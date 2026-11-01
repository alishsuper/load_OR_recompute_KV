"""
Tests for the learned eviction arm.

The dangerous failures here are silent ones: a policy that loads mismatched
weights, that gets candidates in the wrong order (making lru_rank a constant),
or that ranks ascending instead of descending. All three would run to
completion and report a policy that merely ties LRU.
"""
import os
import unittest

import numpy as np

from learned_policy import LearnedEvictionPolicy
from rl_agent import Scorer
from rl_env import FEATURE_NAMES, N_FEATURES
from tier_tracker import Tier, TierTracker


def _tracker(n=1000, req_blocks=100):
    tr = TierTracker({Tier.DRAM: 1 << 30})
    for i in range(n):
        tr.on_store(f"k{i:06d}", Tier.DRAM, 1,
                    block_idx=i % req_blocks, req_blocks=req_blocks,
                    req_id=f"r{i // req_blocks}")
    return tr


class _OneFeature(Scorer):
    """Scorer that returns a chosen feature column verbatim."""

    @classmethod
    def picking(cls, col: int) -> "Scorer":
        W1 = np.zeros((N_FEATURES, 2), np.float32)
        W1[col, 0] = 1.0
        W2 = np.array([1.0, 0.0], np.float32)
        return Scorer(W1, np.zeros(2, np.float32), W2, 0.0)


class TestRankingDirection(unittest.TestCase):
    def test_higher_score_is_evicted_first(self):
        """Scorer's contract is "higher = evict sooner"; agent_from_scorer
        takes argmax. Ranking ascending would invert the whole policy and
        still produce a plausible-looking run."""
        tr = _tracker()
        cands = [f"k{i:06d}" for i in range(256)]
        # Feature 0 is lru_rank, which increases along the candidate list.
        p = LearnedEvictionPolicy(tr, scorer=_OneFeature.picking(0))
        out = p.rank_eviction(Tier.DRAM, cands)
        self.assertEqual(out[0], cands[-1], "highest-scoring block not first")
        self.assertEqual(out[-1], cands[0])

    def test_ties_fall_back_to_coldest_first(self):
        """np.argmax returns the FIRST maximum, so a tied group must keep LRU
        order. An unstable sort would make the policy nondeterministic."""
        tr = _tracker()
        cands = [f"k{i:06d}" for i in range(256)]
        p = LearnedEvictionPolicy(tr, scorer=Scorer.zeros())
        self.assertEqual(p.rank_eviction(Tier.DRAM, cands), cands)


class TestRankingIsTotalAndFaithful(unittest.TestCase):
    def test_output_is_a_permutation_of_the_input(self):
        """The adapter refills any unranked candidate, so a dropped block
        turns into a silent LRU fallback rather than an error."""
        tr = _tracker()
        cands = [f"k{i:06d}" for i in range(256)]
        p = LearnedEvictionPolicy(tr, scorer=_OneFeature.picking(4))
        out = p.rank_eviction(Tier.DRAM, cands)
        self.assertEqual(sorted(out), sorted(cands))
        self.assertEqual(len(out), len(set(out)))

    def test_empty_candidates(self):
        p = LearnedEvictionPolicy(_tracker(), scorer=Scorer.zeros())
        self.assertEqual(p.rank_eviction(Tier.DRAM, []), [])
        self.assertEqual(p.stats["empty"], 1)

    def test_block_pos_actually_drives_the_order(self):
        """block_pos is the feature the whole rebuild rested on. If the live
        path fed it a constant this test would fail, which is the point."""
        tr = _tracker(n=300, req_blocks=100)
        cands = [f"k{i:06d}" for i in range(256)]
        p = LearnedEvictionPolicy(tr, scorer=_OneFeature.picking(4))
        out = p.rank_eviction(Tier.DRAM, cands)
        pos = [tr.get(k).block_idx / 99 for k in out]
        self.assertGreater(pos[0], pos[-1],
                           "block_pos did not order the output")


class TestCheckpointDiscipline(unittest.TestCase):
    def test_refuses_to_run_without_a_checkpoint(self):
        old = os.environ.pop("RLKV_MODEL", None)
        try:
            with self.assertRaises(ValueError):
                LearnedEvictionPolicy(_tracker())
        finally:
            if old is not None:
                os.environ["RLKV_MODEL"] = old

    def test_feature_drift_is_refused_not_scored(self):
        """The in_dram class of bug: weights trained on a different feature
        set must not be silently applied."""
        import json
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as f:
            json.dump({"features": ["lru_rank", "age"],
                       "W1": [[0.0]], "b1": [0.0], "W2": [0.0], "b2": 0.0}, f)
            path = f.name
        try:
            with self.assertRaises(ValueError):
                LearnedEvictionPolicy(_tracker(), model_path=path)
        finally:
            os.unlink(path)

    def test_pre_rename_checkpoints_are_rejected(self):
        """The 2026-08-12 feature swap (hits -> reuses) renamed on purpose so
        stale checkpoints cannot be silently served with 6.1x-skewed inputs.
        Loading one must RAISE, not degrade."""
        path = "models/stage1_v2/loo_loaded1200.json"
        if not os.path.exists(path):
            self.skipTest(f"{path} not present")
        with self.assertRaises(ValueError):
            LearnedEvictionPolicy(_tracker(), model_path=path)

    def test_a_current_checkpoint_loads_and_ranks(self):
        import tempfile
        rng = np.random.default_rng(9)
        sc = Scorer(rng.normal(size=(8, 32)).astype(np.float32) * 0.3,
                    np.zeros(32, np.float32),
                    rng.normal(size=32).astype(np.float32) * 0.3, 0.0)
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = f.name
        sc.save(path)
        try:
            tr = _tracker()
            p = LearnedEvictionPolicy(tr, model_path=path)
            cands = [f"k{i:06d}" for i in range(256)]
            out = p.rank_eviction(Tier.DRAM, cands)
            self.assertEqual(sorted(out), sorted(cands))
        finally:
            os.unlink(path)


class TestFusedMatchesNumpy(unittest.TestCase):
    """The serving path is a compiled kernel; the numpy path is the
    specification. This is the middle link of reference -> numpy -> fused, so
    a numba regression cannot silently change what the agent does.

    Bit-equality is NOT asserted: accumulation order differs from numpy's BLAS.
    What must hold is the RANKING, since that is all rank_eviction returns.
    """

    def _case(self, n, known_frac, queued_frac, seed):
        import fast_score
        from rl_env import _HITS_SCALE, extract_features_np
        rng = np.random.default_rng(seed)
        tr = _tracker(n=n + 50, req_blocks=17)
        cands = [f"k{i:06d}" for i in range(n)]
        for k in cands:                     # vary hits so mm() has spread
            for _ in range(int(rng.integers(0, 5))):
                tr.lookup(k, record=False, req_id=object())
        for k in cands[int(n * known_frac):]:   # make a suffix unknown
            tr.on_evict(k, Tier.DRAM)
        needed = {k: (int(rng.integers(0, 4)), 0)
                  for k in cands[:int(n * queued_frac)]}
        qd = 4
        if seed % 2:
            sc = _OneFeature.picking(4)
        else:
            r2 = np.random.default_rng(seed + 100)
            sc = Scorer(r2.normal(size=(8, 32)).astype(np.float32) * 0.3,
                        r2.normal(size=32).astype(np.float32) * 0.1,
                        r2.normal(size=32).astype(np.float32) * 0.3, 0.1)

        X = extract_features_np(cands, tr, needed, 0, qd)
        ref = np.argsort(-sc(X), kind="stable")
        rows, kn = tr.raw_rows(cands)
        nget = needed.get
        qpos = np.asarray([(-1.0 if nget(k) is None else nget(k)[0])
                           for k in cands], dtype=np.float32)
        fused = fast_score.score(rows, kn, qpos, qd, _HITS_SCALE, sc)
        got = np.argsort(-fused, kind="stable")
        np.testing.assert_allclose(fused, sc(X), rtol=1e-4, atol=1e-4)
        self.assertTrue((ref == got).all(),
                        f"fused ranking differs (n={n}, seed={seed})")

    def test_matches_across_shapes(self):
        for seed, (n, kf, qf) in enumerate(
                [(256, 1.0, 0.0), (256, 0.6, 0.3), (64, 1.0, 1.0),
                 (17, 0.5, 0.5), (2, 1.0, 0.0), (1, 1.0, 0.0)]):
            with self.subTest(n=n, known=kf, queued=qf):
                self._case(n, kf, qf, seed)

    def test_all_equal_features_do_not_become_nan(self):
        """`_minmax`'s tie rule (all-equal -> 0.5) is the branch most likely to
        diverge between a vectorised and a scalar implementation."""
        import fast_score
        from rl_env import _HITS_SCALE
        tr = _tracker(n=300, req_blocks=17)
        cands = [f"k{i:06d}" for i in range(64)]
        rows, kn = tr.raw_rows(cands)
        rows[:] = rows[0]                    # every candidate identical
        qpos = np.full(64, -1.0, np.float32)
        out = fast_score.score(rows, kn, qpos, 0, _HITS_SCALE, Scorer.zeros())
        self.assertTrue(np.isfinite(out).all())


class TestQueueWiring(unittest.TestCase):
    def test_observe_queue_builds_the_needed_map(self):
        from baselines import QueuedRequest
        p = LearnedEvictionPolicy(_tracker(), scorer=Scorer.zeros())
        p.observe_queue([QueuedRequest("a", ("x", "y")),
                         QueuedRequest("b", ("y", "z"))])
        # Soonest, most-prefix-critical use wins -- same rule as PCR, so the
        # two arms agree on what "queued" means.
        self.assertEqual(p._needed["y"], (0, 1))
        self.assertEqual(p._needed["z"], (1, 1))
        self.assertEqual(p._queue_depth, 2)

    def test_queue_features_are_live_when_the_queue_is(self):
        from baselines import QueuedRequest
        tr = _tracker()
        cands = [f"k{i:06d}" for i in range(256)]
        p = LearnedEvictionPolicy(tr, scorer=_OneFeature.picking(
            FEATURE_NAMES.index("queued")))
        p.observe_queue([QueuedRequest("a", tuple(cands[:8]))])
        out = p.rank_eviction(Tier.DRAM, cands)
        # Queued blocks score 1.0 and are evicted FIRST by this toy scorer --
        # the point is only that the feature is not constant.
        self.assertEqual(set(out[:8]), set(cands[:8]))


if __name__ == "__main__":
    unittest.main()
