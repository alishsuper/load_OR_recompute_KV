"""trim_keeper: periodic fstrim with every pass logged (bytes reclaimed measure the tier's churn)."""
import os
import subprocess
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(REPO, "tools", "guards", "trim_keeper.sh")
B = open(S).read()


class TrimKeeperTest(unittest.TestCase):
    def test_uses_the_sudoers_path_and_verbose_output(self):
        self.assertIn('sudo -n /usr/sbin/fstrim -v "$MNT"', B)

    def test_logs_every_pass_with_rc_duration_and_bytes(self):
        self.assertIn('rc=$RC took=', B)
        self.assertIn('$OUT" >> "$LOG"', B)

    def test_states_hypothesis_and_falsifier(self):
        self.assertIn("HYPOTHESIS UNDER TEST", B)
        self.assertIn("FALSIFIER", B)

    def test_runs_a_pass_on_a_bogus_mount_and_logs_the_failure(self):
        # A non-existent mount makes fstrim fail fast; the keeper must log rc != 0 and keep going.
        d = tempfile.mkdtemp(); log = os.path.join(d, "t.log")
        env = dict(os.environ, ENGINE_AGE_OVERRIDE="-")   # "-" = no engine; a live engine on the box must not turn this into a skip
        p = subprocess.Popen(["bash", S, "1", os.path.join(d, "nope"), log], env=env, start_new_session=True)
        try:
            time.sleep(2.5)
        finally:
            os.killpg(p.pid, 9); p.wait(timeout=5)
        lines = open(log).read().splitlines()
        self.assertGreaterEqual(len(lines), 1)
        self.assertIn("rc=", lines[0]); self.assertNotIn("rc=0 ", lines[0])

    def test_skips_while_an_engine_is_in_its_fill_phase(self):
        d = tempfile.mkdtemp(); log = os.path.join(d, "t.log")
        env = dict(os.environ, ENGINE_AGE_OVERRIDE="120", MIN_ENGINE_AGE="1500")
        p = subprocess.Popen(["bash", S, "1", os.path.join(d, "nope"), log], env=env, start_new_session=True)
        try:
            time.sleep(2.0)
        finally:
            os.killpg(p.pid, 9); p.wait(timeout=5)  # the keeper's sleep child must die too, or it holds the test runner's pipe
        body = open(log).read()
        self.assertIn("skipped: engine up (120s old)", body)
        self.assertNotIn("rc=", body, "no fstrim may run while an engine is up")

    def test_skips_while_any_engine_is_up_whatever_its_age(self):
        # 08-30 12:42: a 440 GiB, 1,437 s pass on a 26-minute-old engine confounded adaptive_c1; age no longer matters
        d = tempfile.mkdtemp(); log = os.path.join(d, "t.log")
        env = dict(os.environ, ENGINE_AGE_OVERRIDE="99999")
        p = subprocess.Popen(["bash", S, "1", os.path.join(d, "nope"), log], env=env, start_new_session=True)
        try:
            time.sleep(2.0)
        finally:
            os.killpg(p.pid, 9); p.wait(timeout=5)
        body = open(log).read()
        self.assertIn("skipped: engine up (99999s old)", body); self.assertNotIn("rc=", body)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", S]).returncode, 0)



class TrimHoldTest(unittest.TestCase):
    def test_hold_marker_stops_passes(self):
        b = open(S).read()
        self.assertIn("if [ -f logs/TRIM_HOLD ]; then", b)
        self.assertLess(b.index("if [ -f logs/TRIM_HOLD ]"), b.index("fstrim -v"))


if __name__ == "__main__":
    unittest.main()
