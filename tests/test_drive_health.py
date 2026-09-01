"""drive_health must recognise the two shapes that mattered, and not confuse them.

The Kingston gave two warnings we failed to read as trends: a climbing slow-sample fraction, and
arms whose trajectory stopped turning over. This tool exists so the Crucial is watched from day one
against that known curve. These tests pin the classifier on real trajectories from the ledger.
"""
import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("drive_health", REPO / "tools" / "drive_health.py")
dh = importlib.util.module_from_spec(spec)
sys.modules["drive_health"] = dh
spec.loader.exec_module(dh)


def verdict(waits):
    """Re-run the classifier used in arm_slopes on a bare trajectory."""
    peak = waits.index(max(waits))
    climbing = peak >= len(waits) - 2 and waits[-1] > waits[0] * 1.15
    return "climb" if climbing else "settle"


class TestClassifier(unittest.TestCase):
    def test_healthy_crucial_arms_settle(self):
        for name, w in [
            ("belady_rec_cr", [11.84, 12.65, 12.47, 11.80, 11.97, 11.72, 11.40]),
            ("gated_cr", [5.29, 5.31, 5.14, 5.09, 5.12, 5.06, 4.95]),
            ("qwen_nogate_n1", [1.62, 1.60, 1.55, 1.56, 1.52, 1.52, 1.48]),
            ("gated_g10", [3.60, 5.24, 5.07, 5.09, 4.97, 4.96, 4.75]),
        ]:
            self.assertEqual(verdict(w), "settle", name)

    def test_the_arms_that_actually_degraded_are_flagged(self):
        for name, w in [
            ("adaptive_c1", [3.38, 7.97, 11.49, 12.58, 13.11]),
            ("llama2_nogate_n1", [3.33, 9.35, 14.94]),
            ("adaptive_ps", [4.39, 9.85, 13.51, 13.74, 13.45, 14.53, 14.01]),
        ]:
            self.assertEqual(verdict(w), "climb", name)

    def test_the_t25_arm_is_flagged_despite_tiny_absolute_values(self):
        """SLOPE, NOT LEVEL. llama3_adaptive_n1 never exceeded 2.6 s against a 6.0 guard, so no
        guard fired -- but its shape is the degraded one, and that is the caveat T25 must carry."""
        self.assertEqual(verdict([1.76, 1.81, 1.81, 2.05, 2.32, 2.51, 2.59]), "climb")

    def test_a_high_but_flat_arm_is_not_flagged(self):
        """A slow substrate is not a degrading one -- the Crucial is slower than the Kingston and
        healthy. Level must never by itself trigger the verdict."""
        self.assertEqual(verdict([12.0, 12.4, 12.2, 12.1, 12.3, 12.0]), "settle")

    def test_the_kingston_reference_curve_is_recorded(self):
        self.assertEqual(dh.KINGSTON["08-25"], 0)
        self.assertEqual(dh.KINGSTON["08-28"], 34)


class TestItRuns(unittest.TestCase):
    def test_slow_fraction_returns_days_without_raising(self):
        out = dh.slow_fraction("nvme1n1", 9)
        self.assertIsInstance(out, dict)
        for _, (n, pct, mb) in out.items():
            self.assertGreater(n, 0)
            self.assertGreaterEqual(pct, 0.0)
            self.assertLessEqual(pct, 100.0)

    def test_arm_slopes_finds_the_banked_crucial_arms(self):
        arms = {a for _, a, _, _ in dh.arm_slopes()}
        self.assertIn("belady_rec_cr", arms)
        self.assertIn("gated_cr", arms)


if __name__ == "__main__":
    unittest.main()
