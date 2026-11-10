"""T152's runner and reader: T150's machinery verbatim except the task's name, the levers' env and preflight banner, the lv arms,
and the reader reading T150's validity through the lv family plus the levers' own counters."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
R, R150 = "scripts/t152_prefetch_levers.sh", "scripts/t150_prefetch_pilot.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


def mach(text):
    a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n')
    return text[a:text.index("\nphase_$PHASE\n", a)]


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t150s_verbatim_except_the_task_name(self):
        self.assertEqual(mach(read(R)).replace("rlkv-t152-", "rlkv-t150-"), mach(read(R150)))

    def test_the_treatment_env_names_the_three_levers_and_the_preflight_wants_their_banner(self):
        t = read(R)
        self.assertIn("RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1 "
                      "RLKV_PREFETCH_LEVERS=1 RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_PARALLEL=2 RLKV_PREFETCH_RATE_WINDOW_S=60", t)
        self.assertIn('LEV_BANNER=$(echo "$BANNERS" | grep -c "PREFETCH LEVERS ACTIVE")', t)
        self.assertIn('[ "${LEV_BANNER:-0}" -ge 1 ] || {', t)

    def test_six_arms_the_treatment_is_lv_and_reverse_order_parses(self):
        t = read(R)
        a = t.index('ENV_N="$TIMERS_ENV $MINRET_ENV"'); b = t.index('say "cell order', a)
        script = "LMP=lm_r2; ORDER=reverse\n" + t[a:b] + 'for C in $LIST; do echo "${C%%|*}"; done\n'
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout.split()
        self.assertEqual(out, ["lm_r2lv_s32b4", "lm_r2lz_s32b4", "lm_r2ln_s32b4", "lm_r2lv_s8b4", "lm_r2lz_s8b4", "lm_r2ln_s8b4"])
        self.assertNotIn("lp_s", t); self.assertIn("tools/t152_analysis.py", t); self.assertIn("=== T152 COMPLETE", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_it_reads_t150s_validity_through_the_lv_family(self):
        import t152_analysis as A
        self.assertEqual(A.B.TREAT, "lp", "importing T152's reader must not change T150's")
        with A.lv():
            self.assertEqual(A.B.TREAT, "lv"); self.assertEqual(A.B.FAMILY, ("ln", "lz", "lv"))
        self.assertEqual((A.B.TREAT, A.B.FAMILY), ("lp", ("ln", "lz", "lp")))
        self.assertIn("CONFIRMS", A.REGISTRATION); self.assertIn("-300 ms", A.REGISTRATION)

    def test_the_levers_validity_and_line(self):
        import t152_analysis as A
        text = ("RLKV: PREFETCH LEVERS ACTIVE -- x\n(EngineCore pid=1) RLKV-PF-STATS pf_admits_seen=400 pf_fit_checked=90 pf_skip_no_fit=30 "
                "pf_trimmed=12 pf_pred_n=80 pf_pred_ms_sum=400000 pf_actual_ms_sum=480000 pf_abs_err_ms_sum=120000 pf_parallel=2\n")
        self.assertEqual(A.lever_problems("a", text), [])
        self.assertIn("wait predicted 5.00 s vs actual 6.00 s (mean abs error 1.50 s, 80 admissions)", A.lever_line("a", text))
        bad = A.lever_problems("a", "RLKV-PF-STATS pf_admits_seen=0 pf_fit_checked=0\n")
        self.assertEqual(len(bad), 3, bad)

    def test_the_verdict_is_t150s_bar(self):
        import t152_analysis as A
        self.assertTrue(A.verdict([{"s8b4": -400}, {"s8b4": -350}]).startswith("CONFIRMS"))
        self.assertTrue(A.verdict([{"s8b4": 620}, {"s8b4": -100}]).startswith("REFUTES"))
        self.assertEqual(A.verdict([{"s8b4": -400}, {"s8b4": 50}]), "INCONCLUSIVE")
        self.assertTrue(A.verdict([{"s8b4": -400}]).startswith("PENDING"))


class TheLauncher(unittest.TestCase):
    L = "scripts/gated_t152_launch.sh"

    def test_it_waits_for_t151_merges_t152_and_runs_r1_forward_r2_reverse(self):
        t = read(self.L)
        self.assertIn('until grep -q "=== T151 FINISHED" logs/t151_launch.log 2>/dev/null; do', t)
        self.assertIn("BRANCH=t152\n", t); self.assertIn("RUNNER=scripts/t152_prefetch_levers.sh", t)
        self.assertIn('for SESSION in "r1 forward" "r2 reverse"; do', t)
        self.assertIn('bash "$RUNNER" llama "$SFX" "$ORDER"; RC=$?', t)
        self.assertIn("tools/t152_analysis.py lm_r1 lm_r2", t); self.assertIn("=== T152 FINISHED", t)
        self.assertIn("tests.test_t152_prefetch_levers tests.test_t152_prefetch_levers_runner tests.test_rlkv_prefetch", t)
        self.assertLess(t.index("gap_t73_exitline.sh"), t.index('git merge --no-ff -m "merge $BRANCH'),
                        "10-12: T73's exit line missed T151's quiet point; it lands here, before the merge, so both sessions run on it")
        self.assertLess(t.index('git merge --no-ff -m "merge $BRANCH'), t.index('tools/chain_gate.sh "$RUNNER"'))

    def test_every_planned_arm_name_is_checked_unused(self):
        t = read(self.L)
        for sfx in ("r1", "r2"):
            for fam in ("ln", "lz", "lv"):
                for load in ("s8b4", "s32b4"):
                    self.assertIn(f"lm_{sfx}{fam}_{load}", t)
        self.assertIn('[ -f "results/prefetch_ceiling/$A.json" ] && [ ! -f logs/T152_RESUME ] && stop', t)

    def test_its_name_does_not_read_as_a_runner_and_it_parses(self):
        import re
        self.assertIsNone(re.search(r"scripts/t[0-9][0-9a-z_]*\.sh", self.L))
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, self.L)]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
