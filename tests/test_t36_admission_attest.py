"""T36 (2026-09-04): T21's store-admission pair re-run for gate attestation on T30's machinery (T34b verbatim)."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t36_admission_attest.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
Q = open(os.path.join(REPO, "scripts", "t30_wait_rule.sh")).read()
T21 = open(os.path.join(REPO, "scripts", "t21_admission_pair.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


def defined(var):
    return re.search(r"(?m)(^\s*|; |\bthen |\belse |\) )(export )?%s=" % re.escape(var), CODE) is not None


class Arms(unittest.TestCase):
    def test_variables_defined(self):
        for v in ("SUFFIX", "MODEL", "SFX", "LOCK", "LOG", "PORT", "ABS_LIMIT", "REL_LIMIT", "TP", "RLKV_MODEL_PATH", "SSD_B", "DRAM_B", "KV_B",
                  "WORKLOAD", "KEEP", "GATE", "BASE_ENV", "GATE_ENV", "MILESTONES", "TIER_DIR", "LM_DISK_DIR"):
            self.assertTrue(defined(v), v)

    def test_t21_arms_verbatim_one_variable(self):
        self.assertIn('BASE_ENV="RLKV_FETCH_GATE_BYTES=268435456"', B); self.assertIn('BASE_ENV="RLKV_FETCH_GATE_BYTES=268435456"', T21)
        self.assertIn('GATE_ENV="RLKV_STORE_ADMIT_SEEN=2 RLKV_STORE_ADMIT_TRACK=500000"', B); self.assertIn('GATE_ENV="RLKV_STORE_ADMIT_SEEN=2 RLKV_STORE_ADMIT_TRACK=500000"', T21)
        idx = [B.index(k) for k in ('run_guarded "$KEEP" first none "$BASE_ENV"', 'run_guarded "$GATE" second "$KEEP" "$BASE_ENV $GATE_ENV"')]
        self.assertEqual(idx, sorted(idx))
        self.assertIn("KEEP=storeall_$SUFFIX; GATE=admit_$SUFFIX", B); self.assertIn("SUFFIX=${1:-a6}", B)
        self.assertNotIn("storeall_t21", CODE); self.assertNotIn("admit_t21", CODE)   # fresh labels: the T21 arms stay banked

    def test_llama_config_and_own_port_log_lock(self):
        for k in ("TP=2", "models/llama-2-7b-hf", "SSD_B=429496729600", "DRAM_B=69793218560", "KV_B=17179869184", "hiloc4800L/requests.jsonl", "ABS_LIMIT=20",
                  "PORT=8072", "LOG=logs/t36_admission_attest_chain.log", "LOCK=logs/.t36_admission_attest${SFX}.lock"):
            self.assertIn(k, CODE, k)
        self.assertNotIn("Qwen", CODE); self.assertNotIn("t30_wait_rule", CODE)


class Machinery(unittest.TestCase):
    def test_run_arm_and_guards_are_t30_verbatim(self):
        for fn in ("run_arm() {", "run_guarded() {", "run_watched() {", "hard_teardown() {"):
            i, j = Q.index(fn), B.index(fn)
            self.assertEqual(Q[i:Q.index("\n}\n", i)].splitlines(), B[j:B.index("\n}\n", j)].splitlines(), fn)

    def test_enospc_guard_temp_stamp_and_arm_verdict(self):
        i = B.index("run_arm() {"); body = B[i:B.index('say "=== $ARM START', i)]
        for k in ('find "${LM_DISK_DIR:?}" -mindepth 1 -delete', 'find "${TIER_DIR:?}" -mindepth 1 -delete', "-ge 500", "RLKV_TEMP_STAMP_EPOCH"):
            self.assertIn(k, body, k)
        self.assertIn('tools/arm_verdict.py "$ARM"', B); self.assertIn('[ "$VERD" = 1 ]', B)

    def test_no_self_matching_literals_and_syntax(self):
        self.assertNotRegex(B, r"vllm serve"); self.assertNotRegex(B, r"bench_client")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)


class Attestation(unittest.TestCase):
    def test_verify_requires_banner_declines_and_bytes_and_a_clean_control(self):
        i = B.index("verify_admit() {"); body = B[i:B.index("\n}\n", i)]
        for k in ("STORE ADMISSION ACTIVE", "store_declined_admission", "store_declined_admission_bytes", '[ "${KB:-0}" = 0 ]', "AOK=1"):
            self.assertIn(k, body, k)
        self.assertIn('[ "$AOK" = 1 ]', B); self.assertIn("A/A", B)

    def test_registration_and_verdict_logic(self):
        for k in ("PRE-REGISTERED 2026-09-04 14:20", "<= 70%", "> 80%", "=== T36 COMPLETE (admission attest: $KEEP/$GATE) ===", "=== T36 FAILED", "ARM_FAILED t36_admission_attest"):
            self.assertIn(k, B, k)
        py = B[B.index("<<'PY'\n") + 6:B.index("\nPY\n")]
        py = py.replace("K,G=sys.argv[1:3]; A,B=rows(K),rows(G)", "K,G='k','g'; A,B=ROWS_A,ROWS_B")
        py = py.replace('sys.path.insert(0, "tools"); import check_pairing as cp', 'class cp:\n    lookup_wait = staticmethod(lambda p: 1.0)')
        import io, contextlib
        def run(ratio, delta_s):
            src = py.replace("def dev(a):", "def dev(a): return (1e9, 10e9) if a == 'k' else (1e9, 10e9 * RATIO)\ndef _unused(a):")
            g = {"ROWS_A": {i: 5.0 + 0.001 * (i % 7) for i in range(200)}, "ROWS_B": {i: 5.0 + 0.001 * (i % 7) - delta_s + 0.0002 * (i % 3) for i in range(200)}, "RATIO": ratio}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                exec(src, g)
            return out.getvalue()
        self.assertIn("VERDICT: PASS", run(0.5, 0.2))
        self.assertIn("VERDICT: FAIL CONDITION MET", run(0.95, 0.2))
        self.assertIn("VERDICT: FAIL CONDITION MET", run(0.5, -0.3))
        self.assertIn("VERDICT: INCONCLUSIVE", run(0.75, 0.0))

    def test_the_attestation_grep_cannot_match_the_runners_own_message(self):
        """09-07 17:05: the guard grepped the last 40 log lines for 'A/A' and matched its OWN attestation line
        ("... else the pair is an A/A and VOID"), printing a spurious 'attestation FAILED' beside a clean PASS.
        Only tools/check_pairing.py emits the checker's phrasing, so match that; the runner's own mentions are bracketed."""
        import re as _re, subprocess as _sp, tempfile as _tf, os as _os
        self.assertIn("grep -qF 'is this an A/A pair?'", B)
        self.assertNotIn("grep -qiE 'A/A'", B)
        # every OTHER mention in the runner is bracketed so no future grep can match it
        code = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))
        for line in code.splitlines():
            if "is this an A/A pair?" in line:
                continue
            self.assertNotIn("A/A", line, line)
        # behaviour: the runner's own attestation wording must not trip the checker's grep
        own = "  attestation: control admission banner=0 (must be 0); admission banner=1 declined=7313 (all > 0, else the pair is an A[/]A and VOID)"
        checker = "  WARN  one_variable: configs identical — is this an A/A pair?"
        with _tf.NamedTemporaryFile("w", suffix=".log", delete=False) as fh:
            fh.write(own + "\n  PASS  one_variable: exactly one treatment differs: store admission\n")
            clean = fh.name
        with _tf.NamedTemporaryFile("w", suffix=".log", delete=False) as fh:
            fh.write(own + "\n" + checker + "\n")
            dirty = fh.name
        try:
            for path, expect in ((clean, 1), (dirty, 0)):
                rc = _sp.run(["bash", "-c", f"grep -qF 'is this an A/A pair?' <(tail -40 {path})"]).returncode
                self.assertEqual(rc, 0 if expect == 0 else 1,
                                 "the grep must fire only on the checker's wording, never on the runner's own line")
        finally:
            _os.unlink(clean); _os.unlink(dirty)


if __name__ == "__main__":
    unittest.main()
