"""T114b (2026-09-23): the host-CPU pair -- T114's anchor cell under `performance` and under `power-saver`, chained behind T115.

Pulled forward from Thursday night on the user's word ("pull t114b forward to tonight, chain it behind t115"). What is pinned:
  * the machinery is T114's runner VERBATIM except the unit name -- the machinery that produced an anchor exact to the ms;
  * the profile is set AROUND lm_run: the hold is placed before power-saver is set and released after `performance` is re-set,
    the EXIT trap does the same, and the control runs FIRST under the keeper's pin;
  * the treatment env reaches the CLIENT (RLKV_HOST_PROFILE through $EXTRA) and is a stamped key, so the pair cannot read as
    an A/A (T59 -- the defect T114's timers and T110's K knob both had);
  * the marker the effect gate keys on is written BEFORE the arm and closed after it;
  * the effect gate judges the profile BY EFFECT from logs/host_state.csv: a re-pin mid-arm FAILs (08-28 21:24:51, the keeper
    defeating the experiment it guards), a dead sampler FAILs (a guard that is not running is a guard that passes), a clean
    window PASSes -- and it does so on EVERY return path of the judgement, the stock arm's included;
  * the launcher waits on T115's marker, its hold waits rather than refuses, another user's busy process refuses (the knob is
    machine-wide), and everything after the quiet wait is T115's launcher verbatim except the named changes;
  * the watchdog's default list carries the launcher; the analysis prints its registration before any number.
"""
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
R = "scripts/t114b_host_cpu.sh"
L = "scripts/gated_t114b_launch.sh"
T114 = "scripts/t114_gpu_load_sweep.sh"
L115 = "scripts/gated_t115_launch.sh"


def read(rel):
    with open(os.path.join(REPO, rel)) as fh:
        return fh.read()


class TheRunner(unittest.TestCase):
    def test_the_machinery_is_t114s_verbatim_except_the_unit_name(self):
        def mach(text, end):
            a = text.index('Q=0\nsay "waiting for 5 quiet minutes (no engine)"\n'); return text[a:text.index(end, a)]
        ours = mach(read(R), "\nphase_$PHASE\n#").replace("rlkv-t114b-", "rlkv-t114-")
        theirs = mach(read(T114), "\nphase_$PHASE\n#")
        self.assertEqual(ours.rstrip("\n"), theirs.rstrip("\n"))

    def test_the_profile_is_set_around_lm_run_with_the_keeper_held(self):
        t = read(R)
        fn = t[t.index("run_profiled() {"):t.index("run_profiled ${LMP}_s8b4 ")]
        order = ["touch logs/PROFILE_HOLD", 'powerprofilesctl set "$PROF"', 'logs/.host_profile_${ARM}"', 'lm_run "$ARM" 0',
                 "printf 'end=", "powerprofilesctl set performance", "rm -f logs/PROFILE_HOLD"]
        idx = [fn.index(x) for x in order[:-1]] + [fn.rindex(order[-1])]   # the LAST release: the abort branches release too
        self.assertEqual(idx, sorted(idx), "hold -> set -> marker -> arm -> close marker -> re-pin -> release")
        self.assertIn('[ "$(powerprofilesctl get)" = "$PROF" ] ||', fn, "the set is checked by reading it back")
        self.assertIn('if [ "$PROF" != performance ]; then touch logs/PROFILE_HOLD', fn, "the keeper is held only for a profile that is not its pin")

    def test_the_exit_trap_re_pins_performance_and_releases_the_hold(self):
        t = read(R)
        self.assertIn("restore_profile() { sudo -n powerprofilesctl set performance 2>/dev/null; rm -f logs/PROFILE_HOLD; }", t)
        self.assertIn("trap 'restore_profile; rmdir \"$LOCK\" 2>/dev/null' EXIT", t)
        self.assertNotIn("powerprofilesctl set balanced", t, "T114 restores balanced and lets the keeper re-pin; here the keeper is held")

    def test_the_control_runs_first_under_the_pin_then_power_saver(self):
        t = read(R)
        a = re.search(r"^run_profiled \$\{LMP\}_s8b4 +performance$", t, re.M)
        b = re.search(r"^run_profiled \$\{LMP\}_s8b4_saver +power-saver$", t, re.M)
        self.assertTrue(a and b); self.assertLess(a.start(), b.start())
        self.assertIn("MNS=4; SCHED=stoch_a; lm_run", t, "the anchor cell: stoch_a at B=4, disk 0")
        self.assertRegex(t, r'lm_run "\$ARM" 0 "\$TIMERS_ENV RLKV_HOST_PROFILE=\$PROF"')

    def test_the_treatment_env_reaches_the_client_that_writes_provenance(self):
        t = read(R)
        client = t[t.index("RLKV_TTFT_FEED="):t.index('--out "$PWD/results')]
        self.assertIn("$EXTRA", client)
        self.assertIn('"RLKV_HOST_PROFILE",', read("tools/provenance.py"), "the profile must be a stamped key")

    def test_it_refuses_without_the_keeper_or_under_a_foreign_hold(self):
        t = read(R)
        pre = t[:t.index('say "waiting for 5 quiet minutes')]
        self.assertRegex(pre, r'pgrep -f "\^bash tools/profile_keeper\\\.sh" >/dev/null \|\| \{ say "ABORT')
        self.assertIn('[ -f logs/PROFILE_HOLD ] && { say "ABORT', pre)

    def test_the_registration_and_the_three_predictions_are_in_the_header(self):
        head = read(R)[:6000].lower()
        for word in ("pre-registered", "prediction", "(a)", "(b)", "(c)", "verified by effect", "deliverable", "08-28 21:24:51"):
            self.assertIn(word, head, word)

    def test_the_verify_lines_ask_the_gate_by_effect_and_the_analysis_runs_last(self):
        t = read(R)
        self.assertIn("host profile by effect: $(.venv/bin/python3 tools/effect_gate.py \"$ARM\" --at 1000", t)
        self.assertLess(t.index("ENOSPC lines=$(grep -c 'Errno 28'"), t.rindex("t114b_analysis.py"), "the analysis is the last step")
        self.assertIn("=== T114B COMPLETE $PHASE", t)

    def test_it_parses_and_names_no_engine_or_client_in_full(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        t = read(R)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)


class TheGate(unittest.TestCase):
    """host_profile_by_effect, on synthetic markers and host_state rows."""
    HDR = "t,load1,psi_cpu_some,psi_cpu_full,psi_mem_some,psi_mem_full,psi_io_some,psi_io_full,pswpin,pswpout,cpu_mhz_mean,cpu_tctl_c,epp,profile,swap_used_mb\n"

    def setUp(self):
        import effect_gate
        self.g = effect_gate
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        os.makedirs(os.path.join(self.tmp.name, "logs"))

    def files(self, profile, rows, start=1000, end=None):
        mk = os.path.join(self.tmp.name, "logs", ".host_profile_x")
        with open(mk, "w") as fh:
            fh.write(f"profile={profile} start={start}\n" + (f"end={end}\n" if end else ""))
        csv = os.path.join(self.tmp.name, "logs", "host_state.csv")
        with open(csv, "w") as fh:
            fh.write(self.HDR)
            for t, prof, mhz in rows:
                fh.write(f"{t},1,0,0,0,0,0,0,0,0,{mhz},80,{prof},{prof},0\n")
        return mk, csv

    def test_no_marker_means_no_opinion(self):
        self.assertIsNone(self.g.host_profile_by_effect("x", marker=os.path.join(self.tmp.name, "logs", ".host_profile_x")))

    def test_a_clean_window_passes_with_the_mhz_note(self):
        mk, csv = self.files("power-saver", [(1030, "performance", 3000), (1100, "power-saver", 1500), (1200, "power-saver", 1600)], end=1300)
        out = self.g.host_profile_by_effect("x", marker=mk, csv_path=csv)
        self.assertEqual([k for k, _ in out], ["ok", "note"])
        self.assertIn("all 2 host_state rows", out[0][1]); self.assertIn("mean 1,550", out[1][1])

    def test_a_re_pin_mid_arm_fails_and_names_the_second(self):
        mk, csv = self.files("power-saver", [(1100, "power-saver", 1500), (1160, "performance", 3000), (1220, "power-saver", 1500)], end=1300)
        out = self.g.host_profile_by_effect("x", marker=mk, csv_path=csv)
        self.assertEqual(out[0][0], "fail"); self.assertIn("1 of 3 rows read 'performance'", out[0][1]); self.assertIn("first at 1160", out[0][1])

    def test_a_dead_sampler_fails_rather_than_passes(self):
        mk, csv = self.files("power-saver", [(1100, "power-saver", 1500)], end=1300)
        out = self.g.host_profile_by_effect("x", marker=mk, csv_path=csv)
        self.assertEqual(out[0][0], "fail"); self.assertIn("1 host_state row(s) inside the arm", out[0][1])

    def test_rows_after_the_close_and_inside_the_grace_are_ignored(self):
        mk, csv = self.files("power-saver", [(1030, "performance", 3000), (1100, "power-saver", 1500), (1200, "power-saver", 1500),
                                             (1400, "performance", 3000)], end=1300)
        out = self.g.host_profile_by_effect("x", marker=mk, csv_path=csv)
        self.assertEqual(out[0][0], "ok")

    def test_without_a_close_the_window_runs_to_now(self):
        mk, csv = self.files("power-saver", [(1100, "power-saver", 1500), (1200, "power-saver", 1500), (1400, "performance", 3000)])
        self.assertEqual(self.g.host_profile_by_effect("x", marker=mk, csv_path=csv, now=1500)[0][0], "fail")
        self.assertEqual(self.g.host_profile_by_effect("x", marker=mk, csv_path=csv, now=1300)[0][0], "ok")

    def test_judge_carries_the_verdict_on_every_return_path(self):
        """The stock arm returns early from the body; the wrapper must still hold it to its declared profile."""
        self.files("performance", [(1100, "performance", 3000), (1160, "power-saver", 1500)], end=1300)
        cwd = os.getcwd(); os.chdir(self.tmp.name); self.addCleanup(os.chdir, cwd)
        text = "STOCK VLLM ARM\n" + "200 OK\n" * 5
        verdict, lines = self.g.judge("x", text, 0, lmcache=False)
        self.assertEqual(verdict, "FAIL")
        self.assertTrue(any("FAIL  host profile by effect" in l for l in lines), lines)
        self.files("performance", [(1100, "performance", 3000), (1160, "performance", 3000)], end=1300)
        verdict, lines = self.g.judge("x", text, 0, lmcache=False)
        self.assertTrue(any("PASS  host profile by effect" in l for l in lines), lines)


class TheLauncher(unittest.TestCase):
    def test_it_waits_on_t115s_finished_marker_and_stops_on_its_refusal(self):
        t = read(L)
        self.assertIn('until grep -q "=== T115 FINISHED" logs/t115_launch.log', t)
        self.assertIn('grep -qE "=== T115 NOT RUN"', t)

    def test_the_hold_waits_and_a_foreign_busy_process_refuses_before_the_quiet_wait(self):
        t = read(L)
        self.assertIn("while [ -f logs/T114B_HOLD ]; do", t)
        self.assertNotIn('stop "logs/T114B_HOLD present"', t)
        self.assertLess(t.index("while [ -f logs/T114B_HOLD ]"), t.index("FOREIGN=$("))
        self.assertLess(t.index("FOREIGN=$("), t.index("Q=0; while [ $Q -lt 12 ]; do"))
        self.assertIn('[ -z "$FOREIGN" ] || stop', t)

    def test_everything_after_the_quiet_wait_is_t115s_launcher_up_to_the_session_loop(self):
        def part(text):
            a = text.index("Q=0; while [ $Q -lt 12 ]; do"); return text[a:text.index("RC_ALL=0\n", a)]
        ours = part(read(L)); theirs = part(read(L115))
        for a, b in (("T114b is NOT started", "T115 is NOT started"), ("t114b host-cpu pair", "t115 ssd term"),
                     ("=== T114B NOT RUN", "=== T115 NOT RUN"), ("llama: performance then power-saver", "llama then qwen")):
            ours = ours.replace(a, b)
        self.assertEqual(ours, theirs)

    def test_the_session_is_llama_only_through_the_runner_and_marks_finished(self):
        t = read(L)
        self.assertIn("for PHASE in llama; do", t)
        self.assertIn('bash "$RUNNER" "$PHASE"; RC=$?', t)
        self.assertIn("RUNNER=scripts/t114b_host_cpu.sh", t)
        self.assertIn('echo "=== T114B FINISHED (worst runner exit $RC_ALL) ==="', t)
        self.assertLess(t.index("[ -f logs/T114B_HOLD ] && { say"), t.index('bash "$RUNNER"'), "the hold is honoured inside the loop too")

    def test_it_parses_is_not_named_like_a_runner_and_names_no_engine(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(L)))
        t = read(L)
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)


class TheWatchdogAndTheAnalysis(unittest.TestCase):
    def test_the_watchdog_watches_the_launcher_by_default(self):
        self.assertIn('"scripts/gated_t114b_launch.sh|logs/t114b_launch.log|=== T114B FINISHED"', read("tools/launcher_watchdog.sh"))

    def test_the_analysis_reads_the_mhz_from_a_real_shaped_note(self):
        """09-23 21:52: the live analysis crashed on 'cpu_mhz_mean over the arm: mean 2,151, ...' -- it split on the first
        'mean ', which is inside the counter's name. The test that would have caught it never built a marker."""
        import t114b_analysis as A
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        os.makedirs(os.path.join(tmp.name, "logs"))
        with open(os.path.join(tmp.name, "logs", ".host_profile_lm_t_s8b4_saver"), "w") as fh:
            fh.write("profile=power-saver start=1000\nend=1300\n")
        with open(os.path.join(tmp.name, "logs", "host_state.csv"), "w") as fh:
            fh.write(TheGate.HDR)
            for t, mhz in ((1100, 2000), (1200, 2302)):
                fh.write(f"{t},1,0,0,0,0,0,0,0,0,{mhz},80,power,power-saver,0\n")
        real = A.REPO; A.REPO = tmp.name; self.addCleanup(setattr, A, "REPO", real)
        lines, mhz = A.host_rows("lm_t_s8b4_saver")
        self.assertEqual(mhz, 2151.0)
        self.assertTrue(any("all 2 host_state rows" in l for l in lines), lines)

    def test_the_analysis_prints_its_registration_before_any_number(self):
        import t114b_analysis as A
        for word in ("(a)", "(b)", "(c)", "verified", "VALID iff"):
            self.assertIn(word, A.REGISTRATION, word)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            A.main(["lm_zz_nothing", "--phase", "llama"])
        out = buf.getvalue()
        self.assertLess(out.index("REGISTERED PREDICTIONS"), out.index("not banked"))
        self.assertIn("INVALID: no host profile marker", out)
        self.assertIn("arms banked: 0 of 2", out)


if __name__ == "__main__":
    unittest.main()
