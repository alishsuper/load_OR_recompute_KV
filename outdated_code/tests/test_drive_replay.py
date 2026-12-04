"""drive_replay (T22): the tier's I/O pattern on the Kingston with fio and nothing else running."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(REPO, "scripts", "drive_replay.sh")
B = open(P).read()


class DriveReplayTest(unittest.TestCase):
    def test_needs_the_disk_to_itself(self):
        self.assertIn("waiting for 5 quiet minutes (no engine)", B)
        self.assertIn("touch logs/TRIM_HOLD", B)
        self.assertIn('rm -f logs/TRIM_HOLD; rm -rf "$DIR"', B, "hold released and the 400 GB file set removed on exit")
        self.assertIn("REFUSING: only ${FREE_GB} GB free", B)

    def test_reproduces_the_tiers_pattern(self):
        # ~1,600 outstanding 128 kB requests, 50/50 mixed, ~1.5 GB/s total, 400 GB footprint, direct I/O
        for k in ("--iodepth=400 --numjobs=4", "--bs=128k", "--rwmixread=50", "--rate=190m,190m", "--direct=1",
                  "--size=$((SIZE_GB / 4))G", "--log_avg_msec=10000 --log_unix_epoch=1"):
            self.assertIn(k, B, k)

    def test_pre_registration_falsifier_and_markers(self):
        self.assertIn("PRE-REGISTERED 2026-08-28 23:30", B)
        self.assertIn("slow / n >= 0.30 and fast / n >= 0.20", B)
        self.assertIn("FALSIFIER TRIPPED: one level only", B)
        self.assertIn("DRIVE REPLAY COMPLETE", B); self.assertIn("DRIVE REPLAY FAILED", B)
        self.assertIn("ARM_FAILED drive_replay", B)
        self.assertRegex(B, r'mkdir "\$LOCK" 2>/dev/null \|\|')

    def test_analysis_reads_fio_clat_logs_as_epoch_ms_and_ns(self):
        # fio log line: time_ms, value_ns, direction, bs, offset (with log_unix_epoch=1)
        self.assertIn("t = int(p[0]) // 10000; v = float(p[1]) / 1e6", B)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", P]).returncode, 0)


class WeekendChainV3Test(unittest.TestCase):
    V3 = open(os.path.join(REPO, "scripts", "weekend_chain_v3.sh")).read()

    def test_waits_for_v2_marker_then_replay_before_llama3(self):
        self.assertIn('grep -qE "RECOVERY TEST V2 (COMPLETE|FAILED)" logs/recovery_test_v2_chain.log', self.V3)
        order = [self.V3.index(s) for s in ("step drive_replay.sh", "step llama3_pair.sh", "step adaptive_pair.sh",
                                             "step bandit_pair.sh", "step ol375_pair.sh", "step ctx_sweep.sh")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("step recovery_test_v2.sh", self.V3)

    def test_own_lock_and_syntax(self):
        self.assertIn("LOCK=logs/.weekend_chain_v3.lock", self.V3)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "weekend_chain_v3.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
