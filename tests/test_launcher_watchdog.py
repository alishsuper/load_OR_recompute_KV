"""tools/guards/launcher_watchdog.sh (2026-09-22 23:45): keep an armed launcher armed.

WHY IT EXISTS. Tonight's chain is pilot -> merge the term timers -> the GPU-load sweep, each stage waiting on the previous
stage's marker. At 23:39 a routine check found scripts/gated_t113_merge.sh simply gone, with logs/t113_merge.log not existing at
all -- it had never written its first line. A waiting launcher and a dead launcher are indistinguishable from outside: both are
silent. The sweep would have waited twelve hours for a marker nobody was left to write, and the night would have been lost with
no alert at all.

WHY THIS TEST IS WRITTEN THE WAY IT IS. The first version of it, run at 23:43, used the production script names in a throwaway
directory and killed them with `pkill -f "bash scripts/gated_t113_merge.sh"`. pkill -f matches every process's whole command
line and does not care what directory you are in, so it killed the REAL merge launcher -- and, still running in the background,
the real T114 launcher a minute later. Exit 144, the self-kill signature recorded on 09-06. So:

  * the fakes are named wdfake_*.sh, which no production pattern can match;
  * the watch list is injected through RLKV_WATCHDOG_LIST rather than the file's own defaults;
  * every kill in here is by PID.
"""
import os
import signal
import subprocess
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WD = os.path.join(REPO, "tools", "guards", "launcher_watchdog.sh")

FAKE_A = "scripts/wdfake_alpha.sh"
FAKE_B = "scripts/wdfake_beta.sh"


def read():
    with open(WD) as fh:
        return fh.read()


class Harness:
    """A throwaway repo with two fake launchers. Nothing here shares a name with anything in production."""

    def __init__(self, tmp):
        self.tmp = tmp
        for d in ("tools", "tools/analysis", "tools/cotenants", "tools/drive", "tools/figures", "tools/guards", "tools/hooks", "tools/run", "logs", "scripts"):
            os.makedirs(os.path.join(tmp, d), exist_ok=True)
        import shutil
        shutil.copy(WD, os.path.join(tmp, "tools", "guards", "launcher_watchdog.sh"))
        for rel, mark in ((FAKE_A, "alpha"), (FAKE_B, "beta")):
            p = os.path.join(tmp, rel)
            with open(p, "w") as fh:
                fh.write('#!/bin/bash\ncd "$(dirname "$0")/.."\n'
                         'echo "armed %s" >> logs/%s.log\nsleep 600\n' % (mark, mark))
            os.chmod(p, 0o755)
        self.wd = None

    def start(self, watchlist, period="2"):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["RLKV_WATCHDOG_LIST"] = watchlist
        self.wd = subprocess.Popen(["bash", "tools/guards/launcher_watchdog.sh", period], cwd=self.tmp, env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return self.wd

    def pids_of(self, rel):
        """PIDs of the fake launcher started from THIS harness only -- matched on the temp path, never a bare script name."""
        out = subprocess.run(["pgrep", "-f", os.path.join(self.tmp, rel)], capture_output=True, text=True).stdout
        direct = subprocess.run(["pgrep", "-f", "bash %s" % rel], capture_output=True, text=True).stdout
        pids = set()
        for chunk in (out, direct):
            for line in chunk.split():
                try:
                    pid = int(line)
                except ValueError:
                    continue
                try:                                   # only ours: its cwd must be inside this harness
                    if os.readlink("/proc/%d/cwd" % pid) == os.path.realpath(self.tmp):
                        pids.add(pid)
                except OSError:
                    continue
        return sorted(pids)

    def kill_fake(self, rel):
        for pid in self.pids_of(rel):
            try:
                os.kill(pid, signal.SIGTERM)           # BY PID. Never pkill -f with a script name.
            except OSError:
                pass

    def wait_for(self, fn, timeout=12.0):
        end = time.time() + timeout
        while time.time() < end:
            if fn():
                return True
            time.sleep(0.4)
        return False

    def log(self):
        p = os.path.join(self.tmp, "logs", "launcher_watchdog.log")
        if not os.path.exists(p):
            return ""
        with open(p) as fh:
            return fh.read()

    def stop(self):
        for proc in (self.wd,):
            if proc and proc.poll() is None:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                except OSError:
                    pass
                proc.wait(timeout=10)
        for rel in (FAKE_A, FAKE_B):
            self.kill_fake(rel)


class TheWatchdog(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.h = Harness(self.tmpdir.name)
        self.addCleanup(self.tmpdir.cleanup)
        self.addCleanup(self.h.stop)
        self.list_a = "%s|logs/alpha.log|=== ALPHA DONE" % FAKE_A

    def test_it_starts_a_launcher_that_is_not_running(self):
        self.h.start(self.list_a)
        self.assertTrue(self.h.wait_for(lambda: self.h.pids_of(FAKE_A)),
                        "the watchdog never started the missing launcher\n%s" % self.h.log())

    def test_it_brings_one_back_after_it_dies(self):
        """The actual failure of 09-22: a launcher vanishes silently and nothing notices."""
        self.h.start(self.list_a)
        self.assertTrue(self.h.wait_for(lambda: self.h.pids_of(FAKE_A)))
        first = self.h.pids_of(FAKE_A)
        self.h.kill_fake(FAKE_A)
        self.assertTrue(self.h.wait_for(lambda: self.h.pids_of(FAKE_A) and self.h.pids_of(FAKE_A) != first),
                        "it did not come back\n%s" % self.h.log())
        self.assertIn("RESTARTING", self.h.log())

    def test_it_does_not_start_a_second_copy_of_a_live_launcher(self):
        self.h.start(self.list_a)
        self.assertTrue(self.h.wait_for(lambda: self.h.pids_of(FAKE_A)))
        time.sleep(6)
        self.assertEqual(len(self.h.pids_of(FAKE_A)), 1, "a second copy was started: %s" % self.h.log())

    def test_once_the_marker_is_written_it_leaves_the_launcher_alone(self):
        """A finished launcher is not a missing one, and restarting it would re-run finished work."""
        with open(os.path.join(self.tmpdir.name, "logs", "alpha.log"), "w") as fh:
            fh.write("=== ALPHA DONE abc123 ===\n")
        wd = self.h.start(self.list_a)
        time.sleep(6)
        self.assertEqual(self.h.pids_of(FAKE_A), [], "it restarted work that was already finished\n%s" % self.h.log())
        self.assertIn("still polling", self.h.log())
        self.assertIsNone(wd.poll(), "09-23: it must NOT exit when nothing is watched -- a relaunch with a rotated log needs it")

    def test_a_launcher_relaunched_after_its_marker_was_rotated_away_is_guarded_again(self):
        """The 09-23 shape, three times over: marker written, log rotated, launcher relaunched, watchdog gone."""
        alpha = os.path.join(self.tmpdir.name, "logs", "alpha.log")
        with open(alpha, "w") as fh:
            fh.write("=== ALPHA DONE abc ===\n")
        self.h.start(self.list_a)
        time.sleep(4)
        self.assertEqual(self.h.pids_of(FAKE_A), [])
        os.replace(alpha, alpha + ".old")                        # the rotation before a relaunch
        self.assertTrue(self.h.wait_for(lambda: self.h.pids_of(FAKE_A)),
                        "after the marker was rotated away the watchdog must start the launcher again\n%s" % self.h.log())

    def test_a_launcher_that_refused_is_not_restarted_into_refusing_again(self):
        with open(os.path.join(self.tmpdir.name, "logs", "alpha.log"), "w") as fh:
            fh.write("=== ALPHA NOT RUN: the chain gate refused ===\n")
        self.h.start(self.list_a)
        time.sleep(6)
        self.assertEqual(self.h.pids_of(FAKE_A), [], "it restarted a launcher that had already refused")

    def test_it_will_not_restart_anything_once_an_alert_is_up(self):
        """An ARM_ALERT means a human has to look; a watchdog that keeps relaunching hides the thing it should surface."""
        with open(os.path.join(self.tmpdir.name, "logs", "ARM_ALERT"), "w") as fh:
            fh.write("SOMETHING_BROKE 09-22 23:50\n")
        self.h.start(self.list_a)
        time.sleep(6)
        self.assertEqual(self.h.pids_of(FAKE_A), [], "it restarted a launcher under an alert")
        self.assertIn("NOT restarting", self.h.log())

    def test_it_honours_a_hold(self):
        with open(os.path.join(self.tmpdir.name, "logs", "LAUNCHER_WATCHDOG_HOLD"), "w") as fh:
            fh.write("")
        self.h.start(self.list_a)
        time.sleep(6)
        self.assertEqual(self.h.pids_of(FAKE_A), [], "it acted through a hold marker")

    def test_it_watches_more_than_one(self):
        self.h.start("%s;%s|logs/beta.log|=== BETA DONE" % (self.list_a, FAKE_B))
        self.assertTrue(self.h.wait_for(lambda: self.h.pids_of(FAKE_A) and self.h.pids_of(FAKE_B)),
                        "both launchers should have been started\n%s" % self.h.log())


class ItsShape(unittest.TestCase):
    def test_it_parses(self):
        self.assertEqual(subprocess.run(["bash", "-n", WD]).returncode, 0)

    def test_the_production_watch_list_names_the_chain_we_actually_run(self):
        t = read()
        for name in ("gated_t237_launch.sh", "=== T237 FINISHED"):   # 11-24: the list keeps only current tasks' launchers
            self.assertIn(name, t)

    def test_it_names_no_engine_or_client_in_full(self):
        t = read()
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)

    def test_it_never_kills_anything(self):
        """It restores; it does not reap. Anything that ends a process belongs in a runner, where an arm can be voided.

        Read from the CODE, not the prose: the watchdog's header explains the pattern-kill mistake at length, and a check
        that cannot tell an explanation from an instruction would force the explanation out of the file."""
        code = "\n".join(l for l in read().splitlines() if not l.lstrip().startswith("#"))
        for verb in ("p" + "kill", "kill -", "kill" + "all", "reap_" + "engine"):
            self.assertNotIn(verb, code, "the watchdog must only ever START things")

    def test_this_test_file_kills_only_by_pid(self):
        """Pinned because getting it wrong took down the real chain twice on 09-22."""
        with open(os.path.abspath(__file__)) as fh:
            src = fh.read()
        body = src.split('"""', 2)[2]                 # skip the module docstring, which explains the mistake
        code = "\n".join(l.split("#")[0] for l in body.splitlines())
        needle = "p" + "kill"      # split, or this assertion is itself the match it looks for
        self.assertEqual(code.count(needle), 0, "a pattern kill in this file can reach production processes")
        self.assertIn("os.kill(pid", code)


if __name__ == "__main__":
    unittest.main()
