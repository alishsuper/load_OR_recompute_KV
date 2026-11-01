"""T56 (2026-09-07): the backlog coefficient sweep -- T30's machinery, four arms, one variable per arm.

T37b priced lane 4 at 2,548 ms of headroom whose gain is monotone in the rule's own margin and changes sign in the
middle: the rule's defers are right, its fetches are wrong in the three lowest quintiles. The suspect is the GPU-queue
term added on 09-04, which credits a fetch with fully overlapping the queue. This runner sweeps that credit.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "t56_backlog_alpha.sh"
B = open(os.path.join(REPO, "scripts", S)).read()
T30 = open(os.path.join(REPO, "scripts", "t30_wait_rule.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


def block(text, start):
    i = text.index(start)
    return text[i:text.index("\n}\n", i)]


class Arms(unittest.TestCase):
    def test_four_arms_in_order_and_one_variable_each(self):
        runs = re.findall(r'^run_guarded "\$(\w+)" (\w+) (\S+) "\$(\w+)"', B, re.M)
        self.assertEqual([r[0] for r in runs], ["KEEP", "A10", "A05", "A00"])
        self.assertEqual([r[1] for r in runs], ["first", "second", "second", "second"])
        for r in runs[1:]:
            self.assertEqual(r[2], '"$KEEP"', "every rule arm is guarded against the same control")
        rule = re.search(r'^RULE="([^"]*)"', B, re.M).group(1)
        for name, alpha in (("A10_ENV", "1.0"), ("A05_ENV", "0.5"), ("A00_ENV", "0.0")):
            env = re.search(rf'^{name}="([^"]*)"', B, re.M).group(1)
            self.assertEqual(env, f"$RULE RLKV_WAIT_BACKLOG_ALPHA={alpha}", name)
        self.assertIn("RLKV_FETCH_GATE_MODE=wait", rule)

    def test_machinery_is_t30_verbatim(self):
        for fn in ("run_arm() {", "run_guarded() {"):
            self.assertEqual(block(B, fn), block(T30, fn), fn)

    def test_llama_only_own_log_and_markers(self):
        self.assertIn('MODEL=${1:?usage: t56_backlog_alpha.sh llama [SUFFIX]}; SUFFIX=${2:-b1}', B)
        # 09-10: the guard became OPT-IN so T72 can run the Qwen sweep under its own registration. The
        # DEFAULT must not move: a bare 'qwen' still exits 2, and a test pinning the exact old string would
        # have to be rewritten every time the message changes -- so pin the BEHAVIOUR, not the sentence.
        self.assertIn('[ "$MODEL" = llama ] || [ "${RLKV_T72:-0}" = 1 ] ||', B)
        self.assertIn('T56 is registered for llama only', B)
        self.assertIn('t72_launch.sh', B, "the refusal must name what to run instead")
        self.assertIn("LOG=logs/t56_backlog_alpha_${SUFFIX}_chain.log", B)
        self.assertIn("=== T56 COMPLETE (backlog alpha: $KEEP/$A10/$A05/$A00) ===", B)
        self.assertIn("=== T56 FAILED", B); self.assertIn("ARM_FAILED t56_backlog_alpha", B)
        self.assertNotIn("t30_wait_rule", CODE); self.assertNotIn("$WAIT\"", CODE)

    def test_the_repeating_effect_gate_and_no_self_matching_literals(self):
        self.assertIn('tools/effect_gate.py "$ARM" --at "$E"', B)
        self.assertIn("for E in 300 1500 $(seq 2100 600 4800); do", B)
        for lit in ("vllm serve", "bench_client"):
            for line in CODE.splitlines():
                if "pgrep" in line or "pkill" in line:
                    self.assertNotIn(lit, line, line)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", S)]).returncode, 0)


class VerifyAndRegistration(unittest.TestCase):
    def test_verify_checks_every_alpha_reached_the_engine(self):
        body = block(B, "verify_alpha() {")
        self.assertIn('grep -c "BACKLOG ALPHA = $WANT"', body, "each swept arm must report the alpha it was given")
        self.assertIn("control gate banners", body)
        self.assertIn("did NOT report alpha", body)
        self.assertIn('case "$WANT" in 0.50|0.00)', body, "alpha 1.00 prints no banner by design; the swept ones must")

    def test_registration_precedes_the_arms_and_names_every_outcome(self):
        self.assertLess(B.index("PRE-REGISTERED 2026-09-07 21:30"), B.index('run_guarded "$KEEP"'))
        for k in ("V > +500 ms at t > 3", "no alpha beats 1.0 by more than 100 ms",
                  "must not collapse to never-fetch", "2,548 ms"):
            self.assertIn(k, B, k)

    def test_the_verdict_logic_covers_every_outcome(self):
        py = B[B.index("<<'PY'\n") + 6:B.index("\nPY\n")]
        py = py.replace('def rows(a): return {r["index"]: r["ttft"] for r in json.load(open(f"results/prefetch_ceiling/{a}.json"))["results"] if not r.get("error") and r.get("ttft") is not None}',
                        "def rows(a): return ROWS[a]")
        py = py.replace("def dev(a):", "def dev(a): return DEV.get(a)\ndef _unused_dev(a):")
        py = py.replace("def share(a):", "def share(a): return SHARE.get(a)\ndef _unused_share(a):")
        py = py.replace("K, A10, A05, A00 = sys.argv[1:5]", "K, A10, A05, A00 = 'k', 'a10', 'a05', 'a00'")
        import contextlib, io

        def run(gain05_s, gain00_s, share00=0.5):
            base = {i: 6.0 + 0.001 * (i % 5) for i in range(400)}
            g = {"ROWS": {"k": {i: v + 2.8 for i, v in base.items()}, "a10": base,
                          "a05": {i: v - gain05_s + 0.0002 * (i % 3) for i, v in base.items()},
                          "a00": {i: v - gain00_s + 0.0003 * (i % 3) for i, v in base.items()}},
                 "DEV": {"k": 5000.0, "a10": 2600.0, "a05": 2000.0, "a00": 1500.0},
                 "SHARE": {"k": None, "a10": 0.51, "a05": 0.66, "a00": share00}}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                exec(py, g)
            return out.getvalue()

        self.assertIn("VERDICT: PASS", run(0.9, 0.4))                      # 0.5 recovers 900 ms
        self.assertIn("FAIL CONDITION MET", run(0.02, 0.03))               # nothing beats the shipped rule
        self.assertIn("INCONCLUSIVE", run(0.3, 0.2))                       # in the 100..500 band
        self.assertIn("term IS load-bearing", run(0.9, 0.4, share00=0.99))  # alpha 0 collapsed to never-fetch


if __name__ == "__main__":
    unittest.main()
