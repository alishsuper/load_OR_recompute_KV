"""
baselines.py -- reference tiering policies the RL agent must beat.

Three policies, in increasing order of sophistication:
  1. StandardLRU          -- weakest reference point.
  2. PCRLookAheadLRU      -- PCR's look-ahead LRU + queue-based prefetching
                             (arXiv:2603.23049). PRIMARY baseline.
  3. BayesianReusePredictor -- Beta-conjugate reuse prediction
                             (arXiv:2604.26968). SECONDARY baseline.

SCOPE -- read before citing either arm as "the paper's method" (added
2026-08-10, after reading both papers from source):
  * #2 is PCR techniques 1 and 3 of 3. Technique 2, layer-wise overlapping,
    is CUDA-stream pipelining of KV load against prefill compute -- not a
    policy, not implementable behind this interface, and not implemented
    anywhere in this project. It is the largest single contributor PCR
    ablates (17.74% vs 20.86% for prefetching), and PCR never ablates its
    eviction policy separately at all. So this class is "PCR's look-ahead
    eviction", never "PCR".
  * #3 is the Beta-prior block-level predictor only, at four classes. The
    paper's head-granular RoPE-aware EMA eviction is not implemented, and
    the paper's headline TTFT numbers are analytical projections carrying,
    in its own words, "no error bars".
See the CORRECTION blocks in rl-kv-cache-tiering-spec.md for the full note.

These are pure logic over a TierTracker: no vLLM imports, no GPU, no I/O. That
keeps them unit-testable at speed and, more importantly, keeps the *policy*
separable from the engine plumbing so the RL controller can later be dropped
in behind the same interface and compared apples-to-apples.

DESIGN NOTE -- why the baselines deliberately keep promote and demote apart:
both papers treat "bring data in" and "push data out" as separate pipelines,
and that separation is precisely what this project's RL agent is meant to
improve on (see "Why RL Instead of Either Baseline" in the spec). So
`rank_eviction` and `select_prefetch` are independent calls here *on purpose*
-- faithfully reproducing the baselines' structure. The RL policy will
implement the same interface but decide both jointly under one shared PCIe
budget. Do not "fix" this asymmetry in the baselines; it is the thing being
measured against.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from tier_tracker import Tier, TierTracker


@dataclass(frozen=True)
class QueuedRequest:
    """A request waiting in the scheduler queue, with the blocks it will need.

    `block_hashes` is in prefix order -- index 0 is the first block of the
    prompt. Order matters: a prefix cache can only serve a request from its
    start, so an early block is worth more than a late one.
    """
    req_id: str
    block_hashes: tuple[str, ...]


@dataclass(frozen=True)
class PrefetchAction:
    block_hash: str
    src: Tier
    dst: Tier


class TieringPolicy(ABC):
    """Common interface for baselines and (later) the RL controller."""

    name: str = "abstract"

    def __init__(self, tracker: TierTracker):
        self.tracker = tracker

    def observe_queue(self, pending: Sequence[QueuedRequest]) -> None:
        """Called each scheduling step with the current waiting queue."""

    @abstractmethod
    def rank_eviction(self, tier: Tier,
                      candidates: Sequence[str] | None = None) -> list[str]:
        """Blocks in `tier`, best-to-evict FIRST.

        `candidates` restricts the ranking to a specific set. The engine
        adapter needs this: vLLM's CachePolicy owns the authoritative set of
        *evictable* blocks (ref_cnt == 0, not protected), which is a subset of
        what the tracker knows about. Ranking the tracker's full set and
        filtering afterwards would silently rank blocks the engine cannot
        actually evict. When None, falls back to the tracker's own order.
        """

    def select_prefetch(self, max_blocks: int) -> list[PrefetchAction]:
        """Blocks to promote this step, most valuable first.

        Simulation-side entry point: it discovers candidates from the tracker,
        which requires the tracker to know what lives in every tier.
        """
        return []

    def rank_prefetch(self, candidates: Sequence[str],
                      max_blocks: int) -> list[str]:
        """Order engine-supplied prefetch candidates, most valuable first.

        Engine-side counterpart to `select_prefetch`, mirroring how
        `rank_eviction` takes candidates. It exists because inside vLLM the
        tracker only ever learns about the DRAM tier -- the adapter is a
        DRAM `CachePolicy` and never sees SSD contents -- so
        `select_prefetch`'s scan of `tracker.blocks_in(Tier.SSD)` is always
        empty and the whole mechanism was silently inert. The engine knows
        which queued blocks are actually resident on SSD; the policy's job is
        only to say which of them are worth the PCIe budget.

        Returning fewer than `max_blocks` (or none) is a real decision: it
        declines to spend bandwidth.
        """
        return []

    # Feedback hooks. Default no-ops; learning policies override.
    def on_hit(self, block_hash: str) -> None: ...
    def on_miss(self, block_hash: str) -> None: ...
    def on_evicted(self, block_hash: str, tier: Tier) -> None: ...


class StandardLRU(TieringPolicy):
    """Weakest reference: pure recency, no queue awareness, no prefetching."""

    name = "standard_lru"

    def rank_eviction(self, tier: Tier,
                      candidates: Sequence[str] | None = None) -> list[str]:
        if candidates is not None:
            # Caller's order is already recency-ordered (coldest first).
            return list(candidates)
        # TierTracker maintains coldest-first order already.
        return list(self.tracker.lru_candidates(tier))


class PCRLookAheadLRU(TieringPolicy):
    """
    PCR's primary techniques, reimplemented from the paper description.

    1. Look-ahead LRU: blocks that pending queue requests will need are
       PROTECTED from eviction -- evict unneeded blocks first (by recency),
       and only fall back to needed ones when there is nothing else. This is
       the "use the queue, not just recency" idea.
    2. Queue-based prefetching: proactively promote blocks that pending
       requests need but that are not yet in GPU, ordered by how soon the
       request is expected to run and how early the block sits in its prompt.

    Ambiguity resolved by assumption (PCR does not specify, no code released):
    when several queued requests need a block, we score it by its EARLIEST
    (queue_position, block_index) -- i.e. the soonest and most-prefix-critical
    use wins. Prefetch order follows that score ascending.
    """

    name = "pcr_lookahead_lru"

    def __init__(self, tracker: TierTracker):
        super().__init__(tracker)
        # block -> best (queue_pos, block_idx) seen in the current queue
        self._needed: dict[str, tuple[int, int]] = {}

    def observe_queue(self, pending: Sequence[QueuedRequest]) -> None:
        needed: dict[str, tuple[int, int]] = {}
        for qpos, req in enumerate(pending):
            for bidx, bh in enumerate(req.block_hashes):
                score = (qpos, bidx)
                if bh not in needed or score < needed[bh]:
                    needed[bh] = score
        self._needed = needed

    def rank_eviction(self, tier: Tier,
                      candidates: Sequence[str] | None = None) -> list[str]:
        lru = (list(candidates) if candidates is not None
               else list(self.tracker.lru_candidates(tier)))
        unneeded = [b for b in lru if b not in self._needed]
        needed = [b for b in lru if b in self._needed]
        # Protected blocks go last, and among them the LATEST-needed first,
        # so the soonest-needed block is the very last thing evicted.
        needed.sort(key=lambda b: self._needed[b], reverse=True)
        return unneeded + needed

    def select_prefetch(self, max_blocks: int) -> list[PrefetchAction]:
        if max_blocks <= 0:
            return []
        actions: list[PrefetchAction] = []
        for bh, _score in sorted(self._needed.items(), key=lambda kv: kv[1]):
            info = self.tracker.get(bh)
            if info is None or not info.is_resident:
                continue  # not cached anywhere; nothing to promote
            src = info.fastest_tier
            if src is None or src == Tier.GPU:
                continue  # already as fast as it gets
            # Promote one step toward GPU: SSD->DRAM, DRAM->GPU. One hop per
            # step mirrors the cascade structure rather than teleporting
            # SSD->GPU, which the hardware cannot do directly anyway.
            dst = Tier(src.value - 1)
            actions.append(PrefetchAction(bh, src, dst))
            if len(actions) >= max_blocks:
                break
        return actions

    def rank_prefetch(self, candidates: Sequence[str],
                      max_blocks: int) -> list[str]:
        # PCR technique 3: promote what the queue will need, soonest first.
        # Same (queue_pos, block_idx) score as eviction uses, so protection
        # and prefetching agree on what "soon" means. A candidate absent from
        # _needed is not queue-relevant and is not prefetched at all.
        scored = [(self._needed[b], b) for b in candidates if b in self._needed]
        scored.sort()
        return [b for _, b in scored[:max_blocks]]


@dataclass
class BetaPrior:
    """Beta(alpha, beta) posterior over the reuse probability of a class."""
    alpha: float = 1.0
    beta: float = 1.0

    @property
    def mean(self) -> float:
        return self.alpha / (self.alpha + self.beta)

    def update(self, reused: bool) -> None:
        if reused:
            self.alpha += 1.0
        else:
            self.beta += 1.0


class BayesianReusePredictor(TieringPolicy):
    """
    Simplified reuse predictor from arXiv:2604.26968.

    Scope, per the spec's recommendation: the three-tier reuse-prediction
    CORE only -- no six-tier CXL/RDMA hierarchy, no RoPE-aware head-granular
    eviction. What is reproduced is the mechanism that matters here: Beta
    conjugate priors over (block-type, transition-type) pairs driving
    promote/demote proactively rather than reacting to a miss.

    Class key (our stand-in for the paper's block-type/transition-type):
    (current fastest tier, bucketed access count). Blocks that behave alike
    share statistics, so a never-before-seen block inherits a useful prior
    from its class instead of starting blind -- which is the entire point of
    the conjugate-prior approach.
    """

    name = "bayesian_reuse"

    def __init__(self, tracker: TierTracker, prior_alpha: float = 1.0,
                 prior_beta: float = 1.0):
        super().__init__(tracker)
        self._prior = (prior_alpha, prior_beta)
        self._classes: dict[tuple, BetaPrior] = defaultdict(
            lambda: BetaPrior(*self._prior))

    @staticmethod
    def _bucket(n: int) -> int:
        if n <= 0:
            return 0
        if n == 1:
            return 1
        if n < 4:
            return 2
        if n < 16:
            return 3
        return 4

    def _hits(self, block_hash: str) -> int:
        # The block may already be gone from the tracker (callers are free to
        # report an eviction after applying it), so read hits defensively.
        info = self.tracker.get(block_hash)
        return info.hits if info is not None else 0

    def _class_of(self, block_hash: str) -> tuple:
        info = self.tracker.get(block_hash)
        if info is None:
            return (Tier.SSD, 0)
        tier = info.fastest_tier or Tier.SSD
        return (tier, self._bucket(info.hits))

    def reuse_probability(self, block_hash: str) -> float:
        return self._classes[self._class_of(block_hash)].mean

    # -- PREDICT-THEN-OBSERVE conjugate updates -------------------------
    #
    # Each resident block is in an "episode": it entered some class, and the
    # episode ends either in a hit (success for that class) or an eviction
    # with no further hit (failure for that class). A hit closes one episode
    # and opens the next in the block's new, higher class.
    #
    # The class must therefore be the one held BEFORE the event. The original
    # code scored the post-event class, which made the update tautological:
    # `TierTracker.lookup()` increments `info.hits` before the caller reports
    # `on_hit()`, so a block hit for the first time already read hits=1 and
    # credited bucket 1. Bucket 0 could then never receive a positive update
    # -- over a 100-request replay it took 34,143 failures and zero successes,
    # pinning it at mean=0.0000 while every ever-hit bucket pinned at ~1.0.
    # The posterior encoded "blocks that have been hit have been hit" (one
    # bit), discarded recency whenever it reordered, and ranked buckets 1-3 by
    # sample-size noise -- which came out inverted, evicting the hottest
    # blocks first. It lost to plain LRU: regret_rate 0.345 vs 0.335.

    def on_hit(self, block_hash: str) -> None:
        # hits already includes THIS hit, so the episode being closed started
        # one hit ago.
        prev = max(self._hits(block_hash) - 1, 0)
        info = self.tracker.get(block_hash)
        tier = (info.fastest_tier or Tier.SSD) if info is not None else Tier.SSD
        self._classes[(tier, self._bucket(prev))].update(reused=True)

    def on_miss(self, block_hash: str) -> None:
        # A miss is evidence about the class we *would* have assigned it.
        self._classes[(Tier.SSD, 0)].update(reused=False)

    def on_evicted(self, block_hash: str, tier: Tier) -> None:
        # The episode ended without another hit -- a failure for the class the
        # block was sitting in. `tier` is authoritative: it is the tier the
        # eviction actually happened in, which the tracker may already have
        # dropped by the time this is reported.
        self._classes[(tier, self._bucket(self._hits(block_hash)))].update(
            reused=False)

    def rank_eviction(self, tier: Tier,
                      candidates: Sequence[str] | None = None) -> list[str]:
        cands = (list(candidates) if candidates is not None
                 else list(self.tracker.lru_candidates(tier)))
        # Least likely to be reused goes first. Ties break on LRU order, which
        # the sort's stability preserves.
        return sorted(cands, key=self.reuse_probability)

    def rank_prefetch(self, candidates: Sequence[str],
                      max_blocks: int) -> list[str]:
        # Highest predicted reuse probability first -- the same posterior that
        # drives eviction, applied in the opposite direction.
        return sorted(candidates, key=self.reuse_probability,
                      reverse=True)[:max_blocks]

    def select_prefetch(self, max_blocks: int) -> list[PrefetchAction]:
        if max_blocks <= 0:
            return []
        scored: list[tuple[float, str, Tier]] = []
        for tier in (Tier.DRAM, Tier.SSD):
            for bh in self.tracker.blocks_in(tier):
                info = self.tracker.get(bh)
                if info is None or info.fastest_tier == Tier.GPU:
                    continue
                src = info.fastest_tier
                if src is None or src == Tier.GPU:
                    continue
                scored.append((self.reuse_probability(bh), bh, src))
        scored.sort(key=lambda t: -t[0])
        actions = []
        seen: set[str] = set()
        for _p, bh, src in scored:
            if bh in seen:
                continue
            seen.add(bh)
            actions.append(PrefetchAction(bh, src, Tier(src.value - 1)))
            if len(actions) >= max_blocks:
                break
        return actions


POLICIES: dict[str, type[TieringPolicy]] = {
    StandardLRU.name: StandardLRU,
    PCRLookAheadLRU.name: PCRLookAheadLRU,
    BayesianReusePredictor.name: BayesianReusePredictor,
}


# Deliberately NOT in POLICIES: belady_oracle is a measuring instrument, not a
# baseline. It reads the future off a recorded trace, so it can never ship --
# but it prices how much any policy could win, which is what tells us whether
# the RL agent has room to work. Imported lazily because belady_oracle imports
# TieringPolicy from this module.
_INSTRUMENTS = {"belady_oracle", "chunk_belady_oracle"}


def make_policy(name: str, tracker: TierTracker) -> TieringPolicy:
    if name in _INSTRUMENTS:
        # chunk_belady_oracle evicts RUNS rather than blocks -- same
        # clairvoyance, different action granularity. It exists because
        # per-block scoring shattered prefixes live (+23.7% load ops for +2.3%
        # bytes) and cost 109ms despite a BETTER hit rate.
        from belady_oracle import BeladyOracle, ChunkBeladyOracle
        cls = ChunkBeladyOracle if name == "chunk_belady_oracle" else BeladyOracle
        return cls(tracker)
    if name == "learned_eviction":
        # Imported lazily: it pulls in numpy and rl_env, which the three
        # heuristics do not need, and this module is imported inside
        # EngineCore where import cost is startup latency.
        from learned_policy import LearnedEvictionPolicy
        return LearnedEvictionPolicy(tracker)
    if name not in POLICIES:
        raise ValueError(f"unknown policy {name!r}; have "
                         f"{sorted(POLICIES) + sorted(_INSTRUMENTS) + ['learned_eviction']}")
    return POLICIES[name](tracker)
