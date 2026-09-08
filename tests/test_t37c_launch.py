"""T37c must read T56's verdict and REFUSE when no coefficient earned a re-price (2026-09-08).

T37c re-prices lane 4 at the coefficient T56 selects, so it cannot be written in advance -- it has to read a verdict and
act. Until now it was hand-started, which meant it depended on somebody noticing at 18:15. Chaining it removes that, but
only if it refuses correctly: two of T56's three verdicts name no coefficient worth re-pricing, and launching anyway
would spend 2.5 h repeating T37b at the same calibration.
"""
import os
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = os.path.join(REPO, "scripts", "t37c_launch.sh")
B = open(L).read()

PASS_LINE = "  VERDICT: PASS -- alpha 0.5 recovers 1400 ms of T37b's 2,548 ms headroom: the rule's calibration was the gap\n"
FAIL_LINE = "  VERDICT: FAIL CONDITION MET -- no alpha beats the shipped rule by > 100 ms: the headroom is not in this coefficient (T57 is the route)\n"
INCONC_LINE = "  VERDICT: INCONCLUSIVE -- best alpha 0.0 gains 300 ms (100..500 band or t <= 3)\n"


class ItReadsTheVerdict(unittest.TestCase):
    def run_with(self, verdict_line):
        """Run the launcher against a synthetic T56 log, with the exec replaced so no engine is ever started."""
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "logs"))
        os.makedirs(os.path.join(d, "scripts"))
        open(os.path.join(d, "logs", "t56_backlog_alpha_b1_chain.log"), "w").write("noise\n" + verdict_line)
        body = B.replace('bash scripts/t37b_counterfactual.sh llama "$SUFFIX"',
                         'echo "WOULD LAUNCH alpha=$ALPHA env=$T37C_ALPHA_ENV" >> $LOG')
        body = body.replace('cd "$(dirname "$0")/.." || exit 1', f'cd "{d}" || exit 1')
        body = body.replace('[ -z "$(git status --porcelain', '[ -z "" ] || [ -z "$(git status --porcelain')
        body = body.replace(".venv/bin/python3 -m unittest tests.test_wait_gate tests.test_lane4_counterfactual", "true")
        # An engine really IS running while this suite runs (T56's arms), and the launcher correctly refuses then.
        # Neutralise that guard here so the test exercises the VERDICT logic; a separate test asserts the guard exists.
        body = body.replace('if pgrep -f "${V}serve" >/dev/null 2>&1; then', 'if false; then')
        p = os.path.join(d, "scripts", "t37c_launch.sh")
        open(p, "w").write(body)
        r = subprocess.run(["bash", p, "zz"], cwd=d, capture_output=True, text=True, timeout=120)
        log = open(os.path.join(d, "logs", "t37c_launch_zz.log")).read()
        return r.returncode, log

    def test_a_PASS_verdict_launches_at_the_alpha_it_names(self):
        rc, log = self.run_with(PASS_LINE)
        self.assertEqual(rc, 0, log)
        self.assertIn("WOULD LAUNCH alpha=0.5", log)
        self.assertIn("RLKV_WAIT_BACKLOG_ALPHA=0.5", log)
        self.assertIn("=== T37c FINISHED", log, "every path must end in a terminal marker, or a waiter has two files")

    def test_a_FAIL_verdict_does_NOT_launch(self):
        """No alpha beat the shipped rule, so the rule is unchanged and re-pricing repeats T37b for 2.5 h."""
        rc, log = self.run_with(FAIL_LINE)
        self.assertEqual(rc, 0)
        self.assertIn("NOT RUN", log)
        self.assertNotIn("WOULD LAUNCH", log)

    def test_an_INCONCLUSIVE_verdict_does_NOT_launch(self):
        rc, log = self.run_with(INCONC_LINE)
        self.assertEqual(rc, 0)
        self.assertIn("NOT RUN", log)
        self.assertNotIn("WOULD LAUNCH", log)

    def test_no_verdict_at_all_does_NOT_launch(self):
        rc, log = self.run_with("the run died before printing anything\n")
        self.assertEqual(rc, 0)
        self.assertNotIn("WOULD LAUNCH", log)


class Safety(unittest.TestCase):
    def test_it_refuses_a_running_engine_and_a_dirty_serving_path(self):
        for k in ('pgrep -f "${V}serve"', "git status --porcelain --", "ARM_FAILED", "-m unittest"):
            self.assertIn(k, B, k)

    def test_no_self_matching_literals(self):
        for line in B.splitlines():
            if "pgrep" in line or "pkill" in line:
                for lit in ("vllm serve", "bench_client"):
                    self.assertNotIn(lit, line, line)

    def test_the_t37b_runner_defaults_the_alpha_to_empty(self):
        """T37b must still run exactly as it was banked when nothing sets the coefficient."""
        r = open(os.path.join(REPO, "scripts", "t37b_counterfactual.sh")).read()
        self.assertIn("${T37C_ALPHA_ENV:-}", r)
        self.assertNotIn("RLKV_WAIT_BACKLOG_ALPHA=", r, "the runner must not hard-code a coefficient of its own")

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", L]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
