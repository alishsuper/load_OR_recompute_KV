"""T41 (2026-09-04): the MTDS nominal-bandwidth rule beside our wait rule, T30's machinery verbatim, pre-registered pair."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t41_mtds_rule.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
Q = open(os.path.join(REPO, "scripts", "t30_wait_rule.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


def defined(var):
    return re.search(r"(?m)(^\s*|; |\bthen |\belse |\) )(export )?%s=" % re.escape(var), CODE) is not None


class Arms(unittest.TestCase):
    def test_variables_defined(self):
        for v in ("SUFFIX", "MODEL", "SFX", "LOCK", "LOG", "PORT", "ABS_LIMIT", "REL_LIMIT", "TP", "RLKV_MODEL_PATH", "SSD_B", "DRAM_B", "KV_B",
                  "WORKLOAD", "MTDS", "WAIT", "MTDS_ENV", "WAIT_ENV", "MILESTONES", "TIER_DIR", "LM_DISK_DIR"):
            self.assertTrue(defined(v), v)

    def test_the_two_rules_and_their_order(self):
        self.assertIn('MTDS_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=mtds RLKV_MTDS_BW_BPS=3500000000"', B)
        self.assertIn('WAIT_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"', B)
        idx = [B.index(k) for k in ('run_guarded "$MTDS" first none "$MTDS_ENV"', 'run_guarded "$WAIT" second "$MTDS" "$WAIT_ENV"')]
        self.assertEqual(idx, sorted(idx)); self.assertIn("MTDS=mtds_$SUFFIX; WAIT=wait_$SUFFIX", B); self.assertIn("SUFFIX=${1:-m6}", B)
        self.assertNotIn("$KEEP", CODE)

    def test_llama_config_port_log_lock(self):
        for k in ("TP=2", "models/llama-2-7b-hf", "SSD_B=429496729600", "hiloc4800L/requests.jsonl", "ABS_LIMIT=20", "PORT=8073",
                  "LOG=logs/t41_mtds_rule_chain.log", "LOCK=logs/.t41_mtds_rule${SFX}.lock"):
            self.assertIn(k, CODE, k)
        self.assertNotIn("Qwen", CODE); self.assertNotIn("t30_wait_rule", CODE)


class Machinery(unittest.TestCase):
    def test_run_arm_and_guards_are_t30_verbatim(self):
        for fn in ("run_arm() {", "run_guarded() {", "run_watched() {", "hard_teardown() {"):
            i, j = Q.index(fn), B.index(fn)
            self.assertEqual(Q[i:Q.index("\n}\n", i)].splitlines(), B[j:B.index("\n}\n", j)].splitlines(), fn)

    def test_guards_verdict_and_no_self_matching_literals(self):
        i = B.index("run_arm() {"); body = B[i:B.index('say "=== $ARM START', i)]
        for k in ('find "${LM_DISK_DIR:?}" -mindepth 1 -delete', 'find "${TIER_DIR:?}" -mindepth 1 -delete', "-ge 500", "RLKV_TEMP_STAMP_EPOCH"):
            self.assertIn(k, body, k)
        self.assertIn('tools/arm_verdict.py "$ARM"', B); self.assertIn('[ "$VERD" = 1 ]', B)
        self.assertNotRegex(B, r"vllm serve"); self.assertNotRegex(B, r"bench_client")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)


class VerifyAndRegistration(unittest.TestCase):
    def test_verify_checks_both_banners_and_decisions(self):
        i = B.index("verify_pair() {"); body = B[i:B.index("\n}\n", i)]
        for k in ("MTDS NOMINAL-BANDWIDTH RULE ACTIVE", "WAIT-VS-RECOMPUTE GATE ACTIVE", "mtds_decisions", "wait_decisions", "wait_prefill_us_per_token", "wait_svc_mbps", "POK=1"):
            self.assertIn(k, body, k)
        self.assertIn('[ "$POK" = 1 ]', B)

    def test_registration_markers_and_verdict_logic(self):
        for k in ("PRE-REGISTERED 2026-09-04 14:45", ">= 1,500 ms", "within 500 ms", "=== T41 COMPLETE (mtds vs wait: $MTDS/$WAIT) ===", "=== T41 FAILED", "ARM_FAILED t41_mtds_rule"):
            self.assertIn(k, B, k)
        py = B[B.index("<<'PY'\n") + 6:B.index("\nPY\n")]
        py = py.replace("M,W=sys.argv[1:3]; A,B=rows(M),rows(W)", "M,W='m','w'; A,B=ROWS_A,ROWS_B")
        py = py.replace('sys.path.insert(0, "tools"); import check_pairing as cp', 'class cp:\n    lookup_wait = staticmethod(lambda p: 1.0)')
        py = py.replace("def dev(a):", "def dev(a): return 'dev'\ndef _unused(a):")
        import io, contextlib
        def run(delta_s):
            g = {"ROWS_A": {i: 8.0 + 0.001 * (i % 7) for i in range(200)}, "ROWS_B": {i: 8.0 + 0.001 * (i % 7) - delta_s + 0.0002 * (i % 3) for i in range(200)}}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                exec(py, g)
            return out.getvalue()
        self.assertIn("VERDICT: PASS", run(2.5)); self.assertIn("VERDICT: FAIL CONDITION MET", run(0.2)); self.assertIn("VERDICT: INCONCLUSIVE", run(1.0))


if __name__ == "__main__":
    unittest.main()
