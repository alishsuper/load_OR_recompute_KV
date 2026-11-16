"""T260 (2026-11-16): the busy CPU again with the CPU fix -- scripts/t260_busy_cpu_fix_llama31.sh, scripts/gated_t260_launch.sh,
tools/t260_analysis.py, the queue row and the registration.

Pinned here: six arms n a h e x s in that order; the fast split on exactly h e x s and the quiet-drive pricing on exactly x s (in
the envs and in the runner's own preflight); T256's setting otherwise (the CPU job's phases, its checks, the other-user look) under
T260's own names (log, lock, hold, unit); the launcher held on logs/T260_GO, after T257's marker (one already there counts), session
lm_b2, starting nothing after itself; the reader's two bars, R2 on (mean, se) pairs, and the fix's NOT READ checks.
These tests must survive the run itself: nothing pins a queue status beyond its allowed words or the absence of the run's own files.
"""
import json
import os
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
RUNNER = os.path.join(REPO, "scripts", "t260_busy_cpu_fix_llama31.sh")
LAUNCH = os.path.join(REPO, "scripts", "gated_t260_launch.sh")
import t260_analysis as R  # noqa: E402


def read(p):
    with open(p) as fh:
        return fh.read()


class TheRunner(unittest.TestCase):
    def setUp(self):
        self.s = read(RUNNER)

    def test_six_arms_in_order(self):
        m = re.search(r'^LIST="(.*?)"', self.s, re.M)
        arms = [c.split("|")[0] for c in m.group(1).split()]
        self.assertEqual(arms, ["${LMP}${P}%s_s16b4" % k for k in "naheXs".lower()])

    def test_the_fix_on_exactly_the_registered_arms(self):
        self.assertIn('FAST_ENV="RLKV_SCHED_FAST_SPLIT=1"', self.s)
        self.assertRegex(self.s, r'DEVQ_ENV="RLKV_SCHED_DEVQ=1 RLKV_SCHED_DEVQ_DEV=\$TIER_DEV RLKV_SCHED_DEVQ_LAT_MS=5 RLKV_SCHED_DEVQ_RS_MBPS=2198 RLKV_SCHED_DEVQ_WS_MS=50"')
        self.assertIn('ENV_E="$ENV_E $FAST_ENV"; ENV_H="$ENV_H $FAST_ENV"; ENV_X="$ENV_X $FAST_ENV $DEVQ_ENV"; ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV"', self.s)
        for k in ("N", "A"):
            line = re.search(r'(?:^|; )ENV_%s="([^"]*)"' % k, self.s, re.M).group(1)
            self.assertNotIn("FAST", line); self.assertNotIn("DEVQ", line)
        self.assertIn('case $K in N|A) WANT="0 0";; H|E) WANT="1 0";; X|S) WANT="1 1";; esac', self.s)

    def test_the_fix_env_comes_after_every_arm_env_it_extends(self):
        fix = self.s.index('ENV_E="$ENV_E $FAST_ENV"')
        for k in ("E", "H", "X", "S"):
            first = self.s.index('ENV_%s="' % k)
            self.assertLess(first, fix, k)
        self.assertLess(fix, self.s.index('LIST="'))

    def test_t256s_setting_under_t260s_names(self):
        self.assertIn("LOG=logs/t260_busy_cpu_fix_${SUFFIX}${PHASE}_chain.log", self.s)
        self.assertIn("--unit=rlkv-t260-${ARM}", self.s)
        self.assertNotIn("logs/T256_HOLD", self.s)
        self.assertIn("logs/T260_HOLD", self.s)
        self.assertIn("COTENANT_MODE=phases", self.s)
        self.assertIn("tools/t256_analysis.py --effect \"$ARM\"", self.s)       # T256's CPU-load check, unchanged
        self.assertIn("tools/t260_analysis.py \"$LMP\"", self.s)
        self.assertIn("=== T260 COMPLETE", self.s)


class TheLauncher(unittest.TestCase):
    def setUp(self):
        self.s = read(LAUNCH)

    def test_held_on_its_own_go_after_t257(self):
        self.assertIn("[ -f logs/T260_GO ] || touch logs/T260_HOLD", self.s)
        self.assertIn("PRED=T257; PREDLOG=logs/t257_launch.log", self.s)
        self.assertIn('until [ "$(marks)" -ge 1 ]; do sleep 60; done', self.s)
        self.assertIn("SESSION=${RLKV_T260_SESSION:-llama31 b2 forward}", self.s)
        self.assertIn("RUNNER=scripts/t260_busy_cpu_fix_llama31.sh", self.s)

    def test_it_starts_nothing_after_itself(self):
        tail = self.s[self.s.index('say "the reading: tools/t260_analysis.py"'):]
        self.assertNotRegex(tail, r"bash scripts/|touch logs/T2\d\d_GO|rm -f logs/T2\d\d_HOLD")
        self.assertNotIn("T256_", self.s)

    def test_session_names_checked_for_the_six_arms(self):
        self.assertIn("for K in n a h e x s; do echo lm_${SFX}v${K}_s16b4; done", self.s)


class TheReader(unittest.TestCase):
    def test_r2(self):
        self.assertEqual(R.r2((0.58, 0.21), (1.17, 0.36)), "BEHIND")
        self.assertEqual(R.r2((0.10, 0.20), (0.30, 0.30)), "LEVEL")
        self.assertEqual(R.r2((-0.50, 0.20), (-0.20, 0.30)), "AHEAD")
        self.assertEqual(R.r2((-0.50, 0.20), (0.80, 0.30)), "BEHIND")       # ahead on the whole run, behind on the busy half
        self.assertEqual(R.r2(None, (0.1, 0.1)), "NOT READ")

    def test_hook_time_reads_the_devq_token(self):
        lines = "\n".join("(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv%06d-0-ab L=6761 gpu=0 hits=3328 hC=0 hS=13 p_us=275 rC_mbps=0 rS_mbps=0 "
                          "waitS_ms=0 cut=3328 class=all tie=0 t_load_ms=0 t_rec_ms=0 rtt_us=4000 rule_us=%d devq=%d admit_ms=1" % (i, 500 + i, int(i % 5 != 0))
                          for i in range(250, 500))
        h = R.hook_time(lines)
        self.assertEqual(h["busy"]["decisions"], 250); self.assertEqual(h["quiet"]["decisions"], 0)
        self.assertAlmostEqual(h["busy"]["devq_quiet_share"], 0.8)
        self.assertAlmostEqual(h["busy"]["lookup_ms"], 4.0)

    def test_the_registered_switches_per_arm(self):
        self.assertEqual(R.WANT, {"n": (0, 0), "a": (0, 0), "h": (1, 0), "e": (1, 0), "x": (1, 1), "s": (1, 1)})
        self.assertEqual(R.KINDS, ("n", "a", "h", "e", "x", "s"))
        self.assertEqual(R.QUIET_MIN, 0.80)


class TheQueueAndTheRegistration(unittest.TestCase):
    def test_the_queue_row(self):
        with open(os.path.join(REPO, "data", "task_queue.json")) as fh:
            q = json.load(fh)
        row = [t for t in q["tasks"] if t["id"] == "T260"]
        self.assertEqual(len(row), 1)
        row = row[0]
        self.assertLessEqual(len(row["status"]), 60)
        self.assertRegex(row["status"], r"^(held|next|running|done)")
        self.assertIn("gated_t260_launch.sh", row["runner"])

    def test_the_registration_names_both_bars(self):
        s = read(os.path.join(REPO, "docs", "notes", "t260_busy_cpu_fix_2026-11-16.md"))
        for w in ("R1", "R2", "BEHIND", "LEVEL", "AHEAD", "HOLDS", "LOSES", "NOT READ", "80 %"):
            self.assertIn(w, s)


if __name__ == "__main__":
    unittest.main()
