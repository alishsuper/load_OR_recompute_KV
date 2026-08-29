"""tier_replay_v3.sh (T22 v3: the tier's pattern under a GPU+DRAM-only engine) and weekend_chain_v5."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(REPO, "scripts", "tier_replay_v3.sh")
B = open(P).read()


class TierReplayV3RunnerTest(unittest.TestCase):
    def test_engine_is_stock_gpu_dram_with_no_fs_tier(self):
        env = B[B.index("env CONCURRENCY=8"):B.index("bash run_baseline.sh")]
        self.assertIn("STOCK_TIER=1", env)
        self.assertNotIn("SSD_BYTES", env, "no SSD_BYTES and STOCK_TIER=1 => no secondary tier of any kind")
        self.assertIn("RUN_TAG=\"$ARM\"", env)
        self.assertIn("ARM=stock_dram_replay", B)
        self.assertIn("RLKV hooks present (MUST be 0)", B)

    def test_replay_starts_at_server_ready_and_ends_on_the_stop_file_after_the_tail(self):
        self.assertLess(B.index("grep -q 'server ready'"), B.index("start_replay\n"))
        self.assertIn('--stop-file "$STOP"', B)
        self.assertLess(B.index('sleep "$TAIL"'), B.rindex('touch "$STOP"'), "the tail window runs alone, then the stop file ends the replay")
        self.assertIn('--analyze "$OUT/replay.csv" --engine-window "$T0" "$T1"', B)
        self.assertIn("engine never ready", B)

    def test_disk_exclusive_cleanup_and_markers(self):
        self.assertIn("waiting for 5 quiet minutes (no engine)", B)
        self.assertIn("touch logs/TRIM_HOLD", B)
        self.assertIn('rm -f logs/TRIM_HOLD; sleep 15; rm -rf "$DIR"', B)
        self.assertIn("DIR=data/tier_replay_v3", B)
        self.assertIn("PRE-REGISTERED 2026-08-29 09:00", B)
        self.assertIn("TIER REPLAY V3 COMPLETE", B); self.assertIn("TIER REPLAY V3 FAILED", B)
        self.assertIn("ARM_FAILED tier_replay_v3", B)
        self.assertIn('[ "${DN:-0}" -ge 180 ]', B, "the verdict needs 30 min of steady windows under the engine")
        self.assertRegex(B, r'mkdir "\$LOCK" 2>/dev/null \|\|')

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", P]).returncode, 0)


class WeekendChainV5Test(unittest.TestCase):
    V5 = open(os.path.join(REPO, "scripts", "weekend_chain_v5.sh")).read()

    def test_waits_for_the_adaptive_marker_then_bandit_replay_v3_ol375(self):
        self.assertIn('grep -qE "ADAPTIVE PAIR (COMPLETE|FAILED)" logs/adaptive_pair_chain.log', self.V5)
        order = [self.V5.index(s) for s in ("step bandit_pair.sh", "step tier_replay_v3.sh", "step ol375_pair.sh", "step ctx_sweep.sh")]
        self.assertEqual(order, sorted(order))
        for gone in ("step tier_replay.sh", "step llama3_pair.sh", "step adaptive_pair.sh"):
            self.assertNotIn(gone, self.V5)
        self.assertLess(self.V5.index("step tier_replay_v3.sh"), self.V5.index("touch logs/OL375_GO"))

    def test_own_lock_and_syntax(self):
        self.assertIn("LOCK=logs/.weekend_chain_v5.lock", self.V5)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "weekend_chain_v5.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
