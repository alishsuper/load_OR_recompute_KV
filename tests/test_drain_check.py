"""Is the drive draining? Asked every hour instead of when someone remembers (2026-09-08, at the user's instruction).

The Kingston lost 400 GB of effective footprint over three days while every small probe looked fine, because the signal
is the SLOPE of the per-arm wait and only the LEVEL was being read. tools/drive/drain_check.py reads the slope automatically.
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
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import drain_check as dc  # noqa: E402

# the real marks, copied from the chain logs (s/lookup at each 300-request milestone)
# adaptive_c1 as it really appears in cost_pair_chain.log: TEN marks, two runs of the same arm back to back. The
# fixture used to carry only the first five, which after the 09-08 warm-up guard (min 6 marks) put it below the
# judging threshold and silently dropped the project's clearest collapse from the calibration.
KINGSTON_COLLAPSE = {"adaptive_c1": [3.38, 7.97, 11.49, 12.58, 13.11, 3.10, 6.38, 9.62, 11.95, 13.70],
                     "adaptive_ps": [4.39, 9.85, 13.51, 13.74, 13.45, 14.53, 14.01]}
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

    def test_a_filling_tier_mid_arm_is_not_a_drain(self):
        """09-08: fired SUSPECTED on a healthy live arm. belady_rec_b1l had exactly four marks -- 10.49, 11.96, 11.96,
        11.57 -- so the "last four" were all of them, warm-up included, and one cold first mark gave +540 ms/1k while the
        last three were flat and falling. Every calibration arm had seven marks, so the tail excluded warming and the
        bug could not appear until an arm was judged mid-flight."""
        live = [(600 * (i + 1), w) for i, w in enumerate([10.49, 11.96, 11.96, 11.57])]
        self.assertGreater(dc.slope_ms_per_1k(live), dc.SUSPECT_SLOPE, "the raw four-mark slope really is that steep")
        self.assertIsNone(dc.slope_ms_per_1k(live, min_total=dc.MIN_TOTAL_MARKS),
                          "but an arm still warming must not be judged at all")

    def test_the_same_arm_is_judged_once_it_has_run_past_warm_up(self):
        full = [(600 * (i + 1), w) for i, w in enumerate([10.49, 11.96, 11.96, 11.57, 11.60, 11.55, 11.58])]
        sl = dc.slope_ms_per_1k(full, min_total=dc.MIN_TOTAL_MARKS)
        self.assertIsNotNone(sl)
        self.assertLess(sl, dc.WATCH_SLOPE, "post-warm-up the arm is flat and must read clean")

    def test_an_arm_that_collapses_inside_its_first_five_marks_is_NOT_caught_here(self):
        """The warm-up guard's honest cost, stated rather than hidden: an arm judged only after six marks cannot be
        judged before 3,600 requests. That window is covered by the runner's own per-arm same-state guard and its
        absolute wait limit, which abort an arm mid-flight; this check is the slow, cross-arm signal, not the fast one."""
        early = [(600 * (i + 1), w) for i, w in enumerate([3.0, 8.0, 12.0, 14.0, 15.0])]
        self.assertIsNone(dc.slope_ms_per_1k(early, min_total=dc.MIN_TOTAL_MARKS))
        self.assertGreater(dc.slope_ms_per_1k(early), dc.SUSPECT_SLOPE, "the shape IS a collapse; only the timing is early")

    def test_the_warm_up_guard_does_not_hide_the_kingston_collapse(self):
        """The calibration must survive the fix: every collapse arm had enough marks to be judged."""
        for arm, ws in KINGSTON_COLLAPSE.items():
            series = [(600 * (i + 1), w) for i, w in enumerate(ws)]
            if len(ws) >= dc.MIN_TOTAL_MARKS:
                self.assertGreater(dc.slope_ms_per_1k(series, min_total=dc.MIN_TOTAL_MARKS), dc.WATCH_SLOPE, arm)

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
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "drive", "drain_check.py"), "--logs",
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

    def test_a_log_from_before_the_tier_moved_is_not_the_new_drives(self):
        """12-16: the new tier drive sits at the same mount, so tier=/mnt/tier/... in an older log is the old drive's."""
        d = tempfile.mkdtemp(); p = os.path.join(d, "old_chain.log")
        write_log(p, KINGSTON_COLLAPSE, "/mnt/tier/ssd_tier")
        import drive_ident as di
        since = di.tier_now()["since"]
        self.assertTrue(since, "the registry records when the tier moved to the drive it is on")
        for at, rc, seen in ((since - 60, 0, False), (since + 60, 2, True)):
            os.utime(p, (at, at))
            r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "drive", "drain_check.py"), "--logs", os.path.join(d, "*_chain.log"),
                                "--quiet", "--dev", "/dev/null", "--mount", d], capture_output=True, text=True, timeout=120)
            self.assertEqual((r.returncode, "adaptive_c1" in r.stdout), (rc, seen), r.stdout)

    def test_a_kingston_arm_never_raises_an_alarm_about_the_crucial(self):
        """The two drives are separate experimental worlds; an August arm must not alarm tonight's run."""
        both = dict(KINGSTON_COLLAPSE)
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "a_chain.log"), "w") as fh:
            pass
        write_log(os.path.join(d, "k_chain.log"), both, "data/ssd_tier")
        write_log(os.path.join(d, "c_chain.log"), CRUCIAL_HEALTHY, "/mnt/tier/ssd_tier")
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "drive", "drain_check.py"), "--logs",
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
        src = open(os.path.join(REPO, "tools", "drive", "drain_check.py")).read()
        for k in ("CALIBRATION", "adaptive_c1", "admit_a6", "Kingston"):
            self.assertIn(k, src, k)


class Wiring(unittest.TestCase):
    def test_the_hourly_snapshot_runs_the_check(self):
        body = open(os.path.join(REPO, "tools", "analysis", "status_snapshot.sh")).read()
        self.assertIn("tools/drive/drain_check.py --quiet", body)
        self.assertIn("|| true", body, "a drain verdict must never abort the status report")
        self.assertLess(body.index("drain_check.py"), body.index("ARM_ALERT"),
                        "the drain line belongs with the drive's own numbers, above the alert")


class Endurance(unittest.TestCase):
    """Added 09-08: the user asked whether the Crucial has enough life for the planned experiments. The answer has to
    be measured and re-measured, not estimated once -- so it rides in the same hourly line as the drain verdict, on its
    own label, because a healthy drive can be nearly spent and neither condition may hide the other."""

    RAW = ("Data Units Written\t\t\t: 627797704 (321.43 TB)\n"
           "percentage_used\t\t\t\t: 31%\n"
           "media_errors\t\t\t\t: 0\n")

    def setUp(self):
        self.real = dc.smart
        dc.smart = lambda dev: {"_raw": self.RAW, "percentage_used": 31, "media_errors": 0}
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        dc.smart = self.real

    def budget(self, tb_per_day, days=7, dev="nvme1n1", boot="100"):
        """A write_budget.csv covering `days` at a known rate, in 512-byte sectors."""
        path = os.path.join(self.d, "wb.csv")
        t0, per_sample = 1788000000, 300
        n = int(days * 86400 / per_sample)
        sectors = 0
        with open(path, "w") as fh:
            fh.write("t,dev,write_sectors,boot_s\n")
            for i in range(n + 1):
                fh.write(f"{t0 + i * per_sample},{dev},{sectors},{boot}\n")
                sectors += int(tb_per_day * 1e12 / 512 * per_sample / 86400)
        return path

    def test_the_implied_endurance_is_written_over_the_percentage_used(self):
        w, pct, rem, rate, left = dc.endurance("/dev/nvme1n1", self.budget(50.0))
        self.assertAlmostEqual(w, 321.43, places=2)
        self.assertEqual(pct, 31)
        self.assertAlmostEqual(rem, 321.43 / 0.31 - 321.43, delta=0.5)

    def test_the_rate_is_read_from_the_write_history(self):
        _, _, _, rate, _ = dc.endurance("/dev/nvme1n1", self.budget(50.0))
        self.assertAlmostEqual(rate, 50.0, delta=1.0)

    def test_the_runway_is_the_remaining_volume_at_that_rate(self):
        _, _, rem, rate, left = dc.endurance("/dev/nvme1n1", self.budget(50.0))
        self.assertAlmostEqual(left, rem / rate, places=3)

    def test_a_reboot_does_not_read_as_a_negative_write(self):
        """write_sectors is a boot-relative counter; a reboot resets it and a naive delta would subtract a whole run."""
        path = os.path.join(self.d, "wb2.csv")
        with open(path, "w") as fh:
            fh.write("t,dev,write_sectors,boot_s\n")
            t = 1788000000
            for i in range(200):
                fh.write(f"{t + i * 300},nvme1n1,{i * 10**9},100\n")
            for i in range(200):
                fh.write(f"{t + (200 + i) * 300},nvme1n1,{i * 10**9},999\n")   # counter restarts
        _, _, _, rate, _ = dc.endurance("/dev/nvme1n1", path)
        self.assertIsNotNone(rate)
        self.assertGreater(rate, 0, "a reboot must not make the measured rate negative or zero")

    def test_the_labels_bracket_the_runway(self):
        self.assertLess(dc.ENDURANCE_LOW_DAYS, dc.ENDURANCE_WATCH_DAYS)
        self.assertGreaterEqual(dc.ENDURANCE_LOW_DAYS, 7, "under a week's warning is too late to change the plan")

    def test_no_smart_means_no_endurance_line_rather_than_a_guess(self):
        dc.smart = lambda dev: {}
        self.assertIsNone(dc.endurance("/dev/nvme1n1", self.budget(50.0)))


class EnduranceOutput(unittest.TestCase):
    def test_the_hourly_line_carries_both_verdicts_separately(self):
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "drive", "drain_check.py"), "--quiet"],
                           cwd=REPO, capture_output=True, text=True, timeout=180)
        self.assertIn("drain:", r.stdout)
        if "endurance:" in r.stdout:
            self.assertNotIn("drain: OK | endurance", r.stdout, "the two verdicts are separate lines, not one label")
            self.assertRegex(r.stdout, r"endurance: (OK|WATCH|LOW|\?) \|")


if __name__ == "__main__":
    unittest.main()
