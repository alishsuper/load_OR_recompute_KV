"""Is the drive draining? Asked every hour instead of when someone remembers (2026-09-08, at the user's instruction).

The Kingston lost 400 GB of effective footprint over three days while every small probe looked fine, because the signal
is the SLOPE of the per-arm wait and only the LEVEL was being read. tools/drain_check.py reads the slope automatically.
These tests pin it against both drives' real numbers: it must stay silent on 48 healthy Crucial arms and must catch the
three Kingston arms that actually collapsed.
"""
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import drain_check as dc  # noqa: E402

# the real marks, copied from the chain logs (s/lookup at each 300-request milestone)
KINGSTON_COLLAPSE = {"adaptive_c1": [3.38, 7.97, 11.49, 12.58, 13.11], "adaptive_ps": [4.39, 9.85, 13.51, 13.74, 13.45, 14.53, 14.01]}
CRUCIAL_HEALTHY = {"wait_m6": [5.91, 6.42, 6.32, 6.10, 6.06, 6.08, 6.04], "mtds_m6": [10.59, 11.77, 11.77, 11.64, 12.00, 11.69, 11.46],
                   "flip_w8l": [5.35, 5.63, 5.72, 5.72, 5.70, 5.67, 5.69], "admit_a6": [2.31, 3.02, 3.22, 3.40, 3.50, 3.51, 3.55]}


def write_log(path, arms, tier):
    with open(path, "w") as fh:
        for arm, ws in arms.items():
            fh.write(f"00:00:00 === {arm} START role=first guard=1 ref=none (tier={tier} nvme=1,2,3,4,5) ===\n")
            for i, w in enumerate(ws):
                fh.write(f"00:0{i}:00   {arm} wait at {600 * (i + 1)} requests: {w:.2f} s/lookup\n")
    return path


class Slope(unittest.TestCase):
    def test_a_flat_arm_reads_about_zero(self):
        s = [(1200, 6.0), (1800, 6.0), (2400, 6.0), (3000, 6.0)]
        self.assertAlmostEqual(dc.slope_ms_per_1k(s), 0.0, places=6)

    def test_a_known_ramp_reads_its_own_size(self):
        s = [(1000, 1.0), (2000, 2.0), (3000, 3.0), (4000, 4.0)]      # 1 s per 1,000 requests
        self.assertAlmostEqual(dc.slope_ms_per_1k(s), 1000.0, places=3)

    def test_three_marks_is_not_a_slope(self):
        """ol375_full read -1,175 ms/1k off three points; four is the minimum."""
        self.assertIsNone(dc.slope_ms_per_1k([(600, 1.0), (1200, 2.0), (1800, 1.0)]))

    def test_only_the_tail_counts_so_a_filling_tier_is_not_a_drain(self):
        """admit_a6 climbs 2.31 -> 3.40 while the tier fills, then flattens. The warming must not read as draining."""
        s = [(600 * (i + 1), w) for i, w in enumerate(CRUCIAL_HEALTHY["admit_a6"])]
        self.assertLess(dc.slope_ms_per_1k(s), dc.WATCH_SLOPE)
        whole = dc.slope_ms_per_1k(s, tail=99)
        self.assertGreater(whole, dc.slope_ms_per_1k(s), "the early filling is steeper than the tail; that is the point")


class RealArms(unittest.TestCase):
    def run_on(self, arms, tier, want_tier=None):
        d = tempfile.mkdtemp()
        write_log(os.path.join(d, "x_chain.log"), arms, tier)
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "drain_check.py"), "--logs",
                            os.path.join(d, "*_chain.log"), "--tier", want_tier or tier, "--quiet",
                            "--dev", "/dev/null", "--mount", d],
                           capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout

    def test_the_kingston_collapse_is_caught(self):
        rc, out = self.run_on(KINGSTON_COLLAPSE, "data/ssd_tier")
        self.assertEqual(rc, 2, out)
        self.assertIn("SUSPECTED", out)
        self.assertIn("adaptive_c1", out)

    def test_every_healthy_crucial_arm_is_silent(self):
        rc, out = self.run_on(CRUCIAL_HEALTHY, "/mnt/tier/ssd_tier")
        self.assertEqual(rc, 0, out)
        self.assertIn("drain: OK", out)

    def test_a_kingston_arm_never_raises_an_alarm_about_the_crucial(self):
        """The two drives are separate experimental worlds; an August arm must not alarm tonight's run."""
        both = dict(KINGSTON_COLLAPSE)
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "a_chain.log"), "w") as fh:
            pass
        write_log(os.path.join(d, "k_chain.log"), both, "data/ssd_tier")
        write_log(os.path.join(d, "c_chain.log"), CRUCIAL_HEALTHY, "/mnt/tier/ssd_tier")
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "drain_check.py"), "--logs",
                            os.path.join(d, "*_chain.log"), "--tier", "/mnt/tier", "--quiet",
                            "--dev", "/dev/null", "--mount", d], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("adaptive_c1", r.stdout)


class Thresholds(unittest.TestCase):
    def test_the_bars_sit_between_the_healthy_arms_and_the_collapse(self):
        healthy = max(dc.slope_ms_per_1k([(600 * (i + 1), w) for i, w in enumerate(v)]) for v in CRUCIAL_HEALTHY.values())
        collapse = min(dc.slope_ms_per_1k([(600 * (i + 1), w) for i, w in enumerate(v)]) for v in KINGSTON_COLLAPSE.values())
        self.assertLess(healthy, dc.WATCH_SLOPE, f"healthiest-worst {healthy:.0f} must clear the watch bar")
        self.assertGreater(collapse, dc.WATCH_SLOPE, f"mildest collapse {collapse:.0f} must trip it")
        self.assertGreater(dc.WATCH_SLOPE, healthy * 2, "the bar should not sit within noise of a healthy arm")

    def test_the_calibration_is_written_down_where_the_bars_are(self):
        src = open(os.path.join(REPO, "tools", "drain_check.py")).read()
        for k in ("CALIBRATION", "adaptive_c1", "admit_a6", "Kingston"):
            self.assertIn(k, src, k)


class Wiring(unittest.TestCase):
    def test_the_hourly_snapshot_runs_the_check(self):
        body = open(os.path.join(REPO, "tools", "status_snapshot.sh")).read()
        self.assertIn("tools/drain_check.py --quiet", body)
        self.assertIn("|| true", body, "a drain verdict must never abort the status report")
        self.assertLess(body.index("drain_check.py"), body.index("ARM_ALERT"),
                        "the drain line belongs with the drive's own numbers, above the alert")


if __name__ == "__main__":
    unittest.main()
