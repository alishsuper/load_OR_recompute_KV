"""T44 (2026-09-03): the adaptive rule on LMCache -- four LMCache arms in one session on the Crucial. The runner is T34a's
LMCache machinery verbatim plus a per-engine space guard, the hook's adaptive mode, an arm verdict at bank time and a
pre-registered headline (t5: the rule beats LMCache-without-disk)."""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t44_lmcache_rule.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
A = open(os.path.join(REPO, "scripts", "t34a_crucial_rerun.sh")).read()


class Arms(unittest.TestCase):
    def test_four_arms_in_order_with_the_rule_last(self):
        idx = [B.index(k) for k in ("lm_run ${LMP}_cpuonly       0", "lm_run ${LMP}_disk          1",
                                    'lm_run ${LMP}_disk_gated    1 "RLKV_LMCACHE_GATE_BYTES=268435456"',
                                    'lm_run ${LMP}_disk_adaptive 1 "RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=adaptive"')]
        self.assertIn("LMP=lm_$SUFFIX", B, "labels must follow the suffix")
        code = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("lm4_", code)
        self.assertEqual(idx, sorted(idx))

    def test_labels_are_new_and_the_lm3_set_is_untouched(self):
        self.assertNotIn("lm3_", B.replace("t34a_crucial_rerun.sh", ""), "T44 must not overwrite T34a's banked LMCache arms")

    def test_every_variable_the_lmcache_arm_uses_is_defined(self):
        # 19:15: MODEL was dropped when the file was assembled and the engine was launched with an empty repo id
        import re
        i = B.index("lm_arm() {"); body = B[i:B.index("lm_run() {", i)]
        used = set(re.findall(r"\$\{?([A-Z][A-Z0-9_]+)\b", body)) - {"ARM", "DISK", "EXTRA", "B", "SL", "TH0", "SRV", "LAST_SZ", "STUCK", "SZ", "WD", "LAST", "ST", "N", "FREE_NOW", "PWD", "V", "LMV", "LM_DISK_DIR", "TIER_DIR", "TIER_NVME", "LOG"}
        for var in sorted(used):
            self.assertRegex(B, rf"(?m)(^\s*(local )?|; )(export )?{var}=", f"{var} is used by lm_arm but never defined")
        for var in ("MODEL", "LM_CPU_GB", "LM_REQS", "LM_MEM_MAX", "LM_PORT", "SERVE_CMD"):
            self.assertRegex(B, rf"(?m)(^\s*(local )?|; )(export )?{var}=", var)

    def test_machinery_is_t34a_lm_arm_verbatim(self):
        for k in ('LMCACHE_LOCAL_DISK=file://$LM_DISK_DIR/ LMCACHE_MAX_LOCAL_DISK_SIZE=$LM_DISK_GB', 'PYTHONPATH="$PWD/lmcache_hook"',
                  'tools/device_reads.sh begin "$ARM" "$TIER_NVME"', 'tools/device_reads.sh end "$ARM" "$TIER_NVME"',
                  'tools/cool_down.sh auto 1200 "$LOG"', 'RLKV_SSD_DIR=$LM_DISK_DIR RLKV_SCHED_FILE=', 'LM_CPU_GB=16; LM_DISK_GB=400; LM_REQS=1000',
                  'tools/check_mem_budget.py --cpu-gb "$LM_CPU_GB" --tp 2', "[ \"$LMV\" = \"0.5.4\" ]"):
            self.assertIn(k, B, k); self.assertIn(k, A, k)


class Guards(unittest.TestCase):
    def _lm_arm(self):
        i = B.index("lm_arm() {"); return B[i:B.index("lm_run() {", i)]

    def test_space_guard_before_every_lmcache_engine(self):
        body = self._lm_arm()
        self.assertIn('case "$TIER_DIR" in /mnt/tier/*) find "${TIER_DIR:?}" -mindepth 1 -delete', body)
        self.assertIn('NEED=$((2 * LM_DISK_GB + 50))', body, "09-06: the cap is PER RANK -- 2 x 400 GB needs 850 GB free")
        self.assertIn('-ge "$NEED"', body)
        self.assertLess(body.index('find "${TIER_DIR:?}" -mindepth 1 -delete'), body.index("NEED="))
        self.assertLess(body.index('-ge "$NEED"'), body.index("=== $ARM START"))

    def test_arm_verdict_runs_at_bank_time(self):
        i = B.index("lm_run() {"); body = B[i:B.index("lm_run ${LMP}_cpuonly", i)]
        self.assertIn('tools/arm_verdict.py "$1" --lmcache', body)

    def test_no_self_matching_literals(self):
        self.assertNotRegex(B, r"vllm serve"); self.assertNotRegex(B, r"bench_client")
        self.assertIn("SERVE_CMD=serve", B); self.assertIn("B='bench_cl'", B)


class Registration(unittest.TestCase):
    def test_rule_verified_by_effect(self):
        for k in ("RLKV: LMCACHE ADAPTIVE GATE ACTIVE' logs/serve_lmcache_${LMP}_disk_adaptive.log", "gate_cap_min=", "gate_cap_max=",
                  'gate_fallbacks=', '[ "$MN" != "$MX" ]', "f < 0.05*(u+f)", "RULEOK=1", '[ "$RULEOK" = 1 ]'):
            self.assertIn(k, B, k)
        self.assertIn("adaptive-banner-in-fixed=${LMAF:-0} (must be 0)", B)

    def test_analysis_states_t1_to_t5_and_the_headline(self):
        for k in ("t1 cpu-only -> +disk", "t2 disk -> +FIXED gate", "t3 cpu-only -> gated disk", "t4 fixed gate -> ADAPTIVE RULE",
                  "t5 cpu-only -> RULE on disk (HEADLINE if <0)", "HEADLINE HOLDS", "FALSIFIER TRIPPED", "t4 TIE band |V|<=100 ms"):
            self.assertIn(k, B, k)
        self.assertLess(B.index("PRE-REGISTERED 2026-09-03 14:40"), B.index("lm_run ${LMP}_cpuonly"))

    def test_pairs_and_markers(self):
        for k in ('check_pairing.py "results/prefetch_ceiling/${LMP}_disk.json" "results/prefetch_ceiling/${LMP}_disk_gated.json"',
                  'check_pairing.py "results/prefetch_ceiling/${LMP}_disk_gated.json" "results/prefetch_ceiling/${LMP}_disk_adaptive.json"',
                  'check_pairing.py "results/prefetch_ceiling/${LMP}_cpuonly.json" "results/prefetch_ceiling/${LMP}_disk_adaptive.json"',
                  "=== T44 COMPLETE (${LMP}_cpuonly/${LMP}_disk/${LMP}_disk_gated/${LMP}_disk_adaptive) ===", "=== T44 FAILED", "ARM_FAILED t44_lmcache_rule",
                  "LOG=logs/t44_lmcache_rule_chain.log", 'LOCK=logs/.t44_lmcache_rule${SFX}.lock'):
            self.assertIn(k, B, k)

    def test_syntax(self):
        import subprocess
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)



class HashSeed(unittest.TestCase):
    def test_lmcache_engine_runs_with_a_fixed_hash_seed(self):
        import glob
        for p in glob.glob(os.path.join(REPO, "scripts", "*.sh")):
            s = open(p).read()
            if "LMCACHE_LOCAL_CPU=True" in s:
                self.assertIn("PYTHONHASHSEED=0 LMCACHE_LOCAL_CPU=True", s, p + ": LMCache chunk hashes differ across processes without PYTHONHASHSEED (09-04)")


class DiskCap(unittest.TestCase):
    def test_lmcache_disk_cap_leaves_headroom_on_the_916_gb_drive(self):
        import glob, re
        for p in glob.glob(os.path.join(REPO, "scripts", "*.sh")):
            s = open(p).read()
            for m in re.finditer(r"LM_DISK_GB=(\d+)", s):
                self.assertLessEqual(int(m.group(1)), 450, p + ": l6 died at request 451 with an 800 GB cap on 855 GB free (09-05)")


class VerifyAggregatesAcrossProcesses(unittest.TestCase):
    """09-05: every process prints its own gate-stats line and the scheduler's final line is all zeros; l7 printed FAILED
    with four PASS verdicts because the verify took the LAST line. Counters are now aggregated across lines."""
    def test_no_last_line_reads_of_gate_counters(self):
        self.assertNotRegex(B, r"gate_(cap_min|cap_max|cap_updates|fallbacks|deferred|rate_held)=\[0-9\]\+' [^|\n]+\| tail -1 \| cut")
        self.assertIn("gate_cap_min=[0-9]+' logs/serve_lmcache_${LMP}_disk_adaptive.log 2>/dev/null | cut -d= -f2 | sort -n | head -1", B)
        self.assertIn("gate_cap_max=[0-9]+' logs/serve_lmcache_${LMP}_disk_adaptive.log 2>/dev/null | cut -d= -f2 | sort -n | tail -1", B)

