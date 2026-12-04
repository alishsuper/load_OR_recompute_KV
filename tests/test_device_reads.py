"""tools/drive/device_reads.sh: block-layer read/write bytes around an arm (T34a; the page-cache confound)."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOL = REPO / "tools" / "drive" / "device_reads.sh"


def stat_line(r_sect, w_sect, r_ios=10, w_ios=20):
    return f"{r_ios} 0 {r_sect} 5 {w_ios} 0 {w_sect} 6 0 7 8 0 0 0 0 0 0\n"


class DeviceReads(unittest.TestCase):
    def test_deltas_are_sectors_times_512(self):
        with tempfile.TemporaryDirectory() as td:
            sysfs = Path(td) / "block" / "nvme9n1"; sysfs.mkdir(parents=True)
            (sysfs / "stat").write_text(stat_line(1000, 2000))
            env = dict(os.environ, SYSFS=str(Path(td) / "block"), OUT_DIR=td)
            subprocess.run([str(TOOL), "begin", "armx", "/dev/nvme9n1"], env=env, check=True)
            (sysfs / "stat").write_text(stat_line(1000 + 4096, 2000 + 8, r_ios=13, w_ios=21))
            out = subprocess.run([str(TOOL), "end", "armx", "/dev/nvme9n1"], env=env, check=True,
                                 capture_output=True, text=True).stdout
            d = json.load(open(Path(td) / "device_reads_armx.json"))
            self.assertEqual(d["bytes_read"], 4096 * 512)
            self.assertEqual(d["bytes_written"], 8 * 512)
            self.assertEqual(d["reads"], 3); self.assertEqual(d["writes"], 1)
            self.assertIn("device_reads armx /dev/nvme9n1", out)

    def test_end_without_begin_fails_loudly(self):
        with tempfile.TemporaryDirectory() as td:
            sysfs = Path(td) / "block" / "nvme9n1"; sysfs.mkdir(parents=True)
            (sysfs / "stat").write_text(stat_line(1, 1))
            env = dict(os.environ, SYSFS=str(Path(td) / "block"), OUT_DIR=td)
            r = subprocess.run([str(TOOL), "end", "never", "/dev/nvme9n1"], env=env, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0); self.assertIn("no begin record", r.stderr)

    def test_real_sysfs_is_readable_for_the_crucial(self):
        self.assertTrue(Path("/sys/block/nvme1n1/stat").exists())


if __name__ == "__main__":
    unittest.main()
