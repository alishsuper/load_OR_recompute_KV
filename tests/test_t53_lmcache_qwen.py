"""T53's runner: the Qwen sibling of T46, and the three constants that do not carry across from it.

T53 is scripts/t46_lmcache_wait.sh's machinery with a different model. That is the right way to build it and it is
also how this project has broken runners before: a constant that was correct for Llama-2 at TP=2 gets copied into a
Qwen run at TP=1 and is silently wrong.

  1. THE DISK BUDGET IS PER RANK. LMCACHE_MAX_LOCAL_DISK_SIZE applies to each rank, so T46 checks for 2 x 400 + 50 GB
     free. Qwen runs ONE rank. Copying the 2x would demand 850 GB on a drive that has about 856 and abort the run for
     a footprint it does not have -- the mirror image of the 09-06 bug where l6 filled the drive with 2 x 800.
  2. THE KV BUDGET AND TP. Llama's 16 GB KV and --tensor-parallel-size 2 would not even start this model correctly.
  3. THE PREFILL CONSTANT. The hook cannot see vLLM's scheduler, so it takes a number; T46's is Llama's 300 us/token.
     Qwen's must be Qwen's, and it must be inside what our own engine actually measured on this GPU.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T53 = os.path.join(REPO, "scripts", "t53_lmcache_qwen.sh")
T46 = os.path.join(REPO, "scripts", "t46_lmcache_wait.sh")
BODY = open(T53, errors="ignore").read()
SIB = open(T46, errors="ignore").read()


class Hygiene(unittest.TestCase):
    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", T53]).returncode, 0)

    def test_no_self_matching_literals(self):
        """A command line carrying the engine's two-word name reads as an engine to every pgrep in the tree."""
        self.assertNotRegex(BODY, r"vllm serve")
        self.assertNotRegex(BODY, r"bench_client\.py")
        self.assertIn("V='vllm '", BODY)
        self.assertIn("SERVE_CMD=serve", BODY)

    def test_it_is_executable(self):
        self.assertTrue(os.access(T53, os.X_OK))


class TheConstantsThatDoNotCarryAcross(unittest.TestCase):
    def test_the_disk_check_is_per_rank_and_not_t46s_hard_coded_two(self):
        m = re.search(r"local NEED=\$\(\((.*?)\)\)", BODY)
        self.assertTrue(m, "no NEED derivation")
        self.assertIn("TP", m.group(1), f"the free-space requirement ignores the rank count: {m.group(1)}")
        r = subprocess.run(["bash", "-c", f'TP=1; LM_DISK_GB=400; echo $(({m.group(1)}))'],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout.strip(), "450", "Qwen at TP=1 must need 450 GB, not T46's 850")
        r2 = subprocess.run(["bash", "-c", f'TP=2; LM_DISK_GB=400; echo $(({m.group(1)}))'],
                            capture_output=True, text=True, timeout=30)
        self.assertEqual(r2.stdout.strip(), "850", "the same derivation must still give T46's number at TP=2")

    def test_the_mem_budget_check_uses_the_runners_own_tp(self):
        self.assertNotIn('--tp 2', BODY, "T46's TP=2 was copied into a TP=1 run")
        self.assertRegex(BODY, r'check_mem_budget\.py --cpu-gb "\$LM_CPU_GB" --tp "\$TP"')

    def test_the_engine_gets_qwens_model_kv_and_tp(self):
        self.assertIn("MODEL=Qwen/Qwen2.5-7B-Instruct", BODY)
        self.assertIn("KV_BYTES=3758096384", BODY, "Llama's KV budget would be copied in otherwise")
        self.assertIn("TP=1", BODY)
        self.assertIn("--tensor-parallel-size $TP", BODY)
        self.assertIn("--kv-cache-memory-bytes $KV_BYTES", BODY)
        self.assertNotIn("llama-2-7b-hf", BODY)

    def test_it_runs_the_qwen_workload_not_the_llama_one(self):
        self.assertIn("data/workload/hiloc4800/requests.jsonl", BODY)
        self.assertNotIn("hiloc4800L", BODY, "hiloc4800L is the Llama workload")

    def test_the_prefill_constant_is_inside_what_our_engine_measured_on_qwen(self):
        """198-257 us/token across two banked Qwen arms (wait_g7q, flip_w7q). A constant outside that range is a
        number someone picked, and this project's whole line is that its terms are measured."""
        m = re.search(r"^PREFILL_US=(\d+)", BODY, re.M)
        self.assertTrue(m, "no prefill constant")
        self.assertTrue(198 <= int(m.group(1)) <= 257,
                        f"{m.group(1)} us/token is outside the measured Qwen range 198-257")
        self.assertIn("RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US", BODY, "the constant is not actually passed")
        self.assertNotIn("RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300", BODY, "Llama's 300 was carried across")


class TheArms(unittest.TestCase):
    def test_only_the_third_arm_carries_the_rule(self):
        """The arms now pass $CTRL_ENV / $WAIT_ENV rather than literals, so RESOLVE them in a real shell -- the
        point of the shared variables is that the preflight and the arm get the same string, and a test that
        matched the literal text would stop checking that the moment the indirection was introduced."""
        runs = re.findall(r"^lm_run\s+\$\{LMP\}_(\S+)\s+(\d)\s+\"([^\"]*)\"", BODY, re.M)
        self.assertEqual([r[0] for r in runs], ["cpuonly", "disk", "disk_wait", "admit", "both"])
        self.assertEqual([r[1] for r in runs], ["0", "1", "1", "1", "1"], "the disk flag is wrong on some arm")
        assigns = [l for l in BODY.split("\n")
                   if re.match(r"^(PREFILL_US|INERT_GATE|CTRL_ENV|WAIT_ENV|ADMIT_ENV|BOTH_ENV)=", l)]
        def resolve(expr):
            r = subprocess.run(["bash", "-c", "\n".join(assigns) + f'\necho "{expr}"'],
                               cwd=REPO, capture_output=True, text=True, timeout=60)
            return r.stdout.strip()
        self.assertEqual(resolve(runs[0][2]), "", "the cpu-only control carries env")
        self.assertEqual(resolve(runs[1][2]), "", "the plain-disk control carries env -- it would not be a control")
        wait = resolve(runs[2][2])
        self.assertIn("RLKV_LMCACHE_GATE_MODE=wait", wait)
        self.assertIn("RLKV_LMCACHE_PREFILL_US_PER_TOKEN=240", wait, "the measured constant did not reach the arm")
        self.assertNotIn("ADMIT_MIN_TOUCH", wait, "the rule-only rung carries admission")
        admit = resolve(runs[3][2])
        self.assertIn("RLKV_LMCACHE_ADMIT_MIN_TOUCH=2", admit)
        self.assertNotIn("GATE_MODE=wait", admit, "the admission-only rung carries the fetch rule")
        self.assertIn("RLKV_LMCACHE_GATE_BYTES=1000000000000", admit,
                      "admission needs the hook installed, and only an INERT cap installs it without a fetch gate")
        both = resolve(runs[4][2])
        self.assertTrue(both.startswith(wait) and "ADMIT_MIN_TOUCH=2" in both, "BOTH must be the rule's env plus admission")

    def test_the_preflight_checks_the_same_string_the_arm_receives(self):
        """A preflight that proves something about a different string proves nothing about the arm -- which is
        exactly how T68 came to prove something about an EMPTY one on 09-10."""
        pre = re.findall(r'treatment_preflight\.py --lmcache --env "\$(\w+)"', BODY)
        self.assertEqual(sorted(set(pre)), ["ADMIT_ENV", "BOTH_ENV", "CTRL_ENV", "WAIT_ENV"],
                         f"the preflight checks {pre}, not the arms' own variables")
        runs = re.findall(r"^lm_run\s+\$\{LMP\}_\S+\s+\d\s+\"\$(\w+)\"", BODY, re.M)
        self.assertEqual(runs, ["CTRL_ENV", "CTRL_ENV", "WAIT_ENV", "ADMIT_ENV", "BOTH_ENV"])

    def test_the_preflight_requires_the_rule_to_decide_BOTH_ways(self):
        """Running is not deciding. A rule that can only decline, or only fetch, is a constant -- which is what
        T55's priced admitter turned out to be on 09-10, with half its decisions on a default branch."""
        line = next(l for l in BODY.split("\n") if "--expect wait_decisions" in l and "--lmcache" not in l) \
            if any("--expect wait_decisions" in l and "--lmcache" not in l for l in BODY.split("\n")) else ""
        blob = BODY[BODY.index("--lmcache --env \"$WAIT_ENV\""):][:400]
        for c in ("wait_decisions", "wait_defer", "wait_fetch"):
            self.assertIn(f"--expect {c}", blob, f"the treatment preflight does not require {c}")

    def test_the_control_preflight_result_is_inverted(self):
        self.assertRegex(BODY, r'--lmcache --env "\$CTRL_ENV"[^\n]*\n[^\n]*&& PRE_OK=0',
                         "a control that CAN reach the rule would not fail the run")

    def test_the_admission_rung_is_verified_inert_at_runtime_and_the_substitution_is_watched(self):
        """The 1 TB cap must be MEASURED inert (gate_deferred == 0), not assumed; and the question the two new
        rungs exist for -- does the rule go quiet beside admission -- must be printed next to the number."""
        self.assertIn("inert-cap check", BODY)
        self.assertIn('[ "${GD:-0}" = 0 ]', BODY)
        self.assertIn("SUBSTITUTION WATCH", BODY)
        self.assertIn("t8 +ADMISSION -> +BOTH", BODY)

    def test_the_verify_requires_the_banner_absent_from_both_controls(self):
        self.assertRegex(BODY, r'\$\{CB:-0\}" = 0 \] && \[ "\$\{DB:-0\}" = 0')

    def test_a_zero_decline_count_is_documented_as_correct_on_qwen(self):
        """On a substrate where every hit pays, a rule that declines nothing is the right rule -- if that reads as a
        defect the run gets thrown away for behaving correctly."""
        self.assertIn("declines MAY be 0", BODY.replace("Declines MAY be 0", "declines MAY be 0"))


class TheAnalysis(unittest.TestCase):
    def test_the_registration_is_printed_before_any_number(self):
        an = BODY[BODY.index("analysis (the registration"):]
        self.assertLess(an.index("registered: t3"), an.index("mean ttft"),
                        "a number is printed before the bar it is judged against")

    def test_the_headline_bar_matches_the_queue_registration(self):
        self.assertIn("t3 < 0 at t < -2", BODY)
        self.assertIn("t3 > +500", BODY)

    def test_every_pair_gets_a_pairing_check(self):
        self.assertEqual(BODY.count("check_pairing.py"), 1, "the pairing check should run once per pair, in a loop")
        self.assertIn('for P in "${LMP}_cpuonly ${LMP}_disk" "${LMP}_disk ${LMP}_disk_wait" '
                      '"${LMP}_cpuonly ${LMP}_disk_wait"', BODY)

    def test_it_writes_a_completion_marker_a_chain_can_wait_on(self):
        self.assertIn("=== T53 COMPLETE", BODY)
        self.assertIn("=== T53 FAILED", BODY)


class TheMachineryMatchesItsSibling(unittest.TestCase):
    """T53 claims T46's machinery verbatim. If a guard exists in T46 and not here, that claim is false."""

    GUARDS = ["tools/cool_down.sh auto 1200", "hw_etiquette.py", "tools/reap_shm.sh",
              "tools/device_reads.sh begin", "tools/device_reads.sh end", "tools/effect_gate.py",
              "tools/arm_verdict.py", "--lmcache", "tools/arm_banked.sh", "hard_teardown",
              "Application startup complete", "PYTHONHASHSEED=0", "tier_ident.sh",
              'LMV" = "0.5.4"', "rm -rf \"${LM_DISK_DIR:?}\"", "MemorySwapMax=0"]

    def test_every_guard_t46_has_is_here_too(self):
        missing = [g for g in self.GUARDS if g in SIB and g not in BODY]
        self.assertEqual(missing, [], f"T53 dropped guards its sibling has: {missing}")

    def test_the_lock_and_log_are_t53s_own_not_t46s(self):
        self.assertIn("logs/t53_lmcache_qwen${SFX}_chain.log", BODY)
        self.assertNotIn("t46_lmcache_wait_chain.log", BODY, "it would write into T46's log and the chain would stall")
        self.assertIn("logs/.t53_lmcache_qwen${SFX}.lock", BODY)

    def test_the_systemd_scope_name_is_distinct(self):
        """Two runs under one --unit name collide; T46 uses rlkv-lm3-."""
        self.assertIn("--unit=rlkv-t53-", BODY)
        self.assertNotIn("--unit=rlkv-lm3-", BODY)


if __name__ == "__main__":
    unittest.main()
