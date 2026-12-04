"""A verdict must not outlive its pairing (2026-09-09).

At 03:28 the T56 runner printed `V(alpha 0.0) ... -892 +/- 55 ... t=-16.2` and then `VERDICT: FAIL CONDITION MET`,
and thirty lines later its own check_pairing reported PAIRING FAIL on four counts. Every guard fired; none of them
stopped the number being stated as a result. These tests use that exact pair as the fixture, because a number
printed as a result is a number that gets quoted into a deck.
"""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import verdict_guard as vg  # noqa: E402

TOOL = os.path.join(REPO, "tools", "verdict_guard.py")
LINE = "INTERIM V(alpha 0.0) vs the shipped rule   -892 +/- 55  ms  t=-16.2  n=4800"


def fake(verdict, checks):
    return lambda a, b, *args, **kw: {"verdict": verdict, "checks": checks}


class AFailedPairWithholdsItsVerdict(unittest.TestCase):
    def test_the_number_does_not_appear_when_the_pair_failed(self):
        code, text = vg.guard("a", "b", LINE, fake("FAIL", {
            "age_gap": {"level": "FAIL", "msg": "arms banked 14.8 h apart (limit 12 h)"},
            "substrate": {"level": "PASS", "msg": "1.00x"}}))
        self.assertEqual(code, 2)
        self.assertIn("VERDICT WITHHELD", text)
        self.assertIn("14.8 h apart", text, "it must say WHY, not merely refuse")

    def test_every_failed_check_is_named(self):
        code, text = vg.guard("a", "b", LINE, fake("FAIL", {
            "age_gap": {"level": "FAIL", "msg": "14.8 h apart"},
            "code_version": {"level": "FAIL", "msg": "bounded_fs_tier.py"},
            "system_events": {"level": "FAIL", "msg": "straddles a reboot"},
            "substrate": {"level": "FAIL", "msg": "2.02x"}}))
        self.assertEqual(code, 2)
        for expected in ("age_gap", "code_version", "system_events", "substrate"):
            self.assertIn(expected, text)

    def test_it_points_at_the_fix_not_at_reinterpreting_the_delta(self):
        _, text = vg.guard("a", "b", LINE, fake("FAIL", {"age_gap": {"level": "FAIL", "msg": "x"}}))
        self.assertIn("SAME session", text)


class ASoundPairStillReportsNormally(unittest.TestCase):
    def test_an_all_pass_pair_prints_the_line_unchanged(self):
        code, text = vg.guard("a", "b", LINE, fake("PASS", {"age_gap": {"level": "PASS", "msg": "2.5 h apart"}}))
        self.assertEqual(code, 0)
        self.assertEqual(text, LINE, "a clean pair must be reported verbatim, with nothing added")

    def test_a_warn_is_a_caveat_not_a_disqualification(self):
        """WARN must not suppress: T56's valid alpha-0.5 pair carried a traversal WARN and is a real result."""
        code, text = vg.guard("a", "b", LINE, fake("WARN", {
            "traversal": {"level": "WARN", "msg": "15.7min"},
            "age_gap": {"level": "PASS", "msg": "2.5 h"}}))
        self.assertEqual(code, 0)
        self.assertIn("-892", text, "the number still stands under a WARN")
        self.assertIn("traversal", text, "but the caveat travels with it")

    def test_a_guard_that_cannot_check_does_not_swallow_the_verdict(self):
        def boom(*a, **k):
            raise RuntimeError("no such arm")
        code, text = vg.guard("a", "b", LINE, boom)
        self.assertEqual(code, 0, "a guard that dies must not take the runner's whole report with it")
        self.assertIn("-892", text)
        self.assertIn("provisional", text)


class OnTheRealVoidedPair(unittest.TestCase):
    """The 09-09 arms, if they are still on disk."""

    def setUp(self):
        self.ref = os.path.join(REPO, "results/prefetch_ceiling/wait_a10_b1l.json")
        self.arm = os.path.join(REPO, "results/prefetch_ceiling/wait_a00_b1l.json")
        if not (os.path.exists(self.ref) and os.path.exists(self.arm)):
            self.skipTest("run artefacts absent")

    def test_the_cli_withholds_it_and_exits_2(self):
        p = subprocess.run([sys.executable, TOOL, "wait_a10_b1l", "wait_a00_b1l", "--line", LINE],
                           cwd=REPO, capture_output=True, text=True)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("VERDICT WITHHELD", p.stdout)
        self.assertNotIn("-892 +/- 55  ms  t=-16.2", p.stdout.split("Withheld line was:")[0],
                         "the number must not appear above the explanation, where it reads as a finding")


if __name__ == "__main__":
    unittest.main()
