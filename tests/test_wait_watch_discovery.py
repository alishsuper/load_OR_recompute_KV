"""wait_watch must find the engine and use the right threshold for the drive under it.

09-01 20:59, found by a verify-by-effect check: the watcher had been polling port 8055 since 02:04
while T31 ran on 8059 and T21 on 8061. Its pid stayed alive and every process check reported
"alive" — the same silent failure that left the keepers absent for four hours after the cold boot.
Its threshold was also the Kingston's 12.8 s/lookup, which is INSIDE the Crucial's healthy band
(11.4-12.8) and would have fired on every healthy arm.
"""
import http.server
import os
import socket
import subprocess
import threading
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WW = REPO / "scripts" / "wait_watch.sh"
GUARDS = (REPO / "scripts" / "guards_up.sh").read_text()

METRIC = (b'vllm:kv_offload_lookup_async_delay_seconds_count{model_name="llama-2-7b-hf"} 2000\n'
          b'vllm:kv_offload_lookup_async_delay_seconds_sum{model_name="llama-2-7b-hf"} 30000\n')


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(METRIC)

    def log_message(self, *a):
        pass


def free_80xx():
    for p in range(8050, 8100):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p)); return p
            except OSError:
                continue
    raise RuntimeError("no free 80xx port")


def run_ww(env, seconds=6, args="1 auto 1 auto"):
    e = {**os.environ, **env, "PATH": os.environ["PATH"]}
    p = subprocess.Popen(["bash", str(WW)] + args.split(), cwd=REPO, env=e,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(seconds)
    p.terminate(); p.wait(timeout=10)


class TestThresholdFollowsTheDrive(unittest.TestCase):
    def _warn_for(self, src, tmp):
        log = tmp / "ww.csv"
        run_ww({"WAIT_WATCH_TIER_SRC": src, "WAIT_WATCH_LOG": str(log),
                "WAIT_WATCH_FLAG": str(tmp / "flag"),
                "WAIT_WATCH_METRICS_FILE": "/dev/null"}, seconds=3)
        return (tmp / "ww.log").read_text() if (tmp / "ww.log").exists() else ""

    def test_crucial_tier_uses_20_not_the_kingston_12_8(self):
        src = (REPO / "scripts" / "wait_watch.sh").read_text()
        self.assertIn("*/nvme1n1*) WARN=20", src)
        self.assertIn("WARN=12.8", src)

    def test_threshold_is_derived_not_a_constant_default(self):
        src = (REPO / "scripts" / "wait_watch.sh").read_text()
        self.assertIn("WARN=${2:-auto}", src)
        self.assertNotIn("WARN=${2:-12.8}", src)


class TestPortDiscovery(unittest.TestCase):
    def setUp(self):
        self.port = free_80xx()
        self.srv = http.server.HTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        self.srv.shutdown()

    def test_it_finds_a_listening_engine_without_being_told_the_port(self):
        log = self.tmp / "ww.csv"
        run_ww({"WAIT_WATCH_LOG": str(log), "WAIT_WATCH_FLAG": str(self.tmp / "flag"),
                "WAIT_WATCH_TIER_SRC": "/dev/nvme1n1"}, seconds=8)
        self.assertTrue(log.exists(), "no csv written — discovery failed")
        rows = [l for l in log.read_text().strip().split("\n")[1:] if l]
        self.assertTrue(rows, "discovered nothing")
        # 30000/2000 = 15.00 s/lookup, under the Crucial's 20 -> logged, not alerted
        self.assertIn("15.00", rows[-1])
        self.assertTrue(rows[-1].endswith(",0"), f"must not alert at 15 s on the Crucial: {rows[-1]}")

    def test_it_alerts_when_the_drive_is_the_kingston(self):
        """The same 15 s/lookup IS an alert against the Kingston's 12.8 threshold."""
        log = self.tmp / "ww2.csv"
        flag = self.tmp / "flag2"
        run_ww({"WAIT_WATCH_LOG": str(log), "WAIT_WATCH_FLAG": str(flag),
                "WAIT_WATCH_TIER_SRC": "/dev/nvme0n1p2"}, seconds=8)
        self.assertTrue(flag.exists(), "should have alerted at 15 s against a 12.8 threshold")
        self.assertIn("WAIT_SLOW", flag.read_text())


class TestGuardsUp(unittest.TestCase):
    def test_guards_up_no_longer_pins_a_port_or_a_threshold(self):
        self.assertIn("wait_watch.sh 120 auto 1200 auto", GUARDS)
        self.assertNotIn("wait_watch.sh 120 12.8 1200 8055", GUARDS)

    def test_the_detection_pattern_still_matches_the_new_invocation(self):
        """guards_up greps '^...wait_watch\\.sh [0-9]' — the new args must still start with a digit."""
        import re
        m = re.search(r"nohup scripts/wait_watch\.sh (\S+)", GUARDS)
        self.assertIsNotNone(m, "could not find the wait_watch invocation in guards_up.sh")
        self.assertTrue(m.group(1)[0].isdigit(),
                        "first arg must be numeric or the detection pattern never matches "
                        "and bring-up starts a duplicate every time")


if __name__ == "__main__":
    unittest.main()
