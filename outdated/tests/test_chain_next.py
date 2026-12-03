"""tools/chain_next.sh: launch the next runner only after the previous chain's marker, with no engine alive; never twice."""
import os
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = open(os.path.join(REPO, "tools", "chain_next.sh")).read()


class ChainNext(unittest.TestCase):
    def test_waits_for_the_marker_then_for_no_engine_then_launches_once(self):
        self.assertLess(B.index('grep -qE "$PAT"'), B.index('pgrep -f "${V}serve"'))
        self.assertLess(B.index('pgrep -f "${V}serve"'), B.index('setsid nohup bash "$NEXT" $ARG'))
        self.assertIn("exit 0", B.split('setsid nohup bash "$NEXT"')[1])
        self.assertIn("ABORT: an engine is still alive", B)

    def test_no_self_matching_literals_and_syntax(self):
        self.assertNotRegex(B, r"vllm serve"); self.assertIn("V='vllm '", B)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "tools", "chain_next.sh")]).returncode, 0)

    def test_refuses_a_missing_runner(self):
        # cwd is a SCRATCH dir, not the repo: chain_next.sh writes to a relative logs/chain_next.log, so running it
        # here with cwd=REPO appended an "ABORT: /nonexistent.sh not found" line to the PRODUCTION chain log on
        # every suite run. By 09-10 that log held nothing but this test's aborts -- the one file you would read to
        # find out why an overnight handoff did not happen, filled with noise by the test suite.
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(tmp, "logs"))
            rc = subprocess.run(["bash", os.path.join(REPO, "tools", "chain_next.sh"),
                                 "/nonexistent.log", "X", "/nonexistent.sh"], capture_output=True, cwd=tmp)
            self.assertEqual(rc.returncode, 1)
            wrote = open(os.path.join(tmp, "logs", "chain_next.log")).read()
            self.assertIn("ABORT", wrote, "it did not log the refusal at all")
        self.assertNotIn("/nonexistent.sh",
                         open(os.path.join(REPO, "logs", "chain_next.log")).read().split("\n")[-1:][0],
                         "the test is still writing into the production chain log")

    def test_a_stale_marker_does_not_fire(self):
        # the marker must appear AFTER the waiter starts (a truncated log resets the baseline)
        self.assertIn('BASE=$( [ -f "$PREV" ] && wc -l < "$PREV" || echo 0 )', B)
        self.assertIn('tail -n +$((BASE+1)) "$PREV" | grep -qE "$PAT"', B)
        self.assertIn('[ "$N" -lt "$BASE" ] && BASE=0', B)


class TheLaunchIsGated(unittest.TestCase):
    """09-09. The chain was stopped on 09-08 after seven consecutive start failures. Re-arming it is only defensible
    if a launch is checked rather than merely triggered -- and a hand launch at 03:00 checks nothing either, so the
    gate is strictly more protection than the manual path it replaced."""

    def setUp(self):
        with open(os.path.join(REPO, "tools", "chain_next.sh")) as fh:
            self.src = fh.read()

    def test_the_gate_runs_before_the_launch(self):
        self.assertIn("chain_gate.sh", self.src)
        self.assertLess(self.src.index("chain_gate.sh"), self.src.index('setsid nohup bash "$NEXT"'),
                        "a gate that runs after the launch is not a gate")

    def test_a_refusal_stops_the_chain_and_leaves_an_alert(self):
        self.assertIn("REFUSED by chain_gate", self.src)
        self.assertIn("logs/ARM_ALERT", self.src)
        gate_call = self.src.index('if ! tools/chain_gate.sh')
        self.assertLess(gate_call, self.src.index("REFUSED by chain_gate"),
                        "the refusal must follow the gate call, not precede it")
        self.assertLess(self.src.index("REFUSED by chain_gate"), self.src.index('setsid nohup bash "$NEXT"'),
                        "a refusal that lands after the launch has not stopped anything")

    def test_the_gate_itself_checks_host_tier_and_tree(self):
        with open(os.path.join(REPO, "tools", "chain_gate.sh")) as fh:
            g = fh.read()
        self.assertIn("post_reboot_check.sh", g, "the host must be checked: mapping failures, Xid, foreign tenants")
        self.assertIn("450", g, "the tier must have room for LMCache's PER-RANK budget (risk 15)")
        self.assertIn("git status --porcelain", g, "a dirty tree stamps the coming arms 'not reproducible'")

    def test_a_missing_runner_is_refused_rather_than_launched(self):
        with open(os.path.join(REPO, "tools", "chain_gate.sh")) as fh:
            g = fh.read()
        self.assertIn("does not exist", g)
