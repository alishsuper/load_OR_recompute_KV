"""T272 (2026-11-25): step 10 on the Kingston -- scripts/t272_kingston_sweep_llama31.sh, scripts/gated_t272_launch.sh,
tools/t272_analysis.py and the registration. Pinned: the runner is T257's Kingston runner with T258's writers at levels 0 and 4, five
arms (n a e x s) with the current implementation (T262's switches) and the Kingston's own constants, and the space that fits the system
disk; the launcher is held on logs/T272_GO, needs the window, checks the clock lock, runs four blocks and nothing after itself; the
reader's sessions, banners, bars and the two-session rule. Must survive its own run: no absence of its own files is pinned."""
import os
import random
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t272_analysis as T  # noqa: E402


def read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def code(p):
    return "\n".join(l for l in read(p).splitlines() if not l.lstrip().startswith("#"))


RUN = "scripts/t272_kingston_sweep_llama31.sh"
LAUNCH = "scripts/gated_t272_launch.sh"


class TheRunner(unittest.TestCase):
    c = code(RUN)

    def test_it_parses(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, RUN)]).returncode, 0)

    def test_levels_zero_and_four_only(self):
        self.assertIn('case "$COTENANT_N" in 0|4) ;;', self.c)

    def test_five_arms_n_a_e_x_s_forward(self):
        m = re.search(r'^LIST="(.*?)"', self.c, re.M).group(1).split()
        self.assertEqual([x.split("|")[-1] for x in m], ["N", "A", "E", "X", "S"])
        self.assertEqual([x.split("|")[4] for x in m], ["1000"] * 5)

    def test_the_current_implementation_per_arm(self):
        self.assertIn('ENV_E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV $OFF_ENV"', self.c)
        self.assertIn('ENV_E="$ENV_E $FAST_ENV"; ENV_X="$ENV_X $FAST_ENV $DEVQ_ENV"; ENV_S="$ENV_S $FAST_ENV $DEVQ_ENV RLKV_PREFETCH_RR_DEVQ=1"', self.c)
        self.assertIn('NP_ENV="RLKV_SCHED_DEVQ_NOPROBE=1"; ENV_S="$ENV_S $NP_ENV"; ENV_X="$ENV_X $NP_ENV"', self.c)
        self.assertIn("for K in N A E X S; do", self.c)
        self.assertIn('case $K in N|A) WANT="0 0";; E) WANT="1 0";; X|S) WANT="1 1";; esac', self.c)
        self.assertNotIn("ENV_H", self.c); self.assertNotIn('E="$ENV_Q";; S)', self.c.split("for K in N A E X S")[1].split("done")[0])

    def test_the_kingstons_constants(self):
        self.assertIn("DEVQ_RS=2800; DEVQ_LAT=2.5", self.c)
        self.assertIn('RLKV_SCHED_DEVQ_LAT_MS=$DEVQ_LAT RLKV_SCHED_DEVQ_RS_MBPS=$DEVQ_RS', self.c)
        self.assertIn('TIER_DEV=$(basename "$TIER_NVME")', self.c)
        self.assertIn('lat_ms=$DEVQ_LAT ")', self.c)
        self.assertIn('llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2800"', self.c)

    def test_k6_level_four_writes_120_gb_a_start(self):
        self.assertIn('[ "$COTENANT_N" = 4 ] && COTENANT_MAX_GB=120', self.c)
        self.assertIn('{ [ "$COTENANT_MAX_GB" = 430 ] || { [ "$COTENANT_N" = 4 ] && [ "$COTENANT_MAX_GB" = 120 ]; }; }', self.c)
        self.assertLess(self.c.index('COTENANT_N=${4:-}'), self.c.index('[ "$COTENANT_N" = 4 ] && COTENANT_MAX_GB=120'))   # the level is known first

    def test_t260_summary_sums_the_per_window_counters(self):
        # 11-26: the summary printed the LAST window's value (0) for every arm; the counters are per window and must be summed
        import subprocess, tempfile
        fn = next(l for l in self.c.splitlines() if l.startswith("wsum() {"))
        line = next(l for l in self.c.splitlines() if 'say "  T260 $ARM: fast-split banner=' in l)
        self.assertNotIn("$(wstat sched_", line)
        self.assertIn('$(wsum sched_devq_busy "$SL")', line)
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as fh:
            fh.write("x sched_devq_busy=5 y\nx sched_devq_busy=7 y\nx sched_devq_busy=0 y\n")
        try:
            out = subprocess.run(["bash", "-c", fn + '\nwsum sched_devq_busy "$1"', "_", fh.name], capture_output=True, text=True).stdout.strip()
            self.assertEqual(out, "12")
        finally:
            os.unlink(fh.name)

    def test_the_space_fits_the_system_disk(self):
        self.assertIn("phase_llama31() { MODEL=unsloth/Llama-3.1-8B-Instruct; TP=2; KV_BYTES=4294967296; LM_DISK_GB=100; }", self.c)
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=75", self.c)
        self.assertIn("local NEED=$((TP * LM_DISK_GB + 50 + COTENANT_FOOT_GB * COTENANT_N + K2_MIN_FREE_GB))", self.c)
        self.assertEqual(2 * 100 + 50 + 4 * 75 + 100, 650)
        self.assertIn('[ "${FREE:-0}" -ge 650 ]', self.c)
        self.assertIn('touch "logs/.t272_nospace_${ARM}"', self.c)

    def test_every_kingston_guard_is_kept(self):
        for line in ("K2_ROOT=/home/alisher/kingston_tier; K2_MIN_FREE_GB=100", "= kingston ]", "k2_guard \"$ARM\" & FG_PID=$!",
                     "sudo -n /usr/sbin/fstrim -v /", 'k2_ref "$ARM"', "[ -f logs/T272_GO ] ||", "RLKV_T272_WINDOW", "K2 THERMAL"):
            self.assertIn(line, self.c)

    def test_every_writer_is_started_logged_and_stopped(self):
        self.assertIn('for K_ in $(seq 1 "$COTENANT_N"); do', self.c)
        self.assertIn('echo "$!" >> "logs/.t272_ct_pid_${ARM}"', self.c)
        self.assertIn('for D in $(cat "logs/.t272_ct_pid_${ARM}" 2>/dev/null); do', self.c)
        self.assertIn('say "  $ARM: co-tenant $K_ did not run as registered -- not banked"', self.c)
        self.assertIn('for P_ in $CT_PIDS; do kill -TERM "$P_" 2>/dev/null; done;', self.c)

    def test_its_own_names_reader_and_markers(self):
        for bad in ("t257", "T257_", "RLKV_T257", "logs/.t257"):
            self.assertNotIn(bad, self.c)
        self.assertIn('tools/t272_analysis.py --session "$LMP" "$COTENANT_N"', self.c)
        self.assertIn('echo "=== T272 COMPLETE $PHASE $SUFFIX level=$COTENANT_N', self.c)
        self.assertIn("--unit=rlkv-t272-${ARM}", self.c)


class TheLauncher(unittest.TestCase):
    c = code(LAUNCH)

    def test_it_parses(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, LAUNCH)]).returncode, 0)

    def test_held_until_the_users_word_and_the_window(self):
        self.assertIn("[ -f logs/T272_GO ] || touch logs/T272_HOLD", self.c)
        self.assertIn('[ -n "${RLKV_T272_WINDOW:-}" ] || stop', self.c)

    def test_four_blocks_two_sessions_opposite_orders(self):
        m = re.search(r'RLKV_T272_SESSIONS:-([^}]*)\}"; NS=0', self.c).group(1).split("|")
        self.assertEqual([tuple(x.split()) for x in m], [("llama31", "kz10", "forward", "0"), ("llama31", "kz15", "forward", "4"),
                                                         ("llama31", "kz25", "reverse", "4"), ("llama31", "kz20", "reverse", "0")])   # K6

    def test_the_clock_lock_twice_and_nothing_after(self):
        self.assertEqual(self.c.count("tools/clock_lock_check.py"), 2)
        self.assertEqual(self.c.count('bash "$RUNNER"'), 1)
        self.assertIn('echo "=== T272 FINISHED', self.c)
        self.assertIn('[ "$RC" = "5" ] && { say "the window closed', self.c)
        for bad in ("t271", "qwen3"):
            self.assertNotIn(bad, self.c)


class TheReader(unittest.TestCase):
    def test_sessions_kinds_and_constants(self):
        self.assertEqual(T.LEVELS, (0, 4))
        self.assertEqual(T.SESSIONS, {0: ("lm_kz10", "lm_kz20"), 4: ("lm_kz15", "lm_kz25")})   # K6: kz14 is void
        self.assertEqual((T.VOID, T.CAP_GB[4]), (("lm_kz14",), 120))
        self.assertEqual(T.KINDS, ("n", "a", "e", "x", "s"))
        self.assertEqual((T.DRIVE, T.SERIAL), ("kingston", "50026B7686498AE0"))
        self.assertEqual(T.arm_name("lm_kz14", "s"), "lm_kz14vs_s16b4")
        self.assertIn("SCHED DEVICE QUIET PRICING ACTIVE dev=nvme0n1 lat_ms=2.5 ", T.BANNERS["x"][0])
        self.assertIn("PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE", T.BANNERS["s"][0])
        self.assertIn("SCHED OFFLINE ESTIMATE ACTIVE", T.BANNERS["e"][0])

    def test_writer_logs_per_level(self):
        self.assertEqual(T.writer_logs("A", 0, "/r"), [])
        self.assertEqual([os.path.basename(p) for p in T.writer_logs("A", 4, "/r")], ["cotenant_A.log", "cotenant_A_2.log", "cotenant_A_3.log", "cotenant_A_4.log"])

    def _block(self, means, noise, seed):
        rng = random.Random(seed)
        return {k: {"arm": f"lm_z{k}", "bad": [], "whole": m, "by": {i: m + rng.gauss(0, noise) for i in range(1000)}} for k, m in means.items()}

    def test_q1_q2_follow_and_behind(self):
        m = {"n": 20.0, "a": 12.0, "e": 12.5, "x": 11.9, "s": 11.0}   # x a hair ahead of a: FOLLOWS (a +0.1 gap at this noise is BEHIND)
        r = T.level_reading(0, [self._block(m, 0.5, 1), self._block(m, 0.5, 2)], [{}, {}])
        self.assertEqual((r["better"], r["best"], r["q1"], r["q2"]), ("a", "x", "FOLLOWS", "FOLLOWS"))
        m2 = {"n": 20.0, "a": 30.0, "e": 29.0, "x": 23.0, "s": 24.0}
        r = T.level_reading(4, [self._block(m2, 0.3, 1), self._block(m2, 0.3, 2)], [{}, {}])
        self.assertEqual((r["better"], r["q1"], r["q2"]), ("n", "BEHIND", "BEHIND"))

    def test_running_until_both_sessions_and_the_trigger(self):
        m = {"n": 20.0, "a": 12.0, "e": 12.5, "x": 12.1, "s": 11.0}
        r = T.level_reading(0, [self._block(m, 0.5, 1)], [{}])
        self.assertEqual((r["q1"], r["q2"]), ("RUNNING", "RUNNING"))
        b1 = self._block(m, 0.2, 1); b2 = self._block({**m, "x": 15.0}, 0.2, 2)
        r = T.level_reading(0, [b1, b2], [{}, {}])
        self.assertTrue(any("differs between the sessions" in w for w in r["why"]))

    def test_the_throttle_note(self):
        blk = {k: {"arm": k} for k in "naexs"}
        self.assertIsNone(T.throttle_note(blk, {k: (100, 10, 1, 1) for k in "naexs"}))
        th = {k: (100, 10, 1, 1) for k in "naexs"}; th["x"] = (300, 10, 1, 1)
        self.assertIn("throttled", T.throttle_note(blk, th))
        self.assertEqual(T.throttle_note(blk, {}), "a throttling stamp is missing")


    def test_the_writer_check_reads_the_levels_cap(self):
        import tempfile, shutil
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "c.log")
            with open(p, "w") as fh:
                fh.write("12:00:00 COTENANT ON at feed 250\nDONE 120000000000 1 0 ''\n12:10:00 COTENANT ON at feed 750\nDONE 119500000000 1 0 ''\n")
            w = T.writer_ok(p, 120)
            self.assertEqual(w["gb"], [120.0, 119.5])
            self.assertNotIn("bytes per start", w["why"])
            self.assertIn("bytes per start", T.writer_ok(p, 430)["why"])
        finally:
            shutil.rmtree(d)


class TheRegistration(unittest.TestCase):
    def test_note_names_the_pilot_the_constants_and_the_bars(self):
        n = read("docs/notes/t272_kingston_sweep_2026-11-25.md")
        for s in ("4,990 (4,737)", "251 (202)", "RLKV_SCHED_DEVQ_LAT_MS=2.5", "RLKV_SCHED_DEVQ_RS_MBPS=2800", "650 GB", "**Q1**", "**Q2**",
                  "CROSSOVER", "kz10 (forward, level 0)", "THROTTLE NOTE", "Amendment 11-25 21:50", "120 GB a writer a start", "lm_kz15"):
            self.assertIn(s, n)


if __name__ == "__main__":
    unittest.main()
