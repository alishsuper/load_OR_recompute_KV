"""tools/cotenant_phases.sh (11-10, T238): the fixed mode decouples the other job from the arm -- the writer starts at the request marks,
runs paced at its rate and stops only at its byte cap, never at the OFF mark; the default mode still stops it at the OFF mark. A fake
writer (RLKV_COTENANT_WRITER) records its arguments and sleeps, so the test needs no drive and no engine."""
import os
import signal
import subprocess
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "tools", "cotenant_phases.sh")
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

    def test_a_bad_mode_is_refused(self):
        r = subprocess.run(["bash", TOOL, self.feed, self.log, os.path.join(self.d, "w"), "5", "320", "800", "paced"],
                           capture_output=True, text=True, cwd=REPO)
        self.assertEqual(r.returncode, 2); self.assertIn("mode must be", r.stdout)


if __name__ == "__main__":
    unittest.main()
