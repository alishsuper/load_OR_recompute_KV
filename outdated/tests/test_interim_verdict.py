"""A long session must answer before it ends (2026-09-07 23:15).

T56 sweeps one coefficient across four arms, ~10 hours. The effect gate already fires at request 300 of each arm, but it
only sees mechanism; a paired NUMBER is what says whether the reference arm is the shipped rule at all. This covers
tools/interim_verdict.py: its sign convention (which must equal the runners' final V()), its floor assertion and its
exit codes, plus the wiring that makes T56 stop at the five-hour mark instead of the ten-hour mark.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "tools", "interim_verdict.py")


def write_arm(d, name, ttfts, start=0):
    """ttfts in SECONDS, one row per request index."""
    rows = [{"index": start + i, "ttft": v} for i, v in enumerate(ttfts)]
    with open(os.path.join(d, f"{name}.json"), "w") as fh:
        json.dump({"results": rows}, fh)


def run(d, *args):
    r = subprocess.run([sys.executable, TOOL, *args, "--dir", d], cwd=REPO, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


class Arithmetic(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_positive_means_the_arm_is_faster_than_the_reference(self):
        """The convention is delta = ref - arm, identical to the runners' V(); a sign flip here would read a win as a loss."""
        write_arm(self.d, "arm", [6.0] * 50)
        write_arm(self.d, "ref", [8.0] * 50)
        rc, out = run(self.d, "arm", "ref")
        self.assertEqual(rc, 0, out)
        self.assertIn("+2000", out.replace(" ", ""))
        rc, out = run(self.d, "ref", "arm")
        self.assertIn("-2000", out.replace(" ", ""))

    def test_it_pairs_on_shared_indices_only(self):
        write_arm(self.d, "arm", [6.0] * 50, start=0)
        write_arm(self.d, "ref", [8.0] * 50, start=25)          # 25 indices in common
        rc, out = run(self.d, "arm", "ref")
        self.assertEqual(rc, 0, out)
        self.assertIn("n=25", out)

    def test_errored_and_null_rows_are_dropped(self):
        with open(os.path.join(self.d, "arm.json"), "w") as fh:
            json.dump({"results": [{"index": 0, "ttft": 6.0}, {"index": 1, "ttft": None},
                                   {"index": 2, "ttft": 6.0, "error": "boom"}, {"index": 3, "ttft": 6.0}]}, fh)
        write_arm(self.d, "ref", [8.0] * 4)
        rc, out = run(self.d, "arm", "ref")
        self.assertEqual(rc, 0, out)
        self.assertIn("n=2", out)

    def test_a_standard_error_and_t_are_reported(self):
        write_arm(self.d, "arm", [6.0 + 0.001 * (i % 7) for i in range(200)])
        write_arm(self.d, "ref", [8.0 + 0.001 * (i % 5) for i in range(200)])
        rc, out = run(self.d, "arm", "ref")
        self.assertEqual(rc, 0, out)
        self.assertIn("+/-", out)
        self.assertRegex(out, r"t=\s*\+\d+")


class Floor(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        write_arm(self.d, "ref", [8.0] * 60)

    def test_a_value_above_the_floor_passes(self):
        write_arm(self.d, "arm", [6.0] * 60)                    # +2,000 ms
        rc, out = run(self.d, "arm", "ref", "--expect-min", "500")
        self.assertEqual(rc, 0, out)
        self.assertIn("OK", out)

    def test_an_inert_rule_is_caught_by_the_floor_and_exits_three(self):
        """The failure this exists for: the coefficient never reached the engine, so the arm ties its reference."""
        write_arm(self.d, "arm", [8.0] * 60)
        rc, out = run(self.d, "arm", "ref", "--expect-min", "500")
        self.assertEqual(rc, 3, out)
        self.assertIn("EXPECTATION MISSED", out)

    def test_without_a_floor_nothing_is_asserted(self):
        write_arm(self.d, "arm", [9.0] * 60)                    # the arm is SLOWER; still exit 0, it is a report
        rc, out = run(self.d, "arm", "ref")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("EXPECTATION MISSED", out)


class Unavailable(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_a_missing_arm_is_exit_four_not_a_crash_and_not_a_floor_failure(self):
        write_arm(self.d, "ref", [8.0] * 10)
        rc, out = run(self.d, "nope", "ref", "--expect-min", "500")
        self.assertEqual(rc, 4, out)
        self.assertIn("cannot compute", out)

    def test_non_overlapping_arms_are_exit_four(self):
        write_arm(self.d, "arm", [6.0] * 10, start=0)
        write_arm(self.d, "ref", [8.0] * 10, start=500)
        rc, out = run(self.d, "arm", "ref")
        self.assertEqual(rc, 4, out)


class RunningFile(unittest.TestCase):
    def test_the_markdown_file_gets_a_header_once_and_one_line_per_call(self):
        d = tempfile.mkdtemp()
        write_arm(d, "arm", [6.0] * 20); write_arm(d, "ref", [8.0] * 20)
        out_file = os.path.join(d, "INTERIM.md")
        for _ in range(2):
            rc, out = run(d, "arm", "ref", "--label", "first pair", "--out", out_file, "--stamp", "09-08 04:00")
            self.assertEqual(rc, 0, out)
        body = open(out_file).read()
        self.assertEqual(body.count("# interim verdicts"), 1)
        self.assertEqual(body.count("first pair"), 2)
        self.assertIn("09-08 04:00", body)


class T56Wiring(unittest.TestCase):
    B = open(os.path.join(REPO, "scripts", "t56_backlog_alpha.sh")).read()

    def test_every_rule_arm_is_priced_the_moment_it_banks(self):
        i_a10 = self.B.index('run_guarded "$A10"')
        i_a05 = self.B.index('run_guarded "$A05"')
        i_a00 = self.B.index('run_guarded "$A00"')
        self.assertLess(i_a10, self.B.index('interim "$A10"'))
        self.assertLess(self.B.index('interim "$A10"'), i_a05, "the session check runs BEFORE the swept arms are spent")
        self.assertLess(i_a05, self.B.index('interim "$A05"'))
        self.assertLess(i_a00, self.B.index('interim "$A00"'))

    def test_the_session_check_carries_a_floor_and_the_sweep_lines_do_not(self):
        self.assertIn('interim "$A10" "$KEEP" "the shipped rule vs always-fetch" 500', self.B)
        for a in ("A05", "A00"):
            line = [l for l in self.B.splitlines() if l.startswith(f'interim "${a}"')][0]
            self.assertIn('"$A10"', line, "a swept arm is priced against the shipped rule, not the control")
            self.assertNotIn("500", line, "only the session check asserts; the sweep's own answer is pre-registered")

    def test_exit_three_stops_the_session_with_a_marker_and_an_alert(self):
        body = self.B[self.B.index("interim() {"):self.B.index("\n}\n", self.B.index("interim() {"))]
        self.assertIn('if [ "$RC" = 3 ]; then', body)
        self.assertIn("=== T56 FAILED", body)
        self.assertIn("ARM_FAILED t56_backlog_alpha", body)
        self.assertIn("exit 1", body)
        self.assertIn('[ "$RC" = 4 ]', body, "an uncomputable pair is a note, never an abort")
        self.assertIn("logs/T56_INTERIM.md", body)

    def test_the_launcher_runs_this_test_before_starting_an_engine(self):
        """The launcher lives on main (chain_next launches it from there) and merges this branch first, so on the merged
        tree -- the only tree that ever starts the engine -- this assertion is live. In the side worktree it is absent."""
        path = os.path.join(REPO, "scripts", "t56_launch.sh")
        if not os.path.exists(path):
            self.skipTest("t56_launch.sh lives on main; it arrives here at merge time")
        self.assertIn("tests.test_interim_verdict", open(path).read())


if __name__ == "__main__":
    unittest.main()
