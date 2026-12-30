"""A refused start ends the session and the launcher: the sweep over the number of clients (T290) and the just-in-time preload
in the main run (T291), as the trace runs on two models (T292) already do (12-30).

WHY THIS EXISTS. In both runners a GPU preflight that refused an arm's start (another user's process on a GPU) only wrote
"PREFLIGHT FAILED" and returned: no hold, no alert. The cell loop went on to the next arm, the runner exited 0, and the launcher
went on to the next session -- every arm of every session was offered to a machine that was not free, and the launcher finished
with "worst runner exit 0". The same for GPUs that could not be freed after a failed start. The T292 runner and launcher were
given the stop on 12-28 (T292-5); these two are the launchers a later session of the sweep or of the 6 s margin would use.

THE RULE, the same in the three: a refused start sets the task's hold file and logs/ARM_ALERT; the cell loop reads the task's
hold, logs/ARM_ALERT, logs/GPU_HOLD and logs/DRIVE_HOLD before every cell and stops; a stopped runner exits 3; the launcher does
not start a session after a runner that did not exit 0, nor while one of the four files exists.

Nothing here reads a file a run creates; the loops run in an empty directory against stand-ins.
"""
import os
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*p):
    with open(os.path.join(REPO, *p), encoding="utf-8") as fh:
        return fh.read()


def clean_env():
    return {k: v for k, v in os.environ.items() if not k.startswith("RLKV_")}


TASKS = {
    "T290": {"run": read("experiments", "client_count_sweep", "run_client_count_sweep.sh"),
             "launch": read("experiments", "client_count_sweep", "launch_client_count_sweep.sh"),
             "sessions": ["dynamic zx forward 8", "dynamic zy forward 4"]},
    "T291": {"run": read("experiments", "just_in_time_preload", "run_just_in_time_main_run.sh"),
             "launch": read("experiments", "just_in_time_preload", "launch_just_in_time_main_run.sh"),
             "sessions": ["dynamic zx forward", "dynamic zy forward"]},
}
HOLDS = ("{T}_HOLD", "ARM_ALERT", "GPU_HOLD", "DRIVE_HOLD")


class ARefusedStartSetsTheHoldAndTheAlert(unittest.TestCase):
    def test_the_three_refusals(self):
        for T, d in TASKS.items():
            run = d["run"]
            for l in ('.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED for $ARM -- the arm is not started; logs/%s_HOLD set (the user decides)"; '
                      'touch logs/%s_HOLD "logs/.effect_fail_${ARM}"; echo "%s_REFUSED_START $ARM' % (T, T, T),
                      'touch logs/%s_HOLD "logs/.effect_fail_${ARM}"; echo "%s_OTHER_USER $ARM' % (T, T),
                      'hard_teardown || { say "$1 ABORTING: could not free the GPUs -- logs/%s_HOLD set (the user decides)"; touch logs/%s_HOLD; echo "%s_GPUS_NOT_FREE $1' % (T, T, T)):
                hit = [x for x in run.splitlines() if l in x]
                self.assertEqual(len(hit), 1, T + ": " + l)
                self.assertIn("logs/ARM_ALERT", hit[0])
                after = run.split(hit[0], 1)[1].splitlines()[1]
                self.assertTrue("return 1" in hit[0] or after.strip() == "return 1", T + ": the arm is not started")

    def test_a_refused_preflight_is_not_retried(self):
        """The retry wrapper does not start an arm again whose no-retry marker exists; the refusal writes that marker."""
        for T, d in TASKS.items():
            line = [x for x in d["run"].splitlines() if "%s_REFUSED_START" % T in x][0]
            self.assertIn('"logs/.effect_fail_${ARM}"', line.split("echo ")[0], T)
            self.assertIn('[ -f "logs/.effect_fail_$1" ] && { say "$1 EFFECT GATE FAILED -- not retried"', d["run"], T)

    def test_the_refusal_line_runs_as_written(self):
        """The preflight line itself, with a preflight that refuses: both files are written and the function returns 1."""
        for T, d in TASKS.items():
            line = [x for x in d["run"].splitlines() if "%s_REFUSED_START" % T in x][0]
            with tempfile.TemporaryDirectory() as tmp:
                os.makedirs(os.path.join(tmp, "logs"))
                os.makedirs(os.path.join(tmp, ".venv", "bin"))
                py = os.path.join(tmp, ".venv", "bin", "python")
                with open(py, "w") as fh:
                    fh.write("#!/bin/bash\necho 'another user is on gpu0'\nexit 1\n")
                os.chmod(py, 0o755)
                script = 'say() { echo "SAID $*"; }; LOG=run.log\nlm_arm() {\n  local ARM=$1\n' + line + '\n  echo "THE ENGINE WOULD START"\n}\nlm_arm lm_zx9va_s16b4; echo "rc=$?"\n'
                r = subprocess.run(["bash", "-c", script], cwd=tmp, env=clean_env(), capture_output=True, text=True, timeout=30)
                self.assertIn("rc=1", r.stdout, T + r.stderr)
                self.assertNotIn("THE ENGINE WOULD START", r.stdout, T)
                self.assertIn("SAID PREFLIGHT FAILED for lm_zx9va_s16b4 -- the arm is not started", r.stdout, T)
                for f in ("%s_HOLD" % T, ".effect_fail_lm_zx9va_s16b4", "ARM_ALERT"):
                    self.assertTrue(os.path.exists(os.path.join(tmp, "logs", f)), T + ": " + f)
                with open(os.path.join(tmp, "logs", "ARM_ALERT")) as fh:
                    self.assertTrue(fh.read().startswith("%s_REFUSED_START lm_zx9va_s16b4 " % T), T)


class TheCellLoopStopsAtEachHold(unittest.TestCase):
    def cell_loop(self, T, cell_body, pre=""):
        """The runner's own cell loop and its last two lines, run in an empty directory against a stand-in cell; (exit, cells, log)."""
        run = TASKS[T]["run"]
        loop = 'ARMS=""; STOPPED=0' + run.split('\nARMS=""; STOPPED=0', 1)[1].split("\ndone\n", 1)[0] + "\ndone\n"
        stop = [l for l in run.splitlines() if l.startswith('[ "$STOPPED" = 1 ] && { echo "=== %s STOPPED' % T)]
        done = [l for l in run.splitlines() if l.startswith('echo "=== %s COMPLETE' % T)]
        self.assertEqual((len(stop), len(done)), (1, 1), T)
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(tmp, "logs"))
            script = ('say() { echo "$*" >> run.log; }; LOG=run.log; PHASE=dynamic; SUFFIX=zx; LEVEL=16; LM_CPU_GB=4\n'
                      'LIST="lm_zxvs_s16b4|4|stoch_a_w16|wl|200|S lm_zxvn_s16b4|4|stoch_a_w16|wl|200|N"\n'
                      'run_cell() { echo "$1" >> cells.txt; ' + cell_body + '; }\n' + pre + "\n" + loop + stop[0] + "\n" + done[0] + "\n")
            r = subprocess.run(["bash", "-c", script], cwd=tmp, env=clean_env(), capture_output=True, text=True, timeout=60)

            def text(name):
                p = os.path.join(tmp, name)
                if not os.path.exists(p):
                    return ""
                with open(p) as fh:
                    return fh.read()
            return r.returncode, text("cells.txt").split("\n")[:-1], text("run.log") + r.stderr

    def test_without_a_hold_every_cell_runs_and_the_runner_exits_0(self):
        for T in TASKS:
            rc, cells, log = self.cell_loop(T, ":")
            self.assertEqual((rc, cells), (0, ["lm_zxvs_s16b4", "lm_zxvn_s16b4"]), T + log)
            self.assertIn("=== %s COMPLETE" % T, log)
            self.assertNotIn("STOPPED", log)

    def test_a_hold_set_by_the_first_cell_stops_the_second_and_the_runner_exits_3(self):
        for T in TASKS:
            for h in HOLDS:
                f = h.format(T=T)
                rc, cells, log = self.cell_loop(T, "touch logs/" + f)
                self.assertEqual((rc, cells), (3, ["lm_zxvs_s16b4"]), "%s, %s set during the first cell\n%s" % (T, f, log))
                self.assertIn("lm_zxvn_s16b4 and the cells after it are not started", log, T + " " + f)
                self.assertIn("=== %s STOPPED dynamic zx" % T, log)
                self.assertNotIn("=== %s COMPLETE" % T, log, "a stopped session is not written as complete")

    def test_a_hold_that_is_already_there_starts_no_cell(self):
        for T in TASKS:
            for h in HOLDS:
                f = h.format(T=T)
                rc, cells, log = self.cell_loop(T, ":", pre="touch logs/" + f)
                self.assertEqual((rc, cells), (3, []), "%s, %s present\n%s" % (T, f, log))

    def test_the_holds_are_read_before_the_cell_starts(self):
        for T, d in TASKS.items():
            loop = d["run"].split("for C in $LIST; do", 1)[1].split("\ndone", 1)[0]
            for s in ("[ -f logs/%s_HOLD ] && { say" % T, "[ -f logs/ARM_ALERT ] && { say", "[ -f logs/GPU_HOLD ] && { say", "[ -f logs/DRIVE_HOLD ] && { say"):
                line = [x for x in loop.splitlines() if s in x]
                self.assertEqual(len(line), 1, T + ": " + s)
                self.assertIn("STOPPED=1; break; }", line[0])
                self.assertLess(loop.index(s), loop.index("run_cell "), T)
            self.assertLess(d["run"].index("=== %s STOPPED" % T), d["run"].index("=== %s COMPLETE" % T))


class TheLauncherStopsToo(unittest.TestCase):
    def session_loop(self, T, runner_body, pre=""):
        """The launcher's own session loop, run in an empty directory against a stand-in runner; (exit, calls, log)."""
        loop = TASKS[T]["launch"].split("\nRC_ALL=0\n", 1)[1]
        sessions = TASKS[T]["sessions"]
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(tmp, "logs"))
            with open(os.path.join(tmp, "stand_in.sh"), "w") as fh:
                fh.write("#!/bin/bash\necho \"$*\" >> calls.txt\n" + runner_body + "\n")
            script = ('say() { echo "$*"; }; LOG=launch.log; RUNNER=stand_in.sh\nSESSIONS=(' + " ".join('"%s"' % s for s in sessions) + ")\n"
                      + pre + "\nRC_ALL=0\n" + loop)
            r = subprocess.run(["bash", "-c", script], cwd=tmp, env=clean_env(), capture_output=True, text=True, timeout=60)

            def text(name):
                p = os.path.join(tmp, name)
                if not os.path.exists(p):
                    return ""
                with open(p) as fh:
                    return fh.read()
            return r.returncode, text("calls.txt").split("\n")[:-1], r.stdout + text("launch.log")

    def test_two_good_sessions_both_run(self):
        for T, d in TASKS.items():
            rc, calls, out = self.session_loop(T, "exit 0")
            self.assertEqual((rc, calls), (0, d["sessions"]), T + out)
            self.assertIn("=== %s FINISHED (worst runner exit 0)" % T, out)

    def test_it_stops_after_a_runner_that_did_not_exit_0(self):
        for T, d in TASKS.items():
            rc, calls, out = self.session_loop(T, "exit 3")
            self.assertEqual((rc, calls), (3, d["sessions"][:1]), T + ": a refused start in the first session: the second is not started\n" + out)
            self.assertIn("the sessions after zx are not started", out)
            self.assertIn("worst runner exit 3", out)
            rc, calls, out = self.session_loop(T, "exit 2")
            self.assertEqual((rc, calls), (2, d["sessions"][:1]), T)

    def test_it_stops_at_each_hold_file(self):
        for T, d in TASKS.items():
            for h in HOLDS:
                f = h.format(T=T)
                rc, calls, out = self.session_loop(T, "touch logs/%s; exit 0" % f)
                self.assertEqual(calls, d["sessions"][:1], "%s: %s set during the first session: the second is not started" % (T, f))
                self.assertNotEqual(rc, 0, T + " " + f)
                rc, calls, out = self.session_loop(T, "exit 0", pre="touch logs/" + f)
                self.assertEqual(calls, [], "%s: %s present: no session is started" % (T, f))
                self.assertNotEqual(rc, 0, T + " " + f)

    def test_the_three_launchers_stop_on_the_same_line(self):
        want = 'if [ "$RC" != 0 ]; then RC_ALL=$RC; say "the runner did not exit 0 -- the sessions after $SFX are not started; the user decides"; break; fi'
        t292 = read("experiments", "mooncake_traces_chat_and_agents", "launch_mooncake_traces_two_models.sh")
        for name, text in (("T290", TASKS["T290"]["launch"]), ("T291", TASKS["T291"]["launch"]), ("T292", t292)):
            self.assertEqual(sum(want in l for l in text.splitlines()), 1, name)


if __name__ == "__main__":
    unittest.main()
