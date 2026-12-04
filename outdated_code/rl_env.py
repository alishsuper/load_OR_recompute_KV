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
from itertools import islice
from collections import OrderedDict
from dataclasses import dataclass, field

from tier_tracker import Tier, TierTracker

INF = float("inf")

N_FEATURES = 8

# DROPPED FEATURES. A feature can only inform this decision if it VARIES ACROSS
# THE CANDIDATES OF ONE DECISION. Four were removed after measurement; the
# evidence is in `data/results/stage1/feature_collapse.json`.
#
#   `in_dram`     0.0 on ALL 512,000 candidate rows at tier 27,000 / DRAM
#                 13,500 / window 256. Structural: candidates are the COLDEST
#                 256 of the tier, DRAM holds the HOTTEST 13,500, so a
#                 candidate is never DRAM-resident.
#   `queue_depth` constant across candidates in 100.0% of decisions, in EVERY
#                 cell. It is a per-decision scalar broadcast to all 256 rows,
#                 so it cannot rank them -- the same defect as `in_dram`,
#                 reintroduced. Queue depth is real information about the
#                 WORLD, just not about which candidate to drop.
#   `age`         either perfectly redundant with `lru_rank` -- identical
#                 |Spearman| to three decimals in all eight cells, because the
#                 candidate window is ordered coldest-first, so age is a
#                 monotone function of position -- or saturated outright
#                 (100% at loaded1200 @18%, where log1p(age)/log1p(100,000)
#                 clips for every candidate). Replaced by `interval_rel`,
#                 which measures reuse PERIOD rather than elapsed time and so
#                 is not a restatement of position.
#   `hits_bucket` identical |Spearman| to `hits` in all eight cells. A
#                 monotone re-encoding of a feature we already pass.
#   `n_requests`  REINSTATED 2026-08-12, replacing raw `hits`, and the story
#                 is a lesson in sim-only conclusions. It was dropped because
#                 `n_requests == hits + 1` on all 20,000 blocks sampled --
#                 true, but only IN SIMULATION. Live, `touch()` fires once per
#                 scheduler step per running request, ~6.1x per logical access
#                 (measured: 3,089,561 touches on 506,552 accesses), so raw
#                 hits mean "scheduler cadence" live and "logical reuse" in
#                 training. The very caveat written here at drop time ("it
#                 could diverge in the live engine... the simulator cannot
#                 produce that") was the correct prediction, drawn backwards:
#                 the cadence-immune counter is the one to FEED, and raw hits
#                 the one to drop. The `reuses` feature is n_requests.
#
# The cost of missing this: every Stage 0/Stage 1 arm was effectively ranking
# on `lru_rank` alone, which IS LRU, which is why capture never moved far off
# zero on the large workloads no matter how much data it was given.
_BLOCK_BYTES = 1          # relative sizes only; the tracker needs *a* size

# Normalisers. Two kinds, deliberately:
#
#  * ABSOLUTE (fixed constants) for quantities with a meaningful natural scale,
#    so a model trained on one workload sees the same scale on another and the
#    live engine needs no warm-up before its features mean anything.
#  * WITHIN-DECISION (min-max over the candidates) for quantities whose scale
#    is set by the workload. This is the direct lesson of `age`: a fixed
#    divisor large enough not to clip on a 506k-touch run compresses the
#    within-window differences to a std of 0.0005, which a float32 MLP cannot
#    use. Normalising against the candidates themselves is scale-free by
#    construction.
#
# Min-max rather than rank: ranks with positional tie-breaking would turn a
# CONSTANT vector into a 0..1 ramp identical to `lru_rank`, fabricating a
# duplicate feature out of no information. Min-max maps ties to a genuine
# constant, which the model can learn to ignore.
_HITS_SCALE = math.log1p(64.0)


def _minmax(vals: list[float]) -> list[float]:
    """Scale to [0,1] against the other candidates; all-equal -> all 0.5.

    0.5 rather than 0.0 so that "no information" sits at the midpoint of the
    feature's range instead of at an endpoint the model may read as an extreme.
    """
    lo = min(vals)
    hi = max(vals)
    if hi - lo < 1e-12:
        return [0.5] * len(vals)
    span = hi - lo
    return [(v - lo) / span for v in vals]


# `_bucket` (the Bayesian access-count bucketing) lived here to back the
# `hits_bucket` feature. It was removed with that feature: its |Spearman|
# against true next-use was identical to plain `hits` in all eight cells, so it
# was a monotone re-encoding of an input the model already had. The bucketing
# itself is still real information about P(reuse) and still lives in
# `sim_bayesian_ties` / `analyze_policy_signal` where the Bayesian baseline
# needs it -- it just never added anything ON TOP OF `hits` as a feature.


def extract_features(candidates, tracker: TierTracker, needed: dict,
                     now: int, queue_depth: int) -> list[list[float]]:
    """Per-candidate features, coldest-first, every value in [0, 1].

    `needed` maps block hash -> (queue_position, block_index), exactly the
    structure `PCRLookAheadLRU.observe_queue` already builds, so the live
    policy can pass its own look-ahead map straight through.

    Bounded to [0,1] by construction: an unbounded feature that only grows in
    a long run would silently move the model off-distribution mid-episode.

    `now` is retained in the signature though no feature reads it any more --
    `age` was the only consumer and it was removed as redundant with
    `lru_rank`. Kept so the live call sites do not all have to change, and
    because a future feature wanting wall-clock would need it back.
    """
    n = max(len(candidates) - 1, 1)
    infos = [tracker.get(key) for key in candidates]
    hits_raw = [float(i.n_requests) if i is not None else 0.0 for i in infos]
    # log BEFORE the min-max: intervals span orders of magnitude, and a single
    # very stale candidate would otherwise squash every other value to ~0.
    iv_raw = [math.log1p(float(i.prev_interval)) if i is not None else 0.0
              for i in infos]
    # Request length was measured at |rho| 0.069-0.082 -- three times `hits` --
    # but with a spread of 0.0001 as an absolute fraction of 512, because all
    # candidates come from similarly sized requests. Rank information present,
    # numeric resolution absent: the `age` failure. Min-max restores the range.
    rlen_raw = [float(i.req_blocks) if i is not None else 0.0 for i in infos]
    hits_rel = _minmax(hits_raw)
    iv_rel = _minmax(iv_raw)
    rlen_rel = _minmax(rlen_raw)

    out: list[list[float]] = []
    for i, key in enumerate(candidates):
        info = infos[i]
        q = needed.get(key)
        if q is None:
            queued, qpos = 0.0, 1.0
        else:
            queued = 1.0
            # Smaller = needed sooner. Normalised by depth so the meaning does
            # not shift when the queue grows.
            qpos = min((q[0] + 1.0) / (queue_depth + 1.0), 1.0)
        block_pos = (1.0 if info is None
                     else info.block_idx / max(info.req_blocks - 1, 1))
        out.append([
            i / n,                                            # 0 lru_rank
            min(math.log1p(hits_raw[i]) / _HITS_SCALE, 1.0),  # 1 hits
            hits_rel[i],                                      # 2 hits_rel
            iv_rel[i],                                        # 3 interval_rel
            min(block_pos, 1.0),                              # 4 block_pos
            rlen_rel[i],                                      # 5 req_len_rel
            queued,                                           # 6 queued
            qpos,                                             # 7 queue_pos
        ])
    return out


# "reuses" is the number of DISTINCT REQUESTS that touched the block
# (tracker.n_requests), NOT raw touch-call hits. Live, touch() fires ~6.1x per
# logical access (3,089,561 touches on 506,552 accesses, measured), so a
# hits-based feature means "scheduler cadence" live and "logical reuse" in
# training -- the sixth train/serve gap. n_requests is cadence-immune by
# construction. In simulation n_requests == hits+1 exactly (the store counts
# as a request-touch but not a hit), so training behaviour is unchanged; only
# the serving semantics are repaired. The rename is deliberate: Scorer.load
# checks feature names, so every pre-rename checkpoint is REJECTED rather than
# silently served with skewed inputs.
FEATURE_NAMES = ("lru_rank", "reuses", "reuses_rel", "interval_rel",
                 "block_pos", "req_len_rel", "queued", "queue_pos")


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

    # Four of the five per-candidate reads come from the tracker's write-through
    # mirror in ONE fancy index rather than a 256-iteration Python loop. That
    # loop was 149.8us of a 170.6us hot path -- and only 14.8us of it was the
    # dict lookups, the rest being list-building and per-call numpy overhead.
    # See TierTracker.raw_rows. Measured 149.8 -> 42.8us at n=256.
    rows, known = tracker.raw_rows(candidates)
    hits = rows[:, 0]
    iv = np.log1p(rows[:, 1])
    bidx = rows[:, 2]
    # An unknown block reports req_blocks 1, matching the reference's
    # `info is None` branch (block_pos 1.0 via the `known` mask below).
    rlen = np.where(known, rows[:, 3], 1.0)

    # The queue map stays a Python lookup: `needed` is rebuilt per scheduler
    # step from live queue contents, so there is nothing stable to mirror.
    qpos_l = [-1.0] * n
    nget = needed.get
    for i, key in enumerate(candidates):
        q = nget(key)
        if q is not None:
            qpos_l[i] = q[0]
    qpos = np.asarray(qpos_l, dtype=np.float32)
    is_q = qpos >= 0.0

    def mm(x):
        """Vectorised `_minmax`; all-equal -> 0.5, matching the reference."""
        lo = float(x.min())
        hi = float(x.max())
        if hi - lo < 1e-12:
            return np.full(n, 0.5, dtype=np.float32)
        return ((x - lo) / (hi - lo)).astype(np.float32)

    out = np.empty((n, N_FEATURES), dtype=np.float32)
    out[:, 0] = np.arange(n, dtype=np.float32) / max(n - 1, 1)
    np.minimum(np.log1p(hits) / _HITS_SCALE, 1.0, out=out[:, 1])
    out[:, 2] = mm(hits)
    out[:, 3] = mm(iv)
    # Unknown blocks report block_pos 1.0 -- treated as request tail, the least
    # shareable position -- matching the reference's `info is None` branch.
    out[:, 4] = np.where(known,
                         np.minimum(bidx / np.maximum(rlen - 1.0, 1.0), 1.0),
                         1.0)
    out[:, 5] = mm(np.where(known, rlen, 0.0))
    out[:, 6] = is_q
    out[:, 7] = np.where(is_q, np.minimum((qpos + 1.0) / (queue_depth + 1.0),
                                          1.0), 1.0)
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
        # Per-request block lists, plus each position's index within its own
        # request and that request's length -- PROMPT-relative, i.e. over the
        # request's FULL block list.
        #
        # This used to be built from `_seq`, the GPU-MISS residue, justified as
        # mirroring `list(job_metadata.keys)` at store time. That was wrong in
        # the same way `enumerate(store_keys)` is wrong live (see
        # queue_inspector.BlockProvenance): dropping prefix hits first rescales
        # a request's tail onto [0,1], so a block 95% of the way through a
        # prompt reads as a prefix block. The feature was DESCRIBED as "the
        # shared system+document prefix sits at low indices and the per-query
        # tail at high ones", which is this definition, not that one.
        #
        # Measured impact of the correction on the four training workloads:
        # the GPU stage drops only 0.4-6.0% of touches (1,755 GPU blocks is
        # ~4 requests, while median reuse distance is 13-150 requests), so the
        # two definitions disagree on 0.4-5.3% of blocks and mean |Spearman|
        # vs next-use is IDENTICAL to three decimals in all eight cells. So
        # this aligns train with serve without invalidating Stage 1 -- but it
        # would matter with a larger GPU cache or shorter reuse distances,
        # where the GPU hit rate is what makes the two diverge.
        self._blocks_of: dict[int, list[str]] = {
            r: list(blocks) for r, blocks in enumerate(requests)
        }
        _idx_in_req: dict[int, dict[str, int]] = {}
        for r, blocks in enumerate(requests):
            pos = _idx_in_req.setdefault(r, {})
            for j, k in enumerate(blocks):
                pos.setdefault(k, j)   # first occurrence wins, as on_store does
        self._bidx: list[int] = [_idx_in_req[r][k]
                                 for k, r in zip(self._seq, self._req_of)]
        self._rlen: list[int] = [len(self._blocks_of[r])
                                 for r in self._req_of]

        # Instrumentation hook; see `_advance`. None by default so training and
        # every existing caller are unaffected.
        self.on_request = None
        # Optional DRAM victim chooser; None keeps the historical LRU. See
        # `_admit_dram` for why this exists.
        self.dram_ranker = None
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
        self._store(key)
        self._admit_dram(key)
        self._pending = None
        self._i += 1
        return self._advance()

    def _store(self, key: str) -> None:
        """Store at the CURRENT position, carrying that position's provenance."""
        self.tracker.on_store(key, Tier.SSD, _BLOCK_BYTES,
                              block_idx=self._bidx[self._i],
                              req_blocks=self._rlen[self._i],
                              req_id=self._req_of[self._i])

    def _advance(self) -> Decision | None:
        """Fast-forward hits and free inserts; stop at the next eviction."""
        while self._i < len(self._seq):
            key = self._seq[self._i]
            self._bump(key)

            if self._req_of[self._i] != self._cur_req:
                self._cur_req = self._req_of[self._i]
                self._refresh_queue()
                # Optional instrumentation hook, no-op unless installed. Exists
                # because CacheEnv models cache MEMBERSHIP only and therefore
                # mispredicted the live result by 150-214ms: it cannot see that
                # a fragmented residency costs more transfer round trips than a
                # contiguous one. A caller can install `on_request` to observe
                # which of the request's blocks are resident and in how many
                # maximal contiguous runs. Behaviour is unchanged when absent.
                # BOTH tiers are passed. Counting runs over the SSD tier alone
                # said m_loo fragments hardest (+60%) while live it did not
                # fragment at all (-1.6% load ops) -- and a live load is served
                # from DRAM or SSD at very different cost, so which tier the
                # contiguity lives in decides whether it is ever paid for.
                if self.on_request is not None:
                    self.on_request(self._cur_req, self._cache, self._dram)

            self.stats.accesses += 1
            if key in self._cache:
                self._cache.move_to_end(key)
                # `req_id` is what the engine's `touch(keys, req_context)`
                # carries; it drives the distinct-request count.
                self.tracker.lookup(key, record=True,
                                    req_id=self._req_of[self._i])
                self._admit_dram(key)       # a hit promotes into the fast tier
                self.stats.hits += 1
                self._i += 1
                continue

            self.stats.misses += 1
            if len(self._cache) < self.tier_blocks:
                self._cache[key] = None
                self._store(key)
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

        DRAM eviction defaults to plain LRU, as it always has. The original
        reasoning was that the agent's prize is the SSD decision (hit vs
        RECOMPUTE) while DRAM only chooses fast-hit vs slow-hit, measured at
        0.003s across every policy in Phase 1.

        THAT REASONING WAS ABOUT VALUE AND MISSED A FIDELITY PROBLEM. Live, the
        policy governs BOTH tiers -- `rank_eviction(Tier.SSD)` for the SSD
        victim ranker and `rank_eviction(...)` again inside the DRAM
        CachePolicy.evict (rlkv_engine_ext.py:192 and :370). With DRAM on LRU
        here, the simulated action space is a strict SUBSET of the live one, so
        every policy trained in this environment is deployed making DRAM
        decisions it never saw -- and dram_runs came out IDENTICAL (426) for
        LRU, both learned checkpoints and Belady, i.e. carrying no signal at
        all. That is the third train/serve gap in this project, after `in_dram`
        and the provenance features, and the worst in kind: the two tiers'
        costs differ by ~50x (a DRAM eviction is a DEMOTION costing ~0.25ms on
        the next hit; an SSD eviction is a real loss costing 1.79-13.6ms), yet
        one ranking function scores both.

        `dram_ranker` closes that gap. Given a callable it picks the DRAM
        victim the way the live CachePolicy does; left None the behaviour is
        byte-for-byte what it was, so training and every existing caller are
        unaffected until they opt in.
        """
        if self.dram_blocks <= 0:
            return
        if key in self._dram:
            self._dram.move_to_end(key)
            return
        self._dram[key] = None
        self.tracker.on_store(key, Tier.DRAM, _BLOCK_BYTES)
        while len(self._dram) > self.dram_blocks:
            if self.dram_ranker is None:
                victim, _ = self._dram.popitem(last=False)
            else:
                # Mirrors the live path exactly: the policy is a synchronous
                # function ranking coldest-first candidates, not an agent being
                # queried by the environment. Windowed to match the engine's
                # own cap on how many candidates a policy may rank per call.
                cands = list(islice(self._dram, self.window))
                victim = self.dram_ranker(cands, self.tracker,
                                          self._needed, self._queue_depth)
                self._dram.pop(victim, None)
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
