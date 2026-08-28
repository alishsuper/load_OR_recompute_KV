"""ctx_sweep: four arms on the two derived workloads, XL at a raised context, chained after
the Friday chain and handing to the 0.375 point."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BODY = open(os.path.join(REPO, "scripts", "ctx_sweep.sh")).read()
RB = open(os.path.join(REPO, "run_baseline.sh")).read()


class CtxSweepTest(unittest.TestCase):
    def test_run_baseline_takes_max_model_len_with_the_banked_default(self):
        self.assertIn('MAX_MODEL_LEN="${MAX_MODEL_LEN:-8192}"', RB)
        self.assertIn('--max-model-len "$MAX_MODEL_LEN"', RB)
        self.assertNotIn("--max-model-len 8192", RB)

    def test_four_arms_in_order_with_the_right_contexts(self):
        seq = ["run_arm keep_S    hiloc4800S  8192", 'run_arm bypass_S  hiloc4800S  8192  "RLKV_TIER_READ_BYPASS=1"',
               "run_arm keep_XL   hiloc4800XL 12288", 'run_arm bypass_XL hiloc4800XL 12288 "RLKV_TIER_READ_BYPASS=1"']
        idx = [BODY.index(s) for s in seq]
        self.assertEqual(idx, sorted(idx))

    def test_config_is_belady_rec_v4_verbatim_plus_length_knobs(self):
        ref = open(os.path.join(REPO, "scripts", "belady_v4_pair.sh")).read()
        for k in ("SSD_BYTES=429496729600", "DRAM_BYTES=69793218560", "KV_CACHE_BYTES=17179869184",
                  "RLKV_SCHED_POLICY=priority", "CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2"):
            self.assertIn(k, ref); self.assertIn(k, BODY)
        self.assertIn("MAX_MODEL_LEN=$MML", BODY)

    def test_chaining_and_handoff(self):
        self.assertIn("FRIDAY CHAIN COMPLETE", BODY)
        self.assertIn('[ "$HANDOFF" = 1 ] && touch logs/OL375_GO', BODY, "hands to the parked 0.375 point only after a natural end")
        self.assertNotIn("2>/dev/null; touch logs/OL375_GO", BODY, "08-28: an unconditional touch in the EXIT trap fired on a kill")
        self.assertLess(BODY.index("run_arm"), BODY.index("HANDOFF=1"), "the hand-off flag is set after the arms")
        self.assertLess(BODY.index("HANDOFF=1"), BODY.index("CTX SWEEP COMPLETE"))
        self.assertIn("tools/claim1_substrate.py", BODY)
        self.assertRegex(BODY, r"trap 'restore_profile")

    def test_bypass_verified_by_effect_and_no_false_complete(self):
        self.assertIn("MUST be loads=0", BODY)
        self.assertIn("CTX SWEEP FAILED", BODY)
        self.assertIn("logs/ARM_ALERT", BODY)

    def test_refuses_to_start_without_the_workloads(self):
        self.assertIn("workload $w missing", BODY)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "ctx_sweep.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
