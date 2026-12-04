"""T239's runner and launcher (11-10): six arms on T238's setting; x is z plus the two variables and nothing else; j / k are d / f on x;
r is the throughput rule on x with no wait-based gate; the launcher is HELD until the user's go; the watchdog lists it."""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _here_or_outdated(*parts):          # 11-24: the retired tasks' runners moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
RUN = open(os.path.join(REPO, "scripts", "t239_rate_now_llama31.sh")).read()
LAUNCH = open(os.path.join(REPO, "scripts", "gated_t239_launch.sh")).read()
T238 = open(_here_or_outdated("scripts", "t238_fixed_writer_llama31.sh")).read()


class TheRunner(unittest.TestCase):
    def test_the_arms_and_their_envs(self):
        self.assertIn('NOW_ENV="RLKV_SCHED_RATE_NOW=1 RLKV_SCHED_PROBE_BUDGET_MS=150"', RUN)
        self.assertIn('RR_ENV="RLKV_PREFETCH_RATE_RULE=1 RLKV_PREFETCH_READ_BATCH=4"', RUN)
        self.assertIn('ENV_X="$ENV_Z $NOW_ENV"; ENV_J="$ENV_D $NOW_ENV"; ENV_K="$ENV_F $NOW_ENV"; ENV_R="$ENV_Z $NOW_ENV $F_ENV $RR_ENV"', RUN)
        kinds = re.findall(r"\|1000\|([A-Z])", RUN.split('LIST="', 1)[1].split("\n", 1)[0])
        self.assertEqual(kinds, list("NZXJKR"))
        for k in "XJKR":
            self.assertIn(f'{k}) E="$ENV_{k}";;', RUN)

    def test_the_control_and_the_setting_are_t238s(self):
        for line in ("COTENANT_PH=250; COTENANT_MAX_GB=320; COTENANT_FOOT_GB=100", "COTENANT_RATE=800; COTENANT_MODE=fixed",
                     'RULE_ENV="RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60"', 'PROBE_ENV="RLKV_SCHED_PROBE_S=15"',
                     'ENV_Z="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $PROBE_ENV $FIX_ENV"'):
            self.assertIn(line, RUN); self.assertIn(line, T238)
        self.assertNotIn("RATE_NOW", T238)

    def test_the_preflight_requires_both_banners_and_the_control_without(self):
        self.assertIn('grep -c "SCHED CURRENT RATE ACTIVE window_s=20 stale_s=60 min_reads=2 probe_budget_ms=150"', RUN)
        self.assertIn("under the rule env alone ${NOW_OFF:-0} (want 0)", RUN)
        self.assertIn('"PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4"', RUN)
        self.assertIn("DRIVE GATE ACTIVE|OUTCOME GATE ACTIVE|RATE RULE WARNING|RATE RULE INERT", RUN)
        self.assertIn("tools/analyze_decision1_current_rate.py", RUN)


class TheLauncher(unittest.TestCase):
    def test_it_is_held_and_names_unused_sessions(self):
        self.assertIn("while [ -f logs/T239_HOLD ]; do", LAUNCH)
        self.assertIn("llama31 t8 forward|llama31 u8 reverse", LAUNCH)
        self.assertIn("PRED=T238; PREDLOG=logs/t238_launch.log", LAUNCH)
        for s in ("t8", "u8"):
            for k in "nzxjkr":
                self.assertIn(f"lm_{s}v{k}_s16b4", LAUNCH)
                self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"lm_{s}v{k}_s16b4.json"))
                                 and not os.path.exists(os.path.join(REPO, "logs", "t239_launch.log")), "the session name is taken")
        self.assertIn('"SCHED CURRENT RATE ACTIVE" lmcache_hook/rlkv_sched_rule.py', LAUNCH)
        self.assertNotIn("T238_HOLD", LAUNCH); self.assertNotIn("futility", LAUNCH.split("NOT NAMED", 1)[1])

    def test_the_watchdog_lists_it(self):
        wd = open(os.path.join(REPO, "tools", "launcher_watchdog.sh")).read()
        self.assertIn('"scripts/gated_t239_launch.sh|logs/t239_launch.log|=== T239 FINISHED"', wd)


if __name__ == "__main__":
    unittest.main()
