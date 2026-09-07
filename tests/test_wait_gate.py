"""T30 (2026-09-04): the zero-constant rule -- defer a fetch iff the measured expected wait exceeds this request's measured
recompute time. Born from T34b: the throughput rule read Qwen's idle tier as a slow tier and lost 144 ms to always-fetch."""
import json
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
        self.assertIn('not in ("cost", "wait", "mtds", "ttft")', src)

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


class HybridFloorAndDecisionLog(unittest.TestCase):
    """T24 (09-05): the TTFT learner's floor is the wait rule; T37: every wait decision is logged with its priced inputs."""
    def test_config_flags(self):
        g = gate_config_from_env({"RLKV_FETCH_GATE_MODE": "ttft", "RLKV_FETCH_GATE_BYTES": str(256 * MB), "RLKV_TTFT_FLOOR": "wait", "RLKV_WAIT_DECISION_LOG": "/tmp/x.jsonl"})
        self.assertTrue(g["wait_floor"]); self.assertEqual(g["wait_log"], "/tmp/x.jsonl")
        self.assertFalse(gate_config_from_env({"RLKV_FETCH_GATE_MODE": "wait", "RLKV_FETCH_GATE_BYTES": "1"})["wait_floor"])

    def test_non_sticky_pricing_leaves_no_record_for_the_learner_to_collide_with(self):
        t = wait_tier(); bounded_fs_tier.record_request("r1", 6800); bounded_fs_tier.record_prefill("step", 0.6, 2000)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            t._wait_note_service(64 * MB, 0.075); t._inflight_load_bytes = 3000 * MB
            self.assertTrue(t._wait_defers("r1", sticky=False))
            self.assertNotIn("r1", t._req_decision)
            self.assertTrue(t._wait_defers("r1"))            # the sticky call records
            self.assertIn("r1", t._req_decision)

    def test_decision_log_rows_carry_the_priced_inputs(self):
        import tempfile, json as _json
        t = wait_tier(); d = tempfile.mkdtemp(); t._wait_log_path = os.path.join(d, "w.jsonl"); t._wait_log_buf = []
        bounded_fs_tier.record_prefill("step", 0.6, 2000)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            t._wait_note_service(64 * MB, 0.075)
            for i in range(25):
                bounded_fs_tier.record_request(f"r{i}", 6800); t._inflight_load_bytes = 3000 * MB if i % 2 else 0
                t._gate_defers("k", f"r{i}")
        rows = [_json.loads(l) for l in open(t._wait_log_path)]
        self.assertGreaterEqual(len(rows), 20)
        for k in ("req_id", "tokens", "inflight", "rate", "backlog", "wait_s", "backlog_s", "rec_s", "c_us", "defer"):
            self.assertIn(k, rows[0], k)
        self.assertTrue(any(r["defer"] for r in rows) and any(not r["defer"] for r in rows))

    def test_ttft_dispatch_uses_the_wait_floor_and_hooks_install(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "bounded_fs_tier.py")).read()
        self.assertIn('base = self._wait_defers(req_id, sticky=False) if getattr(self, "_wait_floor", False) else over_cap', src)
        ext = open(os.path.join(os.path.dirname(__file__), "..", "rlkv_engine_ext.py")).read()
        self.assertIn('os.environ.get("RLKV_TTFT_FLOOR", "") == "wait")', ext); self.assertIn('not in ("cost", "wait", "mtds", "ttft")', ext)


class BacklogAlpha(unittest.TestCase):
    """T56 (09-07): the GPU-queue term's coefficient. T37b priced 2,548 ms of headroom and localised it here -- the term
    credits a fetch with fully overlapping the GPU queue, which a saturated drive does not honour."""

    def saturated(self, alpha):
        t = wait_tier(); t._wait_backlog_alpha = alpha
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)          # c = 300 us/token
        return t

    def decide(self, t, rid, tokens=2048, inflight=900 * MB, backlog_tokens=0):
        bounded_fs_tier.record_request(rid, tokens)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            t._load_rate = bounded_fs_tier.LoadRateWindow(2.0, hold=True)
            t._load_rate.add(100.0, 2000 * MB); t._inflight_load_bytes = inflight
            bounded_fs_tier.GPU_BACKLOG.update(tokens=backlog_tokens, t=99.5)
            return t._gate_defers("k" + rid, rid)

    def test_default_is_one_so_the_shipped_rule_is_unchanged(self):
        self.assertEqual(gate_config_from_env({"RLKV_FETCH_GATE_BYTES": "1"})["wait_backlog_alpha"], 1.0)
        cfg = gate_config_from_env({"RLKV_WAIT_BACKLOG_ALPHA": "0.25"})
        self.assertEqual(cfg["wait_backlog_alpha"], 0.25)

    def test_alpha_scales_the_credited_backlog_and_can_flip_the_decision(self):
        """Tier wait 0.964 s (900 MB queued + this request's 64 MB at 1 GB/s), recompute 0.614 s (2,048 tokens x 300 us),
        GPU queue 2,000 tokens = 0.6 s. Crediting all of it leaves 0.364 s < 0.614 -> fetch; crediting half leaves
        0.664 s > 0.614 -> defer. That is exactly the direction T37b says the rule gets wrong."""
        full = self.saturated(1.0)
        self.assertFalse(self.decide(full, "a", backlog_tokens=2000), "alpha 1.0 fetches")
        self.assertEqual(full.stats["wait_last_backlog_ms"], 600)
        half = self.saturated(0.5)
        self.assertTrue(self.decide(half, "b", backlog_tokens=2000), "alpha 0.5 defers")
        self.assertEqual(half.stats["wait_last_backlog_ms"], 300, "alpha halves the credited queue")
        off = self.saturated(0.0)
        self.assertTrue(self.decide(off, "c", backlog_tokens=2000), "alpha 0 ignores the queue entirely")
        self.assertEqual(off.stats["wait_last_backlog_ms"], 0)

    def test_a_bigger_queue_still_fetches_at_every_alpha_when_the_wait_is_small(self):
        """alpha only matters where the two terms are close; it cannot manufacture a deferral the wait does not support."""
        for alpha in (0.0, 0.5, 1.0):
            t = self.saturated(alpha)
            self.assertFalse(self.decide(t, f"s{alpha}", inflight=100 * MB, backlog_tokens=2000), alpha)

    def test_alpha_cannot_flip_a_decision_the_wait_alone_settles(self):
        """With no queue at all, alpha is irrelevant: the rule compares the tier wait against the recompute."""
        for alpha in (0.0, 0.5, 1.0):
            t = self.saturated(alpha)
            self.assertTrue(self.decide(t, f"n{alpha}", backlog_tokens=0), alpha)

    def test_the_banner_names_a_non_default_alpha(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "bounded_fs_tier.py")).read()
        self.assertIn("RLKV: WAIT RULE BACKLOG ALPHA = %.2f", src)
        self.assertIn('"wait_backlog_alpha": float(env.get("RLKV_WAIT_BACKLOG_ALPHA", "1.0") or 1.0)', src)


class RandomisedCounterfactual(unittest.TestCase):
    """T37b (09-06): a seeded share of priced sticky decisions is flipped, logged and followed; cold-start and non-sticky pricing never flip."""
    def saturated(self, frac, seed=43):
        import random, tempfile
        t = wait_tier(); t._wait_flip_frac = frac; t._wait_flip_rng = random.Random(seed)
        fd, t._wait_log_path = tempfile.mkstemp(suffix=".jsonl"); os.close(fd); self.addCleanup(os.unlink, t._wait_log_path); t._wait_log_buf = []
        t._wait_svc_bps = 1000 * MB
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        self.decide(t, "prime")                                       # the fixture's first decision is a cold fetch (pre-existing); prime past it
        for k in [k for k in t.stats if k.startswith("wait_")]: t.stats.pop(k)
        t._wait_log_buf = []; open(t._wait_log_path, "w").close()
        return t

    def rows(self, t):
        out = [json.loads(l) for l in open(t._wait_log_path) if l.strip()]     # the log flushes every 20 rows...
        return out + [json.loads(r) for r in t._wait_log_buf]                  # ...and keeps the tail in its buffer

    def decide(self, t, rid, tokens=2048, inflight=900 * MB):
        bounded_fs_tier.record_request(rid, tokens)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            t._load_rate = bounded_fs_tier.LoadRateWindow(2.0, hold=True)   # a fresh window per decision: 1 GB/s every time
            t._load_rate.add(100.0, 2000 * MB); t._inflight_load_bytes = inflight
            return t._gate_defers("k" + rid, rid)

    def test_off_by_default_and_frac_zero_never_flips(self):
        self.assertEqual(gate_config_from_env({"RLKV_FETCH_GATE_BYTES": "1", "RLKV_FETCH_GATE_MODE": "wait"})["wait_flip_frac"], 0.0)
        self.assertEqual(gate_config_from_env({"RLKV_WAIT_FLIP_FRAC": "0.1", "RLKV_WAIT_FLIP_SEED": "7"})["wait_flip_seed"], 7)
        t = self.saturated(0.0)
        for i in range(50): self.assertTrue(self.decide(t, f"r{i}"))
        self.assertNotIn("wait_flipped", t.stats)
        rows = self.rows(t); self.assertEqual(len(rows), 50)
        self.assertTrue(all(r["flipped"] is False and r["rule_defer"] is True for r in rows))

    def test_frac_one_flips_every_priced_decision_and_the_request_follows_the_flip(self):
        t = self.saturated(1.0)
        self.assertFalse(self.decide(t, "r1"), "the rule said defer; flipped to fetch")
        self.assertEqual(t.stats["wait_flipped"], 1); self.assertEqual(t.stats["wait_flip_to_fetch"], 1); self.assertEqual(t.stats["wait_fetch"], 1)
        row = self.rows(t)[-1]; self.assertTrue(row["rule_defer"]); self.assertTrue(row["flipped"]); self.assertFalse(row["defer"]); self.assertGreater(row["margin"], 0)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=101.0):
            t._inflight_load_bytes = 0
            self.assertFalse(t._gate_defers("k2", "r1"), "sticky: the flipped branch is the request's branch")
        self.assertEqual(t.stats["wait_decisions"], 1)

    def test_flip_share_is_seeded_and_near_the_fraction(self):
        a = self.saturated(0.10, seed=43); fa = [self.decide(a, f"r{i}") for i in range(400)]   # sequential: the fixture's prefill sample is global
        b = self.saturated(0.10, seed=43); fb = [self.decide(b, f"r{i}") for i in range(400)]
        self.assertEqual(fa, fb, "same seed, same flip set")
        n = a.stats.get("wait_flipped", 0); self.assertTrue(20 <= n <= 70, n)
        self.assertEqual(sum(1 for r in self.rows(a) if r["flipped"]), n)

    def test_cold_start_and_non_sticky_pricing_never_flip(self):
        t = self.saturated(1.0); t._wait_prefill_s_per_token = None; bounded_fs_tier.PREFILL_DONE.clear()
        bounded_fs_tier.record_request("c1", 2048)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            self.assertFalse(t._gate_defers("k", "c1")); self.assertNotIn("wait_flipped", t.stats)
        t = self.saturated(1.0); bounded_fs_tier.record_request("n1", 2048)
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            t._load_rate = bounded_fs_tier.LoadRateWindow(2.0, hold=True); t._load_rate.add(100.0, 2000 * MB); t._inflight_load_bytes = 900 * MB
            self.assertTrue(t._wait_defers("n1", sticky=False), "non-sticky pricing (the T24 floor) is never flipped")
        self.assertNotIn("wait_flipped", t.stats)

    def test_banner_names_the_switch(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "bounded_fs_tier.py")).read()
        self.assertIn("RLKV: WAIT RULE RANDOMISED COUNTERFACTUAL ACTIVE", src)

