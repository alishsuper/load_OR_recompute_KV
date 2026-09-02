"""gate_pair_llama_v2: the confounded g9 pair re-run with a same-state guard on the lookup wait."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(REPO, "scripts", "gate_pair_llama_v2.sh")
B = open(P).read()
ORIG = open(os.path.join(REPO, "scripts", "gate_pair_llama.sh")).read()


class ConfigTest(unittest.TestCase):
    def test_same_config_as_the_g9_pair(self):
        for k in ("SSD_BYTES=429496729600", "DRAM_BYTES=69793218560", "KV_CACHE_BYTES=17179869184",
                  "RLKV_SCHED_POLICY=priority", "CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2",
                  'RUN_TAG="$ARM"', "hiloc4800L/requests.jsonl", "tools/claim1_substrate.py"):
            self.assertIn(k, ORIG, k); self.assertIn(k, B, k)
        self.assertIn('GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456"', B)

    def test_new_tags_keep_first_then_gated(self):
        self.assertIn("KEEP=belady_rec_g10; GATE=gated_g10", B)
        self.assertLess(B.index('run_guarded "$KEEP" first none'), B.index('run_guarded "$GATE" second "$KEEP" "$GATE_ENV"'))


class GuardTest(unittest.TestCase):
    def test_reference_and_limits_come_from_the_measured_states(self):
        self.assertIn("REF_WAIT=8.0", B)        # v9 7.9, gated_g9 8.1
        self.assertIn("ABS_LIMIT=${ABS_LIMIT:-12.8}", B)      # 1.6x, below the 14.3-15.6 of slow-state arms
        self.assertIn("REL_LIMIT=1.4", B)       # states differ 1.7-2.0x, twins < 1.1x
        self.assertIn("MILESTONES=\"600 1200 1800 2400 3000 3600 4200\"", B)

    def test_reads_the_outer_counter_from_the_live_engine(self):
        self.assertIn("vllm:kv_offload_lookup_async_delay_seconds_sum\\{", B)
        self.assertIn("vllm:kv_offload_lookup_async_delay_seconds_count\\{", B)
        self.assertNotIn("tiering_lookup_async_delay", B)

    def test_first_arm_absolute_guard_waits_for_1200_requests(self):
        self.assertIn('[ "$M" -ge 1200 ] && awk -v w="$W" -v l="$ABS_LIMIT"', B)

    def test_second_arm_relative_guard_uses_the_first_arms_milestone_from_1200(self):
        self.assertIn('awk -v m="$M" \'$1==m {print $2}\' "logs/gate_v2_waits_${REFTAG}.txt"', B)
        self.assertIn("STATE MISMATCH on $ARM", B)
        self.assertIn('elif [ "$M" -ge 1200 ]; then', B, "600 is fill-phase noise: gated_g10 was aborted at 7.84 vs 4.55")

    def test_resume_skips_an_arm_that_already_banked(self):
        self.assertIn('tools/arm_banked.sh "$ARM" "${TIER_DIR:-}" && { say "$ARM already banked ON THIS DRIVE — skipping (resume)"; return 0; }', B)

    def test_aborted_arm_never_banks_and_returns_2(self):
        i = B.index('if [ -f "$ABORT" ]; then')
        block = B[i:i + 400]
        self.assertIn('rm -f "results/prefetch_ceiling/${ARM}.json"', block)
        self.assertIn("return 2", block)

    def test_retry_twice_then_unguarded(self):
        self.assertIn("for TRY in 1 2 3", B)
        self.assertIn('[ "$TRY" = 3 ] && { G=0;', B)
        self.assertIn("sleep 600", B)

    def test_deviating_arm_rerun_after_check_9_fail(self):
        self.assertIn('if [ "$SV" = "FAIL" ]; then', B)
        self.assertIn('run_guarded "${KEEP}_r" second "$GATE" && KEEP="${KEEP}_r"', B)
        self.assertIn('run_guarded "${GATE}_r" second "$KEEP" "$GATE_ENV" && GATE="${GATE}_r"', B)

    def test_reports_both_waits_beside_the_delta(self):
        self.assertIn("wait {wk:.1f} s/lookup", B)
        self.assertIn("wait {wg:.1f} s/lookup", B)


class InvariantsTest(unittest.TestCase):
    def test_lock_markers_alert_gate_verification(self):
        self.assertRegex(B, r'mkdir "\$LOCK" 2>/dev/null \|\|')
        self.assertIn("GATE PAIR LLAMA V2 COMPLETE", B)
        self.assertIn("GATE PAIR LLAMA V2 FAILED", B)
        self.assertIn("logs/ARM_ALERT", B)
        self.assertIn("CONGESTION-GATED FETCH ACTIVE", B)
        self.assertIn("gate_deferred", B)
        self.assertRegex(B, r"trap 'restore_profile")

    def test_falsifier_and_band_unchanged(self):
        self.assertIn("300 <= m*1000 <= 1200", B)
        self.assertIn("FALSIFIER TRIPPED: gate LOSES at t<-2", B)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", P]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
