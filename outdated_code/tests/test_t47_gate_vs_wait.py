"""T47 (2026-09-05): the fixed gate vs the wait rule, same session, both models -- T30's machinery verbatim."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t47_gate_vs_wait.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
Q = open(os.path.join(REPO, "scripts", "t30_wait_rule.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


def defined(var):
    return re.search(r"(?m)(^\s*|; |\bthen |\belse |\) )(export )?%s=" % re.escape(var), CODE) is not None


class Arms(unittest.TestCase):
    def test_variables_and_both_model_blocks(self):
        for v in ("MODEL", "SUFFIX", "M", "SFX", "LOCK", "LOG", "PORT", "ABS_LIMIT", "TP", "RLKV_MODEL_PATH", "WORKLOAD", "GATE", "WAIT", "GATE_ENV", "WAIT_ENV"):
            self.assertTrue(defined(v), v)
        self.assertIn("PORT=8075; REF_WAIT=4.0; ABS_LIMIT=10", B); self.assertIn("PORT=8076; REF_WAIT=12.5; ABS_LIMIT=20", B)
        self.assertIn("Qwen/Qwen2.5-7B-Instruct", B); self.assertIn("models/llama-2-7b-hf", B)

    def test_the_pair_gate_first_then_wait(self):
        self.assertIn('GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=fixed"', B)
        self.assertIn('WAIT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"', B)
        idx = [B.index(k) for k in ('run_guarded "$GATE" first none "$GATE_ENV"', 'run_guarded "$WAIT" second "$GATE" "$WAIT_ENV"')]
        self.assertEqual(idx, sorted(idx)); self.assertIn("GATE=gated_${SUFFIX}${M}; WAIT=wait_${SUFFIX}${M}; KEEP=belady_rec_${SUFFIX}${M}", B); self.assertIn("SUFFIX=${2:-g7}", B)
        # 09-06 audit: T30's Qwen pair ran the pre-fix rule, so the Qwen session carries an always-fetch control first
        q = B[B.index('if [ "$MODEL" = qwen ]; then\n  run_guarded'):B.index("else\n  run_guarded")]
        for k in ('run_guarded "$KEEP" first none "$KEEP_ENV"', 'run_guarded "$GATE" second "$KEEP" "$GATE_ENV"', 'run_guarded "$WAIT" second "$KEEP" "$WAIT_ENV"'):
            self.assertIn(k, q, k)
        self.assertIn('ARMS="$GATE $WAIT"; [ "$MODEL" = qwen ] && ARMS="$KEEP $GATE $WAIT"', B); self.assertNotIn("t30_wait_rule", CODE)

    def test_machinery_verbatim_and_no_self_matching_literals(self):
        for fn in ("run_arm() {", "run_guarded() {", "run_watched() {", "hard_teardown() {"):
            i, j = Q.index(fn), B.index(fn)
            self.assertEqual(Q[i:Q.index("\n}\n", i)].splitlines(), B[j:B.index("\n}\n", j)].splitlines(), fn)
        self.assertNotRegex(B, r"vllm serve"); self.assertNotRegex(B, r"bench_client")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)


class VerifyAndRegistration(unittest.TestCase):
    def test_verify_and_markers(self):
        i = B.index("verify_pair() {"); body = B[i:B.index("\n}\n", i)]
        for k in ("CONGESTION-GATED FETCH ACTIVE", "WAIT-VS-RECOMPUTE GATE ACTIVE", "fetch_gate_deferred", "wait_decisions", "POK=1",
                  'KB=0; if [ "$MODEL" = qwen ]; then KB=$(grep -cE \'CONGESTION-GATED FETCH ACTIVE|WAIT-VS-RECOMPUTE GATE ACTIVE\' "logs/serve_standard_lru_$KEEP.log"',
                  '[ "${KB:-0}" = 0 ] && POK=1'):
            self.assertIn(k, body, k)
        for k in ("QWEN (extended 2026-09-06 15:11, before any arm ran)", "ALWAYS-FETCH (Qwen): no fixed banner, no wait banner, loads > 0"):
            self.assertIn(k, B, k)   # the Qwen always-fetch arm is REGISTERED in the header, not only verified
        for k in ('[ "$POK" = 1 ]', "=== T47 COMPLETE (gate vs wait $MODEL: $ARMS) ===", "=== T47 FAILED ($MODEL)", "ARM_FAILED t47_gate_vs_wait_$MODEL", "PRE-REGISTERED 2026-09-05 22:30"):
            self.assertIn(k, B, k)
        self.assertIn("=== T47 COMPLETE (gate vs wait $MODEL: $ARMS) ===", B)

    def test_verdict_logic_both_models(self):
        py = B[B.index("<<'PY'\n") + 6:B.index("\nPY\n")]
        py = py.replace("G,W,MODEL=sys.argv[1:4]; A,B=rows(G),rows(W)", "G,W,MODEL='gated_x','w',MODEL_ARG; A,B=ROWS_A,ROWS_B")
        py = py.replace("K=G.replace(\"gated_\", \"belady_rec_\"); A0=rows(K)", "A0=ROWS_K")
        py = py.replace('sys.path.insert(0, "tools"); import check_pairing as cp', 'class cp:\n    lookup_wait = staticmethod(lambda p: 1.0)')
        py = py.replace("def dev(a):", "def dev(a): return 'dev'\ndef _unused(a):")
        import io, contextlib
        def run(model, delta_s):
            g = {"ROWS_A": {i: 5.0 + 0.001 * (i % 7) for i in range(300)}, "ROWS_B": {i: 5.0 + 0.001 * (i % 7) - delta_s + 0.0002 * (i % 3) for i in range(300)},
                 "ROWS_K": {i: 5.0 + 0.001 * (i % 7) - delta_s + 0.0003 * (i % 5) for i in range(300)}, "MODEL_ARG": model}   # always-fetch level with the wait rule (Qwen's prior: the rule ties always-fetch)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                exec(py, g)
            return out.getvalue()
        self.assertIn("VERDICT (qwen): PASS", run("qwen", 0.11)); self.assertIn("VERDICT (qwen): INCONCLUSIVE", run("qwen", 0.02)); self.assertIn("VERDICT (qwen): FAIL CONDITION MET", run("qwen", -0.12))
        self.assertIn("ADDS VALUE", run("llama", 0.2)); self.assertIn("not worse than the gate", run("llama", 0.0)); self.assertIn("VERDICT (llama): FAIL CONDITION MET", run("llama", -0.3))


if __name__ == "__main__":
    unittest.main()
