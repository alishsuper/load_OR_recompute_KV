"""tools/cotenants/cotenant_phases.sh (11-10, T238): the fixed mode decouples the other job from the arm -- the writer starts at the request marks,
runs paced at its rate and stops only at its byte cap, never at the OFF mark; the default mode still stops it at the OFF mark. A fake
writer (RLKV_COTENANT_WRITER) records its arguments and sleeps, so the test needs no drive and no engine."""
import os
import re
import signal
import subprocess
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "tools", "cotenants", "cotenant_phases.sh")
FAKE = """#!/bin/bash
echo "$@" >> "$(dirname "$0")/args"
trap 'echo "DONE 1 0 0 killed"; exit 0' TERM
sleep {secs} & wait $!
echo "DONE 320000000000 0 0 ''"
"""


class TheDriver(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.feed = os.path.join(self.d, "feed.jsonl"); open(self.feed, "w").close()
        self.log = os.path.join(self.d, "cotenant.log")
        self.args = os.path.join(self.d, "args")

    def _fake(self, secs):
        p = os.path.join(self.d, "fake_writer.sh")
        open(p, "w").write(FAKE.format(secs=secs)); os.chmod(p, 0o755)
        return p

    def _feed(self, n):
        with open(self.feed, "a") as f:
            f.write("{}\n" * n)

    def _wait_for(self, text, timeout=15):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if os.path.exists(self.log) and text in open(self.log).read():
                return True
            time.sleep(0.2)
        return False

    def _start(self, secs, *extra):
        env = dict(os.environ, RLKV_COTENANT_WRITER=f"bash {self._fake(secs)}")
        return subprocess.Popen(["bash", TOOL, self.feed, self.log, os.path.join(self.d, "w"), "5", "320", *extra],
                                env=env, cwd=REPO, start_new_session=True)

    def _stop(self, p):
        os.killpg(p.pid, signal.SIGTERM); p.wait(timeout=20)

    def test_fixed_mode_runs_to_the_cap_through_the_off_mark_and_starts_again_at_the_next_mark(self):
        p = self._start(3, "800", "fixed")
        try:
            self.assertTrue(self._wait_for("DRIVER START"))
            self._feed(5)                                                   # completion 5: phase 1, ON
            self.assertTrue(self._wait_for("COTENANT ON at feed 5"))
            self._feed(5)                                                   # completion 10: the OFF mark -- the writer must keep going
            time.sleep(1.5)
            self.assertNotIn("COTENANT OFF at feed 10\n", open(self.log).read(), "fixed mode stopped the writer at the request mark")
            self.assertTrue(self._wait_for("(fixed: the writer reached its cap)"))
            self._feed(5)                                                   # completion 15: phase 3, ON again
            self.assertTrue(self._wait_for("COTENANT ON at feed 15"))
            self.assertTrue(self._wait_for("WRITER STOPPED BY ITSELF at feed 15"))
        finally:
            self._stop(p)
        log = open(self.log).read()
        self.assertEqual(log.count("COTENANT ON"), 2, log)
        self.assertEqual(log.count("WRITER STOPPED BY ITSELF"), 2, log)
        self.assertEqual(log.count("DONE 320000000000"), 2, "each phase ran to its cap")
        self.assertRegex(log, r"STOPPED BY ITSELF at feed \d+ after [2-5] s")
        self.assertIn("rate_mbps=800 mode=fixed", log)
        args = open(self.args).read().splitlines()
        self.assertEqual(len(args), 2)
        for a in args:
            self.assertIn("--rate-mbps 800", a); self.assertIn("--max-gb 320", a)

    def test_fixed_mode_asked_to_end_lets_the_writer_reach_its_cap(self):
        """11-10: decision 1's arm in r8 reached its last request 2 s before the writer's cap -- the writer was cut at 318.7 GB."""
        p = self._start(4, "800", "fixed")
        try:
            self.assertTrue(self._wait_for("DRIVER START"))
            self._feed(5)
            self.assertTrue(self._wait_for("COTENANT ON at feed 5"))
            time.sleep(1)
        finally:
            os.kill(p.pid, signal.SIGTERM); p.wait(timeout=20)          # the runner's kill -TERM of the driver alone
        log = open(self.log).read()
        self.assertIn("END REQUESTED", log)
        self.assertIn("DONE 320000000000", log, "the writer was cut short")
        self.assertNotIn("killed", log)
        self.assertRegex(log, r"STOPPED BY ITSELF after the arm's last request, after [3-6] s")
        self.assertTrue(log.rstrip().endswith("DRIVER END"))

    def test_the_default_mode_still_stops_the_writer_at_the_off_mark(self):
        p = self._start(60)                                                 # no rate, no mode: every runner before T238
        try:
            self.assertTrue(self._wait_for("DRIVER START"))
            self._feed(5)
            self.assertTrue(self._wait_for("COTENANT ON at feed 5"))
            self._feed(5)
            self.assertTrue(self._wait_for("COTENANT OFF at feed 10"))
        finally:
            self._stop(p)
        log = open(self.log).read()
        self.assertNotIn("STOPPED BY ITSELF", log)
        self.assertIn("rate_mbps=max mode=phases", log)
        self.assertIn("--rate-mbps max", open(self.args).read())

    def test_clock_mode_runs_fixed_seconds_from_the_first_completion_whatever_the_arm_does(self):
        """11-11 (T242): the writer starts at fixed seconds after the arm's first completed request and is stopped a fixed number of
        seconds later -- the same seconds of a busy drive for a fast arm and a slow one; the request marks play no part."""
        p = self._start(60, "max", "clock", "2,8", "3")
        try:
            self.assertTrue(self._wait_for("DRIVER START"))
            time.sleep(3)
            self.assertNotIn("COTENANT ON", open(self.log).read(), "the clock started before the arm's first completed request")
            self._feed(1)
            self.assertTrue(self._wait_for("CLOCK START at feed 1"))
            self.assertTrue(self._wait_for("clock: window 1 at +"))
            self._feed(40)                                                  # far past every request mark: no effect on the window
            self.assertTrue(self._wait_for("COTENANT OFF at feed 41 (clock: window 1 ended)"))
            self.assertTrue(self._wait_for("clock: window 2 at +"))
            self.assertTrue(self._wait_for("(clock: window 2 ended)"))
            time.sleep(2)
        finally:
            self._stop(p)
        log = open(self.log).read()
        self.assertEqual(log.count("COTENANT ON"), 2, log); self.assertEqual(log.count("WINDOW END"), 2, log)
        self.assertNotIn("WINDOW CUT", log); self.assertNotIn("STOPPED BY ITSELF", log)
        self.assertIn("mode=clock clock_on=2,8 clock_secs=3", log)
        for at, m in zip((2, 8), re.findall(r"clock: window \d at \+(\d+) s for 3 s", log)):
            self.assertLessEqual(abs(int(m) - at), 2, log)
        for m in re.findall(r"WINDOW END at feed \d+ after (\d+) s", log):
            self.assertIn(int(m), (3, 4, 5), log)
        self.assertEqual(log.count("DONE 1 0 0 killed"), 2, "each window's writer was stopped by the driver and reported its bytes")
        for a in open(self.args).read().splitlines():
            self.assertIn("--rate-mbps max", a)

    def test_clock_mode_says_when_the_arm_cuts_a_window(self):
        p = self._start(60, "max", "clock", "1", "30")
        try:
            self.assertTrue(self._wait_for("DRIVER START")); self._feed(1)
            self.assertTrue(self._wait_for("clock: window 1 at +"))
            time.sleep(1)
        finally:
            os.kill(p.pid, signal.SIGTERM); p.wait(timeout=20)
        log = open(self.log).read()
        self.assertRegex(log, r"WINDOW CUT by the arm's end at feed 1 after \d+ of 30 s")
        self.assertTrue(log.rstrip().endswith("DRIVER END"))

    def test_bad_clock_arguments_are_refused(self):
        for on, secs, why in (("300,200", "60", "overlap"), ("300,330", "60", "overlap"), ("3x", "60", "comma list"), ("300", "0", "positive")):
            r = subprocess.run(["bash", TOOL, self.feed, self.log, os.path.join(self.d, "w"), "5", "320", "max", "clock", on, secs],
                               capture_output=True, text=True, cwd=REPO)
            self.assertEqual(r.returncode, 2, (on, secs)); self.assertIn(why, r.stdout, (on, secs))

    def test_a_bad_mode_is_refused(self):
        r = subprocess.run(["bash", TOOL, self.feed, self.log, os.path.join(self.d, "w"), "5", "320", "800", "paced"],
                           capture_output=True, text=True, cwd=REPO)
        self.assertEqual(r.returncode, 2); self.assertIn("mode must be", r.stdout)


if __name__ == "__main__":
    unittest.main()
