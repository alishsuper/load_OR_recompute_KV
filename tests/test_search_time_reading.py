"""tools/search_time_reading.py: the searching time per request from the scheduler's decision lines and the lookup timers."""
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import search_time_reading as S  # noqa: E402

DEC = "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv%06d-0-x L=6775 gpu=0 hits=3328 hC=0 hS=13 p_us=291 rC_mbps=0 rS_mbps=0 waitS_ms=0 cut=3328 class=all tie=0 t_load_ms=0 t_rec_ms=0 rtt_us=%d rule_us=%d\n"


class Reader(unittest.TestCase):
    def test_rule_arm_rtt_and_pricing_from_the_decision_lines(self):
        with tempfile.TemporaryDirectory() as d:
            text = "".join(DEC % (i, 2000 + 100 * i, 700 + 10 * i) for i in range(20))
            open(os.path.join(d, "serve_lmcache_lm_x.log"), "w").write(text)
            r = S.read_arm("lm_x", d)
            self.assertEqual(r["n_dec"], 20); self.assertAlmostEqual(r["rtt_mean"], 2.95, places=2); self.assertAlmostEqual(r["rule_mean"], 0.795, places=3)
            self.assertAlmostEqual(r["rtt_max"], 3.9, places=2); self.assertIn("both, mean  3.75 ms", S.row(r))

    def test_never_load_arm_reads_the_lookup_timer_alone(self):
        with tempfile.TemporaryDirectory() as d:
            text = "(Worker_TP0 pid=2) RLKV-TERM term_lookup_calls=500 term_lookup_us=550000 term_lookup_us_max=9180\n"
            open(os.path.join(d, "serve_lmcache_lm_n.log"), "w").write(text)
            r = S.read_arm("lm_n", d)
            self.assertEqual(r["n_dec"], 0); self.assertEqual(r["lk_calls"], 500); self.assertAlmostEqual(r["lk_mean"], 1.1, places=3)
            self.assertIn("LMCache's lookup alone", S.row(r))
            self.assertIsNone(S.read_arm("lm_absent", d)); self.assertIn("no serve log", S.row(None))

    def test_the_real_logs_read_when_present(self):
        if not os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_w4lz_s8b4.log")):
            self.skipTest("no banked serve log on this tree")
        r = S.read_arm("lm_w4lz_s8b4")
        self.assertGreater(r["n_dec"], 500); self.assertGreater(r["rtt_mean"], r["rule_mean"])


if __name__ == "__main__":
    unittest.main()
