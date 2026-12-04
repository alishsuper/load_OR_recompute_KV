"""The wedged-start watchdog must kill ONLY an engine that never became healthy.

09-01: run_baseline.sh's readiness loop handles a server that DIES but not one that HANGS --
    until curl .../health; do  if ! kill -0 $SRV; then exit 1; fi;  sleep 5;  done
vLLM 0.26's shm_broadcast lost-wakeup race wedges TP=2 init about one start in four, and a wedged
engine is alive and never healthy, so that loop spins forever. Four engine starts were queued for an
unattended night.

The dangerous failure of a watchdog like this is killing a HEALTHY engine, so these tests pin the
negative cases at least as hard as the positive one.
"""
import http.server
import os
import signal
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WD = REPO / "tools" / "guards" / "engine_start_watchdog.sh"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


class FakeEngine:
    """A process whose argv contains 'vllm serve --port N', optionally answering /health."""

    def __init__(self, port, healthy):
        self.port = port
        self.srv = None
        if healthy:
            self.srv = http.server.HTTPServer(("127.0.0.1", port), Health)
            threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        # argv must contain the literal the watchdog greps for
        self.p = subprocess.Popen(
            ["bash", "-c", f"exec -a 'vllm serve --port {port}' sleep 600"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def alive(self):
        return self.p.poll() is None

    def stop(self):
        if self.srv:
            self.srv.shutdown()
        try:
            self.p.kill()
        except Exception:
            pass


def run_watchdog(deadline, seconds, log, flag=None, until=None):
    """Run the watchdog for `seconds`, or -- when `until` is given -- until that predicate holds, bounded by `seconds`.

    09-23: the two kill-on-sight cases slept a FIXED 8 s and then read the log, and under a box running an arm plus the
    full suite the 1-second poller had not yet probed the fake engine when the log was read (the log held only the "up"
    line); three isolated runs passed, the loaded one refused a serving-path commit. A watchdog that must act is waited
    FOR, with a bound; a watchdog that must NOT act keeps its fixed observation window, because there the point is that
    nothing happens in it."""
    p = subprocess.Popen(["bash", str(WD), str(deadline), "1"], cwd=REPO,
                         env={**os.environ, "ENGINE_WD_LOG": str(log),
                              "ENGINE_WD_FLAG": str(flag or Path(log).parent / "ARM_ALERT")},
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if until is None:
        time.sleep(seconds)
    else:
        end = time.time() + seconds
        while time.time() < end and not until():
            time.sleep(0.25)
        time.sleep(0.5)                       # let the kill and the flag write that follow the log line complete
    p.send_signal(signal.SIGTERM)
    p.wait(timeout=10)


class TestWatchdog(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.log = self.tmp / "wd.log"
        # NEVER the production flag: a test that writes logs/ARM_ALERT forges a real incident.
        self.alert = self.tmp / "ARM_ALERT"

    def test_a_HEALTHY_engine_is_never_killed(self):
        """THE DANGEROUS CASE. Killing a good engine loses a 2 h arm."""
        e = FakeEngine(free_port(), healthy=True)
        try:
            run_watchdog(deadline=0, seconds=6, log=self.log)   # deadline 0 = kill on sight if unhealthy
            self.assertTrue(e.alive(), "watchdog killed a healthy engine")
            self.assertIn("healthy", self.log.read_text())
        finally:
            e.stop()

    def test_an_unhealthy_engine_INSIDE_the_deadline_is_left_alone(self):
        """A slow start is not a wedged one."""
        e = FakeEngine(free_port(), healthy=False)
        try:
            run_watchdog(deadline=3600, seconds=6, log=self.log)
            self.assertTrue(e.alive(), "killed an engine that was merely still starting")
            self.assertNotIn("WEDGED", self.log.read_text())
        finally:
            e.stop()

    def test_an_unhealthy_engine_PAST_the_deadline_is_killed(self):
        e = FakeEngine(free_port(), healthy=False)
        try:
            run_watchdog(deadline=0, seconds=30, log=self.log,
                         until=lambda: self.log.exists() and "WEDGED START" in self.log.read_text())
            time.sleep(1)
            self.assertFalse(e.alive(), "a wedged engine was not killed")
            self.assertIn("WEDGED START", self.log.read_text())
        finally:
            e.stop()

    def test_it_never_writes_the_production_flag_during_tests(self):
        """The flag path must be overridable, or the test suite forges ARM_ALERT."""
        self.assertIn("ENGINE_WD_FLAG", WD.read_text())
        self.assertNotIn(">> logs/ARM_ALERT", WD.read_text())

    def test_it_raises_ARM_ALERT_so_the_hourly_check_sees_it(self):
        e = FakeEngine(free_port(), healthy=False)
        try:
            run_watchdog(deadline=0, seconds=30, log=self.log, flag=self.alert, until=lambda: self.alert.exists())
            self.assertTrue(self.alert.exists())
            self.assertIn("ENGINE_WEDGED", self.alert.read_text())
        finally:
            e.stop()

    def test_the_pattern_is_bracketed_so_it_cannot_match_itself(self):
        src = WD.read_text()
        self.assertIn("vll[m] serv[e]", src)
        self.assertNotIn("pgrep -f 'vllm serve'", src)

    def test_it_never_uses_sigkill(self):
        """-9 leaked SharedOffloadRegions and filled /dev/shm to 95 GB once."""
        self.assertNotIn("kill -9", WD.read_text())
        self.assertNotIn("-KILL", WD.read_text())


if __name__ == "__main__":
    unittest.main()
