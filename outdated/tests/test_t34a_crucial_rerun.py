"""T34a: the Crucial re-run, half 1 (user: "go, run t34a after t33 lands", 2026-09-02).

(A) the LMCache set at equal length on LMCache 0.5.4, (B) the R6 oracle triple. Machinery is extracted from the
reviewed T33 runner, not retyped. These tests pin the substrate, the version assertion, the device-read sampling
that the page-cache confound requires, the arms, the verify-by-effect, the registered falsifiers, and the literals rule.
"""
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))
from test_crucial_runners import effective  # noqa: E402

S = "t34a_crucial_rerun.sh"
B = (REPO / "scripts" / S).read_text()
T33 = (REPO / "scripts" / "t33_fixed_adaptive_crucial.sh").read_text()
LM2 = (REPO / "scripts" / "lmcache_set.sh").read_text()


class Substrate(unittest.TestCase):
    def test_effective_guard_and_tier(self):
        self.assertEqual(effective(S, "ABS_LIMIT"), "20")
        self.assertEqual(effective(S, "TIER_DIR"), "/mnt/tier/ssd_tier")

    def test_lmcache_disk_lives_on_the_crucial_and_provenance_is_told(self):
        self.assertIn("LM_DISK_DIR=/mnt/tier/lmcache_disk", B)
        self.assertIn('LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB', B)
        self.assertIn("RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE=", B, "provenance must stamp nvme1n1 for the LMCache arms")
        self.assertNotIn("data/lmcache_disk", B, "the Kingston-era disk path must not survive")

    def test_residue_cleared_before_the_free_space_check_with_guards(self):
        clear = B.index('find "${TIER_DIR:?}" -mindepth 1 -delete'); check = B.index('[ "${FREE:-0}" -ge 500 ]')
        self.assertLess(clear, check)
        self.assertLess(B.index('case "$TIER_DIR" in /mnt/tier/*) ;; *)'), clear)
        self.assertLess(B.index('if ! pgrep -f "${V}serve"'), clear)

    def test_cool_down_preflight_and_mem_budget_before_every_engine(self):
        self.assertEqual(B.count('tools/cool_down.sh auto 1200 "$LOG"'), 2, "once in run_arm, once in lm_arm")
        self.assertEqual(B.count(".venv/bin/python hw_etiquette.py >> $LOG 2>&1 ||"), 2)
        self.assertIn('tools/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp 2', B)


class VersionAndPageCache(unittest.TestCase):
    def test_lmcache_version_is_asserted_not_assumed(self):
        self.assertIn('[ "$LMV" = "0.5.4" ] || { say "ABORT: LMCache in .venv_lmcache is', B)
        self.assertIn("BYTE-IDENTICAL between 0.5.3 and 0.5.4", B, "the inspection that rewrote the registration is recorded")

    def test_page_cache_status_is_stated_and_device_reads_bracket_every_arm(self):
        self.assertIn("page cache NOT dropped between arms", B)
        self.assertEqual(B.count('tools/device_reads.sh begin "$ARM" "$TIER_NVME"'), 2)
        self.assertGreaterEqual(B.count('tools/device_reads.sh end "$ARM" "$TIER_NVME"'), 2)
        self.assertTrue((REPO / "tools" / "device_reads.sh").exists())


class Arms(unittest.TestCase):
    def test_lmcache_arms_have_new_labels_and_the_r5_config(self):
        for k in ("lm_run lm3_cpuonly    0", "lm_run lm3_disk       1", 'lm_run lm3_disk_gated 1 "RLKV_LMCACHE_GATE_BYTES=268435456"'):
            self.assertIn(k, B, k)
        for k in ("LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB", 'PYTHONPATH="$PWD/lmcache_hook"',
                  "--max-num-seqs 4 --kv-cache-memory-bytes 17179869184", "--tensor-parallel-size 2 --scheduling-policy priority", "--rate 0.10 --burst 1 --concurrency 8 --label lmcache --limit $LM_REQS"):
            self.assertIn(k, LM2, k); self.assertIn(k, B, k)
        self.assertNotIn("lm2_", B.replace("lm2_disk.json", ""), "Kingston-era labels must not be reused on the Crucial")

    def test_r6_triple_envs_and_order(self):
        self.assertIn("KEEP=belady_rec_$SUFFIX; BYP=bypass_$SUFFIX; GATE=gated_$SUFFIX; ADAPT=gated_adaptive_$SUFFIX", B)
        self.assertIn('FIXED_ENV=""', B)
        self.assertIn('BYP_ENV="RLKV_TIER_READ_BYPASS=1"', B)
        self.assertIn('GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=fixed"', B)
        self.assertIn('run_guarded "$KEEP" first none "$FIXED_ENV"', B)
        self.assertIn('run_guarded "$BYP"  second "$KEEP" "$BYP_ENV"', B)
        self.assertIn('run_guarded "$GATE" second "$KEEP" "$GATE_ENV"', B)

    def test_machinery_is_the_t33_runners(self):
        for k in ("run_arm() {", "run_guarded() {", "SAME-STATE GUARD", 'tools/arm_banked.sh "$ARM" "${TIER_DIR:-}"',
                  "SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184"):
            self.assertIn(k, T33, k); self.assertIn(k, B, k)


class VerifyAndRegistration(unittest.TestCase):
    def test_verify_by_effect(self):
        self.assertIn("gate hook in lm3_disk_gated: ${LMB:-0} banner line(s)", B)
        self.assertIn("grep -c 'CONGESTION-GATED FETCH ACTIVE' \"logs/serve_standard_lru_$KEEP.log\"", B)
        self.assertIn('[ "${KB:-0}" = 0 ] && [ "${GB:-0}" -gt 0 ] && [ "${DG:-0}" -gt 0 ] && R6OK=1', B)
        self.assertIn('[ "${LMB:-0}" -gt 0 ] && [ "$R6OK" = 1 ]', B)

    def test_registration_bands_in_header_and_verdict(self):
        self.assertIn("PRE-REGISTERED 2026-09-02 18:20, before any arm ran", B)
        self.assertIn("WITHDRAWN by the inspection above", B)
        self.assertIn("pre-registered: t1>2, t2<-2, t3<-2", B)
        self.assertIn("FALSIFIER: share < 20%", B)
        self.assertIn("share < 0.20", B)


class MarkersAndLiterals(unittest.TestCase):
    def test_names_and_markers(self):
        self.assertIn("LOG=logs/t34a_crucial_rerun_chain.log", B)
        self.assertIn("LOCK=logs/.t34a_crucial_rerun${SFX}.lock", B)
        self.assertIn("=== T34A COMPLETE (lm3 set + $KEEP/$BYP/$GATE/$ADAPT) ===", B)
        self.assertIn("=== T34A FAILED", B); self.assertIn("ARM_FAILED t34a_crucial_rerun", B)

    def test_no_self_matching_literals(self):
        for lit in ("vllm serve", "bench_client"):
            self.assertNotIn(lit, B, lit)


if __name__ == "__main__":
    unittest.main()


class EnospcGuard(unittest.TestCase):
    """2026-09-03: belady_rec_c4 ran on a drive filled by the 827 GB LMCache residue of lm3_disk_gated. ENOSPC from
    minute two, every tier store failed, and the run looked healthy from the outside. The vLLM phase must clear the
    LMCache directory and re-check free space before EVERY engine, not once at launch."""

    def _run_arm_body(self):
        ra = B.index("run_arm() {")
        return B[ra:B.index('say "=== $ARM START', ra)]

    def test_every_vllm_arm_clears_lmcache_residue_and_rechecks_free_space(self):
        body = self._run_arm_body()
        self.assertIn('find "${LM_DISK_DIR:?}" -mindepth 1 -delete', body, "the LMCache residue must be cleared inside run_arm")
        self.assertIn("-ge 500", body, "free space must be re-checked before each vLLM engine")
        self.assertIn('say "free space before $ARM', body)
        k = body.index("-ge 500")
        self.assertIn("return 1", body[k:k + 200], "a full drive must abort the arm, not run it")

    def test_the_clear_is_guarded_to_the_crucial_mount(self):
        self.assertIn('case "$LM_DISK_DIR" in /mnt/tier/*)', self._run_arm_body())
        self.assertIn('case "$TIER_DIR" in /mnt/tier/*) find "${TIER_DIR:?}" -mindepth 1 -delete', self._run_arm_body(),
                      "10:45: the previous arm's ~400 GB tier residue is cleared by run_baseline only AFTER the check -- clear it here")

    def test_tier_residue_is_cleared_before_the_free_space_check(self):
        body = self._run_arm_body()
        self.assertLess(body.index('find "${TIER_DIR:?}" -mindepth 1 -delete'), body.index("-ge 500"))


class FourthArmTheRule(unittest.TestCase):
    """USER 2026-09-03 07:20: the adaptive rule is the paper's method, so it runs beside the Kingston-comparable fixed cap."""

    def test_adaptive_arm_env_order_and_verification(self):
        self.assertIn('ADAPT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=adaptive"', B)
        g = B.index('run_guarded "$GATE" second "$KEEP" "$GATE_ENV"'); a = B.index('run_guarded "$ADAPT" second "$KEEP" "$ADAPT_ENV"')
        self.assertLess(g, a, "the rule runs after the fixed gate, both guarded against the keep arm")
        for k in ("ADAPTIVE FETCH GATE ACTIVE' \"logs/serve_standard_lru_$ADAPT.log\"", "fetch_gate_cap_min=", "fetch_gate_cap_max=", '[ "$MN" != "$MX" ]', 'ADOK=1'):
            self.assertIn(k, B, k)
        self.assertIn('[ "$ADOK" = 1 ]; then', B, "a rule arm whose cap never moved must VOID the analysis")

    def test_rule_analysis_is_pre_registered_and_paired(self):
        for k in ("(C) THE RULE on the R6 triple", "RULE VALUE (fixed 256 MB minus adaptive rule", "SHARE(rule)", "T33 prior -50 +/- 58", "share(rule) < 20%",
                  'check_pairing.py "results/prefetch_ceiling/$GATE.json" "results/prefetch_ceiling/$ADAPT.json"'):
            self.assertIn(k, B, k)
