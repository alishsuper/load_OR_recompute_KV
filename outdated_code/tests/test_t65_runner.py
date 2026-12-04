"""T65's runner: the live RL arm (2026-09-09).

Four learner arms have already lost -- T26 (-208 ms), T38 (-176 with a corrected reward), T24's hybrid, T64 (-7 even
with congestion and history in the state). The failure that would waste a fifth is not a wrong policy: it is an arm
that runs the BASELINE under the treatment's name. So the checks here are about the two arms genuinely differing,
and about the runner refusing rather than degrading when the policy is missing.
"""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = os.path.join(REPO, "scripts", "t65_live_rl.sh")
with open(RUN, errors="ignore") as fh:
    B = fh.read()
CODE = [l for l in B.splitlines() if l.strip() and not l.lstrip().startswith("#")]


class TheTwoArms(unittest.TestCase):
    def test_the_rule_arm_is_the_shipped_rule_and_nothing_else(self):
        env = [l for l in CODE if l.startswith("RULE_ENV=")][0]
        self.assertIn("RLKV_STORE_ADMIT_SEEN=2", env)
        self.assertNotIn("RLKV_STORE_ADMIT_POLICY", env, "the reference must not carry the treatment")

    def test_the_policy_arm_adds_exactly_the_admitter(self):
        r = [l for l in CODE if l.startswith("RULE_ENV=")][0].split('"')[1]
        p = [l for l in CODE if l.startswith("POL_ENV=")][0].split('"')[1]
        diff = set(p.split()) ^ set(r.split())
        self.assertEqual(len(diff), 1, f"exactly one variable may move, got {diff}")
        self.assertTrue(next(iter(diff)).startswith("RLKV_STORE_ADMIT_POLICY="))

    def test_the_rule_arm_runs_first_and_is_the_reference(self):
        runs = re.findall(r'^run_guarded\s+"\$(\w+)"\s+(\w+)\s+(\S+)', "\n".join(CODE), re.M)
        self.assertEqual([r[0] for r in runs], ["RULE", "POL"])
        self.assertEqual(runs[0][1], "first")
        self.assertEqual((runs[1][1], runs[1][2]), ("second", '"$RULE"'))


class ItRefusesRatherThanDegrades(unittest.TestCase):
    def test_a_missing_policy_aborts_before_any_engine(self):
        self.assertIn("no learned policy to run", B)
        self.assertLess(B.index('[ -s "$POLICY" ]'), B.index('run_guarded "$RULE"'),
                        "the policy check must precede the first arm, not follow it")

    def test_an_aa_pair_fails_the_verify(self):
        """If the policy stores within 2% of the rule the arms cannot discriminate, whatever the TTFT says."""
        self.assertIn("A/A WARNING", B)
        self.assertIn("0.02*a", B)

    def test_the_admitter_banner_must_be_absent_from_the_reference_arm(self):
        self.assertRegex(B, r'\[ "\$\{RA:-0\}" = 0 \]')
        self.assertRegex(B, r'\[ "\$\{PB:-0\}" -gt 0 \]')

    def test_all_store_or_all_decline_fails_in_either_arm(self):
        for v in ("RS", "RD", "PS", "PD"):
            self.assertRegex(B, r'\[ "\$\{%s:-0\}" -gt 0 \]' % v)


class ThePreRegistration(unittest.TestCase):
    def test_both_outcomes_are_written_down_before_the_run(self):
        self.assertIn("PASSES if the learner beats the rule by > 100 ms at t > 3", B)
        self.assertIn("FAILS  if it loses by > 100 ms at t < -3", B)
        self.assertLess(B.index("PRE-REGISTERED"), B.index("run_guarded"))

    def test_the_negative_is_named_as_a_result_not_a_disappointment(self):
        self.assertIn("proof the advisor asked for", B)

    def test_the_verdict_is_guarded_by_the_pairing(self):
        self.assertIn("verdict_guard.py", B, "a verdict whose pair failed must be withheld, as T56's was not")
        self.assertIn("check_pairing.py", B)

    def test_it_uses_the_registered_margin_as_the_exit_condition(self):
        self.assertIn("--expect-min 100", B)


if __name__ == "__main__":
    unittest.main()
