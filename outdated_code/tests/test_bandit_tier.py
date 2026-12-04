"""The bandit inside the tier: mode from the environment, context recorded at the HIT decision,
measured delay fed back on load completion, adaptive-rule fallback while cold."""
import os
import sys
import unittest
from unittest import mock

import bounded_fs_tier
from bandit_gate import FetchDelayBandit
from bounded_fs_tier import LoadRateWindow, gate_config_from_env

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_adaptive_gate import adaptive_tier  # noqa: E402
from test_bounded_fs_tier import FakeJob, FakeResult  # noqa: E402
from vllm.v1.kv_offload.tiering.base import LookupResult  # noqa: E402

MB = 1024 ** 2


def bandit_tier(min_updates=1, **kw):
    tier, key = adaptive_tier(**kw)
    tier._bandit = FetchDelayBandit(recompute_s=0.5, sigma=0.01, epsilon=0.0, min_updates=min_updates, seed=0)
    tier._bandit_ctx = {}
    tier._bandit_job = {}
    return tier, key


class ModeTest(unittest.TestCase):
    def test_mode_env_and_backward_compatibility(self):
        self.assertEqual(gate_config_from_env({})["mode"], "fixed")
        self.assertEqual(gate_config_from_env({"RLKV_FETCH_GATE_ADAPTIVE": "1"})["mode"], "adaptive")
        b = gate_config_from_env({"RLKV_FETCH_GATE_MODE": "bandit"})
        self.assertEqual(b["mode"], "bandit"); self.assertTrue(b["adaptive"], "the bandit's cold fallback is the adaptive rule")


class BanditInTierTest(unittest.TestCase):
    def test_cold_start_defers_exactly_as_the_adaptive_rule(self):
        tier, key = bandit_tier(min_updates=5)
        tier._inflight_load_bytes = 300 * MB         # over the 256 MB fallback cap -> the rule defers
        self.assertEqual(tier.lookup(key, None), LookupResult.MISS)
        tier._inflight_load_bytes = 10 * MB
        self.assertEqual(tier.lookup(key, None), LookupResult.HIT)
        self.assertEqual(tier.stats["bandit_fallback"], 2)
        self.assertIn(key, tier._bandit_ctx, "the fetch decision's context is remembered for feedback")

    def test_fetch_delay_is_fed_back_on_completion(self):
        tier, key = bandit_tier(min_updates=5)
        tier._inflight_load_bytes = 0
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            self.assertEqual(tier.lookup(key, None), LookupResult.HIT)
            tier.submit_load = bounded_fs_tier.BoundedFileSystemTierManager.submit_load.__get__(tier)
            with mock.patch.object(bounded_fs_tier.FileSystemTierManager, "submit_load", return_value=None):
                tier.submit_load(FakeJob("j1", [key]))
        self.assertIn("j1", tier._bandit_job); self.assertNotIn(key, tier._bandit_ctx)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.7):
            with mock.patch.object(bounded_fs_tier.FileSystemTierManager, "get_finished_jobs", return_value=[FakeResult("j1")]):
                list(tier.get_finished_jobs())
        self.assertEqual(tier._bandit.n_updates, 1)
        self.assertAlmostEqual(tier._bandit.last_delay, 0.7, places=6)
        self.assertNotIn("j1", tier._bandit_job)

    def test_warm_model_overrides_the_cap(self):
        tier, key = bandit_tier(min_updates=1)
        # teach it: fetches are cheap regardless of bytes in flight
        for _ in range(60):
            tier._bandit.update(bounded_fs_tier.__dict__.get("np", __import__("numpy")).array([1.0, 1.2, 1.0, 1.0, 0.0]), 0.1)
        tier._inflight_load_bytes = 300 * MB          # the cap alone would defer
        self.assertEqual(tier.lookup(key, None), LookupResult.HIT)
        self.assertGreaterEqual(tier.stats["bandit_fetch"], 1)

    def test_stats_reach_the_stats_dict(self):
        tier, key = bandit_tier(min_updates=5)
        tier.lookup(key, None)
        for k in ("bandit_fetch", "bandit_defer", "bandit_updates", "bandit_fallback"):
            self.assertIn(k, tier.stats)


if __name__ == "__main__":
    unittest.main()
