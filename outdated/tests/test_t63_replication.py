"""T63: both headlines replicated in one session (2026-09-08).

Every headline we have is a single session. T30 banked +2,818 +/- 96 ms over always-fetch and T41 banked +2,233 +/- 95
over MTDS's Eq. 9 -- and T41's pairing check needed adjudication before it stood. The two pairs share an arm, so they
run as three arms against one control: cheaper than repeating them separately and stronger than either original, since
T30 and T41 were different sessions on different days.

The failure this file exists to prevent is subtle: a "replication" that quietly runs a different experiment. If any env
string drifts from the banked runs, the comparison is to a number that was never measured.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(REPO, "scripts", "t63_replication.sh")
B = open(S).read()
T30 = open(os.path.join(REPO, "scripts", "t30_wait_rule.sh")).read()
T41 = open(os.path.join(REPO, "scripts", "t41_mtds_rule.sh")).read()
CODE = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))


def block(text, start):
    i = text.index(start)
    return text[i:text.index("\n}\n", i)]


def env(text, name):
    return re.search(rf'^{name}="([^"]*)"', text, re.M).group(1)


class ItReplicatesRatherThanResembles(unittest.TestCase):
    """The env strings must match the banked runs character for character, or this is a new experiment."""

    def test_the_mtds_arm_is_T41s_exactly(self):
        self.assertEqual(env(B, "MTDS_ENV"), env(T41, "MTDS_ENV"))

    def test_the_wait_arm_is_T30s_and_T41s_exactly(self):
        self.assertEqual(env(B, "WAIT_ENV"), env(T30, "WAIT_ENV"))
        self.assertEqual(env(B, "WAIT_ENV"), env(T41, "WAIT_ENV"))

    def test_no_new_gate_variable_sneaks_in(self):
        """T58 added RLKV_MTDS_BW_MODE; a replication must not pick it up by being edited nearby."""
        for name in ("MTDS_ENV", "WAIT_ENV"):
            self.assertNotIn("RLKV_MTDS_BW_MODE", env(B, name))
            self.assertNotIn("RLKV_WAIT_BACKLOG_ALPHA", env(B, name), "the swept coefficient is T56's, not a replication's")


class Arms(unittest.TestCase):
    def test_two_arms_matching_T41s_structure(self):
        """Cut to two on 09-08: T56 replicated the T30 half for free (+2,794 against T30's +2,818, 24 ms apart), so what
        remains unreplicated is T41's pair -- and this is T41's structure exactly."""
        runs = re.findall(r'^run_guarded\s+"\$(\w+)"\s+(\w+)\s+(\S+)\s+"\$(\w+)"', B, re.M)
        self.assertEqual([r[0] for r in runs], ["MTDS", "WAIT"])
        self.assertEqual([r[1] for r in runs], ["first", "second"])
        self.assertEqual(runs[1][2], '"$MTDS"', "ours is guarded against their arm, as in T41")
        t41 = re.findall(r'^run_guarded\s+"\$(\w+)"\s+(\w+)', T41, re.M)
        self.assertEqual([r[0] for r in runs], [r[0] for r in t41], "same arms, same order as the run being repeated")

    def test_machinery_is_the_banked_runners_verbatim(self):
        for fn in ("run_arm() {", "run_guarded() {"):
            self.assertEqual(block(B, fn), block(T41, fn), fn)

    def test_its_own_log_lock_and_markers(self):
        self.assertIn("LOG=logs/t63_replication_${SUFFIX}_chain.log", B)
        self.assertIn("LOCK=logs/.t63_replication_${SUFFIX}.lock", B)
        self.assertIn("=== T63 COMPLETE", B)
        self.assertIn("ARM_FAILED t63_replication", B)
        self.assertNotIn("t41_mtds_rule", CODE)

    def test_no_self_matching_literals(self):
        for lit in ("vllm serve", "bench_client"):
            for line in CODE.splitlines():
                if "pgrep" in line or "pkill" in line:
                    self.assertNotIn(lit, line, line)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", S]).returncode, 0)


class VerifyAndRegistration(unittest.TestCase):
    def test_each_arm_is_checked_for_the_ABSENCE_of_the_others_banner(self):
        body = block(B, "verify_arms() {")
        self.assertIn('[ "${MW:-0}" = 0 ]', body)
        self.assertIn('[ "${WM:-0}" = 0 ]', body)

    def test_the_mtds_arm_must_be_NOMINAL_not_T58s_measured_variant(self):
        """T58 added RLKV_MTDS_BW_MODE and merges into main before this runs. A replication that picked it up would
        compare against a number nobody measured."""
        body = block(B, "verify_arms() {")
        self.assertIn("MTDS BANDWIDTH = MEASURED", body)
        self.assertIn('[ "${MMEAS:-0}" = 0 ]', body, "the measured banner must be ABSENT in a replication")

    def test_the_banked_values_are_written_into_the_analysis(self):
        py = B[B.index("<<'PY'\n") + 6:B.index("\nPY\n")]
        self.assertIn("2233.0", py, "T41's banked value must be in the script, not recalled at reading time")
        self.assertIn("+2,794", py, "T56's free replication of the T30 half is recorded where the reader sees it")
        for k in ("REPRODUCES", "SESSION-DEPENDENT", "two-session mean", "spread"):
            self.assertIn(k, py, k)

    def test_registration_precedes_the_arms_and_names_every_outcome(self):
        self.assertLess(B.index("PRE-REGISTERED 2026-09-08"), B.index('run_guarded "$MTDS"'))
        for k in ("within 500 ms", "more than 1,000 ms", "SESSION-DEPENDENT", "NO NEW CODE RUNS", "CUT TO TWO ARMS"):
            self.assertIn(k, B, k)


if __name__ == "__main__":
    unittest.main()
