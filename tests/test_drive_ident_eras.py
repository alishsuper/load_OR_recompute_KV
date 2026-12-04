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


if __name__ == "__main__":
    unittest.main()
