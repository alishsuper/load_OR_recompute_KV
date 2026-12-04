"""host_state_sampler: one row per poll with the host signals that could carry the slow state."""
import csv
import os
import subprocess
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(REPO, "tools", "run", "host_state_sampler.sh")


class HostStateSamplerTest(unittest.TestCase):
    def test_rows_are_numeric_and_complete(self):
        out = os.path.join(tempfile.mkdtemp(), "h.csv")
        p = subprocess.Popen(["bash", S, "1", out])
        try:
            time.sleep(2.5)
        finally:
            p.kill(); p.wait(timeout=5)
        rows = list(csv.DictReader(open(out)))
        self.assertGreaterEqual(len(rows), 1)
        r = rows[-1]
        for k in ("load1", "psi_cpu_some", "psi_mem_full", "psi_io_some", "pswpin", "pswpout", "cpu_mhz_mean", "swap_used_mb"):
            self.assertTrue(r[k] != "" and float(r[k]) >= 0, k)
        self.assertIn(r["epp"], ("performance", "balance_performance", "balance_power", "power", ""))
        self.assertGreater(float(r["cpu_mhz_mean"]), 500)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", S]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
