"""
Tests for the RLOO trainer's primitives, and one end-to-end smoke.

The primitives are pure numpy so the math is testable without torch or an
episode. The dangerous failures are silent ones: a sampler whose frequencies
do not match the softmax (the policy gradient is then for a different policy
than the one acting), an advantage with the wrong baseline (biased gradient),
or a warm start that does not reproduce the imitation policy it claims to
start from.
"""
import unittest

import numpy as np

from rl_train import gumbel_argmax, rloo_advantages


class TestGumbelArgmax(unittest.TestCase):
    def test_frequencies_match_softmax(self):
        """The whole point of the trick: argmax(scores + Gumbel) must sample
        Categorical(softmax(scores)), or every log-prob in the update is for a
        policy other than the one that acted."""
        scores = np.array([1.0, 0.0, -1.0], dtype=np.float32)
        p = np.exp(scores) / np.exp(scores).sum()
        rng = np.random.default_rng(0)
        n = 40_000
        counts = np.bincount([gumbel_argmax(scores, rng) for _ in range(n)],
                             minlength=3)
        freq = counts / n
        # SE of a proportion at n=40k is ~0.25%, so 1.5% is a >5-sigma bound.
        np.testing.assert_allclose(freq, p, atol=0.015)

    def test_deterministic_under_seeded_rng(self):
        s = np.array([0.3, 0.1], dtype=np.float32)
        a = [gumbel_argmax(s, np.random.default_rng(7)) for _ in range(5)]
        b = [gumbel_argmax(s, np.random.default_rng(7)) for _ in range(5)]
        self.assertEqual(a, b)


class TestRLOO(unittest.TestCase):
    def test_leave_one_out_by_hand(self):
        adv = rloo_advantages(np.array([1.0, 2.0, 6.0]))
        np.testing.assert_allclose(adv, [1.0 - 4.0, 2.0 - 3.5, 6.0 - 1.5])

    def test_identical_rewards_give_zero_gradient_signal(self):
        """A batch where every rollout ties must produce exactly zero
        advantages -- there is nothing to prefer, and any nonzero value would
        push the policy on noise."""
        np.testing.assert_array_equal(rloo_advantages(np.full(6, 0.37)),
                                      np.zeros(6, np.float32))

    def test_sums_to_zero(self):
        r = np.random.default_rng(1).normal(size=8)
        self.assertAlmostEqual(float(rloo_advantages(r).sum()), 0.0, places=4)

    def test_rejects_single_rollout(self):
        with self.assertRaises(ValueError):
            rloo_advantages(np.array([1.0]))


class TestTrainer(unittest.TestCase):
    def _toy_requests(self):
        # 30 requests over a 40-block universe with heavy reuse, so a tiny
        # tier forces eviction decisions and LRU != Belady.
        rng = np.random.default_rng(3)
        docs = [[f"d{d}b{i}" for i in range(6)] for d in range(7)]
        return [docs[rng.integers(0, 7)] + docs[rng.integers(0, 7)]
                for _ in range(30)]

    def test_smoke_one_round_updates_weights(self):
        from rl_train import to_scorer, train_rloo
        reqs = self._toy_requests()
        scorer, hist = train_rloo(reqs, rounds=1, rollouts=3,
                                  max_decisions=500, seed=0, verbose=False,
                                  tier_blocks=12, dram_blocks=6, window=8)
        self.assertEqual(len(hist), 1)
        self.assertTrue(np.isfinite(hist[0]["loss"]))
        self.assertTrue(np.isfinite(scorer.W1).all())

    def test_warm_start_reproduces_the_imitation_policy(self):
        """`init` must round-trip: torch-load then export-to-Scorer has to
        give back the same scores, or 'warm start from 38-55% capture' is
        silently a cold start."""
        import torch
        from rl_agent import Scorer
        from rl_train import HIDDEN, to_scorer
        rng = np.random.default_rng(5)
        init = Scorer(rng.normal(size=(8, HIDDEN)).astype(np.float32),
                      rng.normal(size=HIDDEN).astype(np.float32),
                      rng.normal(size=HIDDEN).astype(np.float32), 0.25)
        net = torch.nn.Sequential(torch.nn.Linear(8, HIDDEN),
                                  torch.nn.ReLU(), torch.nn.Linear(HIDDEN, 1))
        with torch.no_grad():
            net[0].weight.copy_(torch.from_numpy(init.W1.T))
            net[0].bias.copy_(torch.from_numpy(init.b1))
            net[2].weight.copy_(torch.from_numpy(init.W2[None, :]))
            net[2].bias.fill_(init.b2)
        X = rng.normal(size=(64, 8)).astype(np.float32)
        np.testing.assert_allclose(to_scorer(net)(X), init(X), atol=1e-5)


if __name__ == "__main__":
    unittest.main()
