"""T30 (2026-09-04): the zero-constant rule runner -- T34b's machinery verbatim, one model per invocation, a pre-registered pair."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t30_wait_rule.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
Q = open(os.path.join(REPO, "scripts", "t34b_qwen_quad.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


def defined(var):
    return re.search(r"(?m)(^\s*|; |\bthen |\belse |\) )(export )?%s=" % re.escape(var), CODE) is not None


class ModelBlock(unittest.TestCase):
    def test_every_variable_the_engine_line_uses_is_defined(self):
        for v in ("MODEL", "SUFFIX", "M", "SFX", "LOCK", "LOG", "PORT", "ABS_LIMIT", "REL_LIMIT", "TP", "RLKV_MODEL_PATH", "SSD_B", "DRAM_B", "KV_B",
                  "WORKLOAD", "KEEP", "WAIT", "FIXED_ENV", "WAIT_ENV", "MILESTONES", "TIER_DIR", "LM_DISK_DIR"):
            self.assertTrue(defined(v), v)

    def test_qwen_and_llama_blocks_are_the_banked_configs(self):
        q = CODE[CODE.index('if [ "$MODEL" = qwen ]'):CODE.index("else", CODE.index('if [ "$MODEL" = qwen ]'))]
        l = CODE[CODE.index("else", CODE.index('if [ "$MODEL" = qwen ]')):CODE.index("fi", CODE.index('if [ "$MODEL" = qwen ]'))]
        for k in ("TP=1", "Qwen/Qwen2.5-7B-Instruct", "SSD_B=46976204800", "DRAM_B=7633633280", "KV_B=3758096384", "hiloc4800/requests.jsonl", "ABS_LIMIT=10"):
            self.assertIn(k, q, k)
        for k in ("TP=2", "models/llama-2-7b-hf", "SSD_B=429496729600", "DRAM_B=69793218560", "KV_B=17179869184", "hiloc4800L/requests.jsonl", "ABS_LIMIT=20"):
            self.assertIn(k, l, k)
        self.assertNotIn("hiloc4800L", q)

    def test_engine_line_reads_the_model_block(self):
        i = B.index("run_arm() {"); body = B[i:B.index("\n}\n", i)]
        for k in ("TENSOR_PARALLEL=$TP", "RLKV_MODEL=$RLKV_MODEL_PATH", "SSD_BYTES=$SSD_B DRAM_BYTES=$DRAM_B KV_CACHE_BYTES=$KV_B", '"$WORKLOAD"'):
            self.assertIn(k, body, k)
        self.assertNotIn("Qwen/Qwen2.5-7B-Instruct", body); self.assertNotIn("hiloc4800", body)

    def test_usage_and_labels(self):
        self.assertIn('MODEL=${1:?usage: t30_wait_rule.sh qwen|llama [SUFFIX]}; SUFFIX=${2:-w4}', B)
        self.assertIn("KEEP=belady_rec_${SUFFIX}${M}; WAIT=wait_${SUFFIX}${M}", B)
        self.assertIn('WAIT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"', B)
        self.assertEqual(B.count('FIXED_ENV=""'), 1)
        for k in ("LOG=logs/t30_wait_rule_${MODEL}_chain.log", "LOCK=logs/.t30_wait_rule${SFX}.lock", "PORT=8070", "PORT=8071"):
            self.assertIn(k, B, k)
        self.assertNotIn("t34b_qwen_quad_chain.log", CODE)

    def test_the_two_arms_run_in_order_both_guarded(self):
        idx = [B.index(k) for k in ('run_guarded "$KEEP" first none "$FIXED_ENV"', 'run_guarded "$WAIT" second "$KEEP" "$WAIT_ENV"')]
        self.assertEqual(idx, sorted(idx))
        self.assertNotIn('run_watched "$WAIT"', B); self.assertNotIn("$BYP", CODE); self.assertNotIn("$ADAPT", CODE); self.assertNotIn("$GATE", CODE)


class Machinery(unittest.TestCase):
    def test_run_arm_and_guards_are_t34b_verbatim(self):
        drop = ("RLKV_MODEL", "SSD_BYTES=", "TENSOR_PARALLEL", "requests.jsonl", '"$WORKLOAD"')
        for fn in ("run_arm() {", "run_guarded() {", "run_watched() {", "hard_teardown() {"):
            i, j = Q.index(fn), B.index(fn)
            a = [l for l in Q[i:Q.index("\n}\n", i)].splitlines() if not any(k in l for k in drop)]
            b = [l for l in B[j:B.index("\n}\n", j)].splitlines() if not any(k in l for k in drop)]
            self.assertEqual(a, b, fn)

    def test_enospc_guard_and_arm_verdict(self):
        i = B.index("run_arm() {"); body = B[i:B.index('say "=== $ARM START', i)]
        self.assertIn('find "${LM_DISK_DIR:?}" -mindepth 1 -delete', body); self.assertIn('find "${TIER_DIR:?}" -mindepth 1 -delete', body); self.assertIn("-ge 500", body)
        self.assertIn('tools/arm_verdict.py "$ARM"', B); self.assertIn('[ "$VERD" = 1 ]', B)

    def test_no_self_matching_literals(self):
        self.assertNotRegex(B, r"vllm serve"); self.assertNotRegex(B, r"bench_client")

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)


class VerifyAndRegistration(unittest.TestCase):
    def test_verify_by_effect_reads_the_wait_stats(self):
        i = B.index("verify_wait() {"); body = B[i:B.index("\n}\n", i)]
        for k in ("WAIT-VS-RECOMPUTE GATE ACTIVE", "wait_decisions", "wait_cold_fetch", "wait_prefill_us_per_token", "wait_svc_mbps",
                  "deferrals MAY be 0", "0.05*d", "WOK=1"):
            self.assertIn(k, body, k)
        self.assertIn('[ "$WOK" = 1 ]', B)

    def test_registration_names_both_models_thresholds_and_the_falsifiers(self):
        for k in ("PRE-REGISTERED 2026-09-04 11:30", "keep 4,597", "keep 8,497", "LOST 144", "does not lose > 50 ms", "loses > 100 ms",
                  "wins >= 2,000 ms", "wins < 1,800 ms", "FALSIFIER TRIPPED", "INCONCLUSIVE", "VERDICT ({MODEL})",
                  "=== T30 COMPLETE (wait rule $MODEL: $KEEP/$WAIT) ===", "=== T30 FAILED ($MODEL)", "ARM_FAILED t30_wait_rule_$MODEL"):
            self.assertIn(k, B, k)

    def test_analysis_verdict_logic(self):
        # lift the python analysis and drive it with synthetic rows
        py = B[B.index("<<'PY'\n") + 6:B.index("\nPY\n")]
        py = py.replace("K,W,MODEL=sys.argv[1:4]; A,B=rows(K),rows(W)", "K,W,MODEL='k','w',MODEL_ARG; A,B=ROWS_A,ROWS_B")
        import io, contextlib
        def run(model, delta_s):
            g = {"ROWS_A": {i: 5.0 + 0.001 * (i % 7) for i in range(200)}, "ROWS_B": {i: 5.0 + 0.001 * (i % 7) - delta_s + 0.0002 * (i % 3) for i in range(200)},
                 "MODEL_ARG": model}
            src = py.replace('sys.path.insert(0, "tools"); import check_pairing as cp', 'class cp:\n    lookup_wait = staticmethod(lambda p: 1.0)')
            src = src.replace("def dev(a):", "def dev(a): return 'dev'\ndef _unused(a):")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                exec(src, g)
            return out.getvalue()
        self.assertIn("VERDICT (qwen): PASS", run("qwen", 0.0))
        self.assertIn("VERDICT (qwen): FALSIFIER TRIPPED", run("qwen", -0.150))
        self.assertIn("VERDICT (qwen): INCONCLUSIVE", run("qwen", -0.070))
        self.assertIn("VERDICT (llama): PASS", run("llama", 2.5))
        self.assertIn("VERDICT (llama): FALSIFIER TRIPPED", run("llama", 1.0))
        self.assertIn("VERDICT (llama): INCONCLUSIVE", run("llama", 1.9))


if __name__ == "__main__":
    unittest.main()
