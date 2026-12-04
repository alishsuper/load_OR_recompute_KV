"""Contract tests for tools/guards/write_budget_keeper.sh.

The keeper exists because nothing counted our writes while we put 172.5 TB through a consumer
drive in 4.9 days (09-01 ledger). These tests pin the parts that decide whether it speaks up:
the trailing-volume arithmetic, the reboot/counter-reset case, and the refusal to cry wolf on a
short burst.

09-01: the first version alerted on a PROJECTED daily rate, so a 30-minute window during a healthy
arm projected 62 TB/day and fired, while the whole pair spent 13 TB. The alert now triggers on the
ACTUAL volume written in the trailing 24 h; the projection is reported as context only.
"""
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
KEEPER = REPO / "tools" / "guards" / "write_budget_keeper.sh"
SECTORS_PER_TB = 1e12 / 512


def write_csv(path, rows):
    """rows: (t, dev, write_sectors, boot_s)"""
    body = "t,dev,write_sectors,boot_s\n" + "".join(
        f"{t},{dev},{int(ws)},{bs}\n" for t, dev, ws, bs in rows
    )
    path.write_text(body)


def check(path, budget):
    r = subprocess.run(
        ["bash", str(KEEPER), "--check", str(path), str(budget)],
        capture_output=True, text=True, cwd=REPO,
    )
    return r.returncode, r.stdout


class TestWriteBudgetKeeper(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(subprocess.run(
            ["mktemp", "-d"], capture_output=True, text=True).stdout.strip())
        self.csv = self.tmp / "wb.csv"

    def test_over_budget_exits_1_and_says_OVER(self):
        # 35 TB across 24 h -- the rate that killed the Kingston -- against a 10 TB budget
        write_csv(self.csv, [
            (1_000_000, "nvme0n1", 0, 999),
            (1_000_000 + 86400, "nvme0n1", 35 * SECTORS_PER_TB, 999),
        ])
        rc, out = check(self.csv, 10)
        self.assertEqual(rc, 1, out)
        self.assertIn("OVER", out)
        self.assertRegex(out, r"3[45]\.\d\d TB in")

    def test_short_burst_does_NOT_alert(self):
        """THE 09-01 REGRESSION. 30 min at a 62 TB/day rate is only 1.3 TB actually written --
        a normal arm. The old projection-based rule fired here; the volume-based rule must not."""
        write_csv(self.csv, [
            (1_000_000, "nvme1n1", 0, 999),
            (1_000_000 + 1800, "nvme1n1", 1.3 * SECTORS_PER_TB, 999),
        ])
        rc, out = check(self.csv, 10)
        self.assertEqual(rc, 0, out)
        self.assertIn("ok", out)
        self.assertNotIn("OVER", out)
        self.assertIn("TB/day", out)   # the projection is still reported as context

    def test_under_budget_exits_0(self):
        write_csv(self.csv, [
            (1_000_000, "nvme0n1", 0, 999),
            (1_000_000 + 86400, "nvme0n1", 4 * SECTORS_PER_TB, 999),
        ])
        rc, out = check(self.csv, 10)
        self.assertEqual(rc, 0, out)
        self.assertIn("ok", out)
        self.assertNotIn("OVER", out)

    def test_reboot_resets_counter_without_a_negative_or_false_alarm(self):
        # counter is cumulative SINCE BOOT; after a reboot it restarts low. Samples from the
        # previous boot must not be differenced against the new one.
        write_csv(self.csv, [
            (1_000_000, "nvme0n1", 900 * SECTORS_PER_TB, 111),      # old boot, huge counter
            (1_000_000 + 3600, "nvme0n1", 1 * SECTORS_PER_TB, 222),  # new boot
            (1_000_000 + 3600 + 7200, "nvme0n1", 2 * SECTORS_PER_TB, 222),
        ])
        rc, out = check(self.csv, 10)
        self.assertNotIn("backwards", out)
        # only the new boot is differenced: 1 TB written, under a 10 TB budget
        self.assertEqual(rc, 0, out)
        self.assertIn("1.00 TB in", out)

    def test_a_genuinely_huge_short_burst_still_alerts(self):
        """Volume, not rate: 12 TB in ten minutes really has spent the day's budget."""
        write_csv(self.csv, [
            (1_000_000, "nvme0n1", 0, 999),
            (1_000_000 + 600, "nvme0n1", 12 * SECTORS_PER_TB, 999),
        ])
        rc, out = check(self.csv, 10)
        self.assertEqual(rc, 1, out)
        self.assertIn("OVER", out)

    def test_samples_older_than_the_window_are_excluded(self):
        # a quiet 48 h ago must not dilute a busy last 24 h
        write_csv(self.csv, [
            (1_000_000, "nvme0n1", 0, 999),
            (1_000_000 + 2 * 86400, "nvme0n1", 20 * SECTORS_PER_TB, 999),
            (1_000_000 + 3 * 86400, "nvme0n1", 55 * SECTORS_PER_TB, 999),
        ])
        rc, out = check(self.csv, 10)
        self.assertEqual(rc, 1, out)
        self.assertIn("35.00 TB in", out)   # the last 24 h only, not the 3-day average

    def test_each_device_is_judged_separately(self):
        write_csv(self.csv, [
            (1_000_000, "nvme0n1", 0, 999),
            (1_000_000 + 86400, "nvme0n1", 1 * SECTORS_PER_TB, 999),   # quiet
            (1_000_000, "nvme1n1", 0, 999),
            (1_000_000 + 86400, "nvme1n1", 30 * SECTORS_PER_TB, 999),  # busy
        ])
        rc, out = check(self.csv, 10)
        self.assertEqual(rc, 1, out)
        self.assertIn("nvme1n1", out)
        self.assertRegex(out, r"nvme0n1.*ok")
        self.assertRegex(out, r"nvme1n1.*OVER")

    def test_loop_mode_writes_a_header_and_one_row_per_device(self):
        out = self.tmp / "live.csv"
        subprocess.run(
            ["bash", str(KEEPER), "--sample-once", str(out)],
            cwd=REPO, capture_output=True, text=True, check=True,
        )
        lines = out.read_text().strip().split("\n")
        self.assertEqual(lines[0], "t,dev,write_sectors,boot_s")
        self.assertGreaterEqual(len(lines), 2, "expected at least one device row")
        for ln in lines[1:]:
            t, dev, ws, bs = ln.split(",")
            self.assertTrue(dev.startswith("nvme"), ln)
            self.assertTrue(ws.isdigit(), ln)
            self.assertTrue(bs.isdigit(), ln)


if __name__ == "__main__":
    unittest.main()
