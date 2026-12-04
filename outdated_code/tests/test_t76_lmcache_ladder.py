"""T76's ladder: four rungs in one session, each carrying exactly its own mechanisms.

This exists because the user asked why T54 and T62 had no cpu-only arm, and the answer turned out to matter: our
two admission arms land at or below the cpu-only mean, which would mean LMCache's disk tier becomes FREE once
both our mechanisms run -- but only across sessions, where the device-touching arms drift 9-12.5% against a
margin of ~110 ms. The ladder settles it in one session.

A ladder measures nothing if its rungs are not distinct, so that is what most of these tests check: the fetch
rule must be in exactly two arms, admission in exactly one, and the controls in neither. The failure this run can
actually have is not a wrong number -- it is a rung that quietly carries a mechanism it should not, which makes
t3 ("the fetch rule alone against no disk", novelty 1's standalone result) mean something other than it says.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(REPO, "scripts", "t76_lmcache_ladder.sh")
BODY = open(R, errors="ignore").read()
SIB = open(os.path.join(REPO, "scripts", "t46_lmcache_wait.sh"), errors="ignore").read()


class Hygiene(unittest.TestCase):
    def test_syntax_and_executable(self):
        self.assertEqual(subprocess.run(["bash", "-n", R]).returncode, 0)

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve")
        self.assertNotRegex(BODY, r"bench_client\.py")
        self.assertIn("V='vllm '", BODY)

    def test_it_writes_its_own_log_and_lock_not_a_sibling_s(self):
        """Naming a sibling in a provenance COMMENT is right and required; writing to its log is the 09-08 stall."""
        self.assertIn("logs/t76_lmcache_ladder${SFX}_chain.log", BODY)
        self.assertIn("logs/.t76_lmcache_ladder${SFX}.lock", BODY)
        code = "\n".join(l for l in BODY.split("\n") if not l.lstrip().startswith("#"))
        for other in ("t46_lmcache_wait_chain.log", "t53_lmcache_qwen_chain.log", "t49_capacity"):
            self.assertNotIn(other, code, f"it would write into {other}")


class TheRungsAreDistinct(unittest.TestCase):
    def test_there_are_exactly_four_arms_in_ladder_order(self):
        runs = re.findall(r"^lm_run\s+\$\{LMP\}_(\S+)\s+(\d)\s+\"\$(\w+)\"", BODY, re.M)
        self.assertEqual([r[0] for r in runs], ["cpuonly", "disk", "disk_wait", "admit", "both"])
        self.assertEqual([r[1] for r in runs], ["0", "1", "1", "1", "1"], "the disk flag is wrong on some rung")
        self.assertEqual([r[2] for r in runs], ["CTRL_ENV", "CTRL_ENV", "WAIT_ENV", "ADMIT_ENV", "BOTH_ENV"])

    def test_the_envs_add_exactly_one_mechanism_per_rung(self):
        assigns = [l for l in BODY.split("\n")
                   if re.match(r"^(PREFILL_US|INERT_GATE|CTRL_ENV|WAIT_ENV|ADMIT_ENV|BOTH_ENV)=", l)]
        def resolve(var):
            r = subprocess.run(["bash", "-c", "\n".join(assigns) + f'\necho "${var}"'],
                               cwd=REPO, capture_output=True, text=True, timeout=60)
            return r.stdout.strip()
        ctrl, wait, both = resolve("CTRL_ENV"), resolve("WAIT_ENV"), resolve("BOTH_ENV")
        admit = resolve("ADMIT_ENV")
        self.assertIn("RLKV_LMCACHE_ADMIT_MIN_TOUCH=2", admit)
        self.assertNotIn("GATE_MODE=wait", admit, "the admission-only rung carries the fetch rule")
        self.assertIn("RLKV_LMCACHE_GATE_BYTES=1000000000000", admit,
                      "admission needs the hook installed, and only an INERT cap installs it without a fetch gate")
        self.assertEqual(ctrl, "", "the controls carry env")
        self.assertIn("RLKV_LMCACHE_GATE_MODE=wait", wait)
        self.assertNotIn("ADMIT_MIN_TOUCH", wait, "the rule-only rung carries admission; t3 would not be the rule alone")
        self.assertIn("RLKV_LMCACHE_GATE_MODE=wait", both)
        self.assertIn("RLKV_LMCACHE_ADMIT_MIN_TOUCH=2", both)
        self.assertTrue(both.startswith(wait), "BOTH must be the rule's env PLUS admission, not a separate config")

    def test_the_preflight_proves_each_mechanism_present_where_it_belongs_and_absent_elsewhere(self):
        """Parsed by joining continuations, because a preflight call spans two or three lines depending on how
        many counters it expects -- a regex pinned to one shape silently stops checking when a counter is added."""
        block = BODY[BODY.index("PRE_OK=1"):BODY.index('if [ "$PRE_OK" != 1 ]')]
        joined, buf = [], ""
        for line in block.split("\n"):
            buf += line.rstrip("\\")
            if not line.rstrip().endswith("\\"):
                joined.append(" ".join(buf.split())); buf = ""
        calls = [c for c in joined if "treatment_preflight.py" in c]
        self.assertEqual(len(calls), 7, f"expected 7 preflight calls, got {len(calls)}: {calls}")
        must_pass = [c for c in calls if c.endswith("|| PRE_OK=0")]
        must_fail = [c for c in calls if c.endswith("&& PRE_OK=0")]
        self.assertEqual(len(must_pass), 3, "the three treated rungs are not all proved reachable")
        self.assertEqual(len(must_fail), 4, "some rung is not proved to LACK the mechanism it must not have")
        admit_pass = [c for c in must_pass if '"$ADMIT_ENV"' in c][0]
        for e in ("admit_declined", "admit_stored"):
            self.assertIn(f"--expect {e}", admit_pass)
        self.assertTrue(any('"$ADMIT_ENV"' in c and "wait_decisions" in c for c in must_fail),
                        "nothing proves the admission-only rung does NOT run the fetch rule")
        # the rule rung must prove the fetch mechanism and DISprove admission
        rule_pass = [c for c in must_pass if '"$WAIT_ENV"' in c][0]
        for e in ("wait_decisions", "wait_defer", "wait_fetch"):
            self.assertIn(f"--expect {e}", rule_pass)
        self.assertNotIn("admit", rule_pass.split("--name")[0])
        self.assertTrue(any('"$WAIT_ENV"' in c and "admit_declined" in c for c in must_fail),
                        "nothing proves the rule-only rung does NOT admit")
        both_pass = [c for c in must_pass if '"$BOTH_ENV"' in c][0]
        for e in ("wait_decisions", "wait_defer", "wait_fetch", "admit_declined", "admit_stored"):
            self.assertIn(f"--expect {e}", both_pass, f"the both rung does not prove {e}")
        self.assertEqual(len([c for c in must_fail if '"$CTRL_ENV"' in c]), 2,
                         "the controls are not proved to lack BOTH mechanisms")

    def test_the_runtime_verify_refuses_a_rung_carrying_the_wrong_mechanism(self):
        for frag in ("which must be a control",
                     "carries ADMISSION; then t3 is not the fetch rule alone",
                     "admission never declined a store"):
            self.assertIn(frag, BODY, f"the verify does not catch: {frag}")


class TheCapacityIsTheFairOne(unittest.TestCase):
    def test_it_runs_the_capacity_matched_budget_not_the_800_gb_one(self):
        """2 x 200 GB = our own tier's budget (risk 15), and the setting T49c11 measured the first three rungs in."""
        self.assertRegex(BODY, r"LM_DISK_GB=200\b")
        self.assertNotRegex(BODY, r"LM_DISK_GB=400\b")

    def test_the_free_space_requirement_follows_the_rank_count(self):
        m = re.search(r"local NEED=\$\(\((.*?)\)\)", BODY)
        self.assertTrue(m)
        r = subprocess.run(["bash", "-c", f'TP=2; LM_DISK_GB=200; echo $(({m.group(1)}))'],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout.strip(), "450")

    def test_it_is_llama_with_llamas_kv_and_the_replicated_prefill_constant(self):
        self.assertIn("models/llama-2-7b-hf", BODY)
        self.assertIn("TP=2", BODY)
        self.assertIn("KV_BYTES=17179869184", BODY)
        self.assertIn("PREFILL_US=300", BODY, "T46/T49c11/T54 used 300; changing it would vary two things")
        self.assertIn("hiloc4800L", BODY)


class TheRegistration(unittest.TestCase):
    def test_the_headline_and_its_three_outcomes_are_stated_before_the_run(self):
        for frag in ("t4 = cpuonly -> BOTH", "PASSES", "PARITY", "FAILS"):
            self.assertIn(frag, BODY, f"the registration does not state {frag}")
        self.assertIn("|t4| <= 300", BODY)
        self.assertIn("t4 > +500", BODY)

    def test_novelty_one_s_standalone_result_is_reported_separately(self):
        """t3 is the fetch rule alone against no disk -- the number that belongs to novelty 1 by itself."""
        self.assertIn("NOVELTY 1 ALONE vs no disk", BODY)
        self.assertIn("NOVELTY 1 ON ITS OWN (t3)", BODY)

    def test_the_registration_is_printed_before_any_number(self):
        an = BODY[BODY.index("analysis (the registration"):]
        self.assertLess(an.index("registered: t4"), an.index("mean {st.mean"))

    def test_it_writes_a_marker_a_chain_can_wait_on(self):
        self.assertIn("=== T76 COMPLETE", BODY)
        self.assertIn("=== T76 FAILED", BODY)


class TheMachineryMatchesItsSibling(unittest.TestCase):
    GUARDS = ["tools/cool_down.sh auto 1200", "hw_etiquette.py", "tools/reap_shm.sh", "tools/device_reads.sh begin",
              "tools/effect_gate.py", "tools/arm_verdict.py", "--lmcache", "tools/arm_banked.sh", "hard_teardown",
              "Application startup complete", "PYTHONHASHSEED=0", "tier_ident.sh", 'LMV" = "0.5.4"', "MemorySwapMax=0"]

    def test_every_guard_t46_has_is_here_too(self):
        missing = [g for g in self.GUARDS if g in SIB and g not in BODY]
        self.assertEqual(missing, [], f"T76 dropped guards its sibling has: {missing}")

    def test_the_systemd_scope_name_is_distinct(self):
        self.assertIn("--unit=rlkv-t76-", BODY)


if __name__ == "__main__":
    unittest.main()


class TheFifthRungAnswersStackOrSubstitute(unittest.TestCase):
    """Without an admission-only arm the ladder measures the PAIR and cannot say which mechanism carries it.
    T54 suggests they do not stack: the wait rule's decline share fell 90% -> 1% once admission ran."""

    def test_the_inert_cap_is_verified_inert_at_runtime_not_assumed(self):
        self.assertIn("inert-cap check", BODY)
        self.assertIn("gate_deferred=${GD:-0} (MUST be 0)", BODY)

    def test_it_reports_whether_the_rule_goes_quiet_beside_admission(self):
        self.assertIn("SUBSTITUTION", BODY)
        self.assertIn("t8 +ADMISSION -> +BOTH", BODY)

    def test_novelty_two_gets_its_own_standalone_number(self):
        self.assertIn("NOVELTY 2 ALONE vs no disk", BODY)

    def test_all_five_arms_are_checked_before_the_analysis_runs(self):
        self.assertIn('ARMS="${LMP}_cpuonly ${LMP}_disk ${LMP}_disk_wait ${LMP}_admit ${LMP}_both"', BODY)
