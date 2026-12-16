"""The 09-14 14:35 reboot swapped the kernel names BACK (journalctl -b 0 -k: nvme0 = 21:00.0 Kingston, nvme1 =
22:00.0 Crucial), so tools/drive/drive_ident.py's two-era map became wrong for any device-name-only record written after
it. The eras are a list now; this pins all three and keeps the undated answer at None."""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import drive_ident as di  # noqa: E402


class ThreeEras(unittest.TestCase):
    def test_before_the_first_swap(self):
        t = di.RENAME_EPOCH - 3600
        self.assertEqual(di.drive_of_record("/dev/nvme1n1", t), "crucial")
        self.assertEqual(di.drive_of_record("/dev/nvme0n1", t), "kingston")

    def test_between_the_swaps(self):
        t = di.RENAME_EPOCH + 3600
        self.assertEqual(di.drive_of_record("/dev/nvme0n1", t), "crucial")
        self.assertEqual(di.drive_of_record("/dev/nvme1n1p2", t), "kingston")

    def test_after_the_swap_back_on_09_14(self):
        t = di.RENAME_EPOCH_2 + 3600
        self.assertEqual(di.drive_of_record("/dev/nvme1n1", t), "crucial")
        self.assertEqual(di.drive_of_record("/dev/nvme0n1", t), "kingston")
        self.assertGreater(di.RENAME_EPOCH_2, di.RENAME_EPOCH)

    def test_undated_is_still_none(self):
        self.assertIsNone(di.drive_of_record("/dev/nvme1n1"))
        self.assertIsNone(di.drive_of_record("/dev/nvme0n1"))

    def test_a_name_that_is_neither_drive_is_none_in_every_era(self):
        for t in (di.RENAME_EPOCH - 1, di.RENAME_EPOCH + 1, di.RENAME_EPOCH_2 + 1):
            self.assertIsNone(di.drive_of_record("/dev/nvme2n1", t))

    def test_from_the_third_drive_on_a_bare_name_names_no_drive(self):
        """12-16 12:49: three NVMe drives, names by probe order. A record with only a name is not attributed; a stamp or a serial is."""
        t = di.THIRD_DRIVE_EPOCH + 60
        for n in ("nvme0n1", "nvme1n1", "nvme2n1"):
            self.assertIsNone(di.drive_of_record(f"/dev/{n}", t), n)
        self.assertEqual(di.drive_of_record("/dev/nvme1n1", di.THIRD_DRIVE_EPOCH - 60), "crucial")
        self.assertEqual(di.drive_of_tier({"device": "/dev/nvme1n1", "serial": "25345272292D"}, t), "t500")


class TheTierNow(unittest.TestCase):
    def test_a_kernel_name_is_read_by_the_serial_it_has_now(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            for n, s in (("nvme0n1", "25345272292D  "), ("nvme1n1", "SOMEONE-ELSE")):
                os.makedirs(os.path.join(td, n, "device"))
                open(os.path.join(td, n, "device", "serial"), "w").write(s + "\n")
            self.assertEqual(di.drive_of_device("/dev/nvme0n1p1", td), "t500")
            self.assertIsNone(di.drive_of_device("nvme1n1", td)); self.assertIsNone(di.drive_of_device("nvme9n1", td))

    def test_the_tier_now_carries_the_moment_it_became_the_tier(self):
        import datetime
        from unittest import mock
        out = "TIER_DEVICE=/dev/nvme5n1\nTIER_MODEL='CT2000T500SSD8'\nTIER_SERIAL=25345272292D\nTIER_DRIVE=t500\n"
        with mock.patch.object(di.subprocess, "run", return_value=mock.Mock(stdout=out)):
            now = di.tier_now("/x")
        self.assertEqual((now["device"], now["serial"], now["drive"]), ("/dev/nvme5n1", "25345272292D", "t500"))
        self.assertEqual(datetime.datetime.fromtimestamp(now["since"]), datetime.datetime(2026, 12, 16, 13, 1))
        with mock.patch.object(di.subprocess, "run", return_value=mock.Mock(stdout="TIER_DEVICE=\nTIER_DRIVE=\n")):
            self.assertEqual(di.tier_now("/x"), {"device": "", "serial": "", "drive": "", "since": None})


if __name__ == "__main__":
    unittest.main()
