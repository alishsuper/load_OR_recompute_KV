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

    def test_the_threshold_is_resolved_by_identity_not_by_device_name(self):
        """09-10: this used to pin `*/nvme1n1*) WARN=20`, and the 09-08 reboot inverted the names.

        The Crucial became nvme0n1, fell through to the Kingston's 12.8, and this guard spent two days
        watching the Crucial with a threshold that sits INSIDE its healthy band (11.4-12.8) -- the very
        thing the file's header warns about. A test that pins a kernel device name pins a fact that a
        reboot can change, so it now checks that no device name decides the threshold at all.
        """
        import re
        src = (REPO / "scripts" / "wait_watch.sh").read_text()
        thr = src.split('if [ "$WARN" = auto ]', 1)[1].split("\nfi\n", 1)[0]
        code = re.sub(r"(?m)^\s*#.*$", "", thr)      # the prose explaining the fix names the old devices
        self.assertNotIn("nvme1n1", code, "the threshold is chosen by an unstable kernel name")
        self.assertNotIn("nvme0n1", code, "the threshold is chosen by an unstable kernel name")
        self.assertIn("tier_ident.sh", thr, "it must resolve the drive by identity")
        self.assertIn("TIER_ABS_LIMIT", thr, "the per-drive limit has one source of truth")

    def test_each_drive_still_gets_its_registered_limit(self):
        """The mapping itself must not move: crucial 20, kingston 12.8, read from the identity tool."""
        import subprocess
        for path, want in (("/mnt/tier/ssd_tier", "20"), ("data/ssd_tier", "12.8")):
            out = subprocess.run(["bash", str(REPO / "tools" / "drive" / "tier_ident.sh"), path],
                                 cwd=REPO, capture_output=True, text=True, timeout=60).stdout
            got = [l.split("=", 1)[1] for l in out.splitlines() if l.startswith("TIER_ABS_LIMIT=")]
            self.assertEqual(got, [want], f"{path}: expected {want}, got {got}")

    def test_an_unidentified_drive_takes_the_tighter_number(self):
        """Over-alerting is recoverable; going quiet is the failure this file exists to prevent."""
        src = (REPO / "scripts" / "wait_watch.sh").read_text()
        thr = src.split('if [ "$WARN" = auto ]', 1)[1].split("\nfi\n", 1)[0]
        self.assertIn('[ -n "$WARN" ] || WARN=12.8', thr)  # noqa: the fallback is deliberate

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
                "WAIT_WATCH_TIER_DIR": "/mnt/tier/ssd_tier",
                "WAIT_WATCH_TRUST_ANY_PORT": "1"}, seconds=8)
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
                "WAIT_WATCH_TIER_DIR": "data/ssd_tier",
                "WAIT_WATCH_TRUST_ANY_PORT": "1"}, seconds=8)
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


class TestItDoesNotScrapeTestFixtures(unittest.TestCase):
    """09-10: the LIVE keeper raised WAIT_SLOW twice from the test suite's own fixture server.

    logs/wait_watch.log named it outright -- `06:24:40 watching port 8050` -- when nothing of ours was on
    8050 and no Llama engine had run since 02:59. Both alerts landed inside a pre-commit run and both read
    `15.00s over 2000 lookups`, byte-identical, which no real measurement is.

    Neither side was wrong alone. The discovery test must bind a real port in 80xx, because discovery is
    what it tests; the keeper must rediscover its port every poll, because engines come and go. Together
    they manufacture false alarms, and a watcher that cries wolf on every commit gets ignored exactly like
    one that never fires. So production now requires the listening socket to belong to the engine.
    """

    def test_production_refuses_a_port_that_is_not_an_engine(self):
        import http.server, threading, subprocess, tempfile, time
        from pathlib import Path as _P
        port = free_80xx()
        srv = http.server.HTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        tmp = _P(tempfile.mkdtemp())
        try:
            # no WAIT_WATCH_TRUST_ANY_PORT: this is the production path
            run_ww({"WAIT_WATCH_LOG": str(tmp / "ww.csv"), "WAIT_WATCH_FLAG": str(tmp / "flag"),
                    "WAIT_WATCH_TIER_DIR": "data/ssd_tier"}, seconds=6)
            flag = tmp / "flag"
            self.assertFalse(flag.exists(),
                             "the keeper alerted on a fixture that is not an engine: " +
                             (flag.read_text() if flag.exists() else ""))
            # NOT "it scraped nothing": a REAL engine may be serving on this machine while the suite runs, and
            # finding that one is the keeper doing its job. On 09-10 this test failed the moment T55's Qwen arm
            # came up on 8070. Assert the precise thing instead -- that the FIXTURE was not scraped.
            csv = tmp / "ww.csv"
            rows = [l for l in csv.read_text().strip().split("\n")[1:] if l] if csv.exists() else []
            fixture_rows = [r for r in rows if "llama-2-7b-hf" in r and ",2000," in r]
            self.assertEqual(fixture_rows, [],
                             f"it scraped the test's fixture, which is not an engine: {fixture_rows}")
            wlog = tmp / "ww.log"
            watched = wlog.read_text() if wlog.exists() else ""
            self.assertNotIn(f"watching port {port}", watched,
                             f"it selected the fixture's port {port}; only an engine-owned socket may be watched")
        finally:
            srv.shutdown()

    def test_the_ownership_check_is_present_and_hookable(self):
        src = (REPO / "scripts" / "wait_watch.sh").read_text()
        fp = src.split("find_port() {", 1)[1].split("\n}", 1)[0]
        self.assertIn("/proc/$pid/cmdline", fp, "the socket's owner is not checked")
        self.assertIn("WAIT_WATCH_TRUST_ANY_PORT", fp, "the discovery test needs a hook, or it cannot run")
