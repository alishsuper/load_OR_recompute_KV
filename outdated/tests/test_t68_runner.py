"""scripts/t68_restricted_policy.sh: the arm stage 1 gated (2026-09-10).

Four learner arms in this project have failed, so the bar for a fifth is that the evidence says it is
different this time. Stage 1 provides that, and this runner must not be able to run WITHOUT it: the gate is
the policy file, and stage 1 refuses to write one when its questions do not pass.

These tests pin what has actually gone wrong in this project's runners: a treatment that never engaged, an
A/A pair wearing a treatment's name, machinery that drifted from the runner it was copied from, a marker no
waiter can see, and -- new here -- a policy that silently becomes a constant when the live distribution
stops matching the one it was fitted on.
"""
import json
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(REPO, "scripts", "t68_restricted_policy.sh")
T37B = os.path.join(REPO, "scripts", "t37b_counterfactual.sh")
B = open(S, encoding="utf-8").read()


def block(text, start):
    i = text.index(start)
    return text[i:text.index("\n}\n", i) + 3]


class Machinery(unittest.TestCase):
    def test_it_parses(self):
        self.assertEqual(subprocess.run(["bash", "-n", S]).returncode, 0)

    def test_run_arm_and_guards_are_t37b_verbatim(self):
        other = open(T37B, encoding="utf-8").read()
        for fn in ("run_arm() {", "run_guarded() {", "hard_teardown() {"):
            self.assertEqual(block(B, fn), block(other, fn), fn)


class StageOneIsTheGate(unittest.TestCase):
    def test_no_policy_file_means_no_arm(self):
        """The gate is enforced here, not trusted: no file, no engine, and the abort says why."""
        self.assertIn('[ -s "$POLICY" ] ||', B)
        self.assertIn("=== T68 NOT RUN", B, "a refusal must leave a terminal marker a waiter can see")
        self.assertLess(B.index('[ -s "$POLICY" ]'), B.index("waiting for 5 quiet minutes"),
                        "the gate must abort before the runner waits for, or starts, an engine")

    def test_it_really_refuses_when_the_policy_is_absent(self):
        """Exercised, not asserted: qwen has no policy because stage 1 closed its gate."""
        qpol = os.path.join(REPO, "results", "sim", "t68_policy_qwen.json")
        self.assertFalse(os.path.exists(qpol),
                         "a qwen policy exists; stage 1 should have refused to write one")
        p = subprocess.run(["bash", S, "qwen", "gtest"], cwd=REPO, capture_output=True, text=True, timeout=120)
        try:
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            log = os.path.join(REPO, "logs", "t68_restricted_policy_qwen_gtest_chain.log")
            body = open(log).read() if os.path.exists(log) else ""
            self.assertIn("NOT RUN", body)
            self.assertIn("uniformly signed", body, "the refusal should say WHY qwen cannot run this")
        finally:
            for pth in (os.path.join(REPO, "logs", "t68_restricted_policy_qwen_gtest_chain.log"),):
                if os.path.exists(pth):
                    os.remove(pth)
            lk = os.path.join(REPO, "logs", ".t68_restricted_policy_qwen_gtest.lock")
            if os.path.isdir(lk):
                os.rmdir(lk)


class TheTreatmentIsExactlyOneVariable(unittest.TestCase):
    def test_the_arms_differ_only_by_the_policy(self):
        renv = set(re.search(r'^RULE_ENV="([^"]*)"', B, re.M).group(1).split())
        penv = set(re.search(r'^POL_ENV="([^"]*)"', B, re.M).group(1).split())
        extra = {e for e in penv - renv if not e.startswith(("RLKV_WAIT_DECISION_LOG", "RLKV_TTFT_FEED"))}
        self.assertEqual(extra, {"RLKV_WAIT_POLICY=$POLICY"}, f"the arms differ by more than the policy: {extra}")

    def test_the_control_runs_first_and_the_treatment_is_guarded_against_it(self):
        i, j = B.index('run_guarded "$RULE"'), B.index('run_guarded "$POL"')
        self.assertLess(i, j, "the control must run first")
        self.assertRegex(B[j:j + 120], r'run_guarded "\$POL"\s+second "\$RULE"')

    def test_no_counterfactual_flip_in_either_arm(self):
        """T37b's flip belongs to the BOUND, not to this pair; leaving it on would add a second variable."""
        for env in ("RULE_ENV", "POL_ENV"):
            v = re.search(rf'^{env}="([^"]*)"', B, re.M).group(1)
            self.assertNotIn("RLKV_WAIT_FLIP_FRAC", v, f"{env} carries the counterfactual flip")


class ItCannotPassAsAConstant(unittest.TestCase):
    def test_the_verify_bounds_the_inverted_share(self):
        v = block(B, "verify_policy() {")
        self.assertIn("wait_policy_decisions", v)
        self.assertIn("wait_policy_inverted", v)
        self.assertRegex(v, r"s\s*>=\s*20\.0\s*&&\s*s\s*<=\s*90\.0",
                         "nothing stops a policy that inverts ~everything or ~nothing from passing")

    def test_the_control_must_not_carry_the_policy_banner(self):
        v = block(B, "verify_policy() {")
        self.assertRegex(v, r'\[ "\$\{RB:-0\}" = 0 \]', "nothing checks the control lacks the treatment")

    def test_the_analysis_attributes_the_gain_to_the_acted_buckets(self):
        """A policy that wins for some other reason has not demonstrated the bound's mechanism."""
        self.assertIn("policy_inverted", B, "the analysis cannot separate inverted from followed requests")
        self.assertIn("attribution", B)
        self.assertIn("0.60", B, "the registered 60% attribution bar is not applied")

    def test_the_effect_gate_runs_before_the_analysis(self):
        self.assertIn("effect_gate.py", B)
        self.assertLess(B.index("effect_gate.py"), B.index("verify_policy"))


class ItPreflightsItsOwnTreatment(unittest.TestCase):
    """tools/treatment_preflight.py has existed since 09-09 and no runner called it until now.

    It builds a tier from THIS arm's env, drives a real load and six real decisions, and checks the counter
    written only inside the treatment's branch -- before any engine, at no cost in writes.
    """

    def test_it_preflights_the_treatment_before_the_quiet_wait(self):
        self.assertIn("treatment_preflight.py", B, "the runner never calls the preflight")
        self.assertLess(B.index("treatment_preflight.py"), B.index("waiting for 5 quiet minutes"),
                        "the preflight must run BEFORE the quiet wait, or an unreachable treatment costs a "
                        "cool-down and an engine start before anyone finds out")

    def test_it_also_checks_the_CONTROL_does_not_carry_the_treatment(self):
        """A counter that moves for both arms identifies nothing; that is what an A/A pair looks like."""
        seg = B.split("treatment_preflight.py", 1)[1][:1600]   # long enough to reach the control's call
        self.assertIn("$RULE_ENV", seg, "only the treatment is preflighted; the control is unchecked")
        self.assertIn("&& PRE_OK=0", seg,
                      "the control's preflight must INVERT -- it passes by failing to move the counter")

    def test_a_failed_preflight_leaves_a_terminal_marker(self):
        self.assertIn("=== T68 NOT RUN: the treatment is not reachable", B)


class MarkersAndPaths(unittest.TestCase):
    def test_terminal_markers_on_every_path(self):
        for m in ("=== T68 COMPLETE", "=== T68 FAILED", "=== T68 NOT RUN"):
            self.assertIn(m, B, m)

    def test_log_and_lock_are_per_suffix(self):
        self.assertIn("LOCK=logs/.t68_restricted_policy${SFX}.lock", B)
        self.assertIn("LOG=logs/t68_restricted_policy${SFX}_chain.log", B)

    def test_it_defaults_to_llama_because_qwens_headroom_is_a_constant(self):
        self.assertIn("MODEL=${1:-llama}", B)
        self.assertIn("hiloc4800L/requests.jsonl", B)

    def test_the_registered_null_is_stated_as_a_result(self):
        """The likeliest outcome must not read as a failure in the log a tired person skims at 2 a.m."""
        self.assertIn("REGISTERED NULL", B)
        self.assertIn("not a failure", B)


if __name__ == "__main__":
    unittest.main()
