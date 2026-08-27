"""fig_1on1: the figures must be built from the result files, be valid XML, keep every text
inside the canvas, and carry the numbers the brief quotes."""
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import fig_1on1 as f  # noqa: E402


def _texts(path):
    root = ET.parse(path).getroot()
    return " | ".join((t.text or "") for t in root.iter("{http://www.w3.org/2000/svg}text"))


class FigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = tempfile.mkdtemp()
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "fig_1on1.py"), cls.out],
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stderr[-800:]

    def test_all_three_written_and_well_formed(self):
        for n in ("tier_value_by_model.svg", "gate_vs_load.svg", "lookup_wait.svg"):
            p = os.path.join(self.out, n)
            self.assertTrue(os.path.exists(p), n)
            ET.parse(p)  # raises on malformed XML

    def test_tier_figure_carries_the_banked_numbers(self):
        t = _texts(os.path.join(self.out, "tier_value_by_model.svg"))
        self.assertIn("+1,434", t)       # Qwen 1x
        self.assertIn("−4,008", t)       # Llama substrate 7
        self.assertIn("−1,426", t)       # Llama 8b 2x PCIe

    def test_gate_figure_carries_both_banked_points(self):
        t = _texts(os.path.join(self.out, "gate_vs_load.svg"))
        self.assertIn("−164", t)
        self.assertIn("+1,753", t)

    def test_lookup_figure_has_both_models(self):
        t = _texts(os.path.join(self.out, "lookup_wait.svg"))
        self.assertIn("Qwen (GQA)", t)
        self.assertIn("s per lookup", t)

    def test_overflow_check_rejects_a_string_past_the_canvas(self):
        s = f.Svg("x")
        s.text(1200, 100, "a string far too long to fit in the eighty pixels that remain on the right", 16)
        with self.assertRaises(ValueError):
            s.check()

    def test_missing_arm_is_skipped_not_fatal(self):
        """The v9 pair and the 0.44 point do not exist yet; the figures must still build."""
        self.assertIsNone(f.delta_ms("no_such_arm_a", "no_such_arm_b"))


if __name__ == "__main__":
    unittest.main()
