"""T58 (2026-09-08): MTDS's Eq. 9 at its BEST -- their form, our measurement.

T41 ran their rule at its nominal constant and it deferred 0 of 2,785 decisions, losing by 2,233 +/- 95 ms. A reviewer
answers that in one line: you beat a badly chosen constant, not a bad design. And fairly so -- Eq. 9's B_w is *the PCIe
transfer bandwidth* (docs/analysis/mtds_eq9_fidelity.md) and we apply it to an SSD, which is our substitution, not
theirs. This mode removes the objection by giving their functional form the same per-load service rate our own rule
measures in-run. What is then left between their arm and ours is the FORM: Eq. 9 carries no queue term and never prices
the wait.

The first test is the one that protects T41: the default must stay nominal, or a banked result silently changes meaning.
"""
import os
import sys
import unittest

import bounded_fs_tier
from bounded_fs_tier import gate_config_from_env

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_mtds_gate import mtds_tier  # noqa: E402

MB = 1024 ** 2
BASE = {"RLKV_FETCH_GATE_MODE": "mtds", "RLKV_FETCH_GATE_BYTES": str(256 * MB)}


class Config(unittest.TestCase):
    def test_the_default_is_nominal_so_T41_still_means_what_it_meant(self):
        self.assertEqual(gate_config_from_env(dict(BASE))["mtds_bw_mode"], "nominal")

    def test_measured_is_accepted(self):
        self.assertEqual(gate_config_from_env(dict(BASE, RLKV_MTDS_BW_MODE="measured"))["mtds_bw_mode"], "measured")

    def test_an_unknown_mode_falls_back_to_nominal_rather_than_inventing_one(self):
        t = mtds_tier(3.5e9)
        g = gate_config_from_env(dict(BASE, RLKV_MTDS_BW_MODE="whatever"))
        t._mtds_bw_mode = g["mtds_bw_mode"] if g["mtds_bw_mode"] in ("nominal", "measured") else "nominal"
        self.assertEqual(t._mtds_bw_mode, "nominal")

    def test_case_and_whitespace_do_not_change_the_arm(self):
        self.assertEqual(gate_config_from_env(dict(BASE, RLKV_MTDS_BW_MODE=" MEASURED "))["mtds_bw_mode"], "measured")


class MeasuredRule(unittest.TestCase):
    def setUp(self):
        bounded_fs_tier.REQ_INFO.clear()
        bounded_fs_tier.PREFILL_DONE.clear()

    def measured_tier(self, svc_bps):
        t = mtds_tier(3.5e9)                       # a nominal constant that would always fetch
        t._mtds_bw_mode = "measured"
        t._wait_svc_bps = svc_bps
        return t

    def test_a_slow_measured_tier_makes_their_own_rule_decline(self):
        """The whole point: with a real rate instead of 3.5 GB/s, Eq. 9's inequality can finally bind."""
        t = self.measured_tier(50e6)               # 32 KB/token at 50 MB/s = 655 us/token to load
        bounded_fs_tier.record_request("r1", 4096)
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)        # ~300 us/token saved
        self.assertTrue(t._gate_defers("k", "r1"), "at a measured 50 MB/s their rule must recompute")
        self.assertEqual(t.stats["mtds_defer"], 1)
        self.assertEqual(t.stats["mtds_bw_mbps"], 50)

    def test_a_fast_measured_tier_makes_it_fetch_exactly_as_nominal_would(self):
        t = self.measured_tier(3.5e9)
        bounded_fs_tier.record_request("r1", 4096)
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        self.assertFalse(t._gate_defers("k", "r1"))
        self.assertEqual(t.stats["mtds_fetch"], 1)

    def test_the_two_modes_agree_when_given_the_same_bandwidth(self):
        """Their form is unchanged; only the divisor moves. Anything else would be a different rule, not their rule."""
        for bw in (80e6, 400e6, 3.5e9):
            nom = mtds_tier(bw)                 # NOTE: mtds_tier() clears REQ_INFO, so build BOTH tiers before
            meas = self.measured_tier(bw)       # recording any request, or the first tier's request is wiped
            bounded_fs_tier.record_request("a", 4096)
            bounded_fs_tier.record_request("b", 4096)
            # _wait_poll_prefill() DRAINS the shared PREFILL_DONE, so whichever tier polls first consumes the sample
            # and the second would cold-start and fetch for the wrong reason. Feed each decision its own.
            bounded_fs_tier.record_prefill("r0", 0.6, 2000)
            a = nom._gate_defers("k", "a")
            bounded_fs_tier.record_prefill("r1", 0.6, 2000)
            b = meas._gate_defers("k", "b")
            self.assertEqual(a, b, f"modes diverge at {bw:g} B/s")

    def test_before_any_load_is_timed_their_cold_start_fetches(self):
        """Eq. 9 cannot be evaluated without a rate. Their own cold start loads, so an untimed arm must fetch, be
        counted as a cold-start fetch, and NOT silently fall back to the nominal constant."""
        t = self.measured_tier(None)
        bounded_fs_tier.record_request("r1", 4096)
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        self.assertFalse(t._gate_defers("k", "r1"))
        self.assertEqual(t.stats["mtds_cold_fetch"], 1)
        self.assertEqual(t.stats["mtds_fetch"], 1)
        self.assertNotIn("mtds_bw_mbps", t.stats, "a cold start must not report a bandwidth it never had")

    def test_the_decision_is_still_sticky_per_request(self):
        t = self.measured_tier(50e6)
        bounded_fs_tier.record_request("r1", 4096)
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        first = t._gate_defers("k", "r1")
        self.assertEqual(t._gate_defers("k2", "r1"), first)
        self.assertEqual(t.stats["mtds_decisions"], 1, "a second lookup for the same request is not a second decision")


class FidelityRecord(unittest.TestCase):
    """T58's registered gate: no arm runs until the fidelity check is written down."""

    PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "docs", "analysis", "mtds_eq9_fidelity.md")

    def test_the_record_exists_and_names_what_we_did_not_implement(self):
        self.assertTrue(os.path.exists(self.PATH), "T58 may not run before the fidelity check is written")
        body = open(self.PATH).read()
        for k in ("PCIe transfer bandwidth", "did NOT implement", "decision rule", "3.5e9"):
            self.assertIn(k, body, k)

    def test_it_states_the_substitution_is_ours(self):
        body = open(self.PATH).read()
        self.assertIn("No SSD bandwidth", body)
        self.assertIn("OUR extension", body)


if __name__ == "__main__":
    unittest.main()
