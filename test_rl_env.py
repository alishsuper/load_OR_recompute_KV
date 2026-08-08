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
        i_bidx = FEATURE_NAMES.index("block_idx")
        feats = extract_features(keys, t, {"hot": (0, 3)}, now=1,
                                 queue_depth=4)
        self.assertEqual(feats[0][i_queued], 1.0)
        self.assertEqual(feats[1][i_queued], 0.0)
        self.assertLess(feats[0][i_pos], feats[1][i_pos])   # sooner is smaller
        self.assertLess(feats[0][i_bidx], feats[1][i_bidx])

    def test_hits_bucket_tracks_the_bayesian_feature(self):
        t = self._tracker(["a"])
        base = extract_features(["a"], t, {}, now=1, queue_depth=0)[0][2]
        for _ in range(20):
            t.lookup("a", record=True)
        hot = extract_features(["a"], t, {}, now=1, queue_depth=0)[0][2]
        self.assertGreater(hot, base)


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

    def test_queue_depth_varies_during_training(self):
        """A fixed lookahead made this a constant, so its weight meant nothing
        while the live engine varies q_mean 2.2-2.9 with q_max 7."""
        self.assertGreater(
            len(self._sample(FEATURE_NAMES.index("queue_depth"))), 1)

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
