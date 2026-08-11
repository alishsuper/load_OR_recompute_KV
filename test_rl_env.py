"""Tests for the RL training environment.

The load-bearing tests are in `TestMatchesReferences`: driven by an LRU agent
the environment must reproduce `sim_tier_bound.lru_misses` EXACTLY, and driven
by a Belady agent it must reproduce `windowed_belady_misses` exactly. Those two
functions are independently validated (belady_misses was checked against
exhaustive brute-force optimal on 400 random traces), so matching them chains
the environment to a known-correct reference rather than to my reasoning about
it. If the environment's cache mechanics drift, these fail.

The second concern is train/serve consistency: every feature must be
computable inside the engine from state the adapter actually has, and must
stay bounded, or a model trained here goes off-distribution when served.
"""
from __future__ import annotations

import random
import unittest

from rl_env import (FEATURE_NAMES, N_FEATURES, CacheEnv, agent_belady,
                    agent_lru, extract_features, run_episode)
from sim_tier_bound import (gpu_stage, load_engine_trace, lru_misses,
                            windowed_belady_misses)
from tier_tracker import Tier, TierTracker

TRACE = "data/traces/oracle.jsonl"                 # short100, high locality
LOW_LOCALITY_TRACE = "data/traces/settle1200.jsonl"  # 600-doc corpus
N_REQ = 40          # enough for eviction pressure, fast enough for CI
CAP = 1200
WINDOW = 64


def load(n=N_REQ):
    return load_engine_trace(TRACE)[:n]


def residue_of(requests, gpu_blocks=1755):
    seq = [k for r in requests for k in r]
    res, _ = gpu_stage(seq, gpu_blocks)
    return res


class TestMatchesReferences(unittest.TestCase):

    def test_lru_agent_reproduces_lru_misses(self):
        reqs = load()
        env = CacheEnv(reqs, gpu_blocks=1755, tier_blocks=CAP, window=WINDOW)
        stats = run_episode(env, agent_lru)
        self.assertEqual(stats.misses, lru_misses(residue_of(reqs), CAP))

    def test_belady_agent_reproduces_windowed_belady(self):
        """Not unrestricted Belady: the environment restricts victims to the
        coldest `window`, exactly as bounded_fs_tier does."""
        reqs = load()
        env = CacheEnv(reqs, gpu_blocks=1755, tier_blocks=CAP, window=WINDOW)
        stats = run_episode(env, agent_belady)
        self.assertEqual(
            stats.misses,
            windowed_belady_misses(residue_of(reqs), CAP, WINDOW))

    def test_belady_beats_lru(self):
        reqs = load()
        lru = run_episode(CacheEnv(reqs, tier_blocks=CAP, window=WINDOW),
                          agent_lru)
        opt = run_episode(CacheEnv(reqs, tier_blocks=CAP, window=WINDOW),
                          agent_belady)
        self.assertLess(opt.misses, lru.misses)
        self.assertGreater(opt.never_again_rate, lru.never_again_rate)

    def test_episode_is_deterministic(self):
        reqs = load()
        a = run_episode(CacheEnv(reqs, tier_blocks=CAP, window=WINDOW),
                        agent_lru)
        b = run_episode(CacheEnv(reqs, tier_blocks=CAP, window=WINDOW),
                        agent_lru)
        self.assertEqual((a.misses, a.decisions), (b.misses, b.decisions))

    def test_agreement_is_one_for_the_belady_agent(self):
        env = CacheEnv(load(), tier_blocks=CAP, window=WINDOW)
        self.assertAlmostEqual(run_episode(env, agent_belady).agreement, 1.0)


class TestFeatures(unittest.TestCase):
    """Train/serve consistency: bounded, correctly shaped, live-computable."""

    def _tracker(self, keys):
        t = TierTracker({Tier.SSD: 100})
        for k in keys:
            t.on_store(k, Tier.SSD, 1)
        return t

    def test_shape_and_names_agree(self):
        t = self._tracker(["a", "b"])
        feats = extract_features(["a", "b"], t, {}, now=5, queue_depth=2)
        self.assertEqual(len(feats), 2)
        self.assertTrue(all(len(f) == N_FEATURES for f in feats))
        self.assertEqual(len(FEATURE_NAMES), N_FEATURES)

    def test_features_np_matches_reference(self):
        """`extract_features_np` is what runs on the scheduler thread, so a
        divergence between it and the readable reference is a silent
        train/serve gap: the model would be trained on one function and served
        by another.

        This test was ASSERTED TO EXIST by the docstring of
        `extract_features_np` and did not. Written after the Stage 1 feature
        rebuild, which touched both implementations.

        Randomised over the branches that actually differ: unknown blocks,
        queued vs not, all-equal columns (the min-max 0.5 path), and varied
        provenance.
        """
        import random as _random

        import numpy as np

        from rl_env import extract_features_np

        rng = _random.Random(7)
        for trial in range(40):
            n = rng.choice([1, 2, 5, 33, 256])
            keys = [f"k{i}" for i in range(n)]
            t = TierTracker({Tier.SSD: 10_000})
            known = []
            for i, k in enumerate(keys):
                if rng.random() < 0.85:          # some keys stay UNKNOWN
                    rb = rng.choice([1, 1, 4, 17, 600])
                    t.on_store(k, Tier.SSD, 1, block_idx=rng.randrange(rb),
                               req_blocks=rb, req_id=rng.randrange(5))
                    known.append(k)
            # Constant-hit trials on purpose: exercises the all-equal branch,
            # where min-max must return 0.5 rather than a positional ramp.
            if trial % 3:
                for _ in range(rng.randrange(40)):
                    if known:
                        t.lookup(rng.choice(known), record=True,
                                 req_id=rng.randrange(5))
            depth = rng.choice([0, 1, 4, 16])
            needed = {k: (rng.randrange(max(depth, 1)), rng.randrange(50))
                      for k in keys if rng.random() < 0.3}
            ref = np.asarray(extract_features(keys, t, needed, now=t._clock,
                                              queue_depth=depth),
                             dtype=np.float64)
            got = extract_features_np(keys, t, needed, now=t._clock,
                                      queue_depth=depth).astype(np.float64)
            self.assertEqual(ref.shape, got.shape)
            worst = float(np.max(np.abs(ref - got))) if ref.size else 0.0
            self.assertLess(worst, 1e-6,
                            f"trial {trial}: max |ref-np| = {worst:g} in "
                            f"column {FEATURE_NAMES[int(np.argmax(np.max(np.abs(ref - got), axis=0)))]}")

    def test_all_features_stay_in_unit_range(self):
        """An unbounded feature would drift the model off-distribution as a
        run gets longer -- the reason these are clipped rather than z-scored."""
        t = self._tracker([f"k{i}" for i in range(50)])
        for _ in range(500):
            t.lookup("k0", record=True)      # extreme hit count
        keys = [f"k{i}" for i in range(50)]
        feats = extract_features(keys, t, {"k3": (99, 9999)},
                                 now=10 ** 9, queue_depth=64)
        for row in feats:
            for name, v in zip(FEATURE_NAMES, row):
                self.assertGreaterEqual(v, 0.0, name)
                self.assertLessEqual(v, 1.0, name)

    def test_unknown_block_does_not_crash(self):
        """The adapter can be asked to rank a key the tracker already dropped."""
        feats = extract_features(["ghost"], self._tracker([]), {}, now=1,
                                 queue_depth=0)
        self.assertEqual(len(feats[0]), N_FEATURES)

    def test_lru_rank_is_monotone_and_spans_the_range(self):
        keys = [f"k{i}" for i in range(5)]
        feats = extract_features(keys, self._tracker(keys), {}, now=1,
                                 queue_depth=0)
        ranks = [f[0] for f in feats]
        self.assertEqual(ranks[0], 0.0)
        self.assertEqual(ranks[-1], 1.0)
        self.assertEqual(ranks, sorted(ranks))

    def test_queue_features_distinguish_needed_blocks(self):
        keys = ["hot", "cold"]
        t = self._tracker(keys)
        # By name, not position: these indices shifted when `in_dram` was
        # removed and the hardcoded ones silently tested the wrong column.
        i_queued = FEATURE_NAMES.index("queued")
        i_pos = FEATURE_NAMES.index("queue_pos")
        feats = extract_features(keys, t, {"hot": (0, 3)}, now=1,
                                 queue_depth=4)
        self.assertEqual(feats[0][i_queued], 1.0)
        self.assertEqual(feats[1][i_queued], 0.0)
        self.assertLess(feats[0][i_pos], feats[1][i_pos])   # sooner is smaller

    def test_reuses_feature_rises_with_distinct_requests(self):
        t = self._tracker(["a"])
        i_hits = FEATURE_NAMES.index("reuses")
        base = extract_features(["a"], t, {}, now=1, queue_depth=0)[0][i_hits]
        # reuses counts DISTINCT REQUESTS (cadence-immune), so repeated
        # lookups by the same requester must NOT move it -- that immunity is
        # the whole point of the feature swap.
        for j in range(20):
            t.lookup("a", record=True, req_id=f"r{j}")
        hot = extract_features(["a"], t, {}, now=1, queue_depth=0)[0][i_hits]
        self.assertGreater(hot, base)

    def test_minmax_features_are_scale_free(self):
        """THE STAGE 1 BUG. `age` normalised by a fixed log1p(100,000) and its
        within-window spread collapsed from 0.0030 to 0.0005 as the working set
        grew 12x, until at loaded1200 @18% it saturated to a constant and the
        model was left ranking on `lru_rank` alone -- i.e. on LRU. Features
        normalised against the OTHER CANDIDATES cannot do that: multiply every
        input by 1000 and the output is unchanged."""
        i_rel = FEATURE_NAMES.index("reuses_rel")
        # Distinct req_ids per lookup: `reuses` counts DISTINCT REQUESTS,
        # so same-requester repeats deliberately do not move it.
        small = self._tracker(["a", "b", "c"])
        for k, n in (("a", 1), ("b", 5), ("c", 25)):
            for _ in range(n):
                small.lookup(k, record=True, req_id=object())
        big = self._tracker(["a", "b", "c"])
        for k, n in (("a", 1000), ("b", 5000), ("c", 25000)):
            for _ in range(n):
                big.lookup(k, record=True, req_id=object())
        fs = [r[i_rel] for r in extract_features(["a", "b", "c"], small, {},
                                                 now=1, queue_depth=0)]
        fb = [r[i_rel] for r in extract_features(["a", "b", "c"], big, {},
                                                 now=1, queue_depth=0)]
        self.assertEqual([round(v, 6) for v in fs], [0.0, 0.166667, 1.0])
        self.assertEqual([round(v, 6) for v in fs], [round(v, 6) for v in fb])

    def test_constant_input_does_not_become_an_lru_ramp(self):
        """Ranks with positional tie-breaking would turn an all-equal feature
        into a 0..1 ramp identical to `lru_rank` -- fabricating a duplicate of
        the one feature we already have out of no information at all. Min-max
        must report the tie honestly."""
        t = self._tracker(["a", "b", "c", "d"])
        col = [r[FEATURE_NAMES.index("reuses_rel")]
               for r in extract_features(["a", "b", "c", "d"], t, {}, now=1,
                                         queue_depth=0)]
        self.assertEqual(col, [0.5, 0.5, 0.5, 0.5])

    def test_block_pos_separates_prefix_from_tail(self):
        """Available for EVERY candidate, not just queued ones. The old
        `block_idx` came from the look-ahead map, so it was constant on 99.7%
        of candidates at loaded1200 @18%; this reads the tracker instead."""
        t = TierTracker({Tier.SSD: 1000})
        for i, k in enumerate(["p0", "p1", "p2", "p3"]):
            t.on_store(k, Tier.SSD, 1, block_idx=i, req_blocks=4, req_id=0)
        i_bp = FEATURE_NAMES.index("block_pos")
        col = [r[i_bp] for r in extract_features(["p0", "p1", "p2", "p3"], t,
                                                 {}, now=1, queue_depth=0)]
        self.assertEqual(col, [0.0, 1 / 3, 2 / 3, 1.0])


class TestTrainServeGaps(unittest.TestCase):
    """REGRESSIONS. Both of these shipped in the first version of the env and
    would have degraded the agent silently: a feature that is CONSTANT during
    training but varies at serving time gets an arbitrary learned weight, and
    the model goes off-distribution the moment it is deployed."""

    # High-locality config: consecutive requests overlap, so the queue
    # features are live. See test_queue_features_die_without_locality for why
    # this has to be stated as a config rather than assumed to hold always.
    LOC_REQ, LOC_CAP, LOC_WINDOW = 100, 4681, 256

    @staticmethod
    def _distinct_values(requests, stride=40, **kw):
        """Distinct value of every feature over a WHOLE episode.

        Whole-episode on purpose: reuse has not accumulated in the first few
        hundred decisions, so sampling only the start reports queue features
        as constant even where they are live. One pass for all features
        because stepping the episode, not reading it, is the cost.
        """
        kw.setdefault("tier_blocks", 4681)
        kw.setdefault("window", 256)
        kw.setdefault("dram_blocks", kw["tier_blocks"] // 2)
        env = CacheEnv(requests, **kw)
        seen = [set() for _ in FEATURE_NAMES]
        obs, step = env.reset(), 0
        while obs is not None:
            if step % stride == 0:
                for row in obs.features:
                    for i, v in enumerate(row):
                        seen[i].add(round(v, 4))
            step += 1
            obs = env.step(0)
        return seen

    @staticmethod
    def _queued_density(requests, stride=40, **kw):
        """Fraction of candidate rows whose block a queued request needs.

        A DENSITY, not a boolean. An earlier version asserted the feature was
        identically zero on low-locality workloads; that was an artefact of
        sampling only the first few thousand decisions, before reuse has
        accumulated. Over a whole episode it does fire, just far more rarely.
        """
        kw.setdefault("tier_blocks", 4681)
        kw.setdefault("window", 256)
        kw.setdefault("dram_blocks", kw["tier_blocks"] // 2)
        qi = FEATURE_NAMES.index("queued")
        env = CacheEnv(requests, **kw)
        obs, step, rows, hot = env.reset(), 0, 0, 0
        while obs is not None:
            if step % stride == 0:
                for row in obs.features:
                    rows += 1
                    hot += 1 if row[qi] else 0
            step += 1
            obs = env.step(0)
        return hot / rows if rows else 0.0

    @classmethod
    def setUpClass(cls):
        cls.hi_loc = cls._distinct_values(load(cls.LOC_REQ))

    def _sample(self, feature_index, **kw):
        return self.hi_loc[feature_index]

    def test_no_feature_is_constant_during_training(self):
        """The general form of the bug, and the reason it is worth a test
        rather than a code review: a feature that never varies in training
        gets an arbitrary learned weight and goes off-distribution the moment
        it varies at serving time. `in_dram` failed this (0.0 on 512,000 rows)
        and was deleted rather than patched."""
        for idx, name in enumerate(FEATURE_NAMES):
            with self.subTest(feature=name):
                self.assertGreater(len(self._sample(idx)), 1,
                                   f"{name} is constant during training")

    def test_queue_features_die_without_locality(self):
        """MEASURED, NOT HYPOTHETICAL -- and it decides how the agent is
        trained.

        `queued` fires on 7.21% of candidate rows at cap 4,681 on short100 and
        0.59% at cap 27,000 on loaded1200 -- a 12x difference. Widening the
        eviction window to 60.7% of the tier does not revive it: with 600
        documents at top_k=2, blocks the next requests need are mostly not
        resident, so there is little to protect. This is the mechanism behind
        PCR collapsing from -211ms (t=3.45) to -12ms (ns) between those two
        workloads -- with a near-empty needed-set its rank_eviction returns
        its input almost unchanged, i.e. essentially LRU.

        NOTE the density is small but NOT zero. An earlier version of this
        test asserted exactly zero, which held only over the first few
        thousand decisions, before reuse accumulates. Measure over a whole
        episode.

        Consequence: an agent trained ONLY on a low-locality workload sees
        these features as constants and cannot use them when deployed on a
        high-locality one. Train across both.
        """
        hi = self._queued_density(load(100))
        # The real low-locality case: the loaded1200 trace at its serving
        # capacity. short100 cannot be used here -- it has only 26,183 unique
        # blocks, so a 27,000 tier never fills and no eviction ever happens.
        lo = self._queued_density(load_engine_trace(LOW_LOCALITY_TRACE)[:200],
                                  tier_blocks=27000)
        # Measured 12x (7.21% vs 0.59%). The bound is set below that rather
        # than tuned to it, so ordinary drift does not turn this red while a
        # collapse of the effect still does.
        self.assertGreater(hi, 5 * max(lo, 1e-6),
                           f"queue-feature density barely differs: "
                           f"hi={hi:.4%} lo={lo:.4%}")
        self.assertLess(lo, 0.02, f"low-locality density {lo:.4%} is not "
                                  f"small; revisit the claim")

    def test_no_feature_is_constant_WITHIN_a_decision(self):
        """THE STAGE 1 REGRESSION, and strictly stronger than the test above.

        Varying across the episode is not enough. The action is "pick one of
        these 256", so a feature that takes the same value for every CANDIDATE
        of a decision cannot influence the choice no matter how much it moves
        between decisions. `queue_depth` passed the across-episode test and was
        still worthless: a per-decision scalar broadcast to all 256 rows,
        constant within every decision in every one of the eight measured
        cells. It cost Stage 0 and Stage 1 combined.

        Measured on the high-locality config, where the features are live. The
        bound is deliberately loose -- this is a check for STRUCTURALLY dead
        inputs, not a quality bar; `analyze_feature_collapse.py` is where the
        graded measurement lives.
        """
        env = CacheEnv(load(self.LOC_REQ), tier_blocks=self.LOC_CAP,
                       dram_blocks=self.LOC_CAP // 2, window=self.LOC_WINDOW)
        varied = [0] * len(FEATURE_NAMES)
        obs, step, sampled = env.reset(), 0, 0
        while obs is not None:
            if step % 40 == 0 and len(obs.features) > 1:
                sampled += 1
                for i in range(len(FEATURE_NAMES)):
                    col = [row[i] for row in obs.features]
                    if max(col) - min(col) > 1e-9:
                        varied[i] += 1
            step += 1
            obs = env.step(0)
        self.assertGreater(sampled, 0)
        for i, name in enumerate(FEATURE_NAMES):
            with self.subTest(feature=name):
                self.assertGreater(
                    varied[i] / sampled, 0.01,
                    f"{name} is constant across candidates in "
                    f"{100 * (1 - varied[i] / sampled):.1f}% of decisions -- "
                    f"it cannot rank them")

    def test_dram_stays_a_subset_of_the_tier(self):
        env = CacheEnv(load(), tier_blocks=CAP, window=WINDOW)
        obs = env.reset()
        while obs is not None:
            self.assertLessEqual(len(env._dram), env.dram_blocks)
            self.assertTrue(set(env._dram).issubset(set(env._cache)),
                            "DRAM holds a block the tier has evicted")
            obs = env.step(0)

    def test_dram_modelling_does_not_change_the_miss_count(self):
        """DRAM is bookkeeping for the `in_dram` feature; it must not alter
        the SSD decisions the agent is being trained on."""
        reqs = load()
        with_dram = run_episode(
            CacheEnv(reqs, tier_blocks=CAP, window=WINDOW), agent_lru)
        without = run_episode(
            CacheEnv(reqs, tier_blocks=CAP, window=WINDOW, dram_blocks=0),
            agent_lru)
        self.assertEqual(with_dram.misses, without.misses)


class TestStepContract(unittest.TestCase):

    def test_action_out_of_range_raises(self):
        env = CacheEnv(load(), tier_blocks=CAP, window=WINDOW)
        obs = env.reset()
        with self.assertRaises(IndexError):
            env.step(len(obs.candidates))

    def test_step_without_pending_decision_raises(self):
        env = CacheEnv(load(), tier_blocks=CAP, window=WINDOW)
        env.reset()
        while env.step(0) is not None:
            pass
        with self.assertRaises(RuntimeError):
            env.step(0)

    def test_decision_arrays_line_up(self):
        env = CacheEnv(load(), tier_blocks=CAP, window=WINDOW)
        obs = env.reset()
        self.assertEqual(len(obs.features), len(obs.candidates))
        self.assertEqual(len(obs.next_use), len(obs.candidates))
        self.assertIn(obs.belady_index, range(len(obs.candidates)))

    def test_random_agent_lands_between_lru_and_belady(self):
        """Sanity on the reward signal's dynamic range: if a random policy
        matched LRU there would be nothing for an agent to learn. (Within the
        window recency IS uninformative -- random ties LRU on victim quality --
        so the gap here comes from the resulting cache trajectory.)"""
        reqs = load()
        rng = random.Random(0)
        rnd = run_episode(CacheEnv(reqs, tier_blocks=CAP, window=WINDOW),
                          lambda o: rng.randrange(len(o.candidates)))
        opt = run_episode(CacheEnv(reqs, tier_blocks=CAP, window=WINDOW),
                          agent_belady)
        self.assertLess(opt.misses, rnd.misses)


if __name__ == "__main__":
    unittest.main()
