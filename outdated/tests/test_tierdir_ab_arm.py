"""tierdir_ab_arm.sh: the same no-gate Llama-2 arm with the tier on another filesystem/drive."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = open(os.path.join(REPO, "scripts", "tierdir_ab_arm.sh")).read()


class TierDirAbTest(unittest.TestCase):
    def test_one_variable_only_the_tier_location(self):
        env = B[B.index("env CONCURRENCY=8"):B.index("bash run_baseline.sh")]
        self.assertIn('RLKV_SSD_DIR="$TIER"', env)
        for k in ("CONCURRENCY=8", "MAX_NUM_SEQS=4", "TENSOR_PARALLEL=2", "SSD_BYTES=429496729600",
                  "DRAM_BYTES=69793218560", "KV_CACHE_BYTES=17179869184", "RLKV_FETCH_GATE_BYTES=0"):
            self.assertIn(k, env, k)
        self.assertIn("hiloc4800L/requests.jsonl", B)
        self.assertIn("tools/cool_down.sh 45 1200", B)

    def test_refuses_unsafe_targets(self):
        self.assertIn('case "$TIER" in /*/*)', B, "run_baseline rm -rf's this path; never a mount root")
        self.assertIn('mountpoint -q "$(dirname "$TIER")"', B)
        self.assertIn("REFUSING: an engine is running", B)
        self.assertIn('[ "$FREE" -gt 250 ]', B)

    def test_same_milestones_as_the_other_diagnostics(self):
        self.assertIn("for M in 600 1200 1800 2400", B)
        self.assertIn("logs/tierdir_ab_waits_${TAG}.txt", B)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "tierdir_ab_arm.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
