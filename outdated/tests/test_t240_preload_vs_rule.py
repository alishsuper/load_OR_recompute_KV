"""T240's runner and launcher (11-10): four arms on T239's setting, all on decision 1 at the current rate; q is x plus the plain preload's
env and nothing else; s is r with the pinned share 0.5 and nothing else; the launcher runs only on a T239 verdict that did not refute the
fix; the watchdog lists it."""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = open(os.path.join(REPO, "scripts", "t240_preload_vs_rule_llama31.sh")).read()
LAUNCH = open(os.path.join(REPO, "scripts", "gated_t240_launch.sh")).read()
T239 = open(os.path.join(REPO, "scripts", "t239_rate_now_llama31.sh")).read()
S1, S2 = "z8", "l8"


class TheRunner(unittest.TestCase):
    def test_the_arms_and_their_envs(self):
        self.assertIn('ENV_Q="$ENV_X $PREFETCH_ENV"; ENV_S="$ENV_Z $NOW_ENV $F2_ENV $RR_ENV"', RUN)
        self.assertIn('F2_ENV="${F_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"', RUN)
        self.assertIn('RLKV_PREFETCH_PIN_FRAC=0.25 ', RUN.split('F_ENV="', 1)[1].split("\n", 1)[0])      # the substitution has something to act on
        self.assertIn('PREFETCH_ENV="RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 ', RUN)
        kinds = re.findall(r"\|1000\|([A-Z])", RUN.split('LIST="', 1)[1].split("\n", 1)[0])
        self.assertEqual(kinds, list("XQRS"))
        for k in "XQRS":
            self.assertIn(f'{k}) E="$ENV_{k}";;', RUN)

    def test_everything_else_is_t239s(self):
        for line in ("COTENANT_PH=250; COTENANT_MAX_GB=320; COTENANT_FOOT_GB=100", "COTENANT_RATE=800; COTENANT_MODE=fixed",
                     'NOW_ENV="RLKV_SCHED_RATE_NOW=1 RLKV_SCHED_PROBE_BUDGET_MS=150"', 'RR_ENV="RLKV_PREFETCH_RATE_RULE=1 RLKV_PREFETCH_READ_BATCH=4"',
                     'ENV_X="$ENV_Z $NOW_ENV"; ENV_J="$ENV_D $NOW_ENV"; ENV_K="$ENV_F $NOW_ENV"; ENV_R="$ENV_Z $NOW_ENV $F_ENV $RR_ENV"'):
            self.assertIn(line, RUN); self.assertIn(line, T239)
        def same(t):
            t = t[t.index("export TIER_DIR="):]
            return [x for x in t.split("\n") if not re.search(r"t2(39|40)|T2(39|40)|F2_ENV|ENV_Q|[SQ]_(ON|BAD)|LIST=|x_s16b4|R\) E=", x)]
        self.assertEqual(same(RUN), same(T239), "the runner departs from T239's outside the named lines")

    def test_the_preflight_checks_the_two_new_arms(self):
        self.assertIn("PREFETCH LEVERS ACTIVE|PREFETCH RATE RULE ACTIVE|DRIVE GATE ACTIVE|OUTCOME GATE ACTIVE|PREFETCH WHOLE HIT ACTIVE", RUN)
        self.assertIn("T240's two new arms did not announce themselves as registered", RUN)
        self.assertIn("tools/analyze_plain_preload_vs_rate_rule.py", RUN); self.assertNotIn("tools/analyze_decision1_current_rate.py", RUN)


class TheLauncher(unittest.TestCase):
    def test_it_runs_only_on_a_fix_t239_did_not_refute(self):
        self.assertIn("PRED=T239; PREDLOG=logs/t239_launch.log", LAUNCH)
        self.assertIn('case "$VER" in "VERDICT: CONFIRMS"|"VERDICT: INCONCLUSIVE") ;; *) [ -f logs/T240_GO ] || {', LAUNCH)
        self.assertIn("touch logs/T240_HOLD", LAUNCH); self.assertIn("while [ -f logs/T240_HOLD ]; do", LAUNCH)
        self.assertLess(LAUNCH.index("touch logs/T240_HOLD"), LAUNCH.index("while [ -f logs/T240_HOLD ]; do"))

    def test_it_names_unused_sessions(self):
        self.assertIn(f"llama31 {S1} forward|llama31 {S2} reverse", LAUNCH)
        for s in (S1, S2):
            for k in "xqrs":
                self.assertIn(f"lm_{s}v{k}_s16b4", LAUNCH)
                self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"lm_{s}v{k}_s16b4.json"))
                                 and not os.path.exists(os.path.join(REPO, "logs", "t240_launch.log")), "the session name is taken")
        for other in os.listdir(os.path.join(REPO, "scripts")):
            if other.startswith("gated_") and other != "gated_t240_launch.sh":
                text = open(os.path.join(REPO, "scripts", other)).read()
                self.assertNotRegex(text, rf"lm_({S1}|{S2})v|llama31 ({S1}|{S2}) ", f"{other} reserves the session name")

    def test_the_watchdog_lists_it(self):
        wd = open(os.path.join(REPO, "tools", "launcher_watchdog.sh")).read()
        self.assertIn('"scripts/gated_t240_launch.sh|logs/t240_launch.log|=== T240 FINISHED"', wd)


if __name__ == "__main__":
    unittest.main()
