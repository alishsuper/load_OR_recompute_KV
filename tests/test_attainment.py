"""The attainment view (11-05): tools/analysis/attainment.py reads every request's TTFT from the banked arms and the prompt tokens from the workload;
attainment is monotone in M, the tail is ordered, the reference is the registered constant; the two slides build from a fresh dump and
sit in the folder's FIGURES."""
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import attainment as A  # noqa: E402
import fig_1109_attainment as FA  # noqa: E402
import fig_1109 as F  # noqa: E402

HAVE = os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", "lm_u8tz_s8b4.json")) and os.path.exists(os.path.join(REPO, "data", "workload", "hiloc4800T3L", "requests.jsonl"))


class ThePureParts(unittest.TestCase):
    def test_the_reference_and_the_classes(self):
        self.assertEqual(A.P_REF, {"Llama-3-8B": 250, "Qwen2.5-7B": 270, "Llama-2-7B": 288, "Llama-3.1-8B": 250, "Qwen3-14B": 404, "Qwen3-8B": 286}); self.assertEqual(A.MS, (2, 4, 6))
        self.assertEqual(sorted(A.CELLS), ["16_2", "17_2", "decision_1_G", "decision_2_E2_L31", "decision_2_H", "decision_2_H31", "decision_2_L31", "decision_2_P",
                                          "decision_2_Q14", "decision_2_Q3"])
        self.assertTrue(set(FA.ATTAINMENT_FIGURES) <= set(F.FIGURES))

    def test_every_goal1_model_slide_has_its_slo_view_next_to_it(self):
        """11-09: Q3 (Qwen3-8B) joined L31 / H31 / Q14 -- each per-model slide is followed by its SLO view, with a reference cost for its model."""
        figs = dict(FA.ATTAINMENT_FIGURES)
        for key in FA.D2_ATT:
            self.assertIn(key + "_1_attainment", figs, key); self.assertIn(key, A.CELLS, key)
            order = list(F.MAIN_ORDER) + list(F.APPENDIX_ORDER)                                   # 11-09: H's view sits in the appendix
            self.assertEqual(order[order.index(key) + 1], key + "_1_attainment", key)
            for g in A.CELLS[key]:
                self.assertIn(g[1], A.P_REF, key)
        self.assertEqual(FA.D2_ATT["decision_2_Q3"], ("Q3", "Qwen3-8B", "Qwen3-8B", "f5 / j5", 16, 4))
        # 11-09 (the user): E2L, H and G had no SLO view -- now each is followed by one; H's session left decision_2_P's view
        order = list(F.MAIN_ORDER) + list(F.APPENDIX_ORDER)
        for key in ("decision_2_E2_L31", "decision_2_H", "decision_1_G"):
            self.assertIn(key + "_1_attainment", figs, key); self.assertEqual(order[order.index(key) + 1], key + "_1_attainment", key)
        self.assertNotIn("lm_x3", [p for g in A.CELLS["decision_2_P"] for p, _ in g[3]])
        self.assertEqual([g[1] for g in A.CELLS["decision_1_G"]], ["Llama-3-8B", "Llama-3-8B", "Qwen2.5-7B", "Qwen2.5-7B", "Llama-2-7B", "Llama-2-7B"])
        self.assertTrue(all(g[5] == "ez" and len(g[3]) == 2 for g in A.CELLS["decision_1_G"]))

    def test_stats_attainment_is_monotone_and_the_tail_ordered(self):
        reqs = [(i, 0.5 + i * 0.01) for i in range(1000)]          # TTFT 0.5 .. 10.5 s
        toks = [6760] * 1000
        s = A.stats(reqs, toks, 250)                                 # R(P) = 1.69 s: deadlines 3.4 / 6.8 / 10.1 s
        self.assertLessEqual(s["att"]["2"], s["att"]["4"]); self.assertLessEqual(s["att"]["4"], s["att"]["6"])
        self.assertLessEqual(s["p50"], s["p95"]); self.assertLessEqual(s["p95"], s["p99"])
        self.assertAlmostEqual(s["att"]["2"], sum(1 for _, t in reqs if t <= 2 * 250e-6 * 6760) / 1000)
        self.assertEqual(s["n"], 1000)


@unittest.skipUnless(HAVE, "the banked arms and the workload are not on this tree")
class TheSlidesBuildFromAFreshDump(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(); os.makedirs(os.path.join(cls.tmp, "data"))
        cls.d = A.cells(cache_dir=os.path.join(A.DECK, "data"))
        json.dump(cls.d, open(os.path.join(cls.tmp, "data", "attainment.json"), "w"))
        cls.deck0 = FA.DECK; FA.DECK = cls.tmp
        FA.main(["x", cls.tmp])

    @classmethod
    def tearDownClass(cls):
        FA.DECK = cls.deck0
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_data(self):
        g = self.d["16_2"][0]
        self.assertEqual((g["model"], g["workload"], g["p_ref_us"]), ("Llama-3-8B", "hiloc4800T3L", 250))
        self.assertTrue(1.6 < g["r_ref_s"] < 1.8, g["r_ref_s"])
        for k, a in g["arms"].items():
            self.assertIn("mean", a, k); self.assertGreaterEqual(a["n"], 1900)
            self.assertLessEqual(a["att"]["2"], a["att"]["4"]); self.assertLessEqual(a["att"]["4"], a["att"]["6"])
        self.assertLess(g["arms"]["z"]["mean"], g["arms"]["n"]["mean"])                    # B: decision 1 ahead of every baseline (11-04)

    def test_the_slides(self):
        e2 = 0
        for name, _ in FA.ATTAINMENT_FIGURES:
            if not os.path.exists(os.path.join(self.tmp, "svg", name + ".svg")):
                continue                                                                   # 11-07: a per-task view is written only once its task has started
            svg = open(os.path.join(self.tmp, "svg", name + ".svg")).read()
            self.assertTrue("WITHIN 4 x R(P)" in svg or "within 4 x R(P)" in svg, name); self.assertTrue("decision 1" in svg or "Decision 1" in svg, name)   # 17_2 (11-06): the load heads the column
            if ">+ decision 2, E2<" in svg:                                                      # 11-09 (the user): the E2 row blue, as g / c / d
                self.assertIn(f'fill="{F.BLUE}" font-weight="bold">+ decision 2, E2<', svg, name); e2 += 1
        if os.path.exists(os.path.join(self.tmp, "svg", "decision_2_Q14_1_attainment.svg")):
            self.assertGreater(e2, 0, "no SLO view drew an E2 row")


if __name__ == "__main__":
    unittest.main()
