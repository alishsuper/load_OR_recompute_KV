"""T24 (2026-09-05): the TTFT-reward learner on top of the wait rule vs the rule alone -- T30's machinery verbatim."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t24_hybrid.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
Q = open(os.path.join(REPO, "scripts", "t30_wait_rule.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


def defined(var):
    return re.search(r"(?m)(^\s*|; |\bthen |\belse |\) )(export )?%s=" % re.escape(var), CODE) is not None


class Arms(unittest.TestCase):
    def test_variables_defined(self):
        for v in ("SUFFIX", "MODEL", "SFX", "LOCK", "LOG", "PORT", "ABS_LIMIT", "TP", "RLKV_MODEL_PATH", "SSD_B", "WORKLOAD", "RULE", "HYB", "RULE_ENV", "HYB_ENV", "MILESTONES"):
            self.assertTrue(defined(v), v)

    def test_the_hybrid_is_the_learner_floored_by_the_wait_rule_and_the_rule_arm_is_plain(self):
        self.assertIn("RLKV_FETCH_GATE_MODE=ttft RLKV_TTFT_FLOOR=wait", B)
        self.assertIn("RLKV_TTFT_BANDIT_MARGIN_S=0.25 RLKV_TTFT_BANDIT_OVERRIDE_CAP=0.3", B)
        self.assertIn('RULE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait RLKV_TTFT_FEED=', B)
        self.assertIn("RLKV_WAIT_DECISION_LOG=$PWD/logs/wait_decisions_$RULE.jsonl", B)
        idx = [B.index(k) for k in ('run_guarded "$RULE" first none "$RULE_ENV"', 'run_guarded "$HYB" second "$RULE" "$HYB_ENV"')]
        self.assertEqual(idx, sorted(idx)); self.assertIn("RULE=wait_$SUFFIX; HYB=hybrid_$SUFFIX", B); self.assertIn("SUFFIX=${1:-h7}", B)
        self.assertIn('rm -f "logs/ttft_feed_$RULE.jsonl" "logs/wait_decisions_$RULE.jsonl"', B)

    def test_llama_port_log_lock(self):
        for k in ("TP=2", "models/llama-2-7b-hf", "hiloc4800L/requests.jsonl", "PORT=8074", "LOG=logs/t24_hybrid_chain.log", "LOCK=logs/.t24_hybrid${SFX}.lock"):
            self.assertIn(k, CODE, k)
        self.assertNotIn("Qwen", CODE)


class Machinery(unittest.TestCase):
    def test_run_arm_and_guards_are_t30_verbatim(self):
        for fn in ("run_arm() {", "run_guarded() {", "run_watched() {", "hard_teardown() {"):
            i, j = Q.index(fn), B.index(fn)
            self.assertEqual(Q[i:Q.index("\n}\n", i)].splitlines(), B[j:B.index("\n}\n", j)].splitlines(), fn)

    def test_guards_verdict_syntax_no_self_matching_literals(self):
        i = B.index("run_arm() {"); body = B[i:B.index('say "=== $ARM START', i)]
        for k in ('find "${LM_DISK_DIR:?}" -mindepth 1 -delete', 'find "${TIER_DIR:?}" -mindepth 1 -delete', "-ge 500", "RLKV_TEMP_STAMP_EPOCH"):
            self.assertIn(k, body, k)
        self.assertIn('tools/arm_verdict.py "$ARM"', B); self.assertIn('[ "$VERD" = 1 ]', B)
        self.assertNotRegex(B, r"vllm serve"); self.assertNotRegex(B, r"bench_client")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)


class VerifyAndRegistration(unittest.TestCase):
    def test_verify_requires_both_banners_learning_and_the_feed(self):
        i = B.index("verify_pair() {"); body = B[i:B.index("\n}\n", i)]
        for k in ("TTFT-REWARD BANDIT ACTIVE", "TTFT LEARNER FLOOR = WAIT RULE", "WAIT-VS-RECOMPUTE GATE ACTIVE", "ttft_updates", "ttft_override", "ttft_reverts", "ttft_feed_$HYB.jsonl", "wait_decisions_$RULE.jsonl", "POK=1"):
            self.assertIn(k, body, k)
        self.assertIn('[ "$POK" = 1 ]', B)

    def test_registration_and_verdict_logic(self):
        for k in ("PRE-REGISTERED 2026-09-05 08:00", "V >= -100 ms", "V > +100 ms at t > 3", "V < -100 ms at t < -3", "=== T24 COMPLETE (hybrid: $RULE/$HYB) ===", "=== T24 FAILED", "ARM_FAILED t24_hybrid"):
            self.assertIn(k, B, k)
        py = B[B.index("<<'PY'\n") + 6:B.index("\nPY\n")]
        py = py.replace("R,H=sys.argv[1:3]; A,B=rows(R),rows(H)", "R,H='r','h'; A,B=ROWS_A,ROWS_B")
        py = py.replace('sys.path.insert(0, "tools"); import check_pairing as cp', 'class cp:\n    lookup_wait = staticmethod(lambda p: 1.0)')
        py = py.replace("def dev(a):", "def dev(a): return 'dev'\ndef _unused(a):")
        py = py.replace('txt=open(f"logs/serve_standard_lru_{H}.log", errors="replace").read()', 'txt="ttft_updates=100 ttft_override=10 ttft_follow=90 ttft_reverts=0 ttft_fetch=60 ttft_defer=40"')
        import io, contextlib
        def run(delta_s):
            g = {"ROWS_A": {i: 6.0 + 0.001 * (i % 7) for i in range(200)}, "ROWS_B": {i: 6.0 + 0.001 * (i % 7) - delta_s + 0.0002 * (i % 3) for i in range(200)}}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                exec(py, g)
            return out.getvalue()
        self.assertIn("ADDS VALUE", run(0.3)); self.assertIn("FAIL CONDITION MET", run(-0.3)); self.assertIn("the floor holds", run(0.0))


if __name__ == "__main__":
    unittest.main()
