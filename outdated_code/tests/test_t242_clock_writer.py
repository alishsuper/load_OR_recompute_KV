"""T242's runner and launcher (11-11): T241's runner with the other job tied to the clock (two windows of 360 s at +300 s and +900 s
from the arm's first completed request, not paced) and a sixth arm s (T240's throughput rule with the pinned share 0.5); the launcher
waits for T241 and a quiet engine, holds itself for the user's word, runs two unused sessions; the watchdog lists it; T241's runner is
unchanged."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _here_or_outdated(*parts):          # 11-24: the retired tasks' runners moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
RUN = open(os.path.join(REPO, "scripts", "t242_clock_writer_llama31.sh")).read()
LAUNCH = open(_here_or_outdated("scripts", "gated_t242b_launch.sh")).read()   # 11-13: the amended run's launcher (the 11-11 one is armed and held)
OLD_LAUNCH = open(os.path.join(REPO, "scripts", "gated_t242_launch.sh")).read()
T241 = open(os.path.join(REPO, "scripts", "t241_heavy_writer_llama31.sh")).read()
T240 = open(_here_or_outdated("scripts", "t240_preload_vs_rule_llama31.sh")).read()
SESSIONS = ("k5", "m5", "t4")


class TheRunner(unittest.TestCase):
    def test_the_seven_arms_in_order(self):                      # 11-13: the estimate e added (the amendment)
        line = RUN.split('LIST="', 1)[1].split("\n", 1)[0]
        self.assertEqual(re.findall(r"\|1000\|([A-Z])", line), list("NAEXQJS"))
        self.assertEqual(re.findall(r"\$\{LMP\}\$\{P\}([a-z])_s16b4", line), list("naexqjs"))
        for k in "NAEXQJS":
            self.assertIn(f'{k}) E="$ENV_{k}";;', RUN)

    def test_the_writer_is_tied_to_the_clock(self):
        self.assertRegex(RUN, r"(?m)^COTENANT_RATE=max; COTENANT_MODE=clock; CLOCK_ON=300,900; CLOCK_SECS=360 ")
        self.assertIn('"$TIER_DIR/cotenant" $COTENANT_PH $COTENANT_MAX_GB $COTENANT_RATE $COTENANT_MODE $CLOCK_ON $CLOCK_SECS &', RUN)
        self.assertIn('[ "$COTENANT_RATE" = max ] && [ "$COTENANT_MODE" = clock ] && [ "$CLOCK_ON" = 300,900 ] && [ "$CLOCK_SECS" = 360 ] ||', RUN)
        self.assertNotIn("COTENANT_MODE=fixed", RUN); self.assertNotIn("COTENANT_MAX_GB=430", RUN)
        drv = open(os.path.join(REPO, "tools", "cotenant_phases.sh")).read()
        self.assertIn("CLOCK_ON=${8:-300,900}; CLOCK_SECS=${9:-360}", drv); self.assertIn('MODE" = clock', drv)

    def test_an_arm_is_banked_only_with_two_whole_windows(self):
        self.assertIn('CT_END=$(grep -c "WINDOW END"', RUN); self.assertIn('CT_CUT=$(grep -c "WINDOW CUT"', RUN)
        self.assertIn('[ "${CT_ON:-0}" -ne 2 ] || [ "${CT_END:-0}" -ne 2 ] || [ "${CT_CUT:-0}" -ne 0 ] || [ "${CT_SELF:-0}" -ne 0 ]', RUN)
        self.assertNotIn("0.98 * cap", RUN)                                   # T241's byte check is gone: the bytes are what the drive took

    def test_the_arms_are_t241s_and_t240s_envs_verbatim(self):
        for line in ('ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_A="$TIMERS_ENV $FIX_ENV";', 'ENV_X="$ENV_Z $NOW_ENV";', 'ENV_Q="$ENV_X $PREFETCH_ENV";',
                     'ENV_J="$ENV_Z $G2_ENV $DRIVE_ENV $NOW_ENV"', 'G2_ENV="${G_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"'):
            self.assertIn(line, RUN); self.assertIn(line, T241)
        for line in ('ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"', 'F2_ENV="${F_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"',
                     'RR_ENV="RLKV_PREFETCH_RATE_RULE=1 RLKV_PREFETCH_READ_BATCH=4"'):
            self.assertIn(line, RUN); self.assertIn(line, T240)

    def test_everything_else_is_t241s(self):
        def same(t):
            t = t[t.index("export TIER_DIR="):]
            return [x for x in t.split("\n") if not re.search(r"t24[12]|T24[12]|COTENANT_(PH|RATE)=|cotenant_phases|co-tenant driver pid|CT_(FULL|END|CUT|SELF)|V2's bytes|LIST=|OFF_C=|MODE\" = clock", x)]
        self.assertEqual(same(RUN), same(T241), "the runner departs from T241's outside the named lines")
        self.assertIn("tools/t242_analysis.py", RUN); self.assertNotIn("tools/analyze_heavy_writer_llama31.py", RUN)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t242_clock_writer_llama31.sh")]).returncode, 0)

    def test_the_estimate_arm_uses_t245s_constants(self):
        self.assertIn('llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2198";;', RUN)
        self.assertIn('ENV_E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV $OFF_ENV"', RUN); self.assertIn("*e_s16b4) say", RUN)

    def test_t241s_runner_is_unchanged(self):
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", T241); self.assertRegex(T241, r"(?m)^COTENANT_RATE=max; COTENANT_MODE=fixed ")
        self.assertNotIn("CLOCK_ON", T241); self.assertNotIn("T242", T241)


class TheLauncher(unittest.TestCase):
    def test_it_waits_for_t241_and_a_quiet_engine_and_holds_itself_for_the_users_word(self):
        self.assertIn("PRED=T248; PREDLOG=logs/t248_launch.log", LAUNCH)                       # 11-13: chained behind the estimate sessions
        self.assertIn("[ -f logs/T242B_GO ] || touch logs/T242B_HOLD", LAUNCH); self.assertIn("while [ -f logs/T242B_HOLD ]; do", LAUNCH)
        self.assertIn("while [ -f logs/T242_HOLD ]; do", OLD_LAUNCH); self.assertNotIn("T242B", OLD_LAUNCH); self.assertNotIn("lm_t4v", OLD_LAUNCH)   # the armed one is untouched
        self.assertLess(LAUNCH.index("while [ -f logs/T242B_HOLD ]; do"), LAUNCH.index("no engine, no runner and no probe for two minutes"))
        self.assertIn("pgrep -f 'bash scripts/t[0-9][0-9a-z_]*\\.sh'", LAUNCH)          # T241's relaunched runner keeps it waiting
        self.assertIn("RUNNER=scripts/t242_clock_writer_llama31.sh", LAUNCH); self.assertIn("=== T242 FINISHED", LAUNCH)
        self.assertNotIn("T241_HOLD", LAUNCH); self.assertNotIn("t241_heavy_writer", LAUNCH)
        self.assertIn("the co-tenant driver's clock mode (T242) is not on the tree", LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", _here_or_outdated("scripts", "gated_t242b_launch.sh")]).returncode, 0)
        self.assertNotIn("gated_t242b_launch.sh", open(os.path.join(REPO, "tools", "launcher_watchdog.sh")).read())

    def test_it_runs_two_unused_sessions_forward_then_reverse(self):
        self.assertIn('"${RLKV_T242_SESSIONS:-llama31 k5 forward|llama31 m5 reverse|llama31 t4 forward}"', LAUNCH)
        self.assertIn("tools/t242_analysis.py lm_k5 lm_m5 lm_t4", LAUNCH)
        for s in SESSIONS:
            for k in "naexqjs":
                self.assertIn(f"lm_{s}v{k}_s16b4", LAUNCH)
                self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"lm_{s}v{k}_s16b4.json"))
                                 and not os.path.exists(os.path.join(REPO, "logs", "t242_launch.log")), "the session name is taken")
            for other in os.listdir(os.path.join(REPO, "scripts")):
                if other.startswith("gated_") and other not in ("gated_t242_launch.sh", "gated_t242b_launch.sh"):
                    self.assertNotRegex(open(os.path.join(REPO, "scripts", other)).read(), rf"lm_{s}v|llama31 {s} ", f"{other} reserves the session name")

    def test_the_watchdog_lists_it(self):
        wd = open(os.path.join(REPO, "tools", "launcher_watchdog.sh")).read()
        self.assertIn('"scripts/gated_t242_launch.sh|logs/t242_launch.log|=== T242 FINISHED"', wd)


if __name__ == "__main__":
    unittest.main()
