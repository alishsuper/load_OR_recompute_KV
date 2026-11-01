"""gate_pair_llama_rerun: salvage the pair when the keep arm dies at startup, same session."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = open(os.path.join(REPO, "scripts", "gate_pair_llama_rerun.sh")).read()
ORIG = open(os.path.join(REPO, "scripts", "gate_pair_llama.sh")).read()


class RerunTest(unittest.TestCase):
    def test_waits_for_the_original_marker_and_yields_if_it_completed(self):
        self.assertIn("GATE PAIR LLAMA (COMPLETE|FAILED)", B)
        self.assertIn("the original pair completed after all; nothing to do", B)

    def test_refuses_to_run_without_the_gated_arm(self):
        self.assertIn("gated_g9 never banked either", B)

    def test_same_config_as_the_original_keep_arm(self):
        for k in ("SSD_BYTES=429496729600", "DRAM_BYTES=69793218560", "KV_CACHE_BYTES=17179869184",
                  "RLKV_SCHED_POLICY=priority", "CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2", 'RUN_TAG="$ARM"'):
            self.assertIn(k, ORIG); self.assertIn(k, B)
        self.assertIn("ARM=belady_rec_g9", B)
        self.assertNotIn("RLKV_FETCH_GATE_BYTES", B, "the keep arm has no gate")

    def test_short_quiet_wait_wins_the_race_with_llama3(self):
        self.assertIn("done; sleep 60", B)
        self.assertNotIn("Q -lt 30", B)

    def test_retries_once_on_the_init_failure_class(self):
        self.assertIn("for TRY in 1 2", B)

    def test_takes_over_the_alert_and_never_writes_a_false_complete(self):
        self.assertIn('grep -q "gate_pair_llama" logs/ARM_ALERT', B)
        self.assertIn("GATE PAIR LLAMA RERUN FAILED", B)
        self.assertIn("GATE PAIR LLAMA RERUN COMPLETE", B)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gate_pair_llama_rerun.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
