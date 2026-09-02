"""Adaptive fetch gate: cap = measured load rate x wait budget, clipped; fixed cap until loads complete.

Learned-controller lane, step 1 (2026-08-28). The same decision as the fixed gate -- defer a fetch
when the expected queueing delay is too long -- with the cap computed from MEASURED throughput.
"""
import os
import sys
import unittest
from unittest import mock

import bounded_fs_tier
from bounded_fs_tier import LoadRateWindow, adaptive_cap, gate_config_from_env

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_bounded_fs_tier import FakeJob, FakeResult, make_tier  # noqa: E402
from vllm.v1.kv_offload.tiering.base import LookupResult  # noqa: E402

MB = 1024 ** 2


class RateWindowTest(unittest.TestCase):
    def test_none_before_any_completion_then_bytes_per_second_over_the_window(self):
        w = LoadRateWindow(2.0)
        self.assertIsNone(w.rate_bps(10.0))
        w.add(10.0, 100 * MB); w.add(11.0, 100 * MB)
        self.assertAlmostEqual(w.rate_bps(11.0), 100 * MB)          # 200 MB over a 2 s window
        self.assertAlmostEqual(w.rate_bps(12.5), 50 * MB)           # the 10.0 completion has aged out
        self.assertIsNone(w.rate_bps(20.0))                          # everything aged out


class CapTest(unittest.TestCase):
    def test_fallback_until_a_rate_exists(self):
        self.assertEqual(adaptive_cap(None, 0.5, 256 * MB, 64 * MB, 2048 * MB), 256 * MB)

    def test_rate_times_budget_clipped(self):
        self.assertEqual(adaptive_cap(400 * MB, 0.5, 256 * MB, 64 * MB, 2048 * MB), 200 * MB)
        self.assertEqual(adaptive_cap(10 * MB, 0.5, 256 * MB, 64 * MB, 2048 * MB), 64 * MB)     # floor
        self.assertEqual(adaptive_cap(8000 * MB, 0.5, 256 * MB, 64 * MB, 2048 * MB), 2048 * MB)  # ceiling

    def test_env_config_defaults_and_overrides(self):
        d = gate_config_from_env({})
        self.assertEqual(d["cap_bytes"], 0); self.assertFalse(d["adaptive"])
        self.assertEqual(d["wait_s"], 0.5); self.assertEqual(d["window_s"], 2.0)
        self.assertEqual(d["cap_min"], 64 * MB); self.assertEqual(d["cap_max"], 2 * 1024 ** 3)
        e = gate_config_from_env({"RLKV_FETCH_GATE_BYTES": "268435456", "RLKV_FETCH_GATE_ADAPTIVE": "1",
                                  "RLKV_FETCH_GATE_WAIT_S": "0.25"})
        self.assertTrue(e["adaptive"]); self.assertEqual(e["cap_bytes"], 256 * MB); self.assertEqual(e["wait_s"], 0.25)


def adaptive_tier(cap=256 * MB, wait_s=0.5, lo=16 * MB, hi=2048 * MB):
    tier, _ = make_tier(capacity_blocks=1000, block_size=MB)
    tier._fetch_gate_bytes = cap
    tier._fetch_gate_adaptive = True
    tier._fetch_gate_wait_s = wait_s
    tier._fetch_gate_cap_lo = lo
    tier._fetch_gate_cap_hi = hi
    tier._load_rate = LoadRateWindow(2.0)
    key = b"\x01" * 16
    tier._resident[key] = True
    return tier, key


class AdaptiveGateTest(unittest.TestCase):
    def test_before_any_completion_the_fixed_cap_decides(self):
        tier, key = adaptive_tier()
        tier._inflight_load_bytes = 300 * MB
        self.assertEqual(tier.lookup(key, None), LookupResult.MISS)      # 300 > 256 fallback
        self.assertEqual(tier.stats["fetch_gate_deferred"], 1)
        self.assertEqual(tier.stats["fetch_gate_cap_bytes"], 256 * MB)

    def test_slow_drive_shrinks_the_cap_below_the_constant(self):
        tier, key = adaptive_tier()
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            tier._load_rate.add(100.0, 200 * MB)        # 100 MB/s over the 2 s window
            tier._inflight_load_bytes = 60 * MB        # under the 256 MB constant ...
            self.assertEqual(tier.lookup(key, None), LookupResult.MISS)  # ... but over 100 MB/s x 0.5 s = 50 MB
        self.assertEqual(tier.stats["fetch_gate_cap_bytes"], 50 * MB)
        self.assertEqual(tier.stats["fetch_gate_rate_bps"], 100 * MB)

    def test_fast_drive_raises_the_cap_above_the_constant(self):
        tier, key = adaptive_tier()
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            tier._load_rate.add(100.0, 4000 * MB)       # 2 GB/s -> cap 1 GB
            tier._inflight_load_bytes = 300 * MB       # the constant would defer this
            self.assertEqual(tier.lookup(key, None), LookupResult.HIT)
        self.assertEqual(tier.stats["fetch_gate_cap_bytes"], 1000 * MB)
        self.assertEqual(tier.stats.get("fetch_gate_deferred", 0), 0)

    def test_completed_loads_feed_the_rate_window(self):
        tier, key = adaptive_tier()
        job = FakeJob("j1", [key])
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=50.0):
            tier._jobs["j1"] = ("load", [key], "r1"); tier._job_pins[key] += 1
            tier._inflight_load_bytes = MB
            with mock.patch.object(bounded_fs_tier.FileSystemTierManager, "get_finished_jobs", return_value=[FakeResult("j1")]):
                list(tier.get_finished_jobs())
            self.assertAlmostEqual(tier._load_rate.rate_bps(50.0), MB / 2.0)
        self.assertEqual(tier._inflight_load_bytes, 0)

    def test_adaptive_off_is_exactly_the_fixed_gate(self):
        tier, key = adaptive_tier()
        tier._fetch_gate_adaptive = False
        tier._load_rate.add(0.0, 200 * MB)
        tier._inflight_load_bytes = 200 * MB
        self.assertEqual(tier.lookup(key, None), LookupResult.HIT)       # 200 <= 256, rate ignored
        self.assertNotIn("fetch_gate_cap_bytes", tier.stats)

    def test_min_max_cap_are_tracked_for_verify_by_effect(self):
        tier, key = adaptive_tier()
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            tier._load_rate.add(100.0, 200 * MB); tier._inflight_load_bytes = 0; tier.lookup(key, None)
            tier._load_rate.add(100.0, 3800 * MB); tier.lookup(key, None)
        self.assertEqual(tier.stats["fetch_gate_cap_min"], 50 * MB)
        self.assertEqual(tier.stats["fetch_gate_cap_max"], 1000 * MB)
        self.assertEqual(tier.stats["fetch_gate_cap_updates"], 2)


if __name__ == "__main__":
    unittest.main()


class HoldLastRateTest(unittest.TestCase):
    """2026-09-03: every banked adaptive arm fell back to the fixed cap at 55-63% of decisions because a 2 s window
    is empty between load bursts. With hold=True the last measured rate carries across empty windows."""

    def test_empty_window_holds_the_last_rate_and_says_so(self):
        w = LoadRateWindow(2.0, hold=True)
        self.assertIsNone(w.rate_bps(10.0))                          # cold start: still the fixed-cap fallback
        self.assertFalse(w.held)
        w.add(10.0, 100 * MB); w.add(11.0, 100 * MB)
        self.assertAlmostEqual(w.rate_bps(11.0), 100 * MB); self.assertFalse(w.held)
        self.assertAlmostEqual(w.rate_bps(20.0), 100 * MB)           # window empty -> held, not None
        self.assertTrue(w.held)
        w.add(30.0, 50 * MB)
        self.assertAlmostEqual(w.rate_bps(30.0), 25 * MB); self.assertFalse(w.held)   # fresh completions win

    def test_hold_off_keeps_the_08_28_semantics(self):
        w = LoadRateWindow(2.0, hold=False)
        w.add(10.0, 100 * MB)
        self.assertIsNone(w.rate_bps(20.0)); self.assertFalse(w.held)

    def test_env_default_is_hold_on_and_zero_turns_it_off(self):
        self.assertTrue(gate_config_from_env({})["hold"])
        self.assertFalse(gate_config_from_env({"RLKV_FETCH_GATE_HOLD": "0"})["hold"])
        self.assertTrue(gate_config_from_env({"RLKV_FETCH_GATE_HOLD": "1"})["hold"])

    def test_tier_counts_holds_and_fallbacks_for_verify_by_effect(self):
        tier, key = adaptive_tier()
        tier._load_rate = LoadRateWindow(2.0, hold=True)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            tier._effective_gate_cap()                               # cold start -> fallback counted
            self.assertEqual(tier.stats.get("fetch_gate_fallbacks", 0), 1)
            tier._load_rate.add(100.0, 800 * MB)                     # 400 MB/s -> cap 200 MB
            self.assertEqual(tier._effective_gate_cap(), 200 * MB)
            self.assertEqual(tier.stats.get("fetch_gate_rate_held", 0), 0)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=130.0):   # window long empty
            cap = tier._effective_gate_cap()
        self.assertEqual(cap, 200 * MB, "a held rate must keep the measured cap, not collapse to the fixed 256 MB")
        self.assertEqual(tier.stats.get("fetch_gate_rate_held", 0), 1)
        self.assertEqual(tier.stats.get("fetch_gate_fallbacks", 0), 1)
