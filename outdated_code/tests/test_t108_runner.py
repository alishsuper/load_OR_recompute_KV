"""T108 (2026-09-20): the token-size rule run live -- LMCache's own `min_retrieve_tokens` beside LMCache as shipped and our
measured rule, one threshold on both models. The runner, the analysis, the effect-gate branch and the marker-time launcher.

What is pinned:
  * the K arms use LMCache's OWN setting and none of our hooks decide anything in them -- otherwise "their rule" is ours in disguise;
  * K = 4,096 is between this workload's two hit sizes (3,328 and 6,656), the only value that is a policy of its own;
  * the machinery is T102's verbatim, the wait env is T76's byte for byte;
  * the registration is honest about what it expects: Claim A (one K cannot be right on both models) carries the pass bar, and
    Claim B (K against our rule on Llama) is REPORTED with a stated band -- a static threshold that beats us is printed as such;
  * a K arm that skips nothing, or everything, is INVALID (another arm under a new name), and the effect gate ends it at 300."""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _here_or_outdated(*parts):          # 11-01: the work before T108 moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
sys.path.insert(0, os.path.join(REPO, "tools"))
import effect_gate  # noqa: E402
import t108_analysis as ta  # noqa: E402


def read(*parts):
    with open(_here_or_outdated(*parts), encoding="utf-8") as fh:
        return fh.read()


def code(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


T102, T108 = read("scripts", "t102_gated_admission.sh"), read("scripts", "t108_length_threshold.sh")
C102, C108 = code(T102), code(T108)
LAUNCHER = read("scripts", "gated_t108_launch.sh"); LCODE = code(LAUNCHER)


class Runner(unittest.TestCase):
    def test_it_parses_and_runs_six_arms_control_first_in_each_phase(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t108_length_threshold.sh")]).returncode, 0)
        seq = re.findall(r"^(phase_llama|phase_qwen|lm_run \$\{LMP\}(\w+))", C108, re.M)
        order = [a if a.startswith("phase") else b for a, b in seq]
        self.assertEqual(order[-8:], ["phase_llama", "l_cpuonly", "l_disk", "l_minret", "l_wait", "phase_qwen", "q_disk", "q_minret"])

    def test_the_k_arms_use_lmcaches_own_setting_and_nothing_of_ours(self):
        self.assertIn('MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"', C108)
        self.assertRegex(C108, r"(?m)^K_TOKENS=4096\b")
        for arm in ("l_minret", "q_minret"):
            self.assertRegex(C108, r'lm_run \$\{LMP\}%s\s+1 "\$MINRET_ENV"' % arm)
        self.assertNotIn("RLKV", re.search(r'^MINRET_ENV="(.*)"', C108, re.M).group(1), "their rule must not be ours in disguise")
        self.assertLess(3328, 4096); self.assertLess(4096, 6656)

    def test_our_rule_is_t76s_wait_env_byte_for_byte(self):
        w = re.search(r'^WAIT_ENV_L="(.*)"', C108, re.M).group(1)
        self.assertEqual(w, "RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=wait RLKV_LMCACHE_PREFILL_US_PER_TOKEN=$PREFILL_US_L")
        self.assertNotIn("ADMIT", w, "store-all: the regime where the fetch decision matters")
        for pat in (r"^PREFILL_US_L=\d+", r"^LM_CPU_GB=.*$", r"^phase_llama\(\) \{.*$", r"^phase_qwen\(\)  \{.*$"):
            self.assertEqual(re.search(pat, C102, re.M).group(0), re.search(pat, C108, re.M).group(0), pat)

    def test_the_machinery_is_t102s_verbatim(self):
        def machinery(c):
            return c[c.index("hard_teardown() {"):c.index("\nphase_llama\nlm_run")].replace("rlkv-t102-", "rlkv-tNNN-").replace("rlkv-t108-", "rlkv-tNNN-")
        self.assertEqual(machinery(C102), machinery(C108))
        self.assertIn("--unit=rlkv-t108-${ARM}", C108)

    def test_the_preflight_checks_that_lmcache_reads_the_threshold_and_that_our_rule_stays_out_of_the_k_arms(self):
        self.assertIn("LMCacheEngineConfig as C; print(C.from_env().min_retrieve_tokens)", C108)
        self.assertIn('[ "$KSEEN" = "$K_TOKENS" ] && [ "$KDEF" = "0" ] || PRE_OK=0', C108)
        self.assertIn('--env "$MINRET_ENV" \\\n  --expect wait_decisions --name "K arms (LMCache\'s knob only: our rule must NOT decide)" >> $LOG 2>&1 && PRE_OK=0', C108)
        self.assertIn('--env "$WAIT_ENV_L" \\\n  --expect wait_decisions --expect wait_defer --expect wait_fetch', C108)

    def test_verify_by_effect_controls_carry_no_threshold_and_k_arms_must_skip(self):
        self.assertIn("for A in ${LMP}l_cpuonly ${LMP}l_disk ${LMP}q_disk; do", C108)
        self.assertIn('[ "$(kconf "$L")" = "$K_TOKENS" ] && [ "${SK:-0}" -gt 0 ] && [ "${NB:-0}" = 0 ] || WOK=0', C108)
        self.assertIn('tools/t108_analysis.py "$LMP" --k "$K_TOKENS"', C108)
        for m in ("=== T108 COMPLETE", "=== T108 FAILED", "=== T108 NOT RUN"):
            self.assertIn(m, C108)
        self.assertNotIn("=== T102", C108); self.assertNotIn("=== T107", C108)

    def test_the_header_registers_the_expectation_before_the_run(self):
        for need in ("CLAIM A", "CLAIM B", "REPORTED", "NOT a pass bar", "If the static", "VALIDITY", "5-95%", "NOT re-run"):
            self.assertIn(need, T108, need)

    def test_no_engine_or_client_literal(self):
        for body in (LAUNCHER, T108):
            self.assertNotIn("vllm serve", body.replace(".venv_lmcache/bin/vllm $SERVE_CMD", "")); self.assertNotIn("bench_client", body)


LOADED = "(EngineCore pid=1) LMCache INFO: Reqid: cmpl-%d, Total tokens 6770, Inference Engine computed tokens: 0, LMCache hit tokens: 6656, need to load: 6656\n"
SKIPPED = ("(EngineCore pid=1) LMCache INFO: Reqid: cmpl-%d, Total tokens 6770, Inference Engine computed tokens: 0, LMCache hit tokens: 3328, "
           "but need to load: 3328 < min_retrieve 4096, skip retrieve but record for save skip\n")
MISS = "(EngineCore pid=1) LMCache INFO: Reqid: cmpl-%d, Total tokens 6770, Inference Engine computed tokens: 0, LMCache hit tokens: 0, need to load: 0\n"
CONF = "LMCache INFO: Creating LMCacheEngine with config: {'chunk_size': 256, 'local_cpu': True, 'min_retrieve_tokens': %d, 'save_unfull_chunk': False}\n"
GUARD = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file)\n"


def log(k, loaded, skipped, missed=50):
    return GUARD + CONF % k + "".join(LOADED % i for i in range(loaded)) + "".join(SKIPPED % i for i in range(skipped)) + "".join(MISS % i for i in range(missed))


class Counting(unittest.TestCase):
    def test_loaded_and_skipped_requests_are_counted_from_lmcaches_two_lines_and_a_miss_is_neither(self):
        text = log(4096, loaded=60, skipped=240)
        self.assertEqual(ta.threshold_counts(text), (60, 240)); self.assertAlmostEqual(ta.skip_share(text), 0.8)
        self.assertEqual(ta.configured_k(text), 4096); self.assertEqual(ta.configured_k(log(0, 10, 0)), 0)
        self.assertIsNone(ta.skip_share(GUARD)); self.assertIsNone(ta.configured_k(GUARD))


class Verdicts(unittest.TestCase):
    def test_claim_a_passes_only_on_two_signs(self):
        v, d = ta.claim_a(-2400, -20.0, +1500, +25.0, 0.8, 0.8)
        self.assertEqual(v, "PASS"); self.assertIn("ONE threshold, two signs", d)

    def test_claim_a_fails_when_the_same_k_is_harmless_on_qwen(self):
        v, d = ta.claim_a(-2400, -20.0, +40, +1.0, 0.8, 0.8)
        self.assertEqual(v, "FAIL"); self.assertIn("serves both models", d)

    def test_claim_a_names_the_half_it_missed(self):
        v, d = ta.claim_a(-200, -1.5, +1500, +25.0, 0.8, 0.8)
        self.assertEqual(v, "INCONCLUSIVE"); self.assertIn("Llama", d); self.assertNotIn("Qwen: K cost", d)
        v, d = ta.claim_a(-2400, -20.0, +180, +2.0, 0.8, 0.8)
        self.assertEqual(v, "INCONCLUSIVE"); self.assertIn("Qwen", d)

    def test_a_threshold_that_did_not_split_the_hits_is_invalid_whatever_the_numbers(self):
        for ls, qs in ((0.0, 0.8), (0.8, 1.0), (None, 0.8), (0.97, 0.5)):
            self.assertEqual(ta.claim_a(-2400, -20.0, +1500, +25.0, ls, qs)[0], "INVALID", (ls, qs))

    def test_claim_b_is_reported_in_all_three_directions_including_the_one_against_us(self):
        self.assertIn("BEATS the threshold", ta.claim_b(-600, -6.0))
        self.assertIn("the static threshold BEATS our rule", ta.claim_b(+600, +6.0))
        self.assertIn("within the stated band", ta.claim_b(+120, +1.4))
        self.assertIn("within the stated band", ta.claim_b(-600, -1.0), "a large mean without significance is not a win")

    def test_the_docstring_registers_what_the_code_enforces(self):
        doc = ta.__doc__
        for need in ("-500", "+300", "<= 100", "+/-300", "5% and 95%", "REPORTED, NOT A PASS BAR", "BEATS ours", "NOT TESTED HERE"):
            self.assertIn(need, doc, need)
        self.assertEqual((ta.LK_BAR, ta.QK_BAR, ta.QK_TIE, ta.KW_BAND, ta.T_BAR), (-500.0, 300.0, 100.0, 300.0, 3.0))


class EffectGate(unittest.TestCase):
    def test_a_k_arm_that_skips_and_loads_passes(self):
        v, lines = effect_gate.judge("lm_k1l_minret", log(4096, 60, 240), 300, lmcache=True)
        self.assertEqual(v, "PASS", lines); self.assertTrue(any("min_retrieve_tokens=4096" in l and "skipped 240" in l for l in lines), lines)

    def test_a_k_arm_that_never_skips_is_always_fetch_under_a_new_name(self):
        v, lines = effect_gate.judge("lm_k1l_minret", log(4096, 300, 0), 300, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertTrue(any("never skipped" in l for l in lines), lines)

    def test_a_k_arm_that_skips_everything_is_never_fetch_under_a_new_name(self):
        v, lines = effect_gate.judge("lm_k1q_minret", log(4096, 0, 300), 300, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertTrue(any("skipped EVERY hit" in l for l in lines), lines)

    def test_controls_and_every_older_arm_are_untouched_by_the_new_branch(self):
        v, lines = effect_gate.judge("lm_k1l_disk", log(0, 300, 0), 300, lmcache=True)
        self.assertEqual(v, "PASS", lines); self.assertFalse(any("min_retrieve" in l for l in lines))
        v, lines = effect_gate.judge("lm_k1l_disk", GUARD + "".join(LOADED % i for i in range(300)), 300, lmcache=True)
        self.assertEqual(v, "PASS", "a log with no config line at all (every arm before 09-20) is judged as before")


class Launcher(unittest.TestCase):
    def test_it_parses_and_is_not_named_like_a_runner(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t108_launch.sh")]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", "gated_t108_launch.sh"))

    def test_order_marker_quiet_holds_loose_files_check_apply_tests_commit_gate_run(self):
        idx = [LCODE.index(x) for x in ("=== T107 (COMPLETE|FAILED|NOT RUN)", 'pgrep -f "${V}serve"', "logs/DRIVE_HOLD", "LOOSE=$(", "DIRT=$(",
                                        "git apply --index --check", 'git apply --index "$PATCH"', "tests.test_t108_runner",
                                        'git commit -q -F "$MSG"', "tools/chain_gate.sh scripts/t108_length_threshold.sh",
                                        "bash scripts/t108_length_threshold.sh")]
        self.assertEqual(idx, sorted(idx))

    def test_it_runs_whatever_t107_concluded_but_not_past_an_alert_or_a_drive_hold(self):
        self.assertIn("[ -e logs/ARM_ALERT ]", LCODE); self.assertIn("[ -e logs/DRIVE_HOLD ]", LCODE)
        self.assertIn("git apply -R --index", LCODE)
        for banned in ("RLKV_ALLOW_MIDRUN_COMMIT", "RLKV_ALLOW_RUNNING_EDIT", "reset --hard", "DRIVE_ALLOW", "--no-verify"):
            self.assertNotIn(banned, LCODE, banned)

    def test_the_loose_step_banks_only_t107s_arm_files(self):
        self.assertIn(r"lm_g2[a-z_]*\.json", LCODE)


if __name__ == "__main__":
    unittest.main()
