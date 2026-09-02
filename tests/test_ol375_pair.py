"""ol375_pair: the 0.375 req/s point must be the sweep's configuration with only RATE changed,
gated on a manual GO and a quiet box, and must verify the offered load by effect."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BODY = open(os.path.join(REPO, "scripts", "ol375_pair.sh")).read()
SWEEP = open(os.path.join(REPO, "scripts", "gate_load_sweep.sh")).read()


class Ol375Test(unittest.TestCase):
    def test_env_block_matches_the_sweep_except_rate(self):
        for k in ("CONCURRENCY=0", "BURST=1", "RLKV_LIMIT=2400", "MAX_NUM_SEQS=4", "TENSOR_PARALLEL=2",
                  "SSD_BYTES=429496729600", "DRAM_BYTES=69793218560", "KV_CACHE_BYTES=17179869184",
                  "RLKV_SCHED_POLICY=priority", "VLLM_HTTP_TIMEOUT_KEEP_ALIVE=120",
                  'GATE="RLKV_FETCH_GATE_BYTES=268435456"'):
            self.assertIn(k, SWEEP, k); self.assertIn(k, BODY, k)
        self.assertIn("RATE=0.375", BODY)

    def test_full_then_gated_same_session(self):
        self.assertLess(BODY.index('run_guarded ol375_full'), BODY.index('run_guarded ol375_gated "$GATED_LIMIT" "$GATE"'))

    def test_manual_go_and_quiet_box(self):
        self.assertIn("logs/OL375_GO", BODY)
        self.assertIn("Q -lt 30", BODY)

    def test_verifies_offered_load_and_gate_by_effect(self):
        self.assertIn("achieved", BODY)
        self.assertIn("CONGESTION-GATED FETCH ACTIVE", BODY)
        self.assertIn("CAPACITY POINT", BODY)

    def test_never_writes_complete_without_both_arms(self):
        self.assertIn("OL375 PAIR FAILED", BODY)
        self.assertIn("logs/ARM_ALERT", BODY)

    def test_same_state_guard_per_arm_absolute_limits_from_the_040_bracket(self):
        self.assertIn('MILESTONES="600 1200 1800"', BODY)
        self.assertIn("FULL_LIMIT=8.0", BODY); self.assertIn("GATED_LIMIT=3.2", BODY)
        self.assertIn("wait_now()", BODY)
        self.assertIn('[ "$M" -ge 1200 ] && awk -v w="$W" -v l="$LIMIT"', BODY, "judged from 1,200 only")
        self.assertNotIn("REL_LIMIT", BODY, "no relative guard: in open loop the gate itself changes the wait")
        self.assertIn('run_guarded ol375_full "$FULL_LIMIT"', BODY)
        self.assertIn('run_guarded ol375_gated "$GATED_LIMIT" "$GATE"', BODY)

    def test_aborted_arm_never_banks_and_a_relaunch_resumes(self):
        i = BODY.index('if [ -f "$ABORT" ]; then')
        block = BODY[i:i + 400]
        self.assertIn('rm -f "results/prefetch_ceiling/${ARM}.json"', block)
        self.assertIn("return 2", block)
        # 09-02 (T32): the resume guard consults the DRIVE, not just file existence -- a Crucial arm
        # whose label matches a banked Kingston arm must re-run, not be silently skipped.
        self.assertIn("already banked ON THIS DRIVE — skipping (resume)", BODY)
        self.assertIn("tools/arm_banked.sh", BODY)
        self.assertIn("attempt 3 runs UNGUARDED", BODY)
        self.assertIn("sleep 600; continue", BODY)

    def test_analysis_prints_both_waits_beside_the_delta(self):
        self.assertIn("lookup wait: full", BODY)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "ol375_pair.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
