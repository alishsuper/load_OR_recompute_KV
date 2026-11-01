"""T88: the third replicate of the Llama anchor, held until Sunday (2026-09-11).

T76 and T81 disagree on cpu-only -> both (+20 +/- 63 vs -291 +/- 61, non-overlapping). T88 is T81's runner under
suffix n2 -- no new runner, so nothing about the measured configuration can drift. These tests pin what the
launcher must do: hold until the target time, refuse to start beside a live engine, gate before launching, exec
the SAME runner with the new suffix, and keep its own log (the runner truncates the chain log at start).
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = os.path.join(REPO, "scripts", "t88_launch.sh")
BODY = open(L, errors="ignore").read()
RUNNER = os.path.join(REPO, "scripts", "t81_stock_anchor.sh")


class TheLauncher(unittest.TestCase):
    def test_syntax_and_executable(self):
        self.assertEqual(subprocess.run(["bash", "-n", L]).returncode, 0)
        self.assertTrue(os.access(L, os.X_OK))

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve")
        self.assertIn("V='vllm '", BODY)

    def test_it_holds_until_the_target_time_before_anything_else(self):
        # the DATE is a schedule decision and moves (it did, when the meeting moved to Mon 09-14); the HOLD is the
        # invariant, so pin the shape and not the literal.
        self.assertRegex(BODY, r'TARGET=\$\(date -d "20\d\d-\d\d-\d\d \d\d:\d\d" \+%s')
        hold = BODY.index('while [ "$(date +%s)" -lt "$TARGET" ]')
        self.assertLess(hold, BODY.index("chain_gate.sh"), "it gates before it has waited")
        self.assertLess(hold, BODY.index("bash scripts/t81_stock_anchor.sh n2"))

    def test_it_waits_for_quiet_then_gates_then_starts(self):
        quiet = BODY.index("waiting for five quiet minutes")
        gate = BODY.index("tools/chain_gate.sh")
        run = BODY.index("bash scripts/t81_stock_anchor.sh n2")
        self.assertLess(quiet, gate); self.assertLess(gate, run)
        self.assertIn("CHAIN_GATE_REFUSED", BODY)

    def test_every_path_writes_a_terminal_marker_and_it_never_execs_away(self):
        """tests/test_chain_log_paths.py's invariant: a launcher with its OWN log must not exec, because a reader
        of that log could then never tell a hold from a death."""
        self.assertNotIn("exec bash", BODY)
        markers = re.findall(r'echo "=== \S+ (?:NOT RUN|FINISHED)[^"]*"', BODY)
        self.assertGreaterEqual(len(markers), 3, markers)

    def test_the_quiet_wait_cannot_spin_forever(self):
        self.assertIn('[ "$TRIES" -gt 2160 ]', BODY)

    def test_it_runs_t81s_runner_verbatim_under_a_new_suffix(self):
        self.assertIn("bash scripts/t81_stock_anchor.sh n2", BODY)
        self.assertIn("SUFFIX=n2", BODY)
        self.assertTrue(os.path.exists(RUNNER), "the runner T88 reuses must exist")
        r = open(RUNNER, errors="ignore").read()
        self.assertIn('SUFFIX=${1:-n1}', r, "the runner must take its suffix from argv for n2 to be a distinct set")
        self.assertIn('LMP=lm_$SUFFIX', r, "the arm names must follow the suffix, or n2 would overwrite n1")

    def test_it_keeps_its_own_log_because_the_runner_truncates_the_chain_log(self):
        self.assertIn("LOG=logs/t88_launch.log", BODY)
        r = open(RUNNER, errors="ignore").read()
        self.assertIn(": > $LOG", r, "the runner truncates its chain log, which is why the launcher needs its own")


if __name__ == "__main__":
    unittest.main()
