"""tools/t242_analysis.py (11-11): the clock writer's reader -- the writer's windows from its log, the requests under the writer, engine
time from the decision lines, and the registered outcome from synthetic sessions."""
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import analyze_decision1_current_rate as A  # noqa: E402
import t242_analysis as T  # noqa: E402

GOOD = """21:00:00 DRIVER START phase_reqs=250 max_gb_per_start=1500 rate_mbps=max mode=clock clock_on=300,900 clock_secs=360 feed=f dir=d
21:00:05 CLOCK START at feed 1 (the arm's first completed request)
21:05:05 COTENANT ON at feed 200 (writer pid 11; clock: window 1 at +300 s for 360 s, max MB/s)
DONE 400000000000 0 0 ''
21:11:06 WINDOW END at feed 420 after 361 s (planned 360)
21:11:06 COTENANT OFF at feed 420 (clock: window 1 ended)
21:15:05 COTENANT ON at feed 600 (writer pid 12; clock: window 2 at +900 s for 360 s, max MB/s)
DONE 410000000000 0 0 ''
21:21:05 WINDOW END at feed 830 after 360 s (planned 360)
21:21:05 COTENANT OFF at feed 830 (clock: window 2 ended)
21:25:00 DRIVER END
"""
SERVE = {"n": "'min_retrieve_tokens': 8192", "a": "'min_retrieve_tokens': 0",
         "e": "SCHED RULE ACTIVE SCHED OFFLINE ESTIMATE ACTIVE",
         "x": "SCHED RULE ACTIVE SCHED CURRENT RATE ACTIVE",
         "q": "SCHED RULE ACTIVE SCHED CURRENT RATE ACTIVE PREFETCH AT ARRIVAL ACTIVE RLKV-PF-STATS pf_pinned_bytes=2147483648",
         "j": "SCHED RULE ACTIVE SCHED CURRENT RATE ACTIVE PREFETCH DRIVE GATE ACTIVE PREFETCH OUTCOME GATE ACTIVE RLKV-PF-STATS pf_pinned_bytes=2147483648",
         "s": "SCHED RULE ACTIVE SCHED CURRENT RATE ACTIVE PREFETCH RATE RULE ACTIVE RLKV-PF-STATS pf_pinned_bytes=2147483648"}


class TheWriter(unittest.TestCase):
    def test_a_registered_clock_writer_is_read(self):
        w = T.writer(GOOD)
        self.assertTrue(w["ok"], w["why"])
        self.assertEqual(w["windows"], [(200, 420, 300, 361), (600, 830, 900, 360)]); self.assertEqual([round(g) for g in w["gb"]], [400, 410])
        u = T.under(w["windows"])
        self.assertEqual([u(i) for i in (199, 200, 419, 420, 600, 829, 830)], [False, True, True, False, True, True, False])

    def test_each_departure_is_named(self):
        self.assertIn("1 writer starts", T.writer(GOOD.split("21:15:05")[0])["why"])
        self.assertIn("cut", T.writer(GOOD + "21:25:00 WINDOW CUT by the arm's end at feed 1000 after 100 of 360 s\n")["why"])
        self.assertIn("byte guard", T.writer(GOOD + "21:25:00 WRITER STOPPED BY ITSELF at feed 9 after 100 of 360 s (its byte guard)\n")["why"])
        self.assertIn("started at +330", T.writer(GOOD.replace("window 1 at +300 s", "window 1 at +330 s"))["why"])
        self.assertIn("ran 380 s", T.writer(GOOD.replace("after 361 s", "after 380 s"))["why"])
        self.assertFalse(T.writer(None)["ok"])


class TheEngineTime(unittest.TestCase):
    def test_engine_time_is_ttft_minus_the_admission_wait_for_hit_requests(self):
        serve = ("(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000007-0-ab L=6775 gpu=0 hits=3328 hC=13 hS=0 p_us=308 class=cpu tie=0 t_load_ms=0 rule_us=961 pf=1 admit_ms=12000\n"
                 "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000008-0-cd L=6775 gpu=0 hits=0 hC=0 hS=0 p_us=308 class=recompute admit_ms=9000\n")
        self.assertEqual(T.engine(serve, {7: 13.5, 8: 11.0}), {7: 1.5})


class SyntheticSessions(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(self.root, "logs"))

    def _arm(self, prefix, k, busy_eng, quiet_eng, wait=12.0, log=GOOD):
        arm = A.arm_name(prefix, k); u = T.under(T.writer(GOOD)["windows"])
        res = [{"index": i, "ttft": wait + (busy_eng if u(i) else quiet_eng), "error": None} for i in range(1000)]
        json.dump({"summary": {"duration_s": 1500}, "results": res}, open(os.path.join(self.root, "results", "prefetch_ceiling", f"{arm}.json"), "w"))
        dec = "".join(f"RLKV-DEC req=cmpl-rlkv{i:06d}-0-x L=6000 gpu=0 hits=3328 hC=0 hS=13 class=all admit_ms={int(wait * 1000)}\n" for i in range(1000)) if k not in "nae" else ""
        open(os.path.join(self.root, "logs", f"serve_lmcache_{arm}.log"), "w").write(SERVE[k] + "\n" + dec)
        open(os.path.join(self.root, "logs", f"cotenant_{arm}.log"), "w").write(log)

    def _session(self, p, q_busy, j_busy, s_busy=2.3, **kw):
        self._arm(p, "n", 6.0, 6.0); self._arm(p, "a", 9.0, 2.0); self._arm(p, "e", 9.5, 1.9); self._arm(p, "x", 2.3, 1.3)
        self._arm(p, "q", q_busy, 1.1); self._arm(p, "j", j_busy, 1.1, **kw); self._arm(p, "s", s_busy, 1.3)

    def test_punished_and_removed_by_the_drive_gate_in_both_sessions(self):
        self._session("lm_k5", 3.0, 2.2, s_busy=2.9); self._session("lm_m5", 2.9, 2.3, s_busy=2.8)   # the rule (s) stays near the plain preload
        r = T.reading(["lm_k5", "lm_m5"], self.root)
        self.assertEqual(r["bad"], []); self.assertEqual(r["missing"], [])
        self.assertAlmostEqual(r["diffs"]["lm_k5"]["A"][0], 0.7, places=6); self.assertAlmostEqual(r["diffs"]["lm_k5"]["B_j"][0], -0.8, places=6)
        self.assertEqual(r["outcome"][:2], ["PUNISHED", "GATE REMOVES IT: j"])
        self.assertIn("GOAL 2 HOLDS", r["outcome"])
        self.assertEqual(r["sessions"]["lm_k5"]["q"]["n_busy"], 450)

    def test_not_punished_when_the_preload_costs_nothing_under_the_writer(self):
        self._session("lm_k5", 2.32, 2.3); self._session("lm_m5", 2.38, 2.3)
        r = T.reading(["lm_k5", "lm_m5"], self.root)
        self.assertEqual(r["outcome"][0], "NOT PUNISHED"); self.assertNotIn("GATE REMOVES IT: j", r["outcome"])

    def test_sessions_that_disagree_are_unclear_and_one_session_is_read_alone(self):
        self._session("lm_k5", 3.0, 2.2); self._session("lm_m5", 2.35, 2.3)
        self.assertEqual(T.reading(["lm_k5", "lm_m5"], self.root)["outcome"][0], "UNCLEAR")
        self.assertEqual(T.reading(["lm_k5"], self.root)["outcome"][0], "PUNISHED")

    def test_an_arm_with_a_cut_window_is_not_read(self):
        self._session("lm_k5", 3.0, 2.2, log=GOOD + "21:25:00 WINDOW CUT by the arm's end at feed 1000 after 100 of 360 s\n")
        r = T.reading(["lm_k5"], self.root)
        self.assertTrue(any("cut" in b for b in r["bad"])); self.assertIsNone(r["diffs"]["lm_k5"]["B_j"])
        self.assertIn("NOT READABLE (goal 1)", r["outcome"])

    def test_the_registered_thresholds(self):
        self.assertEqual((T.A_PUNISHED, T.A_NOT, T.B_REMOVES, T.C_AHEAD, T.D_AHEAD), (0.30, 0.10, -0.30, -0.5, -1.0))
        self.assertEqual((T.CLOCK_ON, T.CLOCK_SECS, T.CLOCK_TOL), ((300, 900), 360, 5)); self.assertEqual(T.KINDS, ("n", "a", "e", "x", "q", "j", "s"))


class TheEstimateLine(unittest.TestCase):
    """11-13 (the amendment): F, decision 1 against the estimate -- every session <= -1.0 s and pooled beyond two standard errors."""
    def test_each_reading(self):
        self.assertTrue(T.estimate_line([{"F_e": (-6.0, 2.0)}, {"F_e": (-5.0, 2.0)}, {"F_e": (-7.0, 2.0)}]).startswith("BEATS THE ESTIMATE (x - e pooled -6.00 +- 1.15 over 3"))
        self.assertTrue(T.estimate_line([{"F_e": (-6.0, 3.5)}]).startswith("NOT SHOWN"))                    # one session, under two standard errors
        self.assertTrue(T.estimate_line([{"F_e": (-6.0, 1.0)}, {"F_e": (-0.5, 1.0)}]).startswith("NOT SHOWN"))  # a session short of -1.0 s
        self.assertEqual(T.estimate_line([{"F_e": (-6.0, 1.0)}, {"F_e": None}]), "AGAINST THE ESTIMATE: NOT READABLE")
        self.assertIn("F goal 2 against the estimate", T.__doc__); self.assertEqual(T.KINDS, ("n", "a", "e", "x", "q", "j", "s"))


if __name__ == "__main__":
    unittest.main()
