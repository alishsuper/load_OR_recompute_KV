"""T62: store admission ALONE on LMCache -- the arm T54 was missing (2026-09-09).

T54 compared rule vs rule+admission, so BOTH arms carried our wait rule. It therefore cannot separate "admission
helps" from "admission helps THE RULE", and its most interesting output -- the fetch rule's deferral collapsing from
478 of 529 to 9 of 623 while reads rose 715 -> 8,784 GB -- had to be filed as an observation rather than a claim.

This runner removes the rule from BOTH arms so admission moves alone, and prices it against an UNMODIFIED baseline,
which is the quotable form of C11's endurance claim. The defining property is therefore an ABSENCE: if a wait banner
appears in either arm, the pair is T54's and answers a different question.
"""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(REPO, "scripts", "t62_admission_alone.sh")
with open(RUNNER, errors="ignore") as fh:
    B = fh.read()
CODE = [l for l in B.splitlines() if l.strip() and not l.lstrip().startswith("#")]


class TheTreatmentIsAdmissionAlone(unittest.TestCase):
    def test_two_arms_a_baseline_and_admission_only(self):
        """09-09: the baseline used to carry NOTHING, and the first attempt failed with offers=0 stored=0. Admission
        lives inside the hook, and sitecustomize installs the hook only when RLKV_LMCACHE_GATE_BYTES is set -- so an
        arm with no gate bytes reads ADMIT_MIN_TOUCH in a module that never loaded. Both arms now carry an INERT
        1 TB cap: enough to install the hook, never enough to decline anything, and identical on both sides so it
        stays out of the comparison."""
        runs = re.findall(r'^lm_run\s+\$\{LMP\}_(\w+)\s+(\d)\s+"([^"]*)"', "\n".join(CODE), re.M)
        self.assertEqual([r[0] for r in runs], ["plain", "admit"], runs)
        self.assertIn("$INERT_GATE", runs[0][2], "the baseline needs the hook installed, or admission cannot exist")
        self.assertIn("$INERT_GATE", runs[1][2])
        self.assertIn("RLKV_LMCACHE_ADMIT_MIN_TOUCH=2", runs[1][2])
        self.assertEqual([r[1] for r in runs], ["1", "1"], "both arms need the disk tier on")

    def test_the_installing_cap_is_far_too_large_to_ever_bind(self):
        """congested = _inflight_bytes > cap. At 1 TB that is never true, so the gate is present and inert."""
        cap = re.search(r'INERT_GATE="RLKV_LMCACHE_GATE_BYTES=(\d+)"', B)
        self.assertIsNotNone(cap, "the inert cap must be declared once and shared by both arms")
        self.assertGreaterEqual(int(cap.group(1)), 10 ** 12)

    def test_the_verify_proves_the_gate_never_declined(self):
        self.assertIn("gate_deferred", B)
        self.assertRegex(B, r'\[ "\$\{GP:-0\}" = 0 \]')
        self.assertRegex(B, r'\[ "\$\{GA:-0\}" = 0 \]')

    def test_neither_arm_carries_the_wait_rule(self):
        """The defining property, and the one that separates this from T54."""
        for _tag, _disk, env in re.findall(r'^lm_run\s+\$\{LMP\}_(\w+)\s+(\d)\s+"([^"]*)"', "\n".join(CODE), re.M):
            self.assertNotIn("RLKV_LMCACHE_GATE_MODE", env, "the wait rule must be absent from BOTH arms")

    def test_the_only_difference_between_the_arms_is_admission(self):
        runs = re.findall(r'^lm_run\s+\$\{LMP\}_\w+\s+\d\s+"([^"]*)"', "\n".join(CODE), re.M)
        a = set(runs[0].split()) ^ set(runs[1].split())
        self.assertEqual(a, {"RLKV_LMCACHE_ADMIT_MIN_TOUCH=2"},
                         f"exactly one variable may move (the inert gate is on BOTH sides), got {a}")


class VerifyByEffect(unittest.TestCase):
    def test_it_fails_the_run_if_a_wait_banner_appears(self):
        self.assertIn("LMCACHE WAIT RULE ACTIVE", B)
        self.assertRegex(B, r'\[ "\$\{WP:-0\}" = 0 \]', "the plain arm must be asserted free of the wait rule")
        self.assertRegex(B, r'\[ "\$\{WA:-0\}" = 0 \]', "the admit arm must be asserted free of the wait rule")

    def test_it_requires_the_admission_banner_only_in_the_admit_arm(self):
        self.assertRegex(B, r'\[ "\$\{AB:-0\}" -gt 0 \]')
        self.assertRegex(B, r'\[ "\$\{RA:-0\}" = 0 \]')

    def test_all_decline_or_all_admit_is_not_a_policy(self):
        self.assertRegex(B, r'\[ "\$\{DEC:-0\}" -gt 0 \]')
        self.assertRegex(B, r'\[ "\$\{STO:-0\}" -gt 0 \]')


class ThePreRegistration(unittest.TestCase):
    def test_the_criterion_is_reads_and_writes_not_ttft(self):
        self.assertIn("reads rise > 2x", B)
        self.assertIn("reads rise < 1.2x", B)
        self.assertIn("rratio", B, "the read ratio must actually be computed, not just described")
        self.assertIn("wshare", B)

    def test_ttft_is_reported_but_explicitly_not_the_bar(self):
        self.assertIn("NOT the criterion", B)

    def test_the_registration_precedes_any_arm(self):
        self.assertLess(B.index("PRE-REGISTERED"), B.index("lm_run"),
                        "a bar written after the arms is not a pre-registration")

    def test_a_missing_device_reads_file_is_inconclusive_not_a_pass(self):
        self.assertIn("INCONCLUSIVE -- device_reads missing", B)


class TheRunnerKeepsTheHouseRules(unittest.TestCase):
    def test_it_never_spells_the_engines_two_word_name(self):
        """The split-literal convention: a runner containing it reads as an engine to every pgrep on this box."""
        for i, line in enumerate(CODE, 1):
            self.assertNotIn("vllm serve", line, f"line {i} spells the engine's name")

    def test_it_identifies_the_drive_rather_than_trusting_a_device_name(self):
        self.assertIn("tools/tier_ident.sh", B)
        self.assertNotIn("= /dev/nvme1n1", B)

    def test_it_guards_lmcache_capacity_before_every_engine(self):
        self.assertIn("2 * LM_DISK_GB + 50", B)

    def test_it_pins_the_hash_seed(self):
        """Every LMCache arm before 09-04 served zero hits because PYTHONHASHSEED was unset."""
        self.assertIn("PYTHONHASHSEED=0", B)

    def test_it_writes_a_completion_marker_a_chain_can_wait_on(self):
        self.assertIn("=== T62 COMPLETE", B)
        self.assertIn("=== T62 FAILED", B)

    def test_its_log_and_lock_are_per_suffix(self):
        self.assertIn("logs/t62_admission_alone${SFX}_chain.log", B)
        self.assertIn("logs/.t62_admission_alone${SFX}.lock", B)


if __name__ == "__main__":
    unittest.main()
