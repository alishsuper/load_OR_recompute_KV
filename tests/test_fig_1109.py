"""The 11-09 folder (11-02, after the meeting): slides 14 and 20 as presented on 11-02 and their companion slides. Pinned here: the
presented tables are transcribed exactly; the breakdown tools read the arms named in the README and produce the fields the figures
use; the four figures build from a fresh breakdown into a temporary folder; every presented number appears on its slide."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import decision_breakdown as DB  # noqa: E402
import wait_breakdown as WB  # noqa: E402
import fig_1109 as F  # noqa: E402

PY = os.path.join(REPO, ".venv", "bin", "python3")
HAVE_ARMS = all(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"{a}.json"))
                for a in ("lm_e6lz_s8b4", "lm_g9tz_s32b4", "lm_d2lo_s8b4", "lm_c0tp_s8b4"))


class ThePresentedTables(unittest.TestCase):
    def test_slide_13_and_16_of_the_presented_deck_are_transcribed(self):
        self.assertEqual([r[:2] for r in F.PRESENTED_14], [("Llama-2-7B", "busy, 8 requests"), ("Llama-2-7B", "overloaded, 32 requests"), ("Qwen2.5-7B", "busy"),
                                                             ("Qwen2.5-7B", "overloaded"), ("Llama-3-8B", "busy"), ("Llama-3-8B", "overloaded")])
        self.assertEqual(F.PRESENTED_14[1][2:], ("42.25", "42.60", "64.02")); self.assertEqual(F.PRESENTED_14[4][2:], ("7.29", "4.67", "4.62"))
        self.assertEqual(F.PRESENTED_20, (("Llama-2-7B", "10.93", "7.64", "8.44", "7.84"), ("Qwen2.5-7B", "3.72", "3.73", "3.69", "3.70"), ("Llama-3-8B", "4.57", "4.68", "4.07", "4.29")))
        self.assertEqual(DB.KB_PER_TOKEN_RANK, {"Llama-2-7B": 256, "Llama-3-8B": 64, "Qwen2.5-7B": 57})
        self.assertEqual(WB.CELLS[0][1]["gated"], ["lm_d2lo_s8b4", "lm_e2lo_s8b4"])                      # the 7.84 shown on 11-02 is T193's


@unittest.skipUnless(HAVE_ARMS, "the banked arms are not on this tree")
class TheFolderBuildsFromAFreshBreakdown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(cls.tmp, "data"))
        DB.report(out=lambda *_: None, json_path=os.path.join(cls.tmp, "data", "breakdown14.json"))
        WB.report(out=lambda *_: None, json_path=os.path.join(cls.tmp, "data", "breakdown20.json"))
        F.DECK = cls.tmp
        F.main(["fig_1109.py", cls.tmp])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_breakdown_carries_what_the_figures_read(self):
        d14 = json.load(open(os.path.join(self.tmp, "data", "breakdown14.json")))
        self.assertEqual(list(d14), list(F.KEYS_14))
        for key, rows in d14.items():
            self.assertEqual(len(rows), 2, key)
            for r in rows:
                for f in ("n_hit", "classes", "p_us", "rS_mbps", "wS_ms_p50", "t_load_ms", "t_rec_ms", "mean", "oracle", "load_better_share"):
                    self.assertIn(f, r, (key, f))
                self.assertGreaterEqual(r["n_hit"], 500); self.assertLess(abs(r["mean"]["rule"] - r["oracle"]), 600)
        llama2 = d14["Llama-2-7B | busy (up to 8)"]
        self.assertTrue(all(r["classes"]["recompute"] >= 500 for r in llama2)); self.assertTrue(all(r["wS_ms_p50"] > 1000 for r in llama2))
        d20 = json.load(open(os.path.join(self.tmp, "data", "breakdown20.json")))
        for model in ("Llama-2-7B", "Qwen2.5-7B", "Llama-3-8B"):
            for k in ("ship", "rule", "preload", "gated"):
                self.assertIsNotNone(d20[model][k]["wait_s"], (model, k))
            self.assertIn("preload_by_class", d20[model]); self.assertIn("gated_by_class", d20[model])

    def test_every_presented_number_is_on_its_slide(self):
        svg14 = open(os.path.join(self.tmp, "svg", "14_ttft_vs_lmcache.svg")).read()
        for row in F.PRESENTED_14:
            for v in row[2:]:
                self.assertIn(f">{v}<", svg14, v)
        svg20 = open(os.path.join(self.tmp, "svg", "20_decision_1_and_2_vs_lmcache.svg")).read()
        for row in F.PRESENTED_20:
            for v in row[1:]:
                self.assertIn(f">{v}<", svg20, v)
            self.assertIn("queue wait", svg20)
        self.assertEqual(sorted(os.listdir(os.path.join(self.tmp, "svg"))), sorted(n + ".svg" for n, _ in F.FIGURES))


if __name__ == "__main__":
    unittest.main()
