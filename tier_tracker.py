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

    def on_store(self, block_hash: str, tier: Tier, size_bytes: int) -> None:
        info = self._blocks.get(block_hash)
        if info is None:
            info = BlockInfo(block_hash=block_hash, size_bytes=size_bytes)
            self._blocks[block_hash] = info
        elif info.size_bytes != size_bytes:
            # Block size is a function of the model + tokens_per_block, so a
            # mismatch means our accounting has drifted from the engine's.
            raise TierError(
                f"size mismatch for {block_hash}: "
                f"tracked {info.size_bytes}, event says {size_bytes}"
            )
        info.last_access = self._tick()
        self._add_to_tier(info, tier)

    def on_evict(self, block_hash: str, tier: Tier) -> None:
        info = self._blocks.get(block_hash)
        if info is None:
            return  # idempotent: engine may evict a block we never tracked
        self._remove_from_tier(info, tier)
        if not info.is_resident:
            del self._blocks[block_hash]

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
        info.last_access = self._tick()
        self._add_to_tier(info, dst)

    def on_promote(self, block_hash: str, src: Tier, dst: Tier) -> None:
        """Copy toward GPU. Source retains the block (vLLM copies, not moves)."""
        self._move(block_hash, src, dst, promoting=True)

    def on_demote(self, block_hash: str, src: Tier, dst: Tier) -> None:
        """Copy away from GPU. Caller issues on_evict(src) separately if freed."""
        self._move(block_hash, src, dst, promoting=False)

    # -- queries -----------------------------------------------------------

    def lookup(self, block_hash: str, record: bool = True) -> Tier | None:
        """Fastest tier holding the block, or None. Records a hit/miss."""
        info = self._blocks.get(block_hash)
        hit = info is not None and info.is_resident
        if record:
            self.hit_history.append(hit)
        if not hit:
            return None
        assert info is not None
        info.hits += 1
        info.last_access = self._tick()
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
