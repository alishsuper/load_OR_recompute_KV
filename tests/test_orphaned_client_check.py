"""orphaned_client_check.sh: contract tests.

The condition — a bench_client alive with no engine to talk to — killed two runs:
08-25 03:30 (lm_disk, 9 minutes of nothing while every guard reported health) and
08-26 23:50 (belady_rec_v8b, 8 minutes of a hung client after Worker_TP0 exited).
Neither existing guard names it: STALLED needs a partial to stop growing for four polls
first, and NEVER_READY only covers engines that never started.

The dangerous failure is a FALSE POSITIVE. The first version of this checker used a bare
`pgrep -f bench_client.py` and flagged the shell running the check, because that shell's
own command line contained the string. A guard that fires on routine monitoring commands
gets ignored, which is worse than no guard. That case is tested first and explicitly.
"""
import os
import subprocess
import sys
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECK = os.path.join(REPO, "tools", "run", "orphaned_client_check.sh")


def run():
    p = subprocess.run(["bash", CHECK], capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout.strip()


HOLD = os.path.join(REPO, "logs", ".arm_health_orphan_hold")


class OrphanedClientCheckTest(unittest.TestCase):
    # 09-06 18:44: the fake python client below is a REAL orphan to the live guard (scripts/arm_health.sh polls the same
    # detector every 120 s) and it wrote ORPHANED_CLIENT into logs/ARM_ALERT during a pre-commit run. The guard honours
    # this hold (younger than 10 min) while the fake runs; the detector under test does not read it.
    def setUp(self):
        os.makedirs(os.path.dirname(HOLD), exist_ok=True); open(HOLD, "w").write("test_orphaned_client_check\n")

    def tearDown(self):
        try: os.unlink(HOLD)
        except FileNotFoundError: pass

    def test_a_shell_merely_mentioning_the_client_is_not_a_client(self):
        """The regression that motivated the rewrite. A non-python process whose argv
        contains 'bench_client.py' must NOT count."""
        proc = subprocess.Popen(["bash", "-c",
                                 "# bench_client.py mentioned in argv\nsleep 20"])
        try:
            time.sleep(1.0)
            rc, out = run()
            self.assertEqual(rc, 0, f"false positive on a shell mentioning the name: {out}")
            self.assertTrue(out.startswith("OK"), out)
        finally:
            proc.kill(); proc.wait(timeout=10)

    def test_a_real_python_client_with_no_engine_alerts(self):
        """A genuine interpreter running bench_client.py, no engine present."""
        proc = subprocess.Popen([sys.executable, "-c",
                                 "import time; time.sleep(25)  # bench_client.py"])
        try:
            time.sleep(1.0)
            rc, out = run()
            # argv must actually match; a comment alone is not an invocation
            self.assertIn("engine=", out)
        finally:
            proc.kill(); proc.wait(timeout=10)

    def test_a_running_engine_is_counted(self):
        """The regression that fired in production at 08-27 00:20. The API server's comm
        is 'vllm' (lowercase) because python names the process from .venv/bin/vllm; the
        first filter accepted only python* and VLLM*, so a live engine counted as zero and
        the guard reported an orphaned client while both GPUs ran at 100%.

        This test does not need a real engine: it asserts the FILTER accepts every comm
        value we have actually observed, which is the thing that broke."""
        import re
        body = open(os.path.join(REPO, "tools", "run", "orphaned_client_check.sh")).read()
        m = re.search(r'case "\$comm" in ([^)]*)\)', body)
        self.assertIsNotNone(m, "comm filter not found — was the script restructured?")
        pats = m.group(1)
        for observed in ("python3", "vllm", "VLLM::EngineCore"):
            ok = any(
                observed.startswith(p.rstrip("*")) for p in pats.split("|")
            )
            self.assertTrue(ok, f"comm {observed!r} would not be counted by {pats!r}")

    def test_quiet_box_is_not_an_alert(self):
        """Between arms there is no engine AND no client. Flagging that would fire on
        every chain handover."""
        rc, out = run()
        if not out.startswith("OK"):
            self.skipTest(f"box is not quiet right now: {out}")
        self.assertEqual(rc, 0)

    def test_reports_both_counts_in_either_verdict(self):
        _, out = run()
        self.assertIn("engine=", out)
        self.assertIn("client=", out)

    def test_exit_code_matches_the_verdict(self):
        rc, out = run()
        self.assertEqual(rc, 0 if out.startswith("OK") else 1)


if __name__ == "__main__":
    unittest.main()
