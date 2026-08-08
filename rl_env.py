"""
rl_env.py -- trace-driven cache environment for training the RL tiering agent.

WHY TRAIN IN SIMULATION. A live 1,200-request engine run takes ~30 minutes;
RL needs millions of decisions. Simulation is the only option, and it is
justified rather than assumed here: the structural block model has reproduced
the engine's recorded stream EXACTLY three times --

    short100     42,208 touches / 26,183 unique
    short200     84,416 / 51,107
    loaded1200  506,554 / 307,758

-- each matching the engine trace to the block. So the reuse structure the
agent trains on is the reuse structure it will serve on.

WHY MISS COUNT IS THE OBJECTIVE. This was an open question until the n=1200
sweep. The n=200 run hinted that a clairvoyant miss-minimiser did NOT win on
TTFT (the "dissociation"), which would have meant training on misses was
training on the wrong thing. Powered up, that was refuted: the oracle beats
PCR by 131ms and LRU by 143ms, both |t|>4. Minimising misses IS minimising
TTFT here, so the environment can reward misses directly and the Belady label
below is a legitimate imitation target rather than a proxy of unknown quality.

TRAIN/SERVE CONSISTENCY IS THE DESIGN CONSTRAINT. Every feature must be
computable inside the engine at eviction time, from state the adapter actually
has: the coldest-first candidate list, the `TierTracker`, and the queue view
that `observe_queue` already receives. `extract_features` is therefore shared
verbatim between this environment and the live policy -- there is no separate
"serving" path to drift out of sync. A feature that cannot be computed live is
not allowed here, however predictive it looks offline.

Usage:
    env = CacheEnv(load_engine_trace("data/traces/settle1200.jsonl"))
    obs = env.reset()
    while obs is not None:
        obs = env.step(my_agent(obs.features))
    print(env.stats)
"""
from __future__ import annotations

import math
import random
from collections import OrderedDict
from dataclasses import dataclass, field

from tier_tracker import Tier, TierTracker

INF = float("inf")

N_FEATURES = 8

# DROPPED FEATURE: `in_dram`. It was measured at 0.0 on ALL 512,000 candidate
# rows in the real configuration (tier 27,000 / DRAM 13,500 / window 256) and
# the reason is structural, not a modelling error: eviction candidates are the
# COLDEST 256 of the tier, while DRAM holds the HOTTEST 13,500, so a candidate
# is never DRAM-resident. No amount of DRAM modelling makes it informative for
# the SSD decision. Carrying it would have handed the model a constant input
# whose learned weight is arbitrary. Left documented rather than silently
# deleted because "add a tier-residency feature" is an obvious idea to have
# again later.
_BLOCK_BYTES = 1          # relative sizes only; the tracker needs *a* size

# Normalisers. Fixed constants rather than running statistics so that a model
# trained on one workload sees the same scale on another -- and so the live
# engine needs no warm-up period before its features mean anything.
_HITS_SCALE = math.log1p(64.0)
_AGE_SCALE = math.log1p(100_000.0)
_MAX_BLOCK_IDX = 512.0
_MAX_QUEUE_DEPTH = 16.0


def _bucket(n: int) -> int:
    """BayesianReusePredictor._bucket. Kept as a feature because the calibrated
    version of this signal reaches 83.2% never-again against LRU's 70.3% --
    real information, which that policy's online estimator failed to extract
    (see analyze_bayesian_gap.py). Handing it to the agent as a raw feature
    lets the model learn the mapping instead of assuming a monotone one, which
    matters because P(reuse) is NOT monotone in access count on this workload:
    0.241 at 0 prior accesses, 0.600 at 1, 0.536 at 2-3, 0.167 at 4-15.
    """
    if n <= 0:
        return 0
    if n == 1:
        return 1
    if n < 4:
        return 2
    if n < 16:
        return 3
    return 4


def extract_features(candidates, tracker: TierTracker, needed: dict,
                     now: int, queue_depth: int) -> list[list[float]]:
    """Per-candidate features, coldest-first, every value in [0, 1].

    `needed` maps block hash -> (queue_position, block_index), exactly the
    structure `PCRLookAheadLRU.observe_queue` already builds, so the live
    policy can pass its own look-ahead map straight through.

    Bounded to [0,1] by construction: an unbounded feature that only grows in
    a long run would silently move the model off-distribution mid-episode.
    """
    n = max(len(candidates) - 1, 1)
    depth_feat = min(queue_depth / _MAX_QUEUE_DEPTH, 1.0)
    out: list[list[float]] = []
    for i, key in enumerate(candidates):
        info = tracker.get(key)
        hits = info.hits if info is not None else 0
        last = info.last_access if info is not None else 0
        q = needed.get(key)
        if q is None:
            queued, qpos, bidx = 0.0, 1.0, 1.0
        else:
            queued = 1.0
            # Smaller = needed sooner. Normalised by depth so the meaning does
            # not shift when the queue grows.
            qpos = min((q[0] + 1.0) / (queue_depth + 1.0), 1.0)
            bidx = min(q[1] / _MAX_BLOCK_IDX, 1.0)
        out.append([
            i / n,                                              # 0 lru_rank
            min(math.log1p(hits) / _HITS_SCALE, 1.0),           # 1 hits
            _bucket(hits) / 4.0,                                # 2 hits_bucket
            min(math.log1p(max(now - last, 0)) / _AGE_SCALE, 1.0),  # 3 age
            queued,                                             # 4 queued
            qpos,                                               # 5 queue_pos
            bidx,                                               # 6 block_idx
            depth_feat,                                         # 7 queue_depth
        ])
    return out


FEATURE_NAMES = ("lru_rank", "hits", "hits_bucket", "age",
                 "queued", "queue_pos", "block_idx", "queue_depth")


def extract_features_np(candidates, tracker: TierTracker, needed: dict,
                        now: int, queue_depth: int):
    """Vectorised `extract_features`, for the engine's hot path.

    Identical output, ~4x faster, and the speed is not optional:
    `bench_policy_latency.py` measured the pure-Python version at 232us of the
    342us end-to-end cost, which at the measured call volume (30k-130k
    rankings per 1,200-request run) is up to 44s of added time ON THE
    SCHEDULER THREAD. Bug #1 of this project was precisely that -- hot-path
    ranking cost starved the scheduler, 32/100 requests completed, and every
    policy failed identically, which reads like "no policy helps" rather than
    "the plumbing is too slow".

    The irreducible part is one `tracker.get` per candidate; everything after
    it is done once over an array instead of 256 times in the interpreter.
    `test_features_np_matches_reference` pins the two implementations
    together, so the readable one stays the specification.
    """
    import numpy as np

    n = len(candidates)
    if n == 0:
        return np.zeros((0, N_FEATURES), dtype=np.float32)

    hits_l = [0] * n
    last_l = [0] * n
    qpos_l = [-1.0] * n
    bidx_l = [-1.0] * n
    get, nget = tracker.get, needed.get
    for i, key in enumerate(candidates):
        info = get(key)
        if info is not None:
            hits_l[i] = info.hits
            last_l[i] = info.last_access
        q = nget(key)
        if q is not None:
            qpos_l[i] = q[0]
            bidx_l[i] = q[1]

    hits = np.asarray(hits_l, dtype=np.float32)
    last = np.asarray(last_l, dtype=np.float32)
    qpos = np.asarray(qpos_l, dtype=np.float32)
    bidx = np.asarray(bidx_l, dtype=np.float32)
    is_q = qpos >= 0.0

    out = np.empty((n, N_FEATURES), dtype=np.float32)
    out[:, 0] = np.arange(n, dtype=np.float32) / max(n - 1, 1)
    np.minimum(np.log1p(hits) / _HITS_SCALE, 1.0, out=out[:, 1])
    # Bucket boundaries of `_bucket`: 0 | 1 | 2-3 | 4-15 | 16+
    out[:, 2] = np.searchsorted(np.array([1, 2, 4, 16], dtype=np.float32),
                                hits, side="right") / 4.0
    np.minimum(np.log1p(np.maximum(now - last, 0.0)) / _AGE_SCALE, 1.0,
               out=out[:, 3])
    out[:, 4] = is_q
    out[:, 5] = np.where(is_q, np.minimum((qpos + 1.0) / (queue_depth + 1.0),
                                          1.0), 1.0)
    out[:, 6] = np.where(is_q, np.minimum(bidx / _MAX_BLOCK_IDX, 1.0), 1.0)
    out[:, 7] = min(queue_depth / _MAX_QUEUE_DEPTH, 1.0)
    return out


@dataclass
class Decision:
    """One eviction decision the agent must make."""
    features: list[list[float]]
    candidates: list[str]
    # Index of the block Belady would evict -- the imitation target. Available
    # only in simulation; the live policy never sees it.
    belady_index: int
    # True next-use distance per candidate, INF for never-again. Lets a reward
    # be shaped by HOW wrong a choice was rather than only whether it matched.
    next_use: list[float]


@dataclass
class EpisodeStats:
    accesses: int = 0
    hits: int = 0
    misses: int = 0
    decisions: int = 0
    belady_agreements: int = 0
    never_again_evictions: int = 0
    extra: dict = field(default_factory=dict)

    @property
    def hit_rate(self) -> float:
        return self.hits / self.accesses if self.accesses else 0.0

    @property
    def agreement(self) -> float:
        return (self.belady_agreements / self.decisions
                if self.decisions else 0.0)

    @property
    def never_again_rate(self) -> float:
        return (self.never_again_evictions / self.decisions
                if self.decisions else 0.0)

    def line(self) -> str:
        return (f"accesses={self.accesses} misses={self.misses} "
                f"hit_rate={self.hit_rate:.3f} decisions={self.decisions} "
                f"never_again={self.never_again_rate:.3f} "
                f"belady_agree={self.agreement:.3f}")


class CacheEnv:
    """Replays a recorded trace through the GPU prefix cache and a bounded tier.

    The agent is consulted only where a real policy is consulted: when the tier
    is full and a victim must be chosen from the coldest `window` candidates.
    Hits and non-evicting misses are fast-forwarded.

    Defaults mirror the measured configuration (`run_settle_sweep.sh`): a 1.5GB
    GPU KV cache is 1,755 blocks, and the tier sits at ~9% of the working set,
    which `sim_tier_bound.py` shows is where the LRU-to-Belady gap peaks. Away
    from that ratio there is progressively less for any policy to win -- at
    >=16.8GB on short100 LRU and Belady were byte-identical.
    """

    def __init__(self, requests: list[list[str]], *, gpu_blocks: int = 1755,
                 tier_blocks: int = 27000, dram_blocks: int = 13500,
                 window: int = 256, queue_depths=(0, 1, 2, 2, 3, 3, 4, 5, 7),
                 seed: int = 0):
        """
        `dram_blocks` and `queue_depths` exist to close TRAIN/SERVE GAPS that a
        single-tier, fixed-lookahead environment silently opens:

        * DRAM. Caching is inclusive (DRAM subset of SSD). Modelling it keeps
          the hierarchy faithful and `tracker` occupancy meaningful; it is NOT
          currently read by any feature, because the tier-residency feature it
          was added for turned out to be structurally constant (see the
          N_FEATURES note). Kept because the environment being a correct model
          of the two-tier system is what caught that in the first place, and
          because a DRAM-side action would need it. Default 13,500 matches
          run_settle_sweep.sh. Set 0 to disable.

        * QUEUE DEPTH. A fixed lookahead makes `queue_depth` a constant in
          training (its learned weight then means nothing) and over-populates
          the other queue features relative to reality. The default samples
          the depth per request from the distribution actually measured in the
          engine: q_mean 2.2-2.9, q_max 7, non-empty on ~93% of steps
          (`grep q_mean logs/serve_*_s1200.log`). Change this if the serving
          concurrency changes, or the features go off-distribution.
        """
        self.window = window
        self.tier_blocks = tier_blocks
        self.dram_blocks = dram_blocks
        self.queue_depths = tuple(queue_depths)
        self.lookahead = max(self.queue_depths)
        self.seed = seed
        self._requests = requests
        # Only GPU misses reach the tier; vLLM computes its external hit rate
        # over exactly this residue (scheduler.py:782).
        self._seq, self._req_of = self._gpu_stage(requests, gpu_blocks)
        self._blocks_of: dict[int, list[str]] = {}
        for k, r in zip(self._seq, self._req_of):
            self._blocks_of.setdefault(r, []).append(k)

        self._occ: dict[str, list[int]] = {}
        for i, k in enumerate(self._seq):
            self._occ.setdefault(k, []).append(i)
        self.reset()

    @staticmethod
    def _gpu_stage(requests, cap):
        seq: list[str] = []
        req_of: list[int] = []
        if cap <= 0:
            for r, blocks in enumerate(requests):
                seq.extend(blocks)
                req_of.extend([r] * len(blocks))
            return seq, req_of
        cache: OrderedDict[str, None] = OrderedDict()
        for r, blocks in enumerate(requests):
            for key in blocks:
                if key in cache:
                    cache.move_to_end(key)
                    continue
                seq.append(key)
                req_of.append(r)
                if len(cache) >= cap:
                    cache.popitem(last=False)
                cache[key] = None
        return seq, req_of

    # -- episode ---------------------------------------------------------
    def reset(self) -> Decision | None:
        self.tracker = TierTracker({Tier.DRAM: max(self.dram_blocks, 1),
                                    Tier.SSD: max(self.tier_blocks, 1)})
        self._rng = random.Random(self.seed)
        self._queue_depth = self.queue_depths[0]
        # DRAM is the hot subset of the SSD set, LRU-ordered, exactly as the
        # inclusive hierarchy behaves in the engine.
        self._dram: OrderedDict[str, None] = OrderedDict()
        self._cache: OrderedDict[str, None] = OrderedDict()
        self._ptr = {k: 0 for k in self._occ}
        self._i = 0
        self._cur_req = -1
        self._needed: dict[str, tuple[int, int]] = {}
        self.stats = EpisodeStats()
        self._pending: str | None = None
        return self._advance()

    def step(self, action: int) -> Decision | None:
        """Evict candidates[action], then run on to the next decision."""
        if self._pending is None:
            raise RuntimeError("step() called with no decision pending")
        cands = self._cands
        if not 0 <= action < len(cands):
            raise IndexError(f"action {action} outside 0..{len(cands) - 1}")
        victim = cands[action]
        if self._next_use[action] == INF:
            self.stats.never_again_evictions += 1
        if self._next_use[action] == max(self._next_use):
            self.stats.belady_agreements += 1
        del self._cache[victim]
        self.tracker.on_evict(victim, Tier.SSD)
        # Inclusive caching: losing the SSD copy loses the DRAM copy too.
        if self._dram.pop(victim, "miss") != "miss":
            self.tracker.on_evict(victim, Tier.DRAM)

        key = self._pending
        self._cache[key] = None
        self.tracker.on_store(key, Tier.SSD, _BLOCK_BYTES)
        self._admit_dram(key)
        self._pending = None
        self._i += 1
        return self._advance()

    def _advance(self) -> Decision | None:
        """Fast-forward hits and free inserts; stop at the next eviction."""
        while self._i < len(self._seq):
            key = self._seq[self._i]
            self._bump(key)

            if self._req_of[self._i] != self._cur_req:
                self._cur_req = self._req_of[self._i]
                self._refresh_queue()

            self.stats.accesses += 1
            if key in self._cache:
                self._cache.move_to_end(key)
                self.tracker.lookup(key, record=True)
                self._admit_dram(key)       # a hit promotes into the fast tier
                self.stats.hits += 1
                self._i += 1
                continue

            self.stats.misses += 1
            if len(self._cache) < self.tier_blocks:
                self._cache[key] = None
                self.tracker.on_store(key, Tier.SSD, _BLOCK_BYTES)
                self._admit_dram(key)
                self._i += 1
                continue

            self._pending = key
            return self._make_decision()
        return None

    def _bump(self, key: str) -> None:
        """Advance a key's occurrence cursor past the current position."""
        p = self._ptr[key]
        occ = self._occ[key]
        while p < len(occ) and occ[p] <= self._i:
            p += 1
        self._ptr[key] = p

    def _admit_dram(self, key: str) -> None:
        """Promote into DRAM, evicting the DRAM-LRU if full.

        DRAM eviction here is plain LRU on purpose: in the engine the agent's
        prize is the SSD decision (hit vs RECOMPUTE, up to 162ms/request),
        while the DRAM decision only chooses fast-hit vs slow-hit and measured
        0.003s across every policy in Phase 1. Modelling DRAM at all is for the
        `in_dram` FEATURE, not to hand the agent a second action space.
        """
        if self.dram_blocks <= 0:
            return
        if key in self._dram:
            self._dram.move_to_end(key)
            return
        self._dram[key] = None
        self.tracker.on_store(key, Tier.DRAM, _BLOCK_BYTES)
        while len(self._dram) > self.dram_blocks:
            victim, _ = self._dram.popitem(last=False)
            self.tracker.on_evict(victim, Tier.DRAM)

    def _refresh_queue(self) -> None:
        """The waiting queue as the engine presents it.

        Depth is resampled per request from the measured occupancy
        distribution rather than held fixed -- see the constructor docstring on
        why a constant depth is a train/serve gap.
        """
        self._queue_depth = self._rng.choice(self.queue_depths)
        needed: dict[str, tuple[int, int]] = {}
        for qpos, r in enumerate(range(self._cur_req + 1,
                                       min(self._cur_req + 1
                                           + self._queue_depth,
                                           len(self._requests)))):
            for bidx, bh in enumerate(self._blocks_of.get(r, ())):
                score = (qpos, bidx)
                if bh not in needed or score < needed[bh]:
                    needed[bh] = score
        self._needed = needed

    def _make_decision(self) -> Decision:
        self._cands = list(self._cache)[:self.window]
        self._next_use = [
            self._occ[c][self._ptr[c]] if self._ptr[c] < len(self._occ[c])
            else INF
            for c in self._cands
        ]
        best = max(range(len(self._cands)), key=lambda j: self._next_use[j])
        self.stats.decisions += 1
        feats = extract_features(self._cands, self.tracker, self._needed,
                                 now=self.tracker._clock,
                                 queue_depth=min(self._queue_depth,
                                                 len(self._requests)
                                                 - self._cur_req - 1))
        return Decision(features=feats, candidates=list(self._cands),
                        belady_index=best, next_use=list(self._next_use))


# -- reference agents, for validating the environment --------------------
def agent_lru(obs: Decision) -> int:
    return 0


def agent_belady(obs: Decision) -> int:
    return obs.belady_index


def agent_random(obs: Decision, rng) -> int:
    return rng.randrange(len(obs.candidates))


def run_episode(env: CacheEnv, agent) -> EpisodeStats:
    obs = env.reset()
    while obs is not None:
        obs = env.step(agent(obs))
    return env.stats
