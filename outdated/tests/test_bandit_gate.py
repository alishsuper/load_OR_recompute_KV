"""FetchDelayBandit: learns the fetch delay from context, fetches when the sampled prediction is
below the recompute cost, falls back to the hand rule while cold, explores with epsilon."""
import unittest

import numpy as np

from bandit_gate import D, FetchDelayBandit, config_from_env, context

MB = 1024 ** 2


def true_delay(x):
    # a synthetic world: 0.2 s base + 1.5 s per 256 MB in flight, rate irrelevant
    return 0.2 + 1.5 * x[1]


class ModelTest(unittest.TestCase):
    def test_context_shape_and_scaling(self):
        x = context(256 * MB, 3, 1e9, 1024 ** 3)
        self.assertEqual(x.shape, (D,)); self.assertEqual(list(x), [1.0, 1.0, 3.0, 1.0, 1.0])
        self.assertEqual(context(0, 0, None, 0)[3], 0.0)

    def test_learns_the_delay_law(self):
        b = FetchDelayBandit(min_updates=5, seed=1)
        rng = np.random.default_rng(0)
        for _ in range(300):
            x = context(int(rng.uniform(0, 512 * MB)), int(rng.integers(0, 8)), rng.uniform(0.2e9, 2e9), 0)
            b.update(x, true_delay(x) + rng.normal(0, 0.05))
        for bytes_ in (0, 128 * MB, 512 * MB):
            x = context(bytes_, 2, 1e9, 0)
            self.assertAlmostEqual(b.predict(x), true_delay(x), delta=0.08)

    def test_cold_start_uses_the_fallback_rule(self):
        b = FetchDelayBandit(min_updates=10)
        x = context(0, 0, 1e9, 0)
        self.assertTrue(b.decide(x, fallback_defer=True))
        self.assertFalse(b.decide(x, fallback_defer=False))
        self.assertEqual(b.n_fallback, 2)

    def test_warm_decisions_follow_the_learned_delay_vs_recompute_cost(self):
        b = FetchDelayBandit(recompute_s=0.5, sigma=0.02, epsilon=0.0, min_updates=5, seed=2)
        rng = np.random.default_rng(3)
        for _ in range(300):
            x = context(int(rng.uniform(0, 512 * MB)), 2, 1e9, 0)
            b.update(x, true_delay(x))
        low = context(0, 2, 1e9, 0)           # delay 0.2 < 0.5 -> fetch
        high = context(256 * MB, 2, 1e9, 0)   # delay 1.7 > 0.5 -> defer
        self.assertFalse(b.decide(low, fallback_defer=True))
        self.assertTrue(b.decide(high, fallback_defer=False))

    def test_epsilon_exploration_fetches_sometimes_when_pessimistic(self):
        b = FetchDelayBandit(recompute_s=0.5, sigma=0.01, epsilon=0.2, min_updates=1, seed=4)
        high = context(512 * MB, 2, 1e9, 0)
        for _ in range(50):
            b.update(high, 3.0)
        fetches = sum(1 for _ in range(400) if not b.decide(high, fallback_defer=True))
        self.assertGreater(fetches, 40); self.assertLess(fetches, 160)
        self.assertEqual(b.n_explore, fetches)

    def test_stats_are_scalars_for_the_stats_line(self):
        b = FetchDelayBandit(min_updates=1)
        b.update(context(MB, 1, 1e9, 0), 0.3); b.decide(context(MB, 1, 1e9, 0), False)
        s = b.stats()
        for k in ("bandit_fetch", "bandit_defer", "bandit_updates", "bandit_w_bytes", "bandit_pred_ms", "bandit_delay_ms"):
            self.assertIn(k, s); self.assertIsInstance(s[k], (int, float))

    def test_env_config(self):
        c = config_from_env({})
        self.assertEqual((c["recompute_s"], c["sigma"], c["epsilon"], c["min_updates"]), (0.5, 0.3, 0.05, 20))
        self.assertEqual(config_from_env({"RLKV_BANDIT_RECOMPUTE_S": "0.8"})["recompute_s"], 0.8)


if __name__ == "__main__":
    unittest.main()
