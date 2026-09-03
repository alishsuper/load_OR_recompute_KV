"""tools/chain_next.sh: launch the next runner only after the previous chain's marker, with no engine alive; never twice."""
import os
import subprocess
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
        rc = subprocess.run(["bash", os.path.join(REPO, "tools", "chain_next.sh"), "/nonexistent.log", "X", "/nonexistent.sh"], capture_output=True, cwd=REPO)
        self.assertEqual(rc.returncode, 1)

    def test_a_stale_marker_does_not_fire(self):
        # the marker must appear AFTER the waiter starts (a truncated log resets the baseline)
        self.assertIn('BASE=$( [ -f "$PREV" ] && wc -l < "$PREV" || echo 0 )', B)
        self.assertIn('tail -n +$((BASE+1)) "$PREV" | grep -qE "$PAT"', B)
        self.assertIn('[ "$N" -lt "$BASE" ] && BASE=0', B)
