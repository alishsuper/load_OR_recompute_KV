"""T34b (2026-09-03): the Qwen quad on the Crucial -- T34a's machinery verbatim, Qwen's banked configuration, its own registration."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t34b_qwen_quad.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
A = open(os.path.join(REPO, "scripts", "t34a_crucial_rerun.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


class QwenConfig(unittest.TestCase):
    def test_model_budgets_and_workload_are_the_banked_kingston_qwen_ones(self):
        for k in ("RLKV_MODEL=Qwen/Qwen2.5-7B-Instruct", "TENSOR_PARALLEL=1", "SSD_BYTES=46976204800 DRAM_BYTES=7633633280 KV_CACHE_BYTES=3758096384",
                  '"$PWD/data/workload/hiloc4800/requests.jsonl"', "CONCURRENCY=8 MAX_NUM_SEQS=4"):
            self.assertIn(k, CODE, k)
        for k in ("llama-2-7b", "hiloc4800L", "TENSOR_PARALLEL=2", "lm3_"):
            self.assertNotIn(k, CODE, k)

    def test_labels_are_q4_and_the_four_arms_run_in_order(self):
        self.assertIn("SUFFIX=${1:-q4}", B)
        idx = [B.index(k) for k in ('run_guarded "$KEEP" first none "$FIXED_ENV"', 'run_watched "$BYP"  second "$KEEP" "$BYP_ENV"',
                                    'run_guarded "$GATE" second "$KEEP" "$GATE_ENV"', 'run_guarded "$ADAPT" second "$KEEP" "$ADAPT_ENV"')]
        self.assertEqual(idx, sorted(idx))
        self.assertEqual(B.count("lm_run lm"), 0, "no LMCache phase in T34b")

    def test_own_log_lock_port_and_markers(self):
        for k in ("LOG=logs/t34b_qwen_quad_chain.log", "LOCK=logs/.t34b_qwen_quad${SFX}.lock", "PORT=8067",
                  "=== T34B COMPLETE (Qwen: $KEEP/$BYP/$GATE/$ADAPT) ===", "=== T34B FAILED", "ARM_FAILED t34b_qwen_quad"):
            self.assertIn(k, B, k)
        self.assertNotIn("t34a_crucial_rerun_chain.log", CODE)


class Machinery(unittest.TestCase):
    def test_bypass_arm_is_watched_not_guarded(self):
        i = B.index("run_watched() {"); body = B[i:B.index("\n}\n", i)]
        self.assertIn("local G=0", body); self.assertNotIn("aborted by the guard", body)
        self.assertIn('run_watched "$BYP"', B); self.assertNotIn('run_guarded "$BYP"', B)

    def test_run_arm_and_guards_are_t34a_verbatim(self):
        for fn in ("run_arm() {", "run_guarded() {", "verify_r6() {", "hard_teardown() {"):
            i, j = A.index(fn), B.index(fn)
            a_body = A[i:A.index("\n}\n", i)]; b_body = B[j:B.index("\n}\n", j)]
            # T34b adds only the arm verdict on the bank line and swaps the Qwen env/workload; everything else is identical
            strip = lambda t: t.replace('; .venv/bin/python3 tools/arm_verdict.py "$ARM" >> $LOG 2>&1 || say "  ARM VERDICT VOID for $ARM -- the analysis will refuse the set"', "")
            a_lines = [l for l in strip(a_body).splitlines() if "RLKV_MODEL" not in l and "SSD_BYTES=" not in l and "TENSOR_PARALLEL" not in l and "requests.jsonl" not in l]
            b_lines = [l for l in strip(b_body).splitlines() if "RLKV_MODEL" not in l and "SSD_BYTES=" not in l and "TENSOR_PARALLEL" not in l and "requests.jsonl" not in l]
            self.assertEqual(a_lines, b_lines, fn)

    def test_enospc_guard_and_arm_verdict(self):
        i = B.index("run_arm() {"); body = B[i:B.index('say "=== $ARM START', i)]
        self.assertIn('find "${LM_DISK_DIR:?}" -mindepth 1 -delete', body); self.assertIn('find "${TIER_DIR:?}" -mindepth 1 -delete', body); self.assertIn("-ge 500", body)
        self.assertIn('tools/arm_verdict.py "$ARM"', B); self.assertIn('[ "$VERD" = 1 ]', B)

    def test_no_self_matching_literals(self):
        self.assertNotRegex(B, r"vllm serve"); self.assertNotRegex(B, r"bench_client")

    def test_registration_and_rule_analysis(self):
        for k in ("PRE-REGISTERED 2026-09-03 15:00", "Kingston Qwen gate vs no gate", "SHARE(rule)", "the rule holds on Qwen", "FALSIFIER TRIPPED for the rule on Qwen", "rule minus BEST CONSTANT, with its own t", "if (best_rule > 0.100 and t_b > 3)",
                  'check_pairing.py "results/prefetch_ceiling/$GATE.json" "results/prefetch_ceiling/$ADAPT.json"'):
            self.assertIn(k, B, k)
        self.assertNotIn("(A) LMCACHE SET", B)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)
