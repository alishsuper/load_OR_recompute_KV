"""tools/analyze_plain_preload_vs_rate_rule.py (11-10): the reader of T240 -- the plain preload against the throughput rule on decision 1 at the current
rate: the three bars, the verdict, the checks that separate the four arms (banners; the pinned bytes that tell r from s)."""
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_plain_preload_vs_rate_rule as B  # noqa: E402
from test_t238_pilot import GOOD_LOG  # noqa: E402

SERVE = {"x": "RLKV: SCHED RULE ACTIVE\nRLKV: SCHED CURRENT RATE ACTIVE\n",
         "q": "RLKV: SCHED RULE ACTIVE\nRLKV: SCHED CURRENT RATE ACTIVE\nRLKV: PREFETCH AT ARRIVAL ACTIVE\nstats pf_pinned_bytes=2147483648 pf_promote_bytes=144000000000 pf_admit_cpu_only=351\n",
         "r": "RLKV: SCHED RULE ACTIVE\nRLKV: SCHED CURRENT RATE ACTIVE\nRLKV: PREFETCH AT ARRIVAL ACTIVE\nRLKV: PREFETCH RATE RULE ACTIVE\nstats pf_pinned_bytes=1073741824 pf_promote_bytes=60000000000\n",
         "s": "RLKV: SCHED RULE ACTIVE\nRLKV: SCHED CURRENT RATE ACTIVE\nRLKV: PREFETCH AT ARRIVAL ACTIVE\nRLKV: PREFETCH RATE RULE ACTIVE\nstats pf_pinned_bytes=0\nstats pf_pinned_bytes=2147483648 pf_rr_skip_pay=12\n"}


class TheBars(unittest.TestCase):
    def test_bar_1_goal_1_on_the_fixed_decision_1(self):
        self.assertEqual(B.bar_1([-0.9, -0.30]), "CONFIRMS"); self.assertEqual(B.bar_1([-0.9, -0.2]), "INCONCLUSIVE")
        self.assertEqual(B.bar_1([0.0, 0.4]), "REFUTES"); self.assertEqual(B.bar_1([-0.5, None]), "INCONCLUSIVE")

    def test_bar_2_the_rule_keeps_up(self):
        self.assertEqual(B.bar_2([-0.2, 0.30]), "CONFIRMS"); self.assertEqual(B.bar_2([0.31, 0.6]), "REFUTES"); self.assertEqual(B.bar_2([0.1, 0.5]), "INCONCLUSIVE")

    def test_bar_3_and_the_verdict(self):
        g = {k: 0.1 for k in B.KINDS}
        self.assertEqual(B.bar_3(g), "CONFIRMS"); self.assertEqual(B.bar_3({**g, "s": 0.31}), "INCONCLUSIVE")
        self.assertEqual(B.verdict("CONFIRMS", "CONFIRMS", "CONFIRMS"), "CONFIRMS")
        self.assertEqual(B.verdict("CONFIRMS", "INCONCLUSIVE", "CONFIRMS"), "INCONCLUSIVE")
        self.assertEqual(B.verdict("INCONCLUSIVE", "REFUTES", "CONFIRMS"), "REFUTES")
        self.assertEqual((B.WIN_BAR, B.KEEP_BAR, B.GAP_BAR), (-0.30, 0.30, 0.30)); self.assertEqual(B.KINDS, ("x", "q", "r", "s"))

    def test_the_counter_is_the_largest_value_of_any_rank(self):
        self.assertEqual(B.counter(SERVE["s"], "pf_pinned_bytes"), 2147483648); self.assertIsNone(B.counter(SERVE["x"], "pf_pinned_bytes"))


class TwoSyntheticSessions(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(self.root, "logs"))

    def _arm(self, prefix, k, ttft, serve=None):
        arm = B.A.arm_name(prefix, k)
        res = [{"index": i, "ttft": ttft, "error": None} for i in range(1000)]
        json.dump({"summary": {}, "results": res}, open(os.path.join(self.root, "results", "prefetch_ceiling", f"{arm}.json"), "w"))
        open(os.path.join(self.root, "logs", f"cotenant_{arm}.log"), "w").write(GOOD_LOG)
        open(os.path.join(self.root, "logs", f"serve_lmcache_{arm}.log"), "w").write(SERVE[k] if serve is None else serve)

    def _both(self, vals):
        for p, d in (("lm_z8", 0.0), ("lm_l8", 0.05)):
            for k, v in vals.items():
                self._arm(p, k, v + d)

    def test_a_winning_preload_and_a_rule_that_keeps_up_confirm(self):
        self._both({"x": 15.0, "q": 14.1, "r": 14.6, "s": 14.2})
        r = B.reading(["lm_z8", "lm_l8"], self.root)
        self.assertEqual(r["bad"], []); self.assertEqual((r["bar_1"], r["bar_2"], r["bar_3"], r["verdict"]), ("CONFIRMS",) * 4)
        self.assertAlmostEqual(r["win"][0], -0.9); self.assertAlmostEqual(r["keep"][1], 0.1); self.assertAlmostEqual(r["mem"][0], -0.4)
        lines = []; B.report(["lm_z8", "lm_l8"], self.root, out=lines.append)
        self.assertTrue(any("VERDICT: CONFIRMS" in x for x in lines)); self.assertTrue(any("preloaded 144 GB" in x for x in lines))

    def test_a_rule_left_behind_refutes_and_a_wrong_pinned_share_is_not_read(self):
        self._both({"x": 15.0, "q": 14.1, "r": 14.9, "s": 14.8})
        self.assertEqual(B.reading(["lm_z8", "lm_l8"], self.root)["verdict"], "REFUTES")
        self._arm("lm_l8", "s", 14.8, serve=SERVE["r"])                      # arm s ran with 1 GB pinned
        r = B.reading(["lm_z8", "lm_l8"], self.root)
        self.assertNotIn("verdict", r); self.assertTrue(any("pinned" in b for b in r["bad"]))
        self._arm("lm_l8", "s", 14.8); self._arm("lm_z8", "q", 14.1, serve=SERVE["q"] + "RLKV: PREFETCH LEVERS ACTIVE\n")
        self.assertTrue(any("PREFETCH LEVERS ACTIVE present" in b for b in B.reading(["lm_z8", "lm_l8"], self.root)["bad"]))


if __name__ == "__main__":
    unittest.main()
