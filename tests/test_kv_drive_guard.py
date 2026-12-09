"""T282 (12-09), the drive guard beside each arm of the network tier with the remote cache on a drive
(tools/guards/kv_drive_guard.py): the stop rule on synthetic sample sequences (one slow sample is not a stop), the device's
counters from a fake sysfs, the files a stop writes and the one process it ends, the loop against a fake server and against the
real disk store in-process, the summary. Nothing here touches a cache server, an engine, the tier drive or the repository's logs:
every path is a temporary directory."""
import csv
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "experiments", "network_tier"))
import _paths  # noqa: E402,F401
import kv_drive_guard as G  # noqa: E402
import kv_disk_store as K  # noqa: E402

GUARD = os.path.join(REPO, "tools", "guards", "kv_drive_guard.py")


def slurp(p):
    with open(p) as fh:
        return fh.read()


def spit(p, text):
    with open(p, "w") as fh:
        fh.write(text)


def sample(t, read_ms=15.0, backlog=0, **kw):
    s = {"t": float(t), "ok": True, "store": "disk", "slowest_read_ms": read_ms, "drop_pending_bytes": backlog,
         "read_errors": 0, "write_errors": 0, "drop_errors": 0, "put_no_room": 0, "last_error": ""}
    s.update(kw)
    return s


def feed(rule, samples):
    """The index and the reason of the first stop, or (None, None)."""
    for i, s in enumerate(samples):
        why = rule.feed(s)
        if why:
            return i, why
    return None, None


class TheStopRule(unittest.TestCase):
    def test_a_quiet_arm_is_never_stopped(self):
        self.assertEqual(feed(G.Rule(), [sample(5 * i, read_ms=14 + i % 4, backlog=(i % 3) * 10**8) for i in range(400)]), (None, None))

    def test_one_slow_sample_is_not_a_stop(self):
        seq = [sample(5 * i) for i in range(10)] + [sample(50, read_ms=4000.0)] + [sample(55 + 5 * i) for i in range(20)]
        self.assertEqual(feed(G.Rule(), seq), (None, None))

    def test_two_slow_samples_in_five_are_not_a_stop_and_three_are(self):
        ms = [15, 900, 15, 900, 15, 15, 15]                       # two of any five
        self.assertEqual(feed(G.Rule(), [sample(5 * i, read_ms=m) for i, m in enumerate(ms)]), (None, None))
        ms = [15, 900, 15, 900, 900]                              # the third within five consecutive samples
        i, why = feed(G.Rule(), [sample(5 * i, read_ms=m) for i, m in enumerate(ms)])
        self.assertEqual(i, 4); self.assertIn("above 500 ms in 3 of the last 5 samples", why)

    def test_slow_samples_spread_wider_than_the_window_are_not_a_stop(self):
        ms = [900, 15, 15, 900, 15, 15, 900, 15, 15, 900, 15, 15]  # never three in five
        self.assertEqual(feed(G.Rule(), [sample(5 * i, read_ms=m) for i, m in enumerate(ms)]), (None, None))

    def test_a_sample_with_no_read_is_not_slow_and_the_threshold_is_strict(self):
        self.assertEqual(feed(G.Rule(), [sample(5 * i, read_ms=0.0) for i in range(30)]), (None, None))
        self.assertEqual(feed(G.Rule(), [sample(5 * i, read_ms=500.0) for i in range(30)]), (None, None))
        self.assertEqual(feed(G.Rule(), [sample(5 * i, read_ms=500.1) for i in range(30)])[0], 2)

    def test_any_error_since_the_guard_started_is_a_stop_but_not_one_from_before(self):
        for key in ("read_errors", "write_errors", "drop_errors"):
            rule = G.Rule()
            self.assertIsNone(rule.feed(sample(0, **{key: 7})))                    # counted before the guard started
            self.assertIsNone(rule.feed(sample(5, **{key: 7})))
            why = rule.feed(sample(10, **{key: 8, "last_error": "read /x: [Errno 5]"}))
            self.assertIn("error(s) since the guard started", why, key); self.assertIn("[Errno 5]", why)

    def test_a_store_with_no_room_is_a_stop(self):
        rule = G.Rule()
        self.assertIsNone(rule.feed(sample(0, put_no_room=2)))
        self.assertIn("no room under the cap", rule.feed(sample(5, put_no_room=3)))

    def test_the_backlog_must_be_large_and_growing_six_samples_in_a_row(self):
        g = 10**9
        growing_small = [sample(5 * i, backlog=int(0.5 * g * i)) for i in range(8)]                 # grows, stays under 4 GB
        self.assertEqual(feed(G.Rule(), growing_small), (None, None))
        large_flat = [sample(5 * i, backlog=6 * g) for i in range(40)]                                # large, not growing
        self.assertEqual(feed(G.Rule(), large_flat), (None, None))
        saw = [sample(5 * i, backlog=5 * g + (i % 5) * g) for i in range(40)]                         # a burst that drains every 25 s
        self.assertEqual(feed(G.Rule(), saw), (None, None))
        up = [sample(5 * i, backlog=g * (i + 1)) for i in range(12)]                                  # 1, 2, ... GB: six rises, above 4 GB
        i, why = feed(G.Rule(), up)
        self.assertEqual(i, 6); self.assertIn("grew in 6 samples in a row to 7.0 GB", why); self.assertIn("outrun the drive", why)

    def test_a_silent_server_is_a_stop_only_after_the_limit(self):
        rule = G.Rule()
        self.assertIsNone(rule.feed(sample(0)))
        for t in range(5, 900, 5):
            self.assertIsNone(rule.feed({"t": float(t), "ok": False}), t)             # a CLEAR of a full store answers nothing for minutes
        self.assertIsNone(rule.feed(sample(900)))                                      # it answered again: the clock starts anew
        self.assertIsNone(rule.feed({"t": 905.0, "ok": False}))
        self.assertIn("gave no STATS for 900 s", rule.feed({"t": 1805.0, "ok": False}))

    def test_a_store_that_is_no_longer_the_drive_is_a_stop(self):
        self.assertIn("not the drive", G.Rule().feed({"t": 0.0, "ok": True, "cap_bytes": 45 * 10**9}))

    def test_the_thresholds_come_from_the_environment_and_a_senseless_set_is_refused(self):
        self.assertEqual(G.thresholds({}), G.DEFAULTS)
        self.assertEqual(G.DEFAULTS, {"SLOW_READ_MS": 500.0, "SLOW_K": 3, "SLOW_N": 5, "BACKLOG_BYTES": 4e9, "BACKLOG_M": 6, "SILENT_S": 900.0})
        th = G.thresholds({"RLKV_KV_GUARD_SLOW_READ_MS": "200", "RLKV_KV_GUARD_SLOW_K": "2", "RLKV_KV_GUARD_BACKLOG_BYTES": "8e9"})
        self.assertEqual((th["SLOW_READ_MS"], th["SLOW_K"], th["BACKLOG_BYTES"]), (200.0, 2, 8e9))
        self.assertEqual(feed(G.Rule(th), [sample(0, read_ms=300), sample(5, read_ms=300)])[0], 1)
        for bad in ({"RLKV_KV_GUARD_SLOW_K": "6"}, {"RLKV_KV_GUARD_SLOW_K": "0"}, {"RLKV_KV_GUARD_BACKLOG_M": "0"}):
            with self.assertRaises(ValueError):
                G.thresholds(bad)


class TheDevicesCounters(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="t282dev_"); self.addCleanup(shutil.rmtree, self.d, True)

    def fake_sys(self, partition):
        dev = os.stat(self.d).st_dev
        disk = os.path.join(self.d, "sys", "devices", "nvme9n1"); node = os.path.join(disk, "nvme9n1p2") if partition else disk
        os.makedirs(node); os.makedirs(os.path.join(self.d, "sys", "dev", "block"))
        if partition:
            spit(os.path.join(node, "partition"), "2\n")
        spit(os.path.join(disk, "stat"), "  100 0 2000000 300 50 0 4000000 700 0 0 0\n")
        os.symlink(node, os.path.join(self.d, "sys", "dev", "block", f"{os.major(dev)}:{os.minor(dev)}"))
        return os.path.join(self.d, "sys"), os.path.join(disk, "stat")

    def test_a_directory_on_a_whole_disk_and_on_a_partition_both_resolve_to_the_disks_stat(self):
        root, stat = self.fake_sys(partition=False)
        self.assertEqual(G.device_stat_path(self.d, root), os.path.realpath(stat))
        shutil.rmtree(os.path.join(self.d, "sys"))
        root, stat = self.fake_sys(partition=True)
        self.assertEqual(G.device_stat_path(self.d, root), os.path.realpath(stat))
        self.assertIsNone(G.device_stat_path(os.path.join(self.d, "absent"), root))

    def test_the_real_sysfs_resolves_a_real_directory_or_says_none(self):
        p = G.device_stat_path(REPO)
        if p is not None:
            self.assertTrue(p.startswith("/sys/") and p.endswith("/stat"), p)
            self.assertEqual(len(G.device_counters(p)), 6)

    def test_rates_are_megabytes_a_second_and_milliseconds_a_request(self):
        _, stat = self.fake_sys(partition=False)
        c0 = G.device_counters(stat)
        self.assertEqual(c0, (100, 2000000 * 512, 300, 50, 4000000 * 512, 700))
        c1 = (200, c0[1] + 5 * 10**9, 1800, 150, c0[4] + 10**10, 2700)
        self.assertEqual(G.device_rates(c0, c1, 5.0), {"dev_read_mb_s": 1000.0, "dev_write_mb_s": 2000.0, "dev_read_await_ms": 15.0, "dev_write_await_ms": 20.0})
        self.assertEqual(G.device_rates(None, c1, 5.0)["dev_read_mb_s"], "")
        self.assertIsNone(G.device_counters(os.path.join(self.d, "absent")))


class FakeServer:
    """A scripted cache server: stats() returns the next reply (the last one again when the script is over)."""

    def __init__(self, replies):
        self.replies, self.i = replies, 0

    def __call__(self):
        r = self.replies[min(self.i, len(self.replies) - 1)]; self.i += 1
        if isinstance(r, Exception):
            raise r
        return dict(r)


def reply(i, read_ms=15.0, backlog=0, **kw):
    r = {"ok": True, "store": "disk", "bypass": "o_direct", "gets": 10 * i, "puts": 20 * i, "evictions": 0, "keys": 20 * i, "bytes": 0,
         "bytes_out": i * 5 * 10**8, "bytes_in": i * 10**9, "read_bytes": i * 5 * 10**8, "write_bytes": i * 10**9, "read_seconds": 0.1 * i,
         "write_seconds": 0.2 * i, "slowest_read_ms": read_ms, "slowest_write_ms": 30.0, "read_errors": 0, "write_errors": 0, "drop_errors": 0,
         "put_no_room": 0, "disk_bytes": i * 10**9, "files": 20 * i, "drop_pending_bytes": backlog, "last_error": ""}
    r.update(kw)
    return r


class TheLoop(unittest.TestCase):
    ARM = "lm_zxvu_s16b4"

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="t282guard_"); self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "logs")); self.proc = os.path.join(self.root, "proc"); os.makedirs(self.proc)
        self.killed = []

    def fake_process(self, pid, cmdline):
        os.makedirs(os.path.join(self.proc, str(pid)))
        with open(os.path.join(self.proc, str(pid), "cmdline"), "wb") as fh:
            fh.write(cmdline.replace(" ", "\0").encode())

    def run_loop(self, replies, n, **kw):
        clock = iter(range(0, 5 * (n + 2), 5)); left = iter([False] * n + [True])
        return G.watch(self.ARM, self.root, "127.0.0.1", 1, 5.0, root=self.root, th=dict(G.DEFAULTS), stats=FakeServer(replies),
                       clock=lambda: float(next(clock)), sleep=lambda s: None, stopped=lambda: next(left), stat_path=None,
                       proc=self.proc, kill=lambda pid, sig: self.killed.append((pid, sig)), **kw)

    def lg(self, name):
        return os.path.join(self.root, "logs", name)

    def rows(self):
        with open(self.lg(f"kv_drive_guard_{self.ARM}.csv"), newline="") as fh:
            return list(csv.DictReader(fh))

    def test_a_quiet_arm_gets_a_row_a_sample_with_the_rates_and_no_stop(self):
        self.assertIsNone(self.run_loop([reply(i) for i in range(10)], 10))
        rows = self.rows()
        self.assertEqual(len(rows), 10); self.assertEqual(list(rows[0].keys()), list(G.COLUMNS))
        self.assertEqual(rows[0]["get_mb_s"], "")                                   # the first sample has nothing before it
        self.assertEqual((rows[3]["get_mb_s"], rows[3]["put_mb_s"], rows[3]["srv_read_mb_s"], rows[3]["srv_write_mb_s"]), ("100.0", "200.0", "100.0", "200.0"))
        self.assertEqual((rows[3]["slowest_read_ms"], rows[3]["drop_pending_bytes"], rows[3]["verdict"], rows[3]["ok"]), ("15.0", "0", "ok", "1"))
        for f in ("DRIVE_HOLD", "ARM_ALERT", f".effect_fail_{self.ARM}", f".substrate_void_{self.ARM}", f"kv_drive_guard_{self.ARM}.abort"):
            self.assertFalse(os.path.exists(self.lg(f)), f)
        self.assertEqual(self.killed, [])
        s = G.summary(self.ARM, self.root)
        self.assertEqual((s["samples"], s["answered"], s["read_ms_median"], s["read_ms_worst"], s["backlog_max_bytes"], s["errors"], s["stopped"]),
                         (10, 10, 15.0, 15.0, 0, 0, None))

    def test_a_read_error_stops_the_arm_writes_the_hold_and_the_alert_and_ends_only_this_arms_client(self):
        client = "bench_cl" + "ient.py"
        self.fake_process(4242, f"python3 {client} --requests r.jsonl --out /x/results/prefetch_ceiling/{self.ARM}.json")
        self.fake_process(4243, f"python3 {client} --requests r.jsonl --out /x/results/prefetch_ceiling/lm_zyvu_s16b4.json")   # another arm's
        self.fake_process(4244, f"python3 tools/guards/kv_drive_guard.py {self.ARM} --dir /x")                               # not a client
        replies = [reply(0), reply(1), reply(2, read_errors=1, last_error="read /s/ab/cd.7: [Errno 5] Input/output error")] + [reply(i) for i in range(3, 6)]
        why = self.run_loop(replies, 6)
        self.assertIn("1 read, 0 write and 0 write-out error(s)", why)
        self.assertEqual({p for p, _ in self.killed}, {4242}); self.assertTrue(all(s == signal.SIGTERM for _, s in self.killed))
        hold, alert = slurp(self.lg("DRIVE_HOLD")), slurp(self.lg("ARM_ALERT"))
        for text in (hold, alert):
            self.assertIn(f"KV_DRIVE_ABORT {self.ARM}", text); self.assertIn("Input/output error", text)
            self.assertIn("the last samples (t,ok,get_mb_s", text); self.assertIn(",STOP", text)
        self.assertIn("remove this file after looking", hold)
        self.assertTrue(os.path.exists(self.lg(f".effect_fail_{self.ARM}"))); self.assertTrue(os.path.exists(self.lg(f".substrate_void_{self.ARM}")))
        self.assertEqual([r["verdict"] for r in self.rows()], ["ok", "ok", "STOP", "STOP", "STOP", "STOP"])            # it keeps recording
        self.assertIn("read", G.summary(self.ARM, self.root)["stopped"])
        log = slurp(self.lg("kv_drive_guard.log"))
        self.assertIn("nothing is restarted", log); self.assertIn("ended the client, pid 4242", log)

    def test_a_stop_before_the_client_exists_ends_the_client_when_it_appears(self):
        replies = [reply(0), reply(1, put_no_room=1)] + [reply(i) for i in range(2, 8)]
        clock = iter(range(0, 100, 5)); n = [0]

        def stopped():
            n[0] += 1
            if n[0] == 5:                                                            # the runner starts the client three samples after the stop
                os.remove(self.lg(f".effect_fail_{self.ARM}"))                       # ... and had cleared the no-retry marker at the attempt's start
                self.fake_process(777, "python3 " + "bench_cl" + f"ient.py --out results/prefetch_ceiling/{self.ARM}.json")
            return n[0] > 7
        why = G.watch(self.ARM, self.root, "h", 1, 5.0, root=self.root, th=dict(G.DEFAULTS), stats=FakeServer(replies),
                      clock=lambda: float(next(clock)), sleep=lambda s: None, stopped=stopped, stat_path=None, proc=self.proc,
                      kill=lambda pid, sig: self.killed.append((pid, sig)))
        self.assertIn("no room", why)
        self.assertIn(777, {p for p, _ in self.killed})
        self.assertTrue(os.path.exists(self.lg(f".effect_fail_{self.ARM}")))

    def test_reads_that_stay_slow_stop_it_and_one_slow_sample_does_not(self):
        self.assertIsNone(self.run_loop([reply(i, read_ms=(3000.0 if i == 4 else 15.0)) for i in range(12)], 12))
        self.assertFalse(os.path.exists(self.lg("DRIVE_HOLD")))
        why = self.run_loop([reply(i, read_ms=(800.0 if i >= 4 else 15.0)) for i in range(12)], 12)
        self.assertIn("above 500 ms in 3 of the last 5 samples", why); self.assertTrue(os.path.exists(self.lg("DRIVE_HOLD")))
        self.assertEqual([r["verdict"] for r in self.rows()].index("STOP"), 6)

    def test_a_silent_server_is_recorded_and_the_guard_goes_on(self):
        replies = [reply(0), ConnectionRefusedError("refused"), {"ok": False, "error": "x"}, reply(1), reply(2)]
        self.assertIsNone(self.run_loop(replies, 5))
        rows = self.rows()
        self.assertEqual([r["ok"] for r in rows], ["1", "0", "0", "1", "1"])
        self.assertEqual(rows[3]["get_mb_s"], str(round(5 * 10**8 / 1e6 / 15.0, 1)))        # against the last ANSWERED sample, 15 s before
        self.assertEqual(G.summary(self.ARM, self.root)["answered"], 3)

    def test_the_guards_own_hold_makes_it_record_only(self):
        spit(self.lg("KV_DRIVE_GUARD_HOLD"), "")
        self.assertIsNone(self.run_loop([reply(0), reply(1, write_errors=3)] + [reply(i, write_errors=3) for i in range(2, 5)], 5))
        self.assertFalse(os.path.exists(self.lg("DRIVE_HOLD"))); self.assertFalse(os.path.exists(self.lg("ARM_ALERT")))
        self.assertIn("would have stopped", slurp(self.lg("kv_drive_guard.log")))

    def test_the_real_disk_store_in_process_gives_the_fields_the_guard_reads(self):
        d = os.path.join(self.root, "store"); os.makedirs(d)
        store = K.DiskStore(d, 10**9)

        class Meta:
            def __init__(self, key, n):
                self.key, self.length, self.fmt, self.dtype, self.shape = key, n, 1, 1, (n,)
        blob = os.urandom(3 * 2**20)
        state = {"n": 0}

        def stats():
            if state["n"]:                                       # between two samples: stores and reads
                buf = K.ReadBuffer()
                for i in range(4):
                    store.put(Meta(f"k{state['n']}-{i}", len(blob)), blob)
                    e = store.get(f"k{state['n']}-{i}"); self.assertEqual(bytes(store.read(f"k{state['n']}-{i}", e, buf)), blob)
                buf.close()
            state["n"] += 1
            return dict(store.stats(), ok=True)
        clock = iter(range(0, 100, 5)); left = iter([False] * 4 + [True])
        why = G.watch(self.ARM, d, "h", 1, 5.0, root=self.root, th=dict(G.DEFAULTS), stats=stats, clock=lambda: float(next(clock)),
                      sleep=lambda s: None, stopped=lambda: next(left), proc=self.proc, kill=lambda *a: self.killed.append(a))
        self.assertIsNone(why)
        rows = self.rows()
        self.assertEqual(len(rows), 4)
        self.assertGreater(float(rows[2]["slowest_read_ms"]), 0.0); self.assertGreater(float(rows[2]["put_mb_s"]), 0.0)
        self.assertEqual(float(rows[2]["get_mb_s"]), round(4 * len(blob) / 1e6 / 5.0, 1))
        self.assertEqual((rows[3]["read_errors"], rows[3]["write_errors"], rows[3]["put_no_room"]), ("0", "0", "0"))
        self.assertEqual(int(rows[3]["files"]), 12)


class TheCommandLine(unittest.TestCase):
    def run_guard(self, *args):
        return subprocess.run([sys.executable, GUARD, *args], capture_output=True, text=True, timeout=60,
                              env={k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "RLKV_"))})

    def test_a_missing_directory_and_a_missing_csv_are_refused(self):
        d = tempfile.mkdtemp(prefix="t282cli_"); self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, "logs"))
        r = self.run_guard("lm_zxvu_s16b4", "--dir", os.path.join(d, "absent"), "--root", d)
        self.assertEqual(r.returncode, 2); self.assertIn("is not a directory", r.stderr)
        r = self.run_guard("lm_zxvu_s16b4", "--summary", "--root", d)
        self.assertEqual(r.returncode, 1); self.assertEqual(r.stdout.strip(), "null")

    def test_it_runs_against_a_port_nobody_listens_on_records_silence_and_ends_on_sigterm(self):
        d = tempfile.mkdtemp(prefix="t282cli_"); self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, "logs"))
        p = subprocess.Popen([sys.executable, GUARD, "lm_zxvu_s16b4", "--dir", d, "--root", d, "--host", "127.0.0.1", "--port", "1", "--interval", "0.2"],
                             env={k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "RLKV_"))})
        try:
            import time
            end = time.time() + 20
            csvp = os.path.join(d, "logs", "kv_drive_guard_lm_zxvu_s16b4.csv")
            while time.time() < end and not (os.path.exists(csvp) and len(slurp(csvp).splitlines()) >= 3):
                time.sleep(0.1)
            p.send_signal(signal.SIGTERM)
            self.assertEqual(p.wait(timeout=20), 0)
        finally:
            if p.poll() is None:
                p.kill()
        rows = list(csv.DictReader(slurp(csvp).splitlines()))
        self.assertGreaterEqual(len(rows), 2); self.assertTrue(all(r["ok"] == "0" for r in rows))
        self.assertFalse(os.path.exists(os.path.join(d, "logs", "DRIVE_HOLD")))             # silent for seconds, not for the limit
        s = json.loads(self.run_guard("lm_zxvu_s16b4", "--summary", "--root", d).stdout)
        self.assertEqual((s["answered"], s["stopped"]), (0, None))

    def test_the_file_names_no_client_and_describes_the_drive_by_what_it_measures(self):
        t = slurp(GUARD)
        self.assertNotIn("bench_cl" + "ient", t); self.assertNotIn("vllm" + " serve", t)
        self.assertNotRegex(t, r"\bpkill\b|\bkillall\b|os\.system")                           # it ends a pid it found by the arm's result file
        for word in ("wear", "health", "smart ", "tbw", "reallocat", "aging", "old drive"):
            self.assertNotIn(word, t.lower(), word)
        self.assertIn("T282", t.split("\n", 2)[1])
        for needle in ("logs/DRIVE_HOLD", "logs/ARM_ALERT", "Nothing is restarted", "KV_DRIVE_GUARD_HOLD", "500", "14-17 ms"):
            self.assertIn(needle, t, needle)


if __name__ == "__main__":
    unittest.main()
