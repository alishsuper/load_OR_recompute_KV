"""T41 (2026-09-04): the MTDS comparison arm -- their Eq. 9 with a NOMINAL bandwidth and no congestion input, as a tier gate mode."""
import os
import sys
import unittest
from unittest import mock

import bounded_fs_tier
from bounded_fs_tier import gate_config_from_env

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_bounded_fs_tier import make_tier  # noqa: E402

MB = 1024 ** 2


def mtds_tier(bw_bps):
    tier, _ = make_tier(1000, block_size=512 * 1024)           # 32 KB/token at 16 tokens/block (Llama-2-like)
    tier._fetch_gate_bytes = 256 * MB; tier._fetch_gate_adaptive = False
    tier._wait_mode = False; tier._mtds_mode = True; tier._mtds_bw_bps = bw_bps
    tier._wait_tokens_per_block = 16; tier._wait_prefill_s_per_token = None
    tier._req_decision = {}; tier._ttft_sticky_s = 120.0
    tier._load_rate = bounded_fs_tier.LoadRateWindow(2.0, hold=True); tier._wait_load_t0 = {}; tier._wait_svc_bps = None
    bounded_fs_tier.REQ_INFO.clear(); bounded_fs_tier.PREFILL_DONE.clear()
    return tier


class MtdsRule(unittest.TestCase):
    def test_mode_accepted_with_a_nominal_bandwidth(self):
        g = gate_config_from_env({"RLKV_FETCH_GATE_MODE": "mtds", "RLKV_FETCH_GATE_BYTES": str(256 * MB), "RLKV_MTDS_BW_BPS": "3500000000"})
        self.assertEqual(g["mode"], "mtds"); self.assertFalse(g["adaptive"]); self.assertEqual(g["mtds_bw_bps"], 3.5e9)

    def test_fetches_at_the_nominal_bandwidth_regardless_of_congestion(self):
        # 32 KB/token at 3.5 GB/s = 9 us/token to load vs 300 us/token saved -> always load, even with 2 GB in flight
        t = mtds_tier(3.5e9); bounded_fs_tier.record_request("r1", 4096); bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        t._inflight_load_bytes = 2000 * MB
        self.assertFalse(t._gate_defers("k", "r1"))
        self.assertEqual(t.stats["mtds_fetch"], 1); self.assertLess(t.stats["mtds_last_load_ms"], t.stats["mtds_last_saved_ms"])

    def test_declines_only_when_the_nominal_transfer_exceeds_the_saved_compute(self):
        t = mtds_tier(50e6); bounded_fs_tier.record_request("r1", 4096); bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        self.assertTrue(t._gate_defers("k", "r1")); self.assertEqual(t.stats["mtds_defer"], 1)

    def test_cold_start_fetches_and_decision_is_sticky(self):
        t = mtds_tier(50e6); bounded_fs_tier.record_request("r1", 4096)
        self.assertFalse(t._gate_defers("k", "r1")); self.assertEqual(t.stats["mtds_cold_fetch"], 1)
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        self.assertFalse(t._gate_defers("k2", "r1"), "sticky: the request keeps its first decision")
        self.assertEqual(t.stats["mtds_decisions"], 1)

    def test_hooks_and_banner(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "rlkv_engine_ext.py")).read()
        self.assertIn('not in ("cost", "wait", "mtds", "ttft")', src)
        self.assertIn("MTDS NOMINAL-BANDWIDTH RULE ACTIVE", open(os.path.join(os.path.dirname(__file__), "..", "bounded_fs_tier.py")).read())
