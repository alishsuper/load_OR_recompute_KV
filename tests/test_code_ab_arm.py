"""code_ab_arm.sh: one arm with the serving path at an older commit, to separate our code from the machine.
The safety property that matters: HEAD's serving path is restored on every exit path."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = open(os.path.join(REPO, "scripts", "code_ab_arm.sh")).read()


class CodeAbArmTest(unittest.TestCase):
    def test_restores_head_on_every_exit_path(self):
        self.assertIn("trap restore EXIT INT TERM", B)
        # 09-01: `git checkout -- $FILES` restores from the index, which `git checkout $REF -- $FILES` has
        # already filled with the OLD versions -- HEAD must be named explicitly
        self.assertIn("git checkout HEAD -- $FILES", B)
        code = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("git checkout -- $FILES", code)
        self.assertIn("git status --porcelain -- $FILES", B, "verify the restore by effect, not by diff")
        self.assertIn('git diff --quiet -- $FILES || { say "REFUSING: serving-path files already differ', B)

    def test_refuses_while_an_engine_runs(self):
        self.assertIn("pgrep -f 'vll[m] serv[e]' > /dev/null &&", B)
        self.assertIn("REFUSING: an engine is running", B)

    def test_swaps_exactly_the_three_files_that_differ(self):
        self.assertIn('FILES="bounded_fs_tier.py rlkv_engine_ext.py bench_client.py"', B)
        # run_baseline.sh and hw_etiquette.py are identical between e610477 and HEAD; swapping them would
        # widen the variable set for no reason
        self.assertNotIn("run_baseline.sh bench_client", B)

    def test_arm_config_is_the_no_gate_arm_verbatim_with_one_variable(self):
        env = B[B.index("env CONCURRENCY=8"):B.index("bash run_baseline.sh")]
        for k in ("CONCURRENCY=8", "MAX_NUM_SEQS=4", "TENSOR_PARALLEL=2", "SSD_BYTES=429496729600",
                  "DRAM_BYTES=69793218560", "KV_CACHE_BYTES=17179869184", "RLKV_FETCH_GATE_BYTES=0",
                  "RLKV_SCHED_POLICY=priority"):
            self.assertIn(k, env, k)
        self.assertIn("tools/cool_down.sh 45 1200", B, "same cool-down as every other arm")
        self.assertIn("hiloc4800L/requests.jsonl", B)

    def test_samples_the_same_milestones_as_the_pair_runners(self):
        self.assertIn("for M in 600 1200 1800 2400", B)
        self.assertIn("kv_offload_lookup_async_delay_seconds_sum", B)
        self.assertIn("logs/code_ab_waits_${TAG}.txt", B)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "code_ab_arm.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
