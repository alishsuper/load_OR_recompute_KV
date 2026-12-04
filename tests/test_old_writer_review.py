"""tools/analysis/old_writer_review.py (11-11): the pooled comparisons and the per-phase table of the ten old-writer sessions -- the arithmetic on
synthetic arms, and the registered numbers on the tree's own arms when they are there."""
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import old_writer_review as OW  # noqa: E402


class TheArithmetic(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(self.root, "logs"))

    def _arm(self, prefix, k, quiet, writing):
        res = [{"index": i, "ttft": writing if OW.writer(i) else quiet, "error": None} for i in range(1000)]
        json.dump({"results": res}, open(os.path.join(self.root, "results", "prefetch_ceiling", f"{prefix}{k}_s16b4.json"), "w"))

    def test_a_pool_weighs_sessions_equally_and_splits_the_halves(self):
        for model, p in OW.SESSIONS:
            for k, (q, w) in {"n": (20, 18), "a": (14, 60), "e": (14, 50), "z": (15, 20), "p": (13, 26), "d": (14, 20)}.items():
                self._arm(p, k, q, w)
        rows = {(r["x"], r["y"], r["group"]): r for r in OW.pooled(self.root)}
        r = rows[("z", "n", "ALL")]
        self.assertEqual((r["n"], r["faster_in"]), (10, 10))
        self.assertAlmostEqual(r["whole"][0], -1.5); self.assertAlmostEqual(r["writer"][0], 2.0); self.assertAlmostEqual(r["quiet"][0], -5.0)
        self.assertEqual(rows[("d", "p", "Qwen3")]["n"], 4); self.assertAlmostEqual(rows[("d", "p", "Llama")]["whole"][0], -2.5)
        self.assertAlmostEqual(rows[("d", "z", "Llama")]["quiet"][0], -1.0)

    def test_the_standard_error_comes_from_block_means(self):
        a = {i: float(i // 25 % 2) for i in range(1000)}; b = {i: 0.0 for i in range(1000)}
        m, se = OW.diff(a, b)
        self.assertAlmostEqual(m, 0.5); self.assertAlmostEqual(se, 0.5064 / 40 ** 0.5, places=3)
        self.assertIsNone(OW.diff({1: 1.0}, {1: 0.0}))

    def test_a_missing_arm_drops_out_of_its_comparison(self):
        for model, p in OW.SESSIONS[:2]:
            for k in "nz":
                self._arm(p, k, 15, 20)
        rows = OW.pooled(self.root)
        self.assertEqual([(r["x"], r["y"], r["n"]) for r in rows], [("z", "n", 2)])


class OnTheTreesArms(unittest.TestCase):
    def test_the_numbers_on_the_slides(self):
        rows = {(r["x"], r["y"], r["group"]): r for r in OW.pooled()}
        if len(rows) < len(OW.COMPARISONS):
            self.skipTest("the old-writer arms are not on this tree")
        self.assertEqual(rows[("d", "p", "ALL")]["faster_in"], 10); self.assertAlmostEqual(rows[("d", "p", "ALL")]["whole"][0], -2.71, delta=0.01)
        self.assertAlmostEqual(rows[("z", "n", "ALL")]["whole"][0], -1.46, delta=0.01)
        self.assertAlmostEqual(rows[("d", "z", "Llama")]["whole"][0], -0.63, delta=0.01); self.assertEqual(rows[("d", "z", "Qwen3")]["faster_in"], 1)


if __name__ == "__main__":
    unittest.main()
