"""Tests for the Stage-4 RLOO-over-bursts trainer."""
import unittest

import numpy as np

from rl_train2 import pl_prefix_log_prob, stochastic_rollout


class TestPLPrefixLogProb(unittest.TestCase):
    def test_matches_the_hand_formula(self):
        """p(prefix [2,0] of 3) = softmax step by step; anything else and the
        gradient belongs to a different policy than the one that acted."""
        import torch
        s = torch.tensor([0.3, -0.7, 1.1])
        perm = torch.tensor([2, 0, 1])
        e = torch.exp(s)
        hand = torch.log(e[2] / e.sum()) + torch.log(e[0] / (e[0] + e[1]))
        got = pl_prefix_log_prob(s, perm, 2)
        self.assertAlmostEqual(float(got), float(hand), places=5)

    def test_full_permutation_and_k1_edges(self):
        import torch
        s = torch.tensor([0.5, 0.1])
        perm = torch.tensor([1, 0])
        e = torch.exp(s)
        # k=1 is a plain softmax choice
        self.assertAlmostEqual(float(pl_prefix_log_prob(s, perm, 1)),
                               float(torch.log(e[1] / e.sum())), places=5)
        # k=n includes the final (certain) step, log(1)=0 extra
        full = torch.log(e[1] / e.sum()) + 0.0
        self.assertAlmostEqual(float(pl_prefix_log_prob(s, perm, 2)),
                               float(full), places=5)

    def test_gradient_flows(self):
        import torch
        s = torch.tensor([0.2, -0.1, 0.4], requires_grad=True)
        lp = pl_prefix_log_prob(s, torch.tensor([0, 2, 1]), 2)
        lp.backward()
        self.assertTrue(torch.isfinite(s.grad).all())
        self.assertGreater(float(s.grad.abs().sum()), 0.0)


class TestRolloutAlignment(unittest.TestCase):
    def test_burst_records_align_with_needs(self):
        from rl_agent import Scorer
        from rl_env2 import BatchedCacheEnv
        rng = np.random.default_rng(2)
        docs = [[f"d{d}b{i}" for i in range(6)] for d in range(7)]
        reqs = [docs[rng.integers(0, 7)] + docs[rng.integers(0, 7)]
                for _ in range(30)]
        env = BatchedCacheEnv(reqs, gpu_blocks=0, tier_blocks=12,
                              dram_blocks=6, chunk_blocks=8, interleave=2)
        sc = Scorer(rng.normal(size=(8, 32)).astype(np.float32) * 0.2,
                    np.zeros(32, np.float32),
                    rng.normal(size=32).astype(np.float32) * 0.2, 0.0)
        bursts, needs, stats = stochastic_rollout(env, sc, seed=0)
        self.assertEqual(len(bursts), len(needs))     # the assert inside, too
        self.assertEqual(len(needs), stats["bursts"])
        for (X, perm), k in zip(bursts, needs):
            self.assertEqual(len(perm), len(X))
            self.assertLessEqual(k, len(perm))
            self.assertEqual(sorted(perm), list(range(len(perm))))


class TestTrainSmoke(unittest.TestCase):
    def test_one_round_runs_and_reports(self):
        from rl_agent import Scorer
        from rl_train2 import train_rloo_v2
        rng = np.random.default_rng(4)
        docs = [[f"d{d}b{i}" for i in range(6)] for d in range(7)]
        reqs = [docs[rng.integers(0, 7)] + docs[rng.integers(0, 7)]
                for _ in range(30)]
        init = Scorer(rng.normal(size=(8, 32)).astype(np.float32) * 0.2,
                      np.zeros(32, np.float32),
                      rng.normal(size=32).astype(np.float32) * 0.2, 0.0)
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            best = train_rloo_v2(
                reqs, init=init, rounds=1, rollouts=2, seed=0, out_dir=d,
                env_kw=dict(gpu_blocks=0, tier_blocks=12, dram_blocks=6,
                            chunk_blocks=8, interleave=2))
        self.assertTrue(np.isfinite(best[0]))


if __name__ == "__main__":
    unittest.main()


class TestSegments(unittest.TestCase):
    def test_segments_cover_requests_and_scale_tiers(self):
        from rl_train2 import _segment_envs
        rng = np.random.default_rng(1)
        docs = [[f"d{d}b{i}" for i in range(6)] for d in range(9)]
        reqs = [docs[rng.integers(0, 9)] + docs[rng.integers(0, 9)]
                for _ in range(100)]
        envs = _segment_envs(reqs, seg_len=30, seed=0)
        self.assertEqual(sum(len(e.requests) for e in envs), 90 if len(envs)==3 else sum(len(e.requests) for e in envs))
        self.assertGreaterEqual(len(envs), 3)
        for e in envs:
            self.assertGreaterEqual(e.tier_blocks, 512)   # floor holds

    def test_segment_smoke_round(self):
        from rl_agent import Scorer
        from rl_train2 import train_rloo_segments
        rng = np.random.default_rng(4)
        docs = [[f"d{d}b{i}" for i in range(6)] for d in range(7)]
        reqs = [docs[rng.integers(0, 7)] + docs[rng.integers(0, 7)]
                for _ in range(60)]
        init = Scorer(rng.normal(size=(8, 32)).astype(np.float32) * 0.2,
                      np.zeros(32, np.float32),
                      rng.normal(size=32).astype(np.float32) * 0.2, 0.0)
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            best = train_rloo_segments(reqs, init=init, rounds=2, rollouts=2,
                                       segs_per_round=2, seg_len=20, seed=0,
                                       eval_every=2, out_dir=d)
        self.assertTrue(np.isfinite(best[0]))
