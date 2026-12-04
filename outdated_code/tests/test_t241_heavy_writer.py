"""T241's runner and launcher (11-11): T240's runner with five arms (n a x q j), the other job NOT paced and capped at 430 GB a start;
j is T239's j with the pinned share 0.5 and nothing else; always-recompute, always-load, x and q are the earlier runners' envs verbatim;
the launcher waits for T240, holds itself for the user's word, runs one unused session; the watchdog lists it; T240's runner is unchanged."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _here_or_outdated(*parts):          # 11-24: the retired tasks' runners moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
RUN = open(os.path.join(REPO, "scripts", "t241_heavy_writer_llama31.sh")).read()
LAUNCH = open(os.path.join(REPO, "scripts", "gated_t241_launch.sh")).read()
T240 = open(_here_or_outdated("scripts", "t240_preload_vs_rule_llama31.sh")).read()
T238 = open(_here_or_outdated("scripts", "t238_fixed_writer_llama31.sh")).read()
S1 = "i5"


class TheRunner(unittest.TestCase):
    def test_the_five_arms_in_order(self):
        kinds = re.findall(r"\|1000\|([A-Z])", RUN.split('LIST="', 1)[1].split("\n", 1)[0])
        self.assertEqual(kinds, list("NAXQJ"))
        arms = re.findall(r"\$\{LMP\}\$\{P\}([a-z])_s16b4", RUN.split('LIST="', 1)[1].split("\n", 1)[0])
        self.assertEqual(arms, list("naxqj"))
        for k in "NAXQJ":
            self.assertIn(f'{k}) E="$ENV_{k}";;', RUN)

    def test_the_writer_is_not_paced_and_capped_at_430_gb(self):
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", RUN)
        self.assertRegex(RUN, r"(?m)^COTENANT_RATE=max; COTENANT_MODE=fixed ")
        self.assertNotIn("COTENANT_RATE=800", RUN); self.assertNotIn("COTENANT_MAX_GB=320", RUN)
        self.assertIn('"$TIER_DIR/cotenant" $COTENANT_PH $COTENANT_MAX_GB $COTENANT_RATE $COTENANT_MODE &', RUN)
        self.assertIn('[ "$COTENANT_RATE" = max ] && [ "$COTENANT_MAX_GB" = 430 ] && [ "$COTENANT_MODE" = fixed ] ||', RUN)
        # the bytes check of every arm follows the cap, and the driver takes "max" in fixed mode
        self.assertIn("$2 >= 0.98 * cap * 1e9 && $2 <= 1.02 * cap * 1e9", RUN)
        drv = open(os.path.join(REPO, "tools", "cotenant_phases.sh")).read()
        self.assertIn("RATE=${6:-max}; MODE=${7:-phases}", drv); self.assertIn('--rate-mbps "$RATE" --max-gb "$MAXGB"', drv)
        self.assertIn('a.rate_mbps.lower() in ("max", "inf", "unlimited")', open(os.path.join(REPO, "tools", "cotenant_probe.py")).read())

    def test_arm_j_is_t239s_j_with_the_pinned_share_and_nothing_else(self):
        self.assertIn('G2_ENV="${G_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"', RUN)
        self.assertIn('ENV_J="$ENV_Z $G2_ENV $DRIVE_ENV $NOW_ENV"', RUN)
        # T239's j = ENV_D + NOW = (ENV_Z + G_ENV + DRIVE_ENV) + NOW: the new line differs from it by G_ENV -> G2_ENV only
        self.assertIn('ENV_D="$ENV_G $DRIVE_ENV"', RUN); self.assertIn('ENV_G="$ENV_Z $G_ENV"', RUN); self.assertIn('ENV_J="$ENV_D $NOW_ENV"', RUN)
        self.assertLess(RUN.index('ENV_J="$ENV_D $NOW_ENV"'), RUN.index('ENV_J="$ENV_Z $G2_ENV $DRIVE_ENV $NOW_ENV"'))      # the later one is what runs
        self.assertIn("RLKV_PREFETCH_PIN_FRAC=0.25 ", RUN.split('\nF_ENV="', 1)[1].split("\n", 1)[0])                         # the substitution has something to act on
        self.assertIn('DRIVE_ENV="RLKV_PREFETCH_DRIVE_MS=500"', RUN)

    def test_the_other_arms_are_the_earlier_envs_verbatim(self):
        for line in ('ENV_N="$TIMERS_ENV $MINRET_ENV $FIX_ENV"; ENV_A="$TIMERS_ENV $FIX_ENV";', 'MINRET_ENV="LMCACHE_MIN_RETRIEVE_TOKENS=$K_TOKENS"', "K_TOKENS=8192 "):
            self.assertIn(line, RUN); self.assertIn(line, T238)                 # always-recompute as T238 ran it; always-load as g6 / h6 (the same line)
        for line in ('ENV_X="$ENV_Z $NOW_ENV";', 'ENV_Q="$ENV_X $PREFETCH_ENV";', 'NOW_ENV="RLKV_SCHED_RATE_NOW=1 RLKV_SCHED_PROBE_BUDGET_MS=150"',
                     'PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 '):
            self.assertIn(line, RUN); self.assertIn(line, T240)

    def test_everything_else_is_t240s(self):
        def same(t):
            t = t[t.index("export TIER_DIR="):]
            return [x for x in t.split("\n") if not re.search(r"t24[01]|T24[01]|COTENANT_(MAX_GB|RATE)=|G2_ENV|[JA]_(ON|BAD|OUT|GATE|NOW)|LIST=|v[na]_s16b4\)|V2's bytes", x)]
        self.assertEqual(same(RUN), same(T240), "the runner departs from T240's outside the named lines")

    def test_the_preflight_checks_the_new_combination_and_always_load(self):
        self.assertIn('grep -c "PREFETCH DRIVE GATE ACTIVE limit_ms=500"', RUN); self.assertIn('grep -c "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8"', RUN)
        self.assertIn('grep -cE "PREFETCH RATE RULE ACTIVE|DRIVE GATE v2 ACTIVE|PREFETCH CPU ROOM ACTIVE"', RUN)
        self.assertIn("arm j's env does not carry the pinned share 0.5", RUN); self.assertIn("arm j's env still carries the pinned share 0.25", RUN)
        self.assertIn("T241's arm j or always-load did not announce itself as registered", RUN)
        self.assertIn("tools/analyze_heavy_writer_llama31.py", RUN); self.assertNotIn("tools/analyze_plain_preload_vs_rate_rule.py", RUN)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t241_heavy_writer_llama31.sh")]).returncode, 0)

    def test_t240s_runner_is_unchanged(self):
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=320; COTENANT_FOOT_GB=100", T240); self.assertIn("COTENANT_RATE=800; COTENANT_MODE=fixed", T240)
        self.assertNotIn("G2_ENV", T240); self.assertNotIn("T241", T240)
        self.assertEqual(re.findall(r"\|1000\|([A-Z])", T240.split('LIST="', 1)[1].split("\n", 1)[0]), list("XQRS"))


class TheLauncher(unittest.TestCase):
    def test_it_waits_for_t240_and_holds_itself_for_the_users_word(self):
        self.assertIn("PRED=T240; PREDLOG=logs/t240_launch.log", LAUNCH)
        self.assertIn("[ -f logs/T241_GO ] || touch logs/T241_HOLD", LAUNCH); self.assertIn("while [ -f logs/T241_HOLD ]; do", LAUNCH)
        self.assertLess(LAUNCH.index("touch logs/T241_HOLD"), LAUNCH.index("while [ -f logs/T241_HOLD ]; do"))
        self.assertNotIn("analyze_decision1_current_rate", LAUNCH); self.assertNotIn("VERDICT", LAUNCH)                 # no condition on T240's verdict
        self.assertIn("RUNNER=scripts/t241_heavy_writer_llama31.sh", LAUNCH); self.assertIn("=== T241 FINISHED", LAUNCH)
        self.assertNotIn("T240_HOLD", LAUNCH); self.assertNotIn("t240_preload_vs_rule", LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t241_launch.sh")]).returncode, 0)

    def test_it_runs_one_unused_session(self):
        self.assertIn(f'"${{RLKV_T241_SESSIONS:-llama31 {S1} forward}}"', LAUNCH); self.assertNotIn("reverse", LAUNCH.split("RC_ALL=0", 1)[1])
        for k in "naxqj":
            self.assertIn(f"lm_{S1}v{k}_s16b4", LAUNCH)
            self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"lm_{S1}v{k}_s16b4.json"))
                             and not os.path.exists(os.path.join(REPO, "logs", "t241_launch.log")), "the session name is taken")
        for other in os.listdir(os.path.join(REPO, "scripts")):
            if other.startswith("gated_") and other != "gated_t241_launch.sh":
                text = open(os.path.join(REPO, "scripts", other)).read()
                self.assertNotRegex(text, rf"lm_{S1}v|llama31 {S1} ", f"{other} reserves the session name")

    def test_the_watchdog_lists_it(self):
        wd = open(os.path.join(REPO, "tools", "launcher_watchdog.sh")).read()
        self.assertIn('"scripts/gated_t241_launch.sh|logs/t241_launch.log|=== T241 FINISHED"', wd)


if __name__ == "__main__":
    unittest.main()
