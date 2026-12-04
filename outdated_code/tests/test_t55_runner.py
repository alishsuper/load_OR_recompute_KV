"""scripts/t55_priced_admission.sh: the arm that closes risk 20 (2026-09-10).

C11 states a priced criterion and the code ships a touch counter. This runner puts them side by side on Qwen,
in one session, differing by exactly one variable. These tests pin the things that have actually gone wrong in
this project's runners: a treatment that never engaged, an A/A pair wearing a treatment's name, machinery that
drifted from the runner it was copied from, and a marker no waiter can see.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(REPO, "scripts", "t55_priced_admission.sh")
T37B = os.path.join(REPO, "scripts", "t37b_counterfactual.sh")
B = open(S, encoding="utf-8").read()


def block(text, start):
    i = text.index(start)
    return text[i:text.index("\n}\n", i) + 3]


class Machinery(unittest.TestCase):
    def test_it_parses(self):
        self.assertEqual(subprocess.run(["bash", "-n", S]).returncode, 0)

    def test_run_arm_and_guards_are_t37b_verbatim(self):
        """The guards, the ENOSPC clear and the effect gate are proven; a copy that drifts is a new bug."""
        other = open(T37B, encoding="utf-8").read()
        for fn in ("run_arm() {", "run_guarded() {", "hard_teardown() {"):
            self.assertEqual(block(B, fn), block(other, fn), fn)


class TheTreatmentIsExactlyOneVariable(unittest.TestCase):
    def test_both_arms_enter_the_same_admission_path(self):
        """Both carry ADMIT_SEEN=2, so the only difference is WHICH criterion decides."""
        cenv = re.search(r'^COUNT_ENV="([^"]*)"', B, re.M).group(1)
        penv = re.search(r'^PRICED_ENV="([^"]*)"', B, re.M).group(1)
        self.assertIn("RLKV_STORE_ADMIT_SEEN=2", cenv)
        self.assertIn("RLKV_STORE_ADMIT_SEEN=2", penv)
        self.assertNotIn("RLKV_STORE_ADMIT_PRICE", cenv, "the control must not carry the treatment")
        self.assertIn("RLKV_STORE_ADMIT_PRICE=1", penv)

    def test_the_treatment_adds_exactly_one_variable(self):
        cenv = set(re.search(r'^COUNT_ENV="([^"]*)"', B, re.M).group(1).split())
        penv = set(re.search(r'^PRICED_ENV="([^"]*)"', B, re.M).group(1).split())
        self.assertEqual(penv - cenv, {"RLKV_STORE_ADMIT_PRICE=1"},
                         f"the arms differ by more than the price: {penv - cenv}")
        self.assertEqual(cenv - penv, set(), "the control carries something the treatment does not")

    def test_the_control_runs_first_and_the_treatment_is_guarded_against_it(self):
        """A substrate drift between the arms must abort the treatment, not be read as the price's effect."""
        i = B.index('run_guarded "$COUNT"')
        j = B.index('run_guarded "$PRICED"')
        self.assertLess(i, j, "the control must run first")
        self.assertRegex(B[j:j + 120], r'run_guarded "\$PRICED" second "\$COUNT"')


class TheArmCannotPassWithoutEngaging(unittest.TestCase):
    def test_the_verify_requires_the_price_to_have_been_evaluated(self):
        v = block(B, "verify_price() {")
        for counter in ("admit_price_decisions", "admit_price_buckets", "admit_price_theta_milli",
                        "admit_price_agree", "admit_price_disagree", "admit_price_cold"):
            self.assertIn(counter, v, f"{counter} is not checked, so a constant could pass as a price")

    def test_the_registered_ten_percent_disagreement_is_enforced(self):
        v = block(B, "verify_price() {")
        self.assertRegex(v, r"s\s*>=\s*10\.0", "the 10% disagreement gate is not enforced in the verify")
        self.assertIn("INCONCLUSIVE", B, "the analysis must be able to report INCONCLUSIVE")

    def test_the_control_must_not_carry_the_priced_banner(self):
        """If the PRICED banner shows up in the control, the arms are the same and the pair is void."""
        v = block(B, "verify_price() {")
        self.assertRegex(v, r'\[ "\$\{CB:-0\}" = 0 \]', "nothing checks that the control lacks the treatment")

    def test_the_effect_gate_runs_before_the_analysis(self):
        self.assertIn("effect_gate.py", B)
        self.assertLess(B.index("effect_gate.py"), B.index("verify_price"),
                        "the gate must abort a dead arm at minute five, not after the analysis")


class MarkersAndPaths(unittest.TestCase):
    def test_it_ends_in_a_terminal_marker_on_both_paths(self):
        self.assertIn("=== T55 COMPLETE", B)
        self.assertIn("=== T55 FAILED", B)

    def test_the_marker_matches_what_a_waiter_would_grep(self):
        import re as _re
        pat = _re.compile(r"=== T55 (COMPLETE|FAILED)")
        for line in ("=== T55 COMPLETE (priced admission qwen: a/b) ===",
                     "=== T55 FAILED (qwen): an arm did not bank ==="):
            self.assertTrue(pat.search(line), line)

    def test_log_and_lock_are_per_suffix(self):
        """A re-run must never overwrite a banked run's log, nor collide with a live one's lock."""
        self.assertIn("LOCK=logs/.t55_priced_admission${SFX}.lock", B)
        self.assertIn("LOG=logs/t55_priced_admission${SFX}_chain.log", B)
        self.assertIn('SFX="_${MODEL}_${SUFFIX}"', B)

    def test_it_defaults_to_qwen_because_the_criterion_is_degenerate_on_llama(self):
        self.assertIn("MODEL=${1:-qwen}", B)
        self.assertIn("hiloc4800/requests.jsonl", B)
        self.assertIn("Qwen/Qwen2.5-7B-Instruct", B)

    def test_the_tier_is_identified_by_serial_not_by_device_name(self):
        """The 09-08 reboot swapped nvme names; five places believed the old ones."""
        self.assertIn("tier_ident.sh", B)
        self.assertNotIn("nvme1n1", B.split("MODEL=${1:-qwen}", 1)[1])


if __name__ == "__main__":
    unittest.main()
