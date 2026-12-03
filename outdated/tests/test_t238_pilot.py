"""tools/analyze_fixed_writer_pilot.py (11-10): the fixed-writer pilot's reader -- V2 from the writer's log, the two bars, the verdict, and the measure the
bars were set from (the session deep dive's whole-run mean over each arm's requests: q7 / q8's gaps must come out as registered)."""
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import analyze_fixed_writer_pilot as P  # noqa: E402

GOOD_LOG = """10:00:00 DRIVER START phase_reqs=250 max_gb_per_start=320 rate_mbps=800 mode=fixed feed=f dir=d
10:05:00 COTENANT ON at feed 250 (writer pid 1; fixed: 800 MB/s up to 320 GB)
DONE 319993200640 1 0 ''
10:11:41 WRITER STOPPED BY ITSELF at feed 431 after 401 s (its cap) -- not restarted in this phase
10:11:41 COTENANT OFF at feed 431 (fixed: the writer reached its cap)
10:20:00 COTENANT ON at feed 750 (writer pid 2; fixed: 800 MB/s up to 320 GB)
DONE 319993200640 1 0 ''
10:26:42 WRITER STOPPED BY ITSELF at feed 933 after 402 s (its cap) -- not restarted in this phase
10:26:42 COTENANT OFF at feed 933 (fixed: the writer reached its cap)
10:30:00 DRIVER END
"""


def no_bad(prefix, k, root):
    return []


class TheWriterCheck(unittest.TestCase):
    def _log(self, text):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d)
        p = os.path.join(d, "c.log"); open(p, "w").write(text); return p

    def test_a_registered_writer_passes_and_its_rate_is_read(self):
        w = P.writer_check(self._log(GOOD_LOG))
        self.assertTrue(w["ok"], w["why"])
        self.assertEqual(w["secs"], [401, 402]); self.assertEqual(w["stop_feed"], [431, 933])
        self.assertAlmostEqual(w["mbps"][0], 319993.20064 / 401, places=3)

    def test_a_writer_ended_by_the_driver_is_timed_to_the_drivers_end(self):
        """r8's decision-1 arm, verbatim: the arm ended 2 s before the cap; 318.7 GB in 398 s is inside the registration."""
        log = ("11:45:11 DRIVER START phase_reqs=250 max_gb_per_start=320 rate_mbps=800 mode=fixed feed=f dir=d\n"
               "11:50:48 COTENANT ON at feed 251 (writer pid 1; fixed: 800 MB/s up to 320 GB)\nDONE 319966674944 1 0 ''\n"
               "11:57:34 WRITER STOPPED BY ITSELF at feed 504 after 406 s (its cap) -- not restarted in this phase\n"
               "11:57:34 COTENANT OFF at feed 504 (fixed: the writer reached its cap)\n"
               "12:02:08 COTENANT ON at feed 751 (writer pid 2; fixed: 800 MB/s up to 320 GB)\nDONE 318708383744 0 0 ''\n12:08:47 DRIVER END\n")
        w = P.writer_check(self._log(log))
        self.assertTrue(w["ok"], w["why"]); self.assertEqual(w["secs"], [406, 399]); self.assertEqual(w["stop_feed"], [504])
        after = log.replace("DONE 318708383744 0 0 ''\n12:08:47 DRIVER END\n", "12:08:46 END REQUESTED at feed 1000 -- the writer finishes its cap first\n"
                            "DONE 319966674944 1 0 ''\n12:08:49 WRITER STOPPED BY ITSELF after the arm's last request, after 401 s (its cap)\n12:08:49 DRIVER END\n")
        w = P.writer_check(self._log(after))
        self.assertTrue(w["ok"], w["why"]); self.assertEqual(w["secs"], [406, 401])

    def test_each_departure_fails_v2(self):
        one = GOOD_LOG.split("10:20:00")[0] + "10:30:00 DRIVER END\n"
        self.assertIn("1 writer starts", P.writer_check(self._log(one))["why"])
        short = GOOD_LOG.replace("DONE 319993200640 1 0 ''\n10:26", "DONE 200000000000 0 0 ''\n10:26")
        self.assertIn("bytes per start", P.writer_check(self._log(short))["why"])
        slow = GOOD_LOG.replace("10:26:42 WRITER STOPPED", "10:27:30 WRITER STOPPED")
        self.assertIn("seconds per start", P.writer_check(self._log(slow))["why"])
        ovl = GOOD_LOG.replace("10:20:00 COTENANT ON", "10:19:00 OVERLAP: the previous writer still runs at feed 750 -- this phase starts when it stops\n10:20:00 COTENANT ON")
        self.assertIn("OVERLAP", P.writer_check(self._log(ovl))["why"])
        self.assertFalse(P.writer_check("/nonexistent/c.log")["ok"])


class TheBars(unittest.TestCase):
    def test_the_registered_thresholds(self):
        self.assertEqual(P.BAR1_REFUTE, {"z": 0.48, "g": 0.49, "p": 1.36})
        self.assertEqual((P.BAR2, P.BAR2_REFUTE), (0.56, 1.12))
        self.assertEqual(P.V2_MAX_S, 421)

    def test_bar1(self):
        ok = {k: 0.2 for k in P.KINDS}
        self.assertEqual(P.bar1(ok), "CONFIRMS")
        self.assertEqual(P.bar1({**ok, "n": 0.35}), "INCONCLUSIVE")
        self.assertEqual(P.bar1({**ok, "z": 0.48}), "REFUTES")
        self.assertEqual(P.bar1({**ok, "p": 1.0}), "INCONCLUSIVE")          # better than its old 1.36, not yet <= 0.30

    def test_bar2_and_the_verdict(self):
        self.assertEqual(P.bar2(0.56), "CONFIRMS"); self.assertEqual(P.bar2(0.8), "INCONCLUSIVE"); self.assertEqual(P.bar2(1.12), "REFUTES")
        self.assertEqual(P.verdict("CONFIRMS", "CONFIRMS"), "CONFIRMS")
        self.assertEqual(P.verdict("CONFIRMS", "INCONCLUSIVE"), "INCONCLUSIVE")
        self.assertEqual(P.verdict("INCONCLUSIVE", "REFUTES"), "REFUTES")


class TwoSyntheticSessions(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(self.root, "logs"))

    def _arm(self, prefix, k, q1, rest, log=GOOD_LOG):
        arm = P.arm_name(prefix, k)
        res = [{"index": i, "ttft": q1 if i < 250 else rest, "error": None} for i in range(1000)]
        json.dump({"summary": {}, "results": res}, open(os.path.join(self.root, "results", "prefetch_ceiling", f"{arm}.json"), "w"))
        open(os.path.join(self.root, "logs", f"cotenant_{arm}.log"), "w").write(log)

    def test_agreeing_sessions_confirm(self):
        for p, shift in (("lm_r8", 0.0), ("lm_s8", 0.1)):
            for k in P.KINDS:
                self._arm(p, k, P.PAST_Q1[k], 17.0 + shift + (0.5 if k == "z" else 0.0))
        r = P.reading(["lm_r8", "lm_s8"], self.root, validity=no_bad)
        self.assertEqual(r["bar1"], "CONFIRMS"); self.assertEqual(r["bar2"], "CONFIRMS"); self.assertEqual(r["verdict"], "CONFIRMS")
        self.assertAlmostEqual(r["gaps"]["n"], 0.075, places=6)              # 0.1 s on 750 of 1,000 requests
        self.assertEqual(r["substrate_moved"], [])

    def test_a_moved_baseline_and_an_unregistered_writer_are_reported(self):
        for p in ("lm_r8", "lm_s8"):
            for k in P.KINDS:
                self._arm(p, k, P.PAST_Q1[k] + (0.5 if k == "n" else 0.0), 17.0)
        r = P.reading(["lm_r8", "lm_s8"], self.root, validity=no_bad)
        self.assertEqual(r["substrate_moved"], ["n"])
        self._arm("lm_s8", "d", P.PAST_Q1["d"], 17.0, log=GOOD_LOG.replace("10:26:42 WRITER STOPPED", "10:27:30 WRITER STOPPED"))
        r = P.reading(["lm_r8", "lm_s8"], self.root, validity=no_bad)
        self.assertNotIn("verdict", r); self.assertTrue(any("V2" in b for b in r["bad"]))


class TheMeasureTheBarsCameFrom(unittest.TestCase):
    def test_q7_q8_gaps_come_out_as_registered(self):
        """The past gaps in the bar (deep dive, 11-09) were computed on q7 / q8 (T235) -- the reader's measure must reproduce them."""
        a, b = P.session("lm_q7", REPO, validity=no_bad), P.session("lm_q8", REPO, validity=no_bad)
        if not a or not b:
            self.skipTest("T235's arm files are not on this tree")
        for k, past in (("n", 0.10), ("z", 0.76), ("p", 4.26), ("g", 0.49), ("d", 0.25), ("f", 0.11)):
            self.assertAlmostEqual(abs(a[k]["whole"] - b[k]["whole"]), past, delta=0.006, msg=k)
        self.assertAlmostEqual(a["z"]["q1"], 14.51, delta=0.01)


if __name__ == "__main__":
    unittest.main()
