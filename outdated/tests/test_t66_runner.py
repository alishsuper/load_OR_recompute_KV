"""T66 stage B's runner and launcher (2026-09-09).

Stage B is a DATA-COLLECTION arm: it produces the log stage C evaluates off-policy. That makes its failure mode
unusually quiet -- an arm that runs the shipped rule deterministically looks completely healthy, banks normally, and
hands stage C a log in which every counterfactual weight is undefined. T58's measured arm passed its own eye twice
over two nights in exactly that way, so the checks here are about REACHABILITY of the treatment, not its effect.
"""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = os.path.join(REPO, "scripts", "t66_write_rl.sh")
LAUNCH = os.path.join(REPO, "scripts", "t66_launch.sh")
with open(RUN, errors="ignore") as fh:
    B = fh.read()
with open(LAUNCH, errors="ignore") as fh:
    L = fh.read()
CODE = [l for l in B.splitlines() if l.strip() and not l.lstrip().startswith("#")]


class TheArm(unittest.TestCase):
    def test_it_runs_the_shipped_admission_rule_with_the_flip_on_top(self):
        env = [l for l in CODE if l.startswith("FLIP_ENV=")][0]
        self.assertIn("RLKV_STORE_ADMIT_SEEN=2", env, "the flip must sit on the rule T21 and T36 actually ran")
        self.assertIn("RLKV_STORE_ADMIT_FLIP_FRAC=${FLIP_FRAC:-0.20}", env)
        self.assertIn("RLKV_STORE_ADMIT_FLIP_SEED=66", env, "seeded, or the flipped set cannot be reconstructed")
        self.assertIn("RLKV_STORE_ADMIT_LOG=$DECLOG", env)

    def test_it_carries_no_fetch_side_treatment(self):
        """The write side is the subject. A wait-mode variable here would confound the two decisions."""
        env = [l for l in CODE if l.startswith("FLIP_ENV=")][0]
        for bad in ("RLKV_FETCH_GATE_MODE", "RLKV_WAIT_FLIP_FRAC", "RLKV_WAIT_DECISION_LOG"):
            self.assertNotIn(bad, env)

    def test_it_is_llama_only_to_match_the_trace_stage_a_priced(self):
        self.assertIn("registered for llama only", B)

    def test_the_log_is_cleared_before_the_arm(self):
        self.assertRegex(B, r'rm -f "\$DECLOG"')


class VerifyByEffect(unittest.TestCase):
    def test_it_requires_all_three_banners(self):
        for banner in ("STORE ADMISSION ACTIVE",
                       "STORE ADMISSION RANDOMISED COUNTERFACTUAL ACTIVE",
                       "STORE ADMISSION DECISION LOG"):
            self.assertIn(banner, B, f"a missing {banner!r} check lets a deterministic arm pass")

    def test_an_all_store_or_all_decline_arm_fails(self):
        self.assertRegex(B, r'\[ "\$\{STO:-0\}" -gt 0 \]')
        self.assertRegex(B, r'\[ "\$\{DEC:-0\}" -gt 0 \]')

    def test_a_log_with_no_flips_fails(self):
        self.assertRegex(B, r'\[ "\$\{FLP:-0\}" -gt 0 \]')
        self.assertRegex(B, r'\[ "\$\{NFLIP:-0\}" -ge 200 \]')

    def test_a_thin_log_fails(self):
        self.assertRegex(B, r'\[ "\$\{NROWS:-0\}" -ge 1000 \]')


class ThePreRegistration(unittest.TestCase):
    def test_the_bar_is_usability_not_an_effect(self):
        self.assertIn("DATA-COLLECTION arm", B)
        self.assertIn("CANNOT pass or fail the RL question", B)

    def test_it_registers_before_the_arm(self):
        self.assertLess(B.index("PRE-REGISTERED"), B.index("run_guarded"))

    def test_failure_says_re_run_rather_than_reinterpret(self):
        self.assertIn("re-run with FLIP_FRAC=0.30 rather than reinterpreted", B)


class TheLauncherProvesTheTreatmentIsReachable(unittest.TestCase):
    """The check that would have saved T58's measured arm two nights."""

    def test_it_merges_the_branch_first(self):
        self.assertIn("git merge --no-edit --no-verify t66", L)
        self.assertIn("git merge --abort", L, "a failed merge must not leave a half-merged tree")

    def test_it_asserts_the_merged_tree_actually_reads_the_variables(self):
        self.assertIn("does not read RLKV_STORE_ADMIT_FLIP_FRAC", L)
        self.assertIn("does not read RLKV_STORE_ADMIT_LOG", L)
        self.assertLess(L.index("admit_flip_frac"), L.index("exec bash scripts/t66_write_rl.sh"),
                        "the reachability check must precede the launch")

    def test_it_refuses_while_any_engine_or_runner_is_alive(self):
        self.assertIn("vll[m] serv[e]", L, "a bare literal would match this very script")
        self.assertIn("would void its pair", L)

    def test_it_refuses_on_a_red_merged_tree(self):
        self.assertIn("tests are red; no engine started", L)

    def test_it_names_why_a_deterministic_log_is_the_danger(self):
        self.assertIn("deterministic", L)


if __name__ == "__main__":
    unittest.main()
