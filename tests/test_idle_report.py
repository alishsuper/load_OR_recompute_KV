"""idle_report.py: contract tests.

The report exists to compare a tier-ON arm against its bypass twin, and its one
dangerous failure is conflating two very different idle states:

    sm=0, mem>0  the GPU waits while a transfer IS in flight -- benign, expected
    sm=0, mem=0  the device does nothing at all -- blocked off-GPU, the real stall

Counting them together would make every arm look equally stalled and destroy the
comparison the tool was built for. That separation is tested first.
"""
import os
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.sys.path.insert(0, os.path.join(REPO, "tools"))
os.chdir(REPO)

import idle_report as ir            # noqa: E402


class IdleReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir="logs")
        self.addCleanup(self._clean)
        self.arm = os.path.basename(self.tmp)

    def _clean(self):
        p = f"logs/idle_{self.arm}.csv"
        if os.path.exists(p):
            os.unlink(p)
        if os.path.isdir(self.tmp):
            os.rmdir(self.tmp)

    def _write(self, samples):
        with open(f"logs/idle_{self.arm}.csv", "w") as f:
            f.write("t_epoch,gpu,sm_util,mem_util\n")
            for sm, mem in samples:
                f.write(f"1.0,0,{sm},{mem}\n")

    def test_separates_a_real_stall_from_waiting_on_a_transfer(self):
        """The load-bearing distinction. Half the samples are idle in each file, but
        only one file is STALLED."""
        self._write([(0, 0)] * 5 + [(100, 20)] * 5)
        stalled = ir.summarise(self.arm)[0]
        self._write([(0, 30)] * 5 + [(100, 20)] * 5)
        waiting = ir.summarise(self.arm)[0]
        self.assertAlmostEqual(stalled["stall"], 50.0, places=1)
        self.assertAlmostEqual(stalled["wait"], 0.0, places=1)
        self.assertAlmostEqual(waiting["stall"], 0.0, places=1,
                               msg="a transfer wait was miscounted as a stall")
        self.assertAlmostEqual(waiting["wait"], 50.0, places=1)

    def test_busy_counts_only_saturated_samples(self):
        self._write([(100, 5)] * 3 + [(98, 5)] * 1)
        r = ir.summarise(self.arm)[0]
        self.assertAlmostEqual(r["busy"], 75.0, places=1)

    def test_mean_sm_is_reported(self):
        self._write([(0, 0), (100, 0)])
        self.assertAlmostEqual(ir.summarise(self.arm)[0]["mean_sm"], 50.0, places=1)

    def test_per_gpu_rows_are_separate(self):
        with open(f"logs/idle_{self.arm}.csv", "w") as f:
            f.write("t_epoch,gpu,sm_util,mem_util\n")
            f.write("1.0,0,100,5\n1.0,1,0,0\n")
        rows = ir.summarise(self.arm)
        self.assertEqual(len(rows), 2, "TP=2 arms must not be averaged across cards")
        self.assertAlmostEqual(rows[0]["busy"], 100.0)
        self.assertAlmostEqual(rows[1]["stall"], 100.0)

    def test_missing_or_malformed_rows_do_not_crash(self):
        with open(f"logs/idle_{self.arm}.csv", "w") as f:
            f.write("t_epoch,gpu,sm_util,mem_util\n")
            f.write("1.0,0,100,5\nbroken line\n1.0,0,not_a_number,5\n")
        r = ir.summarise(self.arm)[0]
        self.assertEqual(r["n"], 1)

    def test_unknown_arm_returns_none(self):
        self.assertIsNone(ir.summarise("no_such_arm_at_all"))


if __name__ == "__main__":
    unittest.main()
