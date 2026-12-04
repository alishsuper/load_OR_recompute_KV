"""T29 (2026-09-03): the cap sweep on the Crucial -- 64 MB / 256 MB / 1 GB constants vs the adaptive rule, T34a's machinery verbatim."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t29_cap_sweep.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
A = open(os.path.join(REPO, "scripts", "t34a_crucial_rerun.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


class Arms(unittest.TestCase):
    def test_four_arms_envs_and_order(self):
        for k in ('FIXED_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=fixed"', 'C64_ENV="RLKV_FETCH_GATE_BYTES=67108864 RLKV_FETCH_GATE_MODE=fixed"',
                  'C1G_ENV="RLKV_FETCH_GATE_BYTES=1073741824 RLKV_FETCH_GATE_MODE=fixed"', 'ADAPT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=adaptive"',
                  "KEEP=gated256_$SUFFIX; C64=gated64_$SUFFIX; C1G=gated1024_$SUFFIX; ADAPT=gated_adaptive_$SUFFIX", "SUFFIX=${1:-s4}"):
            self.assertIn(k, B, k)
        idx = [B.index(k) for k in ('run_guarded "$KEEP" first none "$FIXED_ENV"', 'run_guarded "$C64"  second "$KEEP" "$C64_ENV"',
                                    'run_guarded "$C1G"  second "$KEEP" "$C1G_ENV"', 'run_guarded "$ADAPT" second "$KEEP" "$ADAPT_ENV"')]
        self.assertEqual(idx, sorted(idx))
        for k in ("BYP_ENV", "GATE_ENV", "lm3_", "lm_run ", "R6OK", "belady_rec"):
            self.assertNotIn(k, CODE, k)

    def test_llama_config_is_t34a_verbatim(self):
        for k in ("RLKV_MODEL=$PWD/models/llama-2-7b-hf", "SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184",
                  '"$PWD/data/workload/hiloc4800L/requests.jsonl"', "ABS_LIMIT=20", "REL_LIMIT=1.4"):
            self.assertIn(k, CODE, k); self.assertIn(k, A, k)


class Machinery(unittest.TestCase):
    def test_run_arm_and_run_guarded_are_t34a_verbatim_plus_the_verdict(self):
        strip = lambda t: t.replace('; .venv/bin/python3 tools/arm_verdict.py "$ARM" >> $LOG 2>&1 || say "  ARM VERDICT VOID for $ARM -- the analysis will refuse the set"', "")
        for fn in ("run_arm() {", "run_guarded() {", "hard_teardown() {"):
            i, j = A.index(fn), B.index(fn)
            self.assertEqual(strip(A[i:A.index("\n}\n", i)]), strip(B[j:B.index("\n}\n", j)]), fn)
        self.assertIn('tools/arm_verdict.py "$ARM"', B)

    def test_no_self_matching_literals(self):
        self.assertNotRegex(B, r"vllm serve"); self.assertNotRegex(B, r"bench_client")


class Registration(unittest.TestCase):
    def test_sweep_verified_by_effect(self):
        for k in ("verify_sweep() {", 'for A in "$KEEP" "$C64" "$C1G"; do', "SWEEPOK=0", "f < 0.05*(u+f)", "ADOK=1", '[ "$SWEEPOK" = 1 ] && [ "$ADOK" = 1 ] && [ "$VERD" = 1 ]'):
            self.assertIn(k, B, k)

    def test_analysis_states_the_pass_fail_rule_and_pairs_every_arm_with_the_keep(self):
        for k in ("V_k = TTFT(constant k) - TTFT(rule)", "PASS: the rule matches the best constant and beats a wrong one", "FAIL: a constant beats the rule",
                  "INCONCLUSIVE", "best constant on this drive", 'for A in "$C64" "$C1G" "$ADAPT"; do PYTHONPATH=.:tools .venv/bin/python tools/check_pairing.py "results/prefetch_ceiling/$KEEP.json"',
                  "=== T29 COMPLETE (cap sweep: $KEEP/$C64/$C1G/$ADAPT) ===", "=== T29 FAILED", "ARM_FAILED t29_cap_sweep", "LOG=logs/t29_cap_sweep_chain.log", "PORT=8068"):
            self.assertIn(k, B, k)
        self.assertLess(B.index("PRE-REGISTERED 2026-09-03 15:10"), B.index('run_guarded "$KEEP"'))

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)
