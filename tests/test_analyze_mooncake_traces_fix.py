"""T277 (12-04): the fix test's reader, tools/analysis/analyze_mooncake_traces_fix.py -- the registered bars and the mechanism counts the bars
rest on, on synthetic lines; on step 23's real chat session (when its logs are here) the counts the 12-04 dive found."""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import analyze_mooncake_traces_fix as F  # noqa: E402

W0 = "(Worker_TP0 pid=1) [2026-12-01 12:42:20,668] LMCache INFO: [req_id=cmpl-rlkv%06d-0-x] Retrieved %d out of %d required tokens (from 1 total tokens). size: 1 gb, cost 1.0 ms"
W1 = W0.replace("Worker_TP0", "Worker_TP1")
DEC = "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv%06d-0-x L=4000 gpu=%d hits=3000 hC=%d hS=%d p_us=400 rC_mbps=0 rS_mbps=14 waitS_ms=0 cut=512 class=%s tie=0 t_load_ms=2 t_rec_ms=900 rtt_us=1 rule_us=1%s admit_ms=5"


class TheBars(unittest.TestCase):
    def test_b1_busy_b_must_be_faster_beyond_two_se(self):
        self.assertEqual(F.verdicts((-1.0, 0.3), None, None)["B1"], "MET")
        self.assertEqual(F.verdicts((-0.5, 0.3), None, None)["B1"], "NOT MET")
        self.assertEqual(F.verdicts((+0.5, 0.3), None, None)["B1"], "NOT MET")

    def test_b2_calm_b_not_slower_than_two_se(self):
        self.assertEqual(F.verdicts(None, (0.5, 0.3), None)["B2"], "MET")
        self.assertEqual(F.verdicts(None, (-2.0, 0.3), None)["B2"], "MET")
        self.assertEqual(F.verdicts(None, (0.7, 0.3), None)["B2"], "NOT MET (worse)")

    def test_b3_against_always_recompute(self):
        self.assertEqual(F.verdicts(None, None, (-1.5, 0.4))["B3"], "LEADS")
        self.assertEqual(F.verdicts(None, None, (-0.6, 0.4))["B3"], "FOLLOWS")
        self.assertEqual(F.verdicts(None, None, (+0.6, 0.4))["B3"], "FOLLOWS")
        self.assertEqual(F.verdicts(None, None, (+1.0, 0.4))["B3"], "BEHIND")

    def test_missing_pairs_are_not_read(self):
        self.assertEqual(F.verdicts(None, None, None), {"B1": "NOT READ", "B2": "NOT READ", "B3": "NOT READ"})


class TheMechanism(unittest.TestCase):
    def test_counts_on_synthetic_lines(self):
        lines = [DEC % (1, 512, 2, 2, "cpu", ""),                       # step 23's defect: the CPU part under the GPU's prefix, SSD beyond
                 DEC % (2, 512, 4, 2, "cpu", ""),                       # a real CPU part beyond the GPU: not counted
                 DEC % (3, 512, 2, 2, "cpu", " hCb=0 hSb=2"),           # the same defect on the counts the fixed rule priced
                 DEC % (4, 512, 2, 80, "recompute", ""), W0 % (4, 20480, 20480), W1 % (4, 20480, 20480),   # declined, then loaded
                 DEC % (5, 512, 0, 13, "recompute", ""),                # declined, never loaded
                 DEC % (6, 512, 0, 13, "recompute", ""), W0 % (6, 0, 0),
                 "RLKV-SCHED sched_decisions=6 sched_beyond_gpu=3 sched_decline_kept=0",
                 "RLKV-SCHED sched_decisions=9 sched_beyond_gpu=7 sched_decline_kept=2", "(EngineCore pid=1) RLKV-KEEP req=cmpl-rlkv000005-0-x -- kept"]
        m = F.mechanism("\n".join(lines))
        self.assertEqual(m["decisions"], 6)
        self.assertEqual(m["under_prefix_cpu_raw"], 2)
        self.assertEqual(m["under_prefix_cpu_fixed"], 1)
        self.assertEqual(m["declined_then_loaded"], ["000004"])
        self.assertEqual((m["sched_beyond_gpu"], m["sched_decline_kept"], m["keep_lines"]), (7, 2, 1))

    def test_empty(self):
        m = F.mechanism("")
        self.assertEqual((m["decisions"], m["under_prefix_cpu_raw"], m["declined_then_loaded"]), (0, 0, []))


@unittest.skipUnless(os.path.isfile(os.path.join(REPO, "logs", "serve_lmcache_lm_tc1vs_s16b4.log")), "step 23's logs are not here")
class OnStep23sChatSession(unittest.TestCase):
    def test_the_dives_counts(self):
        s = F.one_session("lm_tc1")
        m = s["s"]["mech"]
        self.assertGreaterEqual(m["under_prefix_cpu_raw"], 73)          # the dive: 73 loaded while the writer ran (76 over the run)
        self.assertEqual(m["declined_then_loaded"], ["000318"])
        self.assertEqual(m["sched_beyond_gpu"], 0)


if __name__ == "__main__":
    unittest.main()
