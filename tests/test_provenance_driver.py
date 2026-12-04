"""tools/run/provenance.py stamps the loaded NVIDIA driver next to the kernel (11-10: the reboot changed both -- kernel 7.0.0-31 ->
7.0.0-42 and driver 595.84 -> 595.99.02 -- and only the kernel was in the arm files)."""
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import provenance as P  # noqa: E402


class TheDriverIsStamped(unittest.TestCase):
    def _file(self, text):
        fh = tempfile.NamedTemporaryFile("w", delete=False); fh.write(text); fh.close()
        self.addCleanup(os.unlink, fh.name)
        return fh.name

    def test_the_open_module_line_of_11_10(self):
        f = self._file("NVRM version: NVIDIA UNIX Open Kernel Module for x86_64  595.99.02  Release Build  "
                       "(dvs-builder@U22-I3-AF05-06-2)  Wed Aug 26 05:20:50 UTC 2026\nGCC version:  gcc version 13.3.0\n")
        self.assertEqual(P._nvidia_driver(f), "595.99.02")

    def test_the_older_proprietary_line(self):
        f = self._file("NVRM version: NVIDIA UNIX x86_64 Kernel Module  535.104.05  Sat Aug 19 01:15:15 UTC 2023\n")
        self.assertEqual(P._nvidia_driver(f), "535.104.05")

    def test_no_module_loaded(self):
        self.assertEqual(P._nvidia_driver("/nonexistent/proc/driver/nvidia/version"), "unavailable")

    def test_stamp_carries_it_next_to_the_kernel(self):
        p = P.stamp()
        self.assertIn("kernel", p)
        self.assertIn("nvidia_driver", p)


if __name__ == "__main__":
    unittest.main()
