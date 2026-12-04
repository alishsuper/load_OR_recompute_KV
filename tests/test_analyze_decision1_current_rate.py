"""tools/analysis/analyze_decision1_current_rate.py (11-10): the reader of T239 -- RESUME (decisions on disk hits after the writer's stop before loading resumes),
the three bars and the verdict; RESUME reproduces the numbers the registration quotes from the banked arms."""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import analyze_decision1_current_rate as A  # noqa: E402

LINE = "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-abc L=6759 gpu=0 hits=3328 hC={hc} hS={hs} p_us=284 rC_mbps=0 rS_mbps=250 waitS_ms=200 cut=0 class={c} tie=0 t_load_ms=0 t_rec_ms=900 rtt_us=1 rule_us=1 admit_ms=9\n"


def log(classes, start=500, hs=13):
    return "".join(LINE.format(i=start + i, hc=0 if hs else 13, hs=hs, c=c) for i, c in enumerate(classes))


class Resume(unittest.TestCase):
    def test_counts_disk_hit_decisions_until_three_loads_in_a_row(self):
        dec = A.decisions(log(["recompute"] * 4 + ["all", "recompute", "probe", "all", "all", "all", "recompute"]))
        self.assertEqual(A.resume(dec, 500), (7, 11))
        self.assertEqual(A.resume(A.decisions(log(["all"] * 5)), 500), (0, 5))
        self.assertEqual(A.resume(A.decisions(log(["recompute"] * 9 + ["all", "all"])), 500), (None, 11))

    def test_cpu_resident_hits_and_requests_outside_the_window_are_not_counted(self):
        text = log(["recompute"] * 3, start=400) + log(["cpu"] * 5, hs=0) + log(["recompute", "all", "all", "all"], start=505)
        self.assertEqual(A.resume(A.decisions(text), 500), (1, 4))
        self.assertEqual(A.writer_stop("11:02:23 COTENANT ON at feed 250 (w)\n11:09:14 COTENANT OFF at feed 502 (fixed: the writer reached its cap)\n11:22:45 COTENANT OFF at feed 991\n"), 502)
        self.assertIsNone(A.writer_stop("DRIVER START\n"))

    def test_the_registrations_numbers_from_the_banked_arms(self):
        want = {"lm_q7vz_s16b4": 97, "lm_q8vz_s16b4": 31, "lm_q7vf_s16b4": None, "lm_r8vz_s16b4": 16, "lm_r8vd_s16b4": 44}
        for arm, n in want.items():
            serve = A._text(os.path.join(REPO, "logs", f"serve_lmcache_{arm}.log")); cot = A._text(os.path.join(REPO, "logs", f"cotenant_{arm}.log"))
            if not serve or not cot:
                self.skipTest("the arms' logs are not on this box")
            self.assertEqual(A.resume(A.decisions(serve), A.writer_stop(cot))[0], n, arm)


class TheBars(unittest.TestCase):
    def test_bar_a(self):
        ok = {k: [3, 8] for k in A.FIXED}
        self.assertEqual(A.bar_a(ok), "CONFIRMS")
        self.assertEqual(A.bar_a({**ok, "x": [3, 11]}), "REFUTES"); self.assertEqual(A.bar_a({**ok, "x": [None, 2]}), "REFUTES")
        self.assertEqual(A.bar_a({**ok, "k": [3, 40]}), "INCONCLUSIVE")           # x resumes; a version on it does not

    def test_bar_b_and_c_and_the_verdict(self):
        self.assertEqual(A.bar_b([-0.3, 0.10]), "CONFIRMS"); self.assertEqual(A.bar_b([0.2, 0.3]), "REFUTES"); self.assertEqual(A.bar_b([-0.3, 0.2]), "INCONCLUSIVE")
        g = {k: 0.1 for k in A.KINDS}
        self.assertEqual(A.bar_c(g), "CONFIRMS"); self.assertEqual(A.bar_c({**g, "r": 0.4}), "INCONCLUSIVE")
        self.assertEqual(A.verdict("CONFIRMS", "CONFIRMS", "CONFIRMS"), "CONFIRMS")
        self.assertEqual(A.verdict("CONFIRMS", "CONFIRMS", "INCONCLUSIVE"), "INCONCLUSIVE")
        self.assertEqual(A.verdict("CONFIRMS", "REFUTES", "CONFIRMS"), "REFUTES")

    def test_paired_needs_thirty_requests_and_reads_the_probe_counters(self):
        a = {i: 15.0 for i in range(40)}; b = {i: 15.25 for i in range(10, 60)}
        self.assertAlmostEqual(A.paired(a, b), -0.25); self.assertIsNone(A.paired(a, {i: 1.0 for i in range(20)}))
        self.assertEqual(A.probe_chunks_per_probe("x sched_probe=3 y\nz sched_probe=9 sched_probe_chunks=21\n"), (9, 21))
        self.assertEqual(A.probe_chunks_per_probe("x sched_probe=3 y\n"), (3, None))

    def test_the_arms_banners_separate_the_treatments(self):
        self.assertIn("SCHED CURRENT RATE ACTIVE", A.BANNERS["z"][1]); self.assertIn("SCHED CURRENT RATE ACTIVE", A.BANNERS["x"][0])
        self.assertIn("PREFETCH RATE RULE ACTIVE", A.BANNERS["r"][0]); self.assertIn("PREFETCH DRIVE GATE ACTIVE", A.BANNERS["r"][1])


if __name__ == "__main__":
    unittest.main()
