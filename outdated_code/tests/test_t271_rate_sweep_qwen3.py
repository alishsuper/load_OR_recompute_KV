"""T271 (2026-11-22): the rate sweep on Qwen3-8B, two sessions a rate, five policies -- scripts/t271_rate_sweep_qwen3.sh,
scripts/gated_t271_launch.sh, tools/t271_analysis.py, tools/clock_lock_check.py and the registration.

Pinned: the runner is T270's with Qwen3's phase line, five arms (n a h x s), the current switches on x and s alone (h: the fast split),
Qwen3's rates and workload; the launcher is held on logs/T271_GO, checks the clock lock before the gate and each session, six sessions
two a rate in opposite orders, nothing after itself; the reader's sessions, switches, bars, the two-session rule and the clock check.
Must survive its own run: no absence of its own files is pinned."""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import clock_lock_check as CL  # noqa: E402
import t271_analysis as T  # noqa: E402


def read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def code(p):
    return "\n".join(l for l in read(p).splitlines() if not l.lstrip().startswith("#"))


class TheRunner(unittest.TestCase):
    c = code("scripts/t271_rate_sweep_qwen3.sh"); donor = code("scripts/t270_rate_sweep_current_llama31.sh")

    def test_five_arms_n_a_h_x_s(self):
        m = re.search(r'^LIST="(.*?)"', self.c, re.M).group(1).split()
        self.assertEqual([x.split("|")[-1] for x in m], ["N", "A", "H", "X", "S"]); self.assertEqual([x.split("|")[4] for x in m], ["1000"] * 5)

    def test_qwen3_only_and_its_rates(self):
        self.assertIn('case "$PHASE" in qwen3) ;;', self.c)
        self.assertIn('case "$RATE" in 0.32|0.45|0.59) ;;', self.c)
        self.assertIn("phase_qwen3() { MODEL=Qwen/Qwen3-8B;", self.c)
        self.assertIn("qwen3) P=w; WL=hiloc4800;;", self.c)
        self.assertIn("DEVQ_RS=1376", self.c); self.assertNotIn("DEVQ_RS=2198", self.c)
        self.assertIn('qwen3) OFF_C="RLKV_SCHED_OFFLINE_P_US=267 RLKV_SCHED_OFFLINE_RS_MBPS=1376"', self.c)

    def test_the_switches_per_arm(self):
        self.assertIn('NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"; ENV_X="$ENV_X $NP_ENV"', self.c)
        self.assertIn('ENV_H="$ENV_H $FAST_ENV"; ENV_X="$ENV_X $FAST_ENV $DEVQ_ENV"; ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"', self.c)
        self.assertIn('ENV_H="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $LOAD_ALL_ENV $FIX_ENV $PREFETCH_ENV"', self.c)
        self.assertIn('LOAD_ALL_ENV="RLKV_SCHED_COIN=1.0 RLKV_SCHED_COIN_SEED=165"', self.c)
        self.assertIn("for K in N A H X S; do", self.c)
        self.assertIn('case $K in N|A) WANT="0 0";; H) WANT="1 0";; X|S) WANT="1 1";; esac', self.c)
        self.assertLess(self.c.index('ENV_H="$TIMERS_ENV'), self.c.index('ENV_H="$ENV_H $FAST_ENV"'))   # defined before it is extended
        self.assertRegex(self.c, r'case "\$KIND" in N\) E="\$ENV_N";; A\) E="\$ENV_A";; H\) E="\$ENV_H";;')

    def test_the_writer_and_the_open_loop_are_t270s(self):
        for line in ('COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100', 'COTENANT_RATE=max; COTENANT_MODE=fixed',
                     '--arrivals poisson --rate $RATE --burst 1 --timeout 1800 --label lmcache --limit $LM_REQS', 'K_TOKENS=8192'):
            self.assertIn(line, self.c); self.assertIn(line, self.donor)

    def test_its_own_reader_and_markers(self):
        self.assertIn("tools/t271_analysis.py", self.c); self.assertNotIn("tools/t270_analysis.py", self.c)
        self.assertIn('echo "=== T271 COMPLETE', self.c); self.assertIn("logs/t271_rate_sweep_${SUFFIX}${PHASE}_chain.log", self.c)
        self.assertIn("--unit=rlkv-t271-${ARM}", self.c)


class TheLauncher(unittest.TestCase):
    c = code("scripts/gated_t271_launch.sh")

    def test_held_until_the_users_word(self):
        self.assertIn("[ -f logs/T271_GO ] || touch logs/T271_HOLD", self.c)
        self.assertIn('[ -f logs/T271_GO ] || stop "logs/T271_GO is absent', self.c)

    def test_no_predecessor_and_nothing_after(self):
        self.assertNotIn("PRED=", self.c); self.assertNotIn("t265_launch.log", self.c)
        self.assertEqual(self.c.count("bash \"$RUNNER\""), 1)
        self.assertIn('echo "=== T271 FINISHED', self.c)

    def test_six_sessions_two_a_rate_in_opposite_orders(self):
        m = re.search(r'RLKV_T271_SESSIONS:-([^}]*)\}"; NS=0', self.c).group(1).split("|")
        got = [tuple(x.split()) for x in m]
        self.assertEqual(got, [("qwen3", "qr1", "forward", "0.32"), ("qwen3", "qr2", "reverse", "0.45"), ("qwen3", "qr3", "forward", "0.59"),
                               ("qwen3", "qr4", "reverse", "0.32"), ("qwen3", "qr5", "forward", "0.45"), ("qwen3", "qr6", "reverse", "0.59")])
        for rate in ("0.32", "0.45", "0.59"):
            self.assertEqual(sorted(o for _, _, o, r in got if r == rate), ["forward", "reverse"])

    def test_the_clock_lock_is_checked_before_the_gate_and_each_session(self):
        self.assertEqual(self.c.count("tools/clock_lock_check.py"), 2)
        self.assertLess(self.c.index("tools/clock_lock_check.py"), self.c.index("tools/chain_gate.sh"))
        self.assertIn("models--Qwen--Qwen3-8B/snapshots", self.c)
        self.assertIn("for A in $(for K in n a h x s; do for S in 1 2 3 4 5 6; do echo lm_qr${S}w${K}_s16b4; done; done); do", self.c)


class TheReader(unittest.TestCase):
    def test_sessions_rates_and_switches(self):
        self.assertEqual(T.RATES, (0.32, 0.45, 0.59))
        self.assertEqual(T.SESSIONS, {0.32: ("lm_qr1", "lm_qr4"), 0.45: ("lm_qr2", "lm_qr5"), 0.59: ("lm_qr3", "lm_qr6")})
        self.assertEqual(T.REG, {"n": (0, 0, 0, 0), "a": (0, 0, 0, 0), "h": (1, 0, 0, 0), "x": (1, 1, 0, 1), "s": (1, 1, 1, 1)})
        self.assertEqual(T.arm_name("lm_qr1", "h"), "lm_qr1wh_s16b4")
        self.assertAlmostEqual(T.R_S, 1.81)

    def _sess(self, means, noise=0.0, seed=0):
        import random
        rng = random.Random(seed)
        return {k: {"arm": f"x{k}", "bad": [], "mean": m, "by": {i: m + rng.gauss(0, noise) for i in range(1000)}} for k, m in means.items()}

    def test_q1_follows_and_q2_holds_on_a_clear_lead(self):
        m = {"n": 5.0, "a": 50.0, "h": 30.0, "x": 4.0, "s": 3.0}
        r = T.rate_reading(0.45, [self._sess(m, 0.5, 1), self._sess(m, 0.5, 2)])
        self.assertEqual((r["best"], r["better"], r["q1"], r["q2"], r["sound"]), ("x", "n", "FOLLOWS", "HOLDS", True))

    def test_behind_beyond_the_noise(self):
        m = {"n": 5.0, "a": 50.0, "h": 30.0, "x": 6.0, "s": 7.0}
        r = T.rate_reading(0.45, [self._sess(m, 0.3, 1), self._sess(m, 0.3, 2)])
        self.assertEqual((r["q1"], r["q2"]), ("BEHIND", "BEHIND"))

    def test_running_until_both_sessions_are_in(self):
        m = {"n": 5.0, "a": 50.0, "h": 30.0, "x": 4.0, "s": 3.0}
        one = self._sess(m, 0.5, 1)
        r = T.rate_reading(0.32, [one, {k: (v if k != "s" else None) for k, v in self._sess(m, 0.5, 2).items()}])
        self.assertEqual((r["q1"], r["q2"], r["sound"]), ("RUNNING", "RUNNING", None))

    def test_not_read_and_a_technical_trigger(self):
        m = {"n": 5.0, "a": 50.0, "h": 30.0, "x": 4.0, "s": 3.0}
        s1, s2 = self._sess(m, 0.2, 1), self._sess(m, 0.2, 2)
        s2["h"]["bad"] = ["GPU clock 1860 MHz under load, the lock (1,800) was off"]
        r = T.rate_reading(0.59, [s1, s2])
        self.assertEqual((r["q1"], r["q2"], r["sound"]), ("NOT READ", "NOT READ", False))
        s3 = self._sess({**m, "s": 3.0}, 0.2, 3); s4 = self._sess({**m, "s": 1.0}, 0.2, 4)   # s - x -1 against -3: beyond their noise
        r = T.rate_reading(0.59, [s3, s4])
        self.assertFalse(r["sound"]); self.assertTrue(any("differs between the sessions" in w for w in r["why"]))

    def test_the_clock_check_reads_gpu_state_under_load(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "gpu_state.csv")
            with open(p, "w") as fh:
                fh.write("t,gpu,temp_c,util_pct,mem_util_pct,power_w,clock_gr_mhz\n100,0,60,99,1,300,1800\n101,1,60,98,1,300,1800\n"
                         "102,0,60,10,1,90,1950\n103,1,60,95,1,300,1860\n200,0,60,99,1,300,1900\n")
            self.assertEqual(T.clock_max((100, 102), p), 1800.0)          # the idle 1,950 sample does not count
            self.assertEqual(T.clock_max((100, 150), p), 1860.0)
            self.assertIsNone(T.clock_max(None, p)); self.assertIsNone(T.clock_max((300, 400), p))
        finally:
            shutil.rmtree(d)


class TheClockCheck(unittest.TestCase):
    def test_locked_unlocked_and_no_load(self):
        self.assertTrue(CL.verdict([(0, 1800, 99), (1, 1800, 70), (0, 1950, 5)])[0])
        ok, per, why = CL.verdict([(0, 1800, 99), (1, 1860, 72)])
        self.assertFalse(ok); self.assertIn("GPU 1 (1860 MHz)", why)
        self.assertFalse(CL.verdict([(0, 210, 0), (1, 210, 0)])[0])


class TheRegistration(unittest.TestCase):
    def test_note_names_the_case_the_rates_and_the_bars(self):
        n = read("docs/notes/t271_rate_sweep_qwen3_2026-11-22.md")
        for s in ("0.32 / 0.45 / 0.59", "0.550", "0.493", "0.631", "0.646", "1.81 s", "Q1", "Q2", "LOCKED at 1,800 MHz", "qr1 0.32 fwd"):
            self.assertIn(s, n)


if __name__ == "__main__":
    unittest.main()
