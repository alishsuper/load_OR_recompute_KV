"""T270 (2026-11-19): the rate sweep again for decision 1 and the full system with the current code, Llama-3.1-8B --
scripts/t270_rate_sweep_current_llama31.sh, scripts/gated_t270_launch.sh, tools/t270_analysis.py, the queue row and the registration.

Pinned: the runner is T248's with three arms (n x s), the current switches on x and s alone and proved in the preflight, T248's rates,
arrivals and writer; the launcher is held on logs/T270_GO, three sessions, nothing after itself; the reader's sessions, switches, bars
and bridge. Must survive its own run: no absence of its own files is pinned."""
import json
import os
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t270_analysis as T  # noqa: E402


def read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def code(p):
    return "\n".join(l for l in read(p).splitlines() if not l.lstrip().startswith("#"))


class TheRunner(unittest.TestCase):
    c = code("scripts/t270_rate_sweep_current_llama31.sh"); donor = code("scripts/t248_rate_sweep_llama31.sh")

    def test_three_arms_n_x_s(self):
        m = re.search(r'^LIST="(.*?)"', self.c, re.M).group(1).split()
        self.assertEqual([x.split("|")[-1] for x in m], ["N", "X", "S"]); self.assertEqual([x.split("|")[4] for x in m], ["1000"] * 3)

    def test_the_current_switches_on_x_and_s_alone(self):
        self.assertIn('NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"; ENV_X="$ENV_X $NP_ENV"', self.c)
        self.assertIn('ENV_X="$ENV_X $FAST_ENV $DEVQ_ENV"; ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"', self.c)
        self.assertIn("DEVQ_RS=2198", self.c); self.assertIn("for K in N X S; do", self.c)
        self.assertIn('case $K in X|S) [ "${NP:-0}" -ge 1 ] && [ "${NPX:-0}" = 0 ]', self.c)
        self.assertNotIn('ENV_N="$ENV_N $NP_ENV"', self.c)

    def test_t248s_setting_is_unchanged(self):
        for w in ("--arrivals poisson --rate $RATE --burst 1 --timeout 1800", 'case "$RATE" in 0.35|0.50|0.65)', "COTENANT_RATE=max; COTENANT_MODE=fixed",
                  '[ "$COTENANT_RATE" = max ] && [ "$COTENANT_MAX_GB" = 430 ] && [ "$COTENANT_MODE" = fixed ]'):
            self.assertIn(w, self.c); self.assertIn(w, self.donor)

    def test_own_names(self):
        for w in ("LOG=logs/t270_rate_sweep_${SUFFIX}${PHASE}_chain.log", "--unit=rlkv-t270-${ARM}", "=== T270 COMPLETE", "tools/t270_analysis.py"):
            self.assertIn(w, self.c)
        self.assertNotIn("t248_rate_sweep_${SUFFIX}", self.c)


class TheLauncher(unittest.TestCase):
    c = code("scripts/gated_t270_launch.sh")

    def test_held_three_sessions_nothing_after(self):
        self.assertIn("[ -f logs/T270_GO ] || touch logs/T270_HOLD", self.c)
        self.assertIn('[ -f logs/T270_GO ] || stop "logs/T270_GO is absent -- the hold was removed without the user\'s word"', self.c)
        self.assertIn("llama31 r1 forward 0.35|llama31 r2 reverse 0.50|llama31 r3 forward 0.65", self.c)
        self.assertIn("RUNNER=scripts/t270_rate_sweep_current_llama31.sh", self.c); self.assertIn("for K in n x s; do", self.c)
        self.assertIn("=== T270 FINISHED", self.c); self.assertNotIn("T248_GO", self.c)
        self.assertIn("PRED=T265; PREDLOG=logs/t265_launch.log", self.c)   # 11-19: the chain T262 -> T265 -> T270
        tail = self.c[self.c.index('say "the reading: tools/t270_analysis.py"'):]
        self.assertNotRegex(tail, r"bash scripts/|touch logs/T2\d\d_GO|rm -f logs/T2\d\d_HOLD")


class TheReader(unittest.TestCase):
    def test_sessions_switches_and_the_old_rows(self):
        self.assertEqual(T.SESSIONS, (("lm_r1", 0.35), ("lm_r2", 0.50), ("lm_r3", 0.65)))
        self.assertEqual(T.OLD_SESSIONS, {0.35: "lm_h3", 0.50: "lm_i3", 0.65: "lm_j3"})
        self.assertEqual(T.REG, {"n": (0, 0, 0, 0), "x": (1, 1, 0, 1), "s": (1, 1, 1, 1)}); self.assertEqual(T.BRIDGE_FRAC, 0.15)

    def test_running_before_any_arm(self):
        s, old, r = T.reading()
        if not any(v for d in s.values() for v in d.values()):
            self.assertEqual(r["g1"], "RUNNING"); self.assertEqual(r["g2"], {})


class TheQueueAndTheRegistration(unittest.TestCase):
    def test_the_row(self):
        row = {t["id"]: t for t in json.loads(read("data/task_queue.json"))["tasks"]}["T270"]
        self.assertIn("gated_t270_launch.sh", row["runner"]); self.assertLessEqual(len(row["status"]), 60)
        self.assertRegex(row["status"], r"^(held|next|running|done)"); self.assertIn("don't queue it yet", row["why"])

    def test_the_registration(self):
        s = read("docs/notes/t270_rate_sweep_current_2026-11-19.md")
        for w in ("G1", "G2", "LEVEL OR AHEAD", "STILL BEHIND", "NOT BEHIND", "NOT READ", "The bridge", "NOT QUEUED", "lm_r1 (0.35, forward)", "Expected, written before the run"):
            self.assertIn(w, s)


if __name__ == "__main__":
    unittest.main()
