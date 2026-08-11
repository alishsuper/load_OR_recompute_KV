"""
tier_tracker.py -- global logical map of KV cache block locations across
GPU HBM, host DRAM, and NVMe SSD.

This is the *logical* view the RL policy and the baselines both read from and
act on. It deliberately does NOT move data (that's async_executor.py's job) and
does NOT talk to vLLM directly -- it consumes tier-transition events, so it can
be unit-tested at speed without a GPU, and driven in production from vLLM's
OffloadingEvent stream / connector metrics.

Design notes grounded in Phase 0 findings:
  * A block can be resident in MORE THAN ONE tier at once. vLLM's tiering
    manager stores GPU->DRAM and then cascades DRAM->SSD, and a promotion
    copies rather than moves, so "which tier is this block in" is a set, not a
    scalar. Modelling it as a scalar was the first thing that broke when
    reconciling against real event streams.
  * Occupancy is tracked in blocks AND bytes. The RL state space needs
    occupancy *ratios*, and tier capacities are configured in bytes
    (cpu_bytes_to_use), while eviction policies operate on block counts.
"""
from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass, field
from itertools import islice

import numpy as np
from enum import Enum
from typing import Iterable, Iterator


class Tier(Enum):
    """Ordered fastest -> slowest. Order matters: promote = toward GPU."""
    GPU = 0
    DRAM = 1
    SSD = 2

    def __lt__(self, other: "Tier") -> bool:
        return self.value < other.value


class TierError(RuntimeError):
    """Raised on a logically impossible tier transition."""


@dataclass
class BlockInfo:
    """Where one KV block currently lives, and how it's being used."""
    block_hash: str
    size_bytes: int
    tiers: set[Tier] = field(default_factory=set)
    # Monotonic counter of accesses, for LRU/LFU baselines and RL features.
    hits: int = 0
    # Logical clock of last access, set by TierTracker._tick.
    last_access: int = 0

    # -- provenance, added after the Stage 1 feature-collapse diagnostic -----
    # That diagnostic found five of eight features CONSTANT across the 256
    # candidates of a decision, leaving only LRU order to rank on. These four
    # fields exist to differentiate two blocks sitting side by side at the cold
    # tail, which recency and frequency provably cannot. All four are available
    # in the live engine, which is the binding constraint: `submit_store` gets
    # an ORDERED `list(job_metadata.keys)` (position and length) and `touch`
    # carries a `req_context` (request identity).

    # Gap between the last two accesses BY DIFFERENT REQUESTS. 0 until two
    # distinct requests have used the block. This is "how long this block
    # usually waits between users", which `last_access` ("how long since it
    # last ran") cannot express -- and unlike age it is not a monotone function
    # of position in an LRU-ordered window, so it is not a restatement of
    # lru_rank.
    #
    # Measured per REQUEST, not per access, on purpose. One logical access
    # produces several tier events -- vLLM stores GPU->DRAM and cascades
    # DRAM->SSD, and CacheEnv mirrors that -- so an access-to-access gap would
    # read 1 almost everywhere and carry nothing.
    prev_interval: int = 0
    # Clock at the last access by a request other than the one before it; the
    # baseline `prev_interval` is measured from.
    last_req_access: int = 0
    # Position of this block within the request that first stored it, and that
    # request's block count. In a RAG prompt the shared system+document prefix
    # sits at low indices and the per-query tail at high ones, so this
    # separates candidates that every recency signal reports as identical.
    block_idx: int = 0
    req_blocks: int = 1
    # Distinct requests that have touched this block -- sharing breadth. A
    # block hit three times by one request is not the same as one hit once by
    # three, and `hits` conflates them.
    n_requests: int = 0
    # Internal: last request id seen, so n_requests counts DISTINCT requests.
    last_req: object = None

    @property
    def fastest_tier(self) -> Tier | None:
        return min(self.tiers) if self.tiers else None

    @property
    def is_resident(self) -> bool:
        return bool(self.tiers)


@dataclass
class TierStats:
    capacity_bytes: int
    used_bytes: int = 0
    n_blocks: int = 0

    @property
    def occupancy_ratio(self) -> float:
        if self.capacity_bytes <= 0:
            return 0.0
        return self.used_bytes / self.capacity_bytes


class TierTracker:
    """
    Logical block-location map.

    Interface (per spec: narrow and testable):
        on_store(block_hash, tier, size_bytes)  -- block landed in `tier`
        on_evict(block_hash, tier)              -- block dropped from `tier`
        on_promote(block_hash, src, dst)        -- copied toward GPU
        on_demote(block_hash, src, dst)         -- copied away from GPU
        lookup(block_hash) -> Tier | None       -- fastest tier holding it
        occupancy(tier) -> TierStats
        lru_candidates(tier) -> iterator, coldest first

    Error modes: TierError on promote/demote whose source doesn't hold the
    block, or whose direction contradicts the tier ordering. Unknown blocks on
    evict are ignored (idempotent) since vLLM can report an eviction for a
    block we never saw stored.
    """

    def __init__(self, capacities_bytes: dict[Tier, int] | None = None):
        caps = capacities_bytes or {}
        self._blocks: dict[str, BlockInfo] = {}
        # Write-through mirror of the four hot features; see `_sync_row`.
        self._slots: dict[str, int] = {}
        self._free_slots: list[int] = []
        self._n_slots = 0
        self._raw = np.zeros((1024, self._RAW_COLS), dtype=np.float32)
        self._stats: dict[Tier, TierStats] = {
            t: TierStats(capacity_bytes=caps.get(t, 0)) for t in Tier
        }
        # Per-tier recency order, coldest first. OrderedDict as a cheap LRU.
        self._recency: dict[Tier, OrderedDict[str, None]] = {
            t: OrderedDict() for t in Tier
        }
        self._clock = 0
        # Bounded: lookup() is called once per block per touch, and a single
        # 6.8k-token request touches ~420 blocks. An unbounded list grows into
        # the millions over a 100-request run for no benefit -- hit_rate()
        # only ever reads a recent window.
        self.hit_history: deque[bool] = deque(maxlen=100_000)

    # -- internals ---------------------------------------------------------

    def _tick(self) -> int:
        self._clock += 1
        return self._clock

    # -- vectorised feature mirror ----------------------------------------
    # WHY. `extract_features_np` was 149.8us of a 170.6us hot path, and only
    # 14.8us of that was the dict lookups -- the rest was a 256-iteration
    # Python loop building six parallel lists. At ~30,300 rankings per run
    # that cost 40ms/request of TTFT, against a 98.2ms Belady ceiling, which
    # made the capture gate 71-104%: unreachable even by a perfect policy.
    #
    # So the four features the loop read are mirrored into a live float32
    # array and gathered with one fancy index instead. Measured 149.8 ->
    # 42.8us.
    #
    # SINGLE SOURCE OF TRUTH IS BlockInfo. The array is a write-through
    # mirror updated by `_sync_row`, called from the only three methods that
    # mutate these fields (`on_store`, `_touch`, `lookup`). A second source of
    # truth is exactly how `in_dram` and the DAgger ordering bugs happened, so
    # `test_raw_mirror_matches_blockinfo` replays a randomised workload and
    # asserts the two agree for every block.
    _RAW_COLS = 4          # n_requests, prev_interval, block_idx, req_blocks

    def _slot_of(self, info: BlockInfo) -> int:
        slot = self._slots.get(info.block_hash)
        if slot is None:
            # Slots are RELEASED when a block is fully evicted (see on_evict),
            # so `_slots` contains exactly the live blocks. That lets the
            # gather in `raw_rows` do ONE dict lookup per candidate instead of
            # a membership test as well.
            slot = self._free_slots.pop() if self._free_slots else self._n_slots
            if slot == self._n_slots:
                self._n_slots += 1
            self._slots[info.block_hash] = slot
            if slot >= len(self._raw):
                # Amortised growth; blocks are never un-slotted, so a hash that
                # is evicted and later re-stored reuses its row (reset below).
                bigger = np.zeros((max(len(self._raw) * 2, 1024),
                                   self._RAW_COLS), dtype=np.float32)
                bigger[:len(self._raw)] = self._raw
                self._raw = bigger
            # Recycled rows carry the previous occupant's features; zero them
            # so a fresh block never inherits a dead one's hits.
            self._raw[slot] = 0.0
        return slot

    def _sync_row(self, info: BlockInfo) -> None:
        # Slot FIRST: `self._raw[self._slot_of(info)]` evaluates `self._raw`
        # before the index, so it would bind the pre-growth array and then
        # index it with the new out-of-range slot.
        slot = self._slot_of(info)
        r = self._raw[slot]
        r[0] = info.n_requests
        r[1] = info.prev_interval
        r[2] = info.block_idx
        r[3] = info.req_blocks

    def raw_rows(self, candidates):
        """`(rows, known)` for `candidates`, gathered without a Python loop.

        `rows[i]` is `[n_requests, prev_interval, block_idx, req_blocks]`; `known[i]`
        is False for a block the tracker has never seen, whose row is zeros and
        which callers must treat as the `info is None` branch.
        """
        # A LIST COMPREHENSION, not per-element numpy assignment. Writing
        # scalars into a numpy array inside a loop costs several times a list
        # append, and the first version of this method was SLOWER than the
        # Python loop it replaced because of exactly that (128us vs 149us).
        # Build with Python, convert once.
        slots = self._slots
        idx = np.asarray([slots.get(k, -1) for k in candidates], dtype=np.intp)
        known = idx >= 0
        rows = self._raw[np.where(known, idx, 0)]
        if not known.all():
            rows = np.where(known[:, None], rows, 0.0)
        return rows, known

    def _touch(self, info: BlockInfo, req_id: object = None) -> None:
        """Record one access: advance the clock, update the reuse interval and
        the distinct-request count.

        Every path that previously wrote `last_access` routes through here, so
        `prev_interval` cannot silently drift out of step with it.
        """
        now = self._tick()
        if req_id is not None and req_id != info.last_req:
            if info.last_req is not None:
                info.prev_interval = now - info.last_req_access
            info.last_req_access = now
            info.n_requests += 1
            info.last_req = req_id
        info.last_access = now
        self._sync_row(info)

    def _add_to_tier(self, info: BlockInfo, tier: Tier) -> None:
        if tier in info.tiers:
            self._recency[tier].move_to_end(info.block_hash)
            return
        info.tiers.add(tier)
        st = self._stats[tier]
        st.used_bytes += info.size_bytes
        st.n_blocks += 1
        self._recency[tier][info.block_hash] = None

    def _remove_from_tier(self, info: BlockInfo, tier: Tier) -> None:
        if tier not in info.tiers:
            return
        info.tiers.discard(tier)
        st = self._stats[tier]
        st.used_bytes -= info.size_bytes
        st.n_blocks -= 1
        self._recency[tier].pop(info.block_hash, None)

    # -- event intake ------------------------------------------------------

    def on_store(self, block_hash: str, tier: Tier, size_bytes: int, *,
                 block_idx: int | None = None, req_blocks: int | None = None,
                 req_id: object = None) -> None:
        """`block_idx`/`req_blocks` are the block's position within the store
        batch and that batch's size -- in the engine, the index into
        `list(job_metadata.keys)` and its length. Recorded on FIRST store only:
        a block's provenance is the request that put it there, and a later
        re-store by a different request should not rewrite it."""
        info = self._blocks.get(block_hash)
        if info is None:
            info = BlockInfo(block_hash=block_hash, size_bytes=size_bytes)
            if block_idx is not None:
                info.block_idx = block_idx
            if req_blocks is not None:
                info.req_blocks = max(req_blocks, 1)
            self._blocks[block_hash] = info
        elif info.size_bytes != size_bytes:
            # Block size is a function of the model + tokens_per_block, so a
            # mismatch means our accounting has drifted from the engine's.
            raise TierError(
                f"size mismatch for {block_hash}: "
                f"tracked {info.size_bytes}, event says {size_bytes}"
            )
        self._touch(info, req_id)
        self._add_to_tier(info, tier)

    def on_evict(self, block_hash: str, tier: Tier) -> None:
        info = self._blocks.get(block_hash)
        if info is None:
            return  # idempotent: engine may evict a block we never tracked
        self._remove_from_tier(info, tier)
        if not info.is_resident:
            del self._blocks[block_hash]
            # Release the mirror row so `_slots` stays exactly the live set --
            # `raw_rows` relies on that to skip a membership test. The row is
            # zeroed on reuse in `_slot_of`, so a recycled slot can never leak
            # a dead block's features into a live one's.
            slot = self._slots.pop(block_hash, None)
            if slot is not None:
                self._free_slots.append(slot)

    def _move(self, block_hash: str, src: Tier, dst: Tier, promoting: bool) -> None:
        info = self._blocks.get(block_hash)
        if info is None:
            raise TierError(f"unknown block {block_hash}")
        if src not in info.tiers:
            raise TierError(
                f"{'promote' if promoting else 'demote'} {block_hash}: "
                f"source {src.name} does not hold it (in {[t.name for t in info.tiers]})"
            )
        if promoting and not dst < src:
            raise TierError(f"promote must move toward GPU, got {src.name}->{dst.name}")
        if not promoting and not src < dst:
            raise TierError(f"demote must move away from GPU, got {src.name}->{dst.name}")
        self._touch(info)
        self._add_to_tier(info, dst)

    def on_promote(self, block_hash: str, src: Tier, dst: Tier) -> None:
        """Copy toward GPU. Source retains the block (vLLM copies, not moves)."""
        self._move(block_hash, src, dst, promoting=True)

    def on_demote(self, block_hash: str, src: Tier, dst: Tier) -> None:
        """Copy away from GPU. Caller issues on_evict(src) separately if freed."""
        self._move(block_hash, src, dst, promoting=False)

    # -- queries -----------------------------------------------------------

    def lookup(self, block_hash: str, record: bool = True,
               req_id: object = None) -> Tier | None:
        """Fastest tier holding the block, or None. Records a hit/miss.

        `req_id` is the requesting request's identity -- `ReqContext` in the
        engine -- and drives the distinct-request count.
        """
        info = self._blocks.get(block_hash)
        hit = info is not None and info.is_resident
        if record:
            self.hit_history.append(hit)
        if not hit:
            return None
        assert info is not None
        info.hits += 1
        self._touch(info, req_id)
        tier = info.fastest_tier
        if tier is not None:
            self._recency[tier].move_to_end(block_hash)
        return tier

    def occupancy(self, tier: Tier) -> TierStats:
        return self._stats[tier]

    def occupancy_ratios(self) -> dict[Tier, float]:
        """RL state-space feature: occupancy ratio per tier."""
        return {t: self._stats[t].occupancy_ratio for t in Tier}

    def hit_rate(self, window: int | None = None) -> float:
        # deque does not support slicing, so take the tail via islice.
        if window is None:
            hist = list(self.hit_history)
        else:
            n = len(self.hit_history)
            hist = list(islice(self.hit_history, max(0, n - window), n))
        if not hist:
            return 0.0
        return sum(hist) / len(hist)

    def lru_candidates(self, tier: Tier) -> Iterator[str]:
        """Block hashes in `tier`, coldest first -- eviction order for LRU."""
        return iter(list(self._recency[tier]))

    def blocks_in(self, tier: Tier) -> set[str]:
        return {h for h, i in self._blocks.items() if tier in i.tiers}

    def get(self, block_hash: str) -> BlockInfo | None:
        return self._blocks.get(block_hash)

    def __len__(self) -> int:
        return len(self._blocks)

    def __contains__(self, block_hash: object) -> bool:
        return block_hash in self._blocks
