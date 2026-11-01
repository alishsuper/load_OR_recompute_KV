"""drive_state_probe: onsets, TB-since-idle binning and busy periods from sar text."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import drive_state_probe as dp  # noqa: E402


def sample(hhmm, rMB, wMB, await_ms, dev="nvme0n1"):
    # sar -d -p line: time tps rkB/s wkB/s dkB/s areq-sz aqu-sz await %util DEV
    return f"{hhmm}:00  8000.00 {rMB*1024:.2f} {wMB*1024:.2f} 0.00 127.00 1500.00 {await_ms:.2f} 90.00 {dev}"


def synthetic():
    lines = []
    # idle 00:00-00:30, then a busy period: fill (writes only) then hit phase whose await rises with TB written
    for m in (0, 10, 20, 30):
        lines.append(sample(f"00:{m:02d}", 0, 0, 3))
    lines.append(sample("00:40", 0, 900, 60))          # fill
    lines.append(sample("00:50", 600, 800, 120))       # hit phase, fast (0.5+0.48 TB so far)
    lines.append(sample("01:00", 600, 800, 130))       # fast
    lines.append(sample("01:10", 550, 450, 200))       # onset
    lines.append(sample("01:20", 540, 460, 210))
    for m in (30, 40, 50):                             # idle again
        lines.append(sample(f"01:{m:02d}", 0, 0, 3))
    lines.append(sample("02:00", 600, 800, 110))       # new period after 30 min idle -> tb resets, fast
    lines.append(sample("02:10", 600, 800, 115))
    return "\n".join(lines)


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.rows = dp.annotate(dp.parse_sar_text(synthetic(), day=28))

    def test_parser_and_annotation(self):
        self.assertEqual(len(self.rows), 14)
        r = self.rows[4]
        self.assertTrue(r["busy"]); self.assertEqual(r["period"], 0)
        self.assertAlmostEqual(r["tb_since_idle"], 0.54, places=2)      # 900 MB/s x 600 s
        self.assertFalse(r["hit_phase"])                                 # reads 0
        self.assertTrue(self.rows[5]["hit_phase"])

    def test_tb_since_idle_resets_after_a_rest(self):
        r = self.rows[-2]
        self.assertEqual(r["period"], 1)
        self.assertAlmostEqual(r["tb_since_idle"], 0.48, places=2)
        self.assertEqual(r.get("idle_before_min"), 30.0)

    def test_onset_found_with_its_tb_and_time_since_idle(self):
        o = dp.onsets(self.rows)
        self.assertEqual(len(o), 1)
        self.assertEqual(o[0]["t"].strftime("%H:%M"), "01:10")
        self.assertAlmostEqual(o[0]["tb_since_idle"], 0.54 + 0.48 + 0.48 + 0.27, places=2)
        self.assertEqual(round(o[0]["min_since_idle"]), 40)

    def test_binned_and_periods(self):
        b = dp.binned(self.rows)
        labels = [x[0] for x in b]
        self.assertIn("<0.5", labels)
        p = dp.periods(self.rows)
        self.assertEqual(len(p), 2)
        self.assertEqual(p[0]["n_slow"], 2); self.assertEqual(p[0]["n_hit"], 4)
        self.assertEqual(p[1]["n_slow"], 0)


if __name__ == "__main__":
    unittest.main()
