"""tier_replay.sh (T22 v2) and weekend_chain_v4: the tier's real pattern, disk-exclusive, before Llama-3."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(REPO, "scripts", "tier_replay.sh")
B = open(P).read()


class TierReplayRunnerTest(unittest.TestCase):
    def test_disk_exclusive_and_cleanup(self):
        self.assertIn("waiting for 5 quiet minutes (no engine)", B)
        self.assertIn("touch logs/TRIM_HOLD", B)
        self.assertIn('rm -f logs/TRIM_HOLD; rm -rf "$DIR"', B)
        self.assertIn("DIR=data/tier_replay", B)

    def test_runs_the_python_driver_with_the_tiers_parameters(self):
        self.assertIn('tools/tier_replay.py --dir "$DIR" --footprint-gb "$SIZE_GB" --block-mb 8 --threads "$THREADS"', B)
        self.assertIn("--read-ratio 0.5", B)
        self.assertIn("tools/tier_replay.py --analyze logs/tier_replay/replay.csv", B)
        self.assertNotIn("fio --name", B)

    def test_pre_registration_markers(self):
        self.assertIn("PRE-REGISTERED 2026-08-29 01:35", B)
        self.assertIn("TIER REPLAY COMPLETE", B); self.assertIn("TIER REPLAY FAILED", B)
        self.assertIn("ARM_FAILED tier_replay", B)
        self.assertRegex(B, r'mkdir "\$LOCK" 2>/dev/null \|\|')

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", P]).returncode, 0)


class WeekendChainV4Test(unittest.TestCase):
    V4 = open(os.path.join(REPO, "scripts", "weekend_chain_v4.sh")).read()

    def test_waits_for_the_fio_replay_marker_then_tier_replay_before_llama3(self):
        self.assertIn('grep -qE "DRIVE REPLAY (COMPLETE|FAILED)" logs/drive_replay_chain.log', self.V4)
        order = [self.V4.index(s) for s in ("step tier_replay.sh", "step llama3_pair.sh", "step adaptive_pair.sh",
                                             "step bandit_pair.sh", "step ol375_pair.sh", "step ctx_sweep.sh")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("step drive_replay.sh", self.V4)

    def test_own_lock_and_syntax(self):
        self.assertIn("LOCK=logs/.weekend_chain_v4.lock", self.V4)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "weekend_chain_v4.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
