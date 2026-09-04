"""T30 (2026-09-04): the zero-constant rule -- defer a fetch iff the measured expected wait exceeds this request's measured
recompute time. Born from T34b: the throughput rule read Qwen's idle tier as a slow tier and lost 144 ms to always-fetch."""
import os
import sys
import unittest
from unittest import mock

import bounded_fs_tier
from bounded_fs_tier import gate_config_from_env

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_bounded_fs_tier import make_tier, FakeJob, key  # noqa: E402
from bounded_fs_tier import BoundedFileSystemTierManager  # noqa: E402

MB = 1024 ** 2


def wait_tier():
    tier, _ = make_tier(1000, block_size=512 * 1024)           # 512 KB per 16-token block = 32 KB/token
    tier._fetch_gate_bytes = 256 * MB
    tier._fetch_gate_adaptive = False
    tier._wait_mode = True
    tier._wait_tokens_per_block = 16
    tier._wait_prefill_s_per_token = None
    tier._req_decision = {}
    tier._ttft_sticky_s = 120.0
    tier._load_rate = bounded_fs_tier.LoadRateWindow(2.0, hold=True)
    tier._wait_load_t0 = {}; tier._wait_svc_bps = None
    bounded_fs_tier.GPU_BACKLOG.update(tokens=0, t=0.0)
    bounded_fs_tier.REQ_INFO.clear(); bounded_fs_tier.PREFILL_DONE.clear()
    return tier


class WaitRule(unittest.TestCase):
    def test_mode_is_accepted_and_uses_no_cap(self):
        g = gate_config_from_env({"RLKV_FETCH_GATE_MODE": "wait", "RLKV_FETCH_GATE_BYTES": str(256 * MB)})
        self.assertEqual(g["mode"], "wait"); self.assertFalse(g["adaptive"])

    def test_cold_start_fetches(self):
        t = wait_tier(); bounded_fs_tier.record_request("r1", 4096)
        self.assertFalse(t._gate_defers("k", "r1"))                 # no rate, no prefill estimate -> fetch
        self.assertEqual(t.stats["wait_cold_fetch"], 1)

    def test_idle_tier_fetches_even_when_the_delivered_rate_looks_slow(self):
        # T34b's trap: aggregate delivered 50 MB/s because demand was low. The per-load service rate says the drive
        # does 1 GB/s, in-flight is ~0 -> wait 65 ms << recompute 0.6 s -> fetch.
        t = wait_tier(); bounded_fs_tier.record_request("r1", 2048); bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            t._load_rate.add(100.0, 100 * MB)                       # aggregate: 50 MB/s over the 2 s window
            t._wait_note_service(64 * MB, 0.064)                    # one load served at 1 GB/s
            t._inflight_load_bytes = 0
            self.assertFalse(t._gate_defers("k", "r1"))
            self.assertEqual(t.stats["wait_fetch"], 1)
            self.assertLess(t.stats["wait_last_wait_ms"], t.stats["wait_last_recompute_ms"])

    def test_capacity_is_the_larger_of_delivered_and_per_load_service_rate(self):
        t = wait_tier()
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            self.assertIsNone(t._wait_rate_bps(100.0))
            t._wait_note_service(64 * MB, 0.064)
            self.assertAlmostEqual(t._wait_rate_bps(100.0) / MB, 1000, delta=1)
            t._load_rate.add(100.0, 4000 * MB)                      # saturated: aggregate 2 GB/s > per-load
            self.assertAlmostEqual(t._wait_rate_bps(100.0) / MB, 2000, delta=1)

    def test_service_rate_is_measured_per_load_job(self):
        t = wait_tier()
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0), \
                mock.patch.object(BoundedFileSystemTierManager.__bases__[0], "submit_load", lambda self, jm: None):
            t.submit_load(FakeJob(7, [key(2)]))
        self.assertIn(7, t._wait_load_t0)

    def test_saturated_tier_defers_when_the_queue_ahead_exceeds_the_recompute_time(self):
        t = wait_tier(); bounded_fs_tier.record_request("r1", 2048); bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            t._load_rate.add(100.0, 2000 * MB)                      # 1 GB/s
            t._inflight_load_bytes = 900 * MB                       # 0.9 s ahead of us + our 64 MB
            self.assertTrue(t._gate_defers("k", "r1"))
            self.assertEqual(t.stats["wait_defer"], 1)
            self.assertGreater(t.stats["wait_last_wait_ms"], t.stats["wait_last_recompute_ms"])

    def test_one_decision_per_request_is_sticky(self):
        t = wait_tier(); bounded_fs_tier.record_request("r1", 2048); bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            t._load_rate.add(100.0, 2000 * MB); t._inflight_load_bytes = 900 * MB
            self.assertTrue(t._gate_defers("k1", "r1"))
            t._inflight_load_bytes = 0
            self.assertTrue(t._gate_defers("k2", "r1"), "the decision is per request, sticky for the request's lifetime")
        self.assertEqual(t.stats["wait_decisions"], 1)

    def test_prefill_estimate_is_measured_and_updated(self):
        t = wait_tier()
        bounded_fs_tier.record_prefill("a", 1.0, 1000); t._wait_poll_prefill()
        self.assertAlmostEqual(t._wait_prefill_s_per_token, 0.001)
        bounded_fs_tier.record_prefill("b", 2.0, 1000); t._wait_poll_prefill()
        self.assertAlmostEqual(t._wait_prefill_s_per_token, 0.9 * 0.001 + 0.1 * 0.002)

    def test_scheduler_hooks_are_installed_for_the_wait_mode(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "rlkv_engine_ext.py")).read()
        self.assertIn('not in ("cost", "wait", "mtds")', src)

    def test_banner_names_the_rule(self):
        self.assertIn("WAIT-VS-RECOMPUTE GATE ACTIVE", open(os.path.join(os.path.dirname(__file__), "..", "bounded_fs_tier.py")).read())


class StepLevelEstimate(unittest.TestCase):
    """09-04 19:50: the per-request wall-time estimate inflated 15x with batch sharing and tier hits; wait/mtds use step samples."""
    def test_step_samples_feed_the_per_token_estimate(self):
        t = wait_tier()
        bounded_fs_tier.record_prefill("step", 0.512, 2048); t._wait_poll_prefill()     # one 2,048-token step took 512 ms
        self.assertAlmostEqual(t._wait_prefill_s_per_token, 0.00025)
        bounded_fs_tier.record_prefill("step", 0.256, 2048); t._wait_poll_prefill()
        self.assertAlmostEqual(t._wait_prefill_s_per_token, 0.9 * 0.00025 + 0.1 * 0.000125)

    def test_hook_uses_step_accounting_for_wait_and_mtds(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "rlkv_engine_ext.py")).read()
        i = src.index("def _install_prefill_cost_hooks"); body = src[i:]
        self.assertIn('step_mode = os.environ.get("RLKV_FETCH_GATE_MODE") in ("wait", "mtds")', body)
        self.assertIn('_bft.record_prefill("step", now - last_t, last_tok)', body)
        self.assertIn("if npt and comp < npt:", body, "only prefill tokens count, decode tokens are excluded")
        self.assertIn("STEP_MIN_TOKENS, STEP_MAX_S = 64, 5.0", body)


class GpuQueueTerm(unittest.TestCase):
    """09-04 23:10: a fetch overlaps with the GPU queue; a recompute joins it. Llama w5 deferred 35 of 36 without this."""
    def test_long_gpu_backlog_turns_a_deferral_into_a_fetch(self):
        t = wait_tier(); bounded_fs_tier.record_request("r1", 6800); bounded_fs_tier.record_prefill("step", 0.6, 2000)   # 300 us/token
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            t._wait_note_service(64 * MB, 0.075)                    # 853 MB/s: own 6,800 x 32 KB = 212 MB -> 0.25 s ... scale up:
            t._inflight_load_bytes = 3000 * MB                      # 3.5 s of queue ahead -> wait 3.77 s vs recompute 2.04 s -> defer
            bounded_fs_tier.record_backlog(0)
            self.assertTrue(t._gate_defers("k", "r1"))
            t2 = wait_tier(); bounded_fs_tier.record_request("r2", 6800); bounded_fs_tier.record_prefill("step", 0.6, 2000)
            t2._wait_note_service(64 * MB, 0.075); t2._inflight_load_bytes = 3000 * MB
            bounded_fs_tier.record_backlog(20000)                   # 20k queued tokens x 300 us = 6 s of GPU wait: the fetch overlaps -> fetch
            self.assertFalse(t2._gate_defers("k", "r2"))
            self.assertEqual(t2.stats["wait_backlog_tokens"], 20000); self.assertEqual(t2.stats["wait_last_backlog_ms"], 6000)

    def test_stale_backlog_is_ignored(self):
        t = wait_tier(); bounded_fs_tier.record_request("r1", 6800); bounded_fs_tier.record_prefill("step", 0.6, 2000)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            bounded_fs_tier.record_backlog(20000)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=200.0):                  # 100 s later: stale
            t._wait_note_service(64 * MB, 0.075); t._inflight_load_bytes = 3000 * MB
            self.assertTrue(t._gate_defers("k", "r1")); self.assertEqual(t.stats["wait_backlog_tokens"], 0)

    def test_hook_publishes_the_backlog_each_step(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "rlkv_engine_ext.py")).read()
        body = src[src.index("def _install_prefill_cost_hooks"):]
        for k in ("_bft.record_backlog(remaining + waiting_tokens)", "queue_inspector.INSPECTOR.snapshot", "remaining += max(0, npt - comp - int(n))"):
            self.assertIn(k, body, k)

