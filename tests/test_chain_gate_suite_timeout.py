"""The chain gate's full-suite limit (10-25 09:54: T193's gate cut its suite off at exactly 1,200 s, the green suite having grown
to 1,163 s; with no FAIL / ERROR line the refusal read as RED with "no module named").

The contract, run on the gate's own block (extracted from tools/guards/chain_gate.sh, executed against a fake interpreter):
  * a suite that runs past the limit refuses as TIMED OUT (alert CHAIN_SUITE_TIMEOUT), never as RED;
  * a red suite still refuses as RED (alert CHAIN_SUITE_RED, the line the launchers' responders key on);
  * a green suite passes through; every outcome keeps the suite's output in logs/chain_gate_suite.out;
  * the default limit has room over the longest green suite the gate has logged.
"""
import os
import re
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(REPO, "tools", "guards", "chain_gate.sh")


def _suite_block():
    body = open(GATE).read()
    start = body.index("  SUITE_TIMEOUT=${RLKV_GATE_SUITE_TIMEOUT")
    end = body.index('  say "suite green:', start)
    return body[start:end]


class TheGateSuiteBlock(unittest.TestCase):
    def _run(self, fake_python, timeout_s):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True, env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
            os.makedirs(os.path.join(d, ".venv", "bin")); os.makedirs(os.path.join(d, "logs"))
            py = os.path.join(d, ".venv", "bin", "python3")
            with open(py, "w") as fh:
                fh.write("#!/bin/bash\n" + fake_python + "\n")
            os.chmod(py, 0o755)
            script = ("set -u\nLOG=logs/chain_gate.log\nNEXT=scripts/x.sh; ARG=\n"
                      "say() { echo \"$*\" >> \"$LOG\"; }\n" + _suite_block() + "echo PASSED_THROUGH\n")
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env["RLKV_GATE_SUITE_TIMEOUT"] = str(timeout_s)
            r = subprocess.run(["bash", "-c", script], cwd=d, env=env, capture_output=True, text=True, timeout=60)
            alert = open(os.path.join(d, "logs", "ARM_ALERT")).read() if os.path.exists(os.path.join(d, "logs", "ARM_ALERT")) else ""
            log = open(os.path.join(d, "logs", "chain_gate.log")).read() if os.path.exists(os.path.join(d, "logs", "chain_gate.log")) else ""
            kept = os.path.exists(os.path.join(d, "logs", "chain_gate_suite.out"))
            return r, alert, log, kept

    def test_a_suite_past_the_limit_refuses_as_timed_out_not_red(self):
        r, alert, log, kept = self._run("sleep 10", 1)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue(alert.startswith("CHAIN_SUITE_TIMEOUT"), alert)
        self.assertNotIn("CHAIN_SUITE_RED", alert)                       # a responder must not re-run "red modules" that do not exist
        self.assertIn("TIMED OUT after 1s", log); self.assertNotIn("is RED", log)
        self.assertNotIn("PASSED_THROUGH", r.stdout); self.assertTrue(kept)

    def test_a_red_suite_still_refuses_as_red(self):
        r, alert, log, kept = self._run('echo "FAIL: test_x (tests.test_y.Z)"; exit 1', 30)
        self.assertEqual(r.returncode, 1)
        self.assertTrue(alert.startswith("CHAIN_SUITE_RED"), alert)
        self.assertIn("the test suite is RED", log); self.assertIn("    FAIL: test_x (tests.test_y.Z)", log)
        self.assertTrue(kept)

    def test_a_green_suite_passes_through(self):
        r, alert, log, kept = self._run('echo "Ran 3 tests in 0.1s"; echo OK; exit 0', 30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASSED_THROUGH", r.stdout); self.assertEqual(alert, ""); self.assertTrue(kept)


class TheLimitHasRoom(unittest.TestCase):
    def test_the_default_limit_is_at_least_twice_the_1200_that_cut_t193_off(self):
        m = re.search(r"SUITE_TIMEOUT=\$\{RLKV_GATE_SUITE_TIMEOUT:-(\d+)\}", open(GATE).read())
        self.assertIsNotNone(m)
        self.assertGreaterEqual(int(m.group(1)), 2400)
        self.assertNotIn("timeout 1200 .venv/bin/python3 -m unittest discover", open(GATE).read())

    def test_the_default_limit_has_half_again_over_the_longest_green_suite_logged(self):
        log = os.path.join(REPO, "logs", "chain_gate.log")
        if not os.path.exists(log):
            self.skipTest("no gate log on this tree (a worktree)")
        runs = [float(x) for x in re.findall(r"suite green: Ran \d+ tests in ([0-9.]+)s", open(log, errors="ignore").read())]
        if not runs:
            self.skipTest("no green suite logged")
        limit = int(re.search(r"RLKV_GATE_SUITE_TIMEOUT:-(\d+)", open(GATE).read()).group(1))
        self.assertGreaterEqual(limit, 1.5 * max(runs), f"the suite has grown to {max(runs):.0f} s; raise the limit before it cuts a gate off")


if __name__ == "__main__":
    unittest.main()
