"""never_ready_check.sh: contract tests.

The detector exists because on 2026-08-26 an engine whose Worker_TP1 had died in
cudagraph capture spun for 79 minutes while three separate guards reported health.
Each of those guards keyed on a PROXY -- partial-file growth, request count, log
mtime -- rather than on the condition it meant to catch. These tests pin the
condition itself: an engine that should have become ready and has not.

The real wedge log is kept at logs/serve_standard_lru_bypass_low2.log.wedged_0935
and is replayed here when present, so the test is anchored to the actual failure
and not only to synthetic text.
"""
import os
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECK = os.path.join(REPO, "tools", "run", "never_ready_check.sh")
SPIN = ("(EngineCore pid=124507) INFO 08-26 10:19:50 [shm_broadcast.py:705] "
        "No available shared memory broadcast block found in 60 seconds.\n")


class NeverReadyCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def run_check(self, text, uptime_s, ready_min=25, path=None):
        if path is None:
            path = os.path.join(self.tmp.name, "serve.log")
            with open(path, "w") as f:
                f.write(text)
        p = subprocess.run([CHECK, path, str(uptime_s), str(ready_min)],
                           capture_output=True, text=True)
        return p.returncode, p.stdout.strip()

    # -- healthy cases: must never cry wolf ---------------------------------
    def test_ready_engine_is_ok_even_with_spin_warnings(self):
        """Spin lines before a successful start are normal (slow cudagraph capture)."""
        rc, out = self.run_check(SPIN * 9 + "\nINFO Application startup complete.\n", 4000)
        self.assertEqual((rc, out), (0, "OK"))

    def test_serving_engine_is_ok(self):
        rc, out = self.run_check('INFO 127.0.0.1 - "POST /v1/completions HTTP/1.1" 200 OK\n', 9000)
        self.assertEqual((rc, out), (0, "OK"))

    def test_young_engine_still_starting_is_ok(self):
        """A quiet log 3 minutes in is a normal bring-up, not a wedge."""
        rc, out = self.run_check("INFO loading weights\n", 180)
        self.assertEqual((rc, out), (0, "OK"))

    def test_missing_log_just_after_launch_is_ok(self):
        rc, out = self.run_check(None, 60, path=os.path.join(self.tmp.name, "absent.log"))
        self.assertEqual((rc, out), (0, "OK"))

    # -- the failures it must catch -----------------------------------------
    def test_shm_spin_without_ready_alerts_fast(self):
        """Five spin lines = ~5 min, well inside the 25 min budget: this is the
        whole point of the fast path."""
        rc, out = self.run_check(SPIN * 5, 400)
        self.assertEqual(rc, 1)
        self.assertIn("shm-broadcast spin", out)

    def test_worker_cuda_error_during_startup_alerts(self):
        rc, out = self.run_check(
            "(Worker_TP1) ERROR torch.AcceleratorError: CUDA error: invalid argument\n", 300)
        self.assertEqual(rc, 1)
        self.assertIn("worker error", out)

    def test_silent_engine_past_budget_alerts(self):
        rc, out = self.run_check("INFO loading weights\n", 26 * 60)
        self.assertEqual(rc, 1)
        self.assertIn("no startup-complete", out)

    def test_missing_log_past_budget_alerts(self):
        rc, out = self.run_check(None, 26 * 60, path=os.path.join(self.tmp.name, "absent.log"))
        self.assertEqual(rc, 1)
        self.assertIn("no-serve-log", out)

    # -- anchored to the real incident --------------------------------------
    def test_replays_the_actual_2026_08_26_wedge_log(self):
        real = os.path.join(REPO, "logs",
                            "serve_standard_lru_bypass_low2.log.wedged_0935")
        if not os.path.exists(real):
            self.skipTest("archived wedge log not present")
        rc, out = self.run_check(None, 79 * 60, path=real)
        self.assertEqual(rc, 1, f"the real wedge must alert, got: {out}")
        self.assertIn("ALERT", out)


if __name__ == "__main__":
    unittest.main()
