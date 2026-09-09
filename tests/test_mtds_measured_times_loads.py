"""T58 (2026-09-09): the MEASURED MTDS arm must actually measure something.

WHAT HAPPENED. T58's measured arm exists to run MTDS's Eq. 9 with the drive's REAL bandwidth instead of their nominal
constant. It never once did. The service-rate timing that produces that bandwidth was gated, at both of its call
sites, on `_wait_mode or _wait_floor` -- and `_wait_mode` is False in mtds mode. So no load was ever timed,
`_wait_svc_bps` stayed None for the whole run, and every decision took the "no measurement yet -> fetch" escape:
120 decisions, 120 cold fetches, while the arm reported itself as the measured variant.

It survived two nights and roughly 14 TB of writes because nothing exercised the measured branch off-engine. On the
first night the arm died at engine start (the driver's DMA-mapping fault) before it could reveal anything; on the
second it ran and failed the same way it always would have. These tests are the thing that should have existed
first: they drive the REAL class through submit_load -> get_finished_jobs -> _gate_defers and assert the measured
branch is reached.
"""
import os
import sys
import time
import unittest
from unittest import mock

import bounded_fs_tier
from bounded_fs_tier import gate_config_from_env

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_bounded_fs_tier import make_tier  # noqa: E402

MB = 1024 ** 2


class Job:
    def __init__(self, job_id, keys):
        self.job_id = job_id
        self.keys = keys
        self.block_hashes = keys
        self.block_ids = list(range(len(keys)))      # vLLM's real submit_load zips keys with these


class Result:
    def __init__(self, job_id, success=True):
        self.job_id = job_id
        self.success = success


def measured_tier(bw_mode="measured"):
    """A tier in mtds mode, with the predicate computed the way __init__ computes it."""
    tier, _ = make_tier(1000, block_size=512 * 1024)
    tier._fetch_gate_bytes = 256 * MB
    tier._fetch_gate_adaptive = False
    tier._wait_mode = False
    tier._wait_floor = False
    tier._mtds_mode = True
    tier._mtds_bw_bps = 3.5e9
    tier._mtds_bw_mode = bw_mode
    tier._wait_tokens_per_block = 16
    tier._wait_prefill_s_per_token = None
    tier._req_decision = {}
    tier._ttft_sticky_s = 120.0
    tier._load_rate = bounded_fs_tier.LoadRateWindow(2.0, hold=True)
    tier._wait_load_t0 = {}
    tier._wait_svc_bps = None
    tier._inflight_load_bytes = 0
    tier._inflight_store_bytes = 0
    tier._synthetic_finished = []
    tier._cost = None
    tier._bandit = None
    tier._pool = mock.Mock()          # vLLM's real submit_load enqueues onto this
    # _times_loads is a derived property -- nothing to set, which is the point
    bounded_fs_tier.REQ_INFO.clear()
    bounded_fs_tier.PREFILL_DONE.clear()
    return tier


class TheConfigReachesTheFlag(unittest.TestCase):
    def test_env_var_produces_measured_mode(self):
        g = gate_config_from_env({"RLKV_FETCH_GATE_MODE": "mtds", "RLKV_FETCH_GATE_BYTES": str(256 * MB),
                                  "RLKV_MTDS_BW_MODE": "measured"})
        self.assertEqual(g["mtds_bw_mode"], "measured")

    def test_measured_mtds_times_its_loads_and_nominal_does_not_need_to(self):
        self.assertTrue(measured_tier("measured")._times_loads,
                        "the arm whose B_w IS the measured rate must time loads")
        self.assertFalse(measured_tier("nominal")._times_loads,
                         "the nominal arm divides by a constant and needs no timing")

    def test_the_source_computes_the_flag_once_and_both_call_sites_use_it(self):
        """The bug was two inline copies of the condition, in the two places that gate the timing, disagreeing with
        the third place that consumed the result. Defining the predicate once is only half the fix -- the call sites
        have to ask it. Reverting either one must break this."""
        with open(os.path.join(os.path.dirname(__file__), "..", "bounded_fs_tier.py")) as fh:
            src = fh.read()
        self.assertEqual(src.count("def _times_loads"), 1, "the predicate must be defined exactly once")
        self.assertIn("@property", src.split("def _times_loads")[0][-40:],
                      "derived, not stored: a stored flag is silently False on any object that skipped __init__")
        self.assertEqual(src.count("self._times_loads"), 2,
                         "exactly the two call sites consult it -- the submit_load setter and the "
                         "get_finished_jobs reader; the bug was one of them not asking")
        self.assertNotIn('_wait_load_t0[job_metadata.job_id] = time.monotonic()' + "\n" +
                         '        if getattr(self, "_wait_mode"', src)
        # the inline form must not come back anywhere the load timing is gated
        for line in src.splitlines():
            if "_wait_load_t0" in line and "getattr" in line:
                self.assertIn("_times_loads", line,
                              f"load timing gated on an inline condition again: {line.strip()[:90]}")


class ALoadActuallyGetsTimed(unittest.TestCase):
    def test_measured_mode_records_a_start_time_for_the_load(self):
        t = measured_tier("measured")
        t.submit_load(Job("j1", ["k0", "k1"]))
        self.assertIn("j1", t._wait_load_t0,
                      "no start time means the load can never be timed, which is exactly the 09-09 failure")

    def test_nominal_mode_records_nothing(self):
        t = measured_tier("nominal")
        t.submit_load(Job("j1", ["k0", "k1"]))
        self.assertEqual(t._wait_load_t0, {})

    def test_a_timed_load_populates_the_service_rate(self):
        t = measured_tier("measured")
        t.submit_load(Job("j1", ["k0", "k1"]))
        self.assertIsNone(t._wait_svc_bps)
        t._wait_note_service(2 * 512 * 1024, 0.01)
        self.assertIsNotNone(t._wait_svc_bps, "this is the number the measured arm divides by")
        self.assertGreater(t._wait_svc_bps, 0)


class TheMeasuredBranchIsReached(unittest.TestCase):
    """The end the whole arm exists for: a decision made with the measured rate, not the cold-start escape."""

    def test_without_a_service_rate_every_decision_is_a_cold_fetch(self):
        """The 09-09 behaviour, pinned as a regression: 120 decisions, 120 cold fetches."""
        t = measured_tier("measured")
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        for i in range(20):
            bounded_fs_tier.record_request(f"r{i}", 4096)
            t._gate_defers("k", f"r{i}")
        self.assertEqual(t.stats.get("mtds_cold_fetch"), 20)
        self.assertIsNone(t.stats.get("mtds_bw_mbps"), "no measured bandwidth was ever used")

    def test_once_a_load_is_timed_the_decision_uses_the_measured_bandwidth(self):
        t = measured_tier("measured")
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        t._wait_note_service(4 * 512 * 1024, 0.01)          # ~210 MB/s
        bounded_fs_tier.record_request("r1", 4096)
        t._gate_defers("k", "r1")
        self.assertIsNotNone(t.stats.get("mtds_bw_mbps"),
                             "the measured branch must run -- this counter is written nowhere else")
        self.assertEqual(t.stats.get("mtds_cold_fetch"), None)

    def test_a_slow_measured_rate_makes_eq9_defer_where_the_nominal_constant_fetches(self):
        """The prediction T58 is being re-run to confirm: their equation flips sides when given the real bandwidth.
        Each tier is built BEFORE its own records -- the factory clears the module-level prefill/request tables, so
        building the second tier would otherwise erase what the first one needs."""
        nom = measured_tier("nominal")
        bounded_fs_tier.record_request("r1", 4096)
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        self.assertFalse(nom._gate_defers("k", "r1"), "at 3.5 GB/s nominal, Eq. 9 fetches")

        meas = measured_tier("measured")
        meas._wait_note_service(1 * 512 * 1024, 0.05)        # ~10 MB/s: a genuinely loaded tier
        bounded_fs_tier.record_request("r2", 4096)
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        self.assertTrue(meas._gate_defers("k", "r2"), "at the real rate, the same equation defers")


if __name__ == "__main__":
    unittest.main()


class TheBannerAVerifierGrepsForMustBeVisible(unittest.TestCase):
    """09-09. T58 x3 printed "T58 FAILED" over a session in which every substantive check passed.

    The runner's verify_arms greps the serve log for "MTDS BANDWIDTH = MEASURED". That banner was logged at INFO
    while its NOMINAL sibling, three lines above it, is WARNING -- and INFO does not survive into the serve log. So
    the banner could never appear, and a verifier that requires it could never pass. The measured branch had in fact
    run: mtds_bw_mbps=835, a counter written nowhere else.

    The rule: a banner some verifier greps for must be emitted at a level that verifier can see, and two banners
    describing the same arm must not disagree about their level."""

    def setUp(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "bounded_fs_tier.py")) as fh:
            self.src = fh.read()

    def _level_of(self, marker):
        i = self.src.index(marker)
        head = self.src[:i]
        return head[head.rindex("logger."):].split("(")[0].split(".")[1]

    def test_the_measured_banner_is_visible_in_the_serve_log(self):
        self.assertEqual(self._level_of("MTDS BANDWIDTH = MEASURED"), "warning",
                         "INFO does not reach the serve log, so the runner's grep can never succeed")

    def test_the_two_mtds_banners_agree_on_level(self):
        self.assertEqual(self._level_of("MTDS BANDWIDTH = MEASURED"),
                         self._level_of("MTDS NOMINAL-BANDWIDTH RULE ACTIVE"),
                         "sibling banners for the same arm must be equally visible")

    def test_every_banner_a_runner_greps_for_is_a_warning(self):
        """Any marker a runner verifies on must be emitted where the runner can see it."""
        import glob
        import re
        greps = set()
        for f in glob.glob(os.path.join(os.path.dirname(__file__), "..", "scripts", "t*.sh")):
            with open(f, errors="ignore") as fh:
                for m in re.finditer(r"grep -c ['\"]([A-Z][A-Z0-9 =/-]{8,})['\"]", fh.read()):
                    greps.add(m.group(1).strip())
        for marker in sorted(greps):
            if marker in self.src:
                self.assertEqual(self._level_of(marker), "warning",
                                 f"a runner greps for {marker!r} but it is logged below WARNING")


