"""tools/cotenants/cotenant_probe.py + tools/cotenants/cotenant_probe.sh (T155 step a, registered 2026-10-12): the co-tenant probe.

Pinned, and why:
  * the arithmetic the registration rests on: Qwen2.5-7B's 57,344 B per token, the flip rate 57,344 B / 260 us = 220 MB/s
    (registered as 220), LMCache's 14,680,064-byte chunk file, 18 files (264 MB) for a 4,800-token hit;
  * the read pattern is LMCache 0.5.4's, checked against the INSTALLED package (a contract test: if an upgrade changes the
    read call, the thread count or the chunk defaults, this goes red before the probe measures the wrong thing);
  * the registered verdict, case by case: PASS needs the no-writer median >= 2 x FLIP AND some writer phase's median < FLIP;
    a phase counts only if valid (>= 8 loads, device share >= 0.8, writer not stopped by the budget); the after-control is
    never judged; the failed condition is named;
  * the cost stays inside the registration's bounds (<= 45 min, <= 1.5 TB written, hard cap 1.4 TB);
  * the writer is paced, bounded in footprint and bytes, and leaves no file behind; the reader reads every byte of a hit;
  * the shell's guards: the engine and GPU refusal, the runner/launcher refusal, the Crucial by serial, the scratch
    directories emptied only with tools/drive/clear_dir.sh, no reference to the models directory, split pgrep literals, the
    FINISHED line written by the EXIT trap.
The tests that write files use a directory on a real filesystem (RLKV_COTENANT_TEST_DIR, else the system temp dir), never
the tier: they skip if that directory is under /mnt/tier. They write a few tens of MB.
"""
import argparse
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _here_or_outdated(*parts):          # 11-24: the retired tasks' runners moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import cotenant_probe as C  # noqa: E402

SH = os.path.join(REPO, "tools", "cotenants", "cotenant_probe.sh")
PY = os.path.join(REPO, "tools", "cotenants", "cotenant_probe.py")
LMC = os.path.join(REPO, ".venv_lmcache", "lib", "python3.12", "site-packages", "lmcache", "v1")
BASE = os.environ.get("RLKV_COTENANT_TEST_DIR") or tempfile.gettempdir()
MiB = 1 << 20


def read(p):
    with open(p, errors="ignore") as fh:
        return fh.read()


def code_lines(text):
    """The shell's non-comment lines."""
    return [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def on_the_tier(path):
    return os.path.realpath(path).startswith("/mnt/tier")


def fs_type(path):
    try:
        return subprocess.run(["findmnt", "-no", "FSTYPE", "-T", path], capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


NO_REAL_FS = on_the_tier(BASE) or fs_type(BASE) in ("tmpfs", "ramfs") or fs_type(BASE).startswith("nfs")


def phase(label, median_mbs, n=40, ds=1.0, capped=False):
    return {"label": label, "n": n, "median_Bps": median_mbs * 1e6, "device_share_median": ds, "writer_capped": capped}


class TheArithmetic(unittest.TestCase):
    def test_qwen_bytes_per_token(self):
        self.assertEqual(C.kv_bytes_per_token(28, 4, 128, 2), 57_344)
        self.assertEqual(C.QWEN_BYTES_PER_TOKEN, 57_344)

    def test_the_flip_rate(self):
        self.assertAlmostEqual(C.flip_rate(57_344, 260e-6) / 1e6, 220.55, places=2)
        self.assertEqual(C.DEFAULT_FLIP_BPS, 220e6)                   # registered, rounded down from 220.55
        self.assertLessEqual(C.DEFAULT_FLIP_BPS, C.flip_rate())
        self.assertEqual(C.BASE_FACTOR * C.DEFAULT_FLIP_BPS, 440e6)

    def test_the_chunk_file_and_the_hit(self):
        cb = C.chunk_file_bytes(256, 57_344)
        self.assertEqual(cb, 14_680_064)
        self.assertEqual(cb, 14 * MiB)
        self.assertEqual(cb % 4096, 0)                                   # block-aligned, as LMCache's O_DIRECT test asks
        self.assertEqual(C.hit_chunks(4800, 256), 18)                    # save_unfull_chunk=False: the 192-token tail is not stored
        self.assertEqual(C.hit_chunks(4800, 256, save_unfull_chunk=True), 19)
        self.assertEqual(C.hit_chunks(4608, 256), 18)
        self.assertEqual(C.hit_chunks(4608, 256, save_unfull_chunk=True), 18)
        self.assertEqual(C.hit_chunks(255, 256), 0)
        self.assertEqual(18 * cb, 264_241_152)
        self.assertAlmostEqual(4800 * 57_344 / 1e6, 275.25, places=2)  # the brief's "~275 MB" is the prompt, not what LMCache holds

    def test_rates_and_phase_labels(self):
        self.assertEqual(C.parse_rates("0,250,500,max"), [0.0, 250e6, 500e6, None])
        self.assertEqual([lab for lab, _ in C.phase_list(C.parse_rates(C.RATES))], ["0", "250", "500", "max", "0_after"])
        self.assertEqual([lab for lab, _ in C.phase_list(C.parse_rates("0,250"), after_control=False)], ["0", "250"])

    def test_quantiles_and_the_summary(self):
        self.assertEqual(C.quantile([5, 1, 3, 2, 4], 0.5), 3)
        self.assertEqual(C.quantile([1, 2, 3, 4, 5], 0.25), 2)
        self.assertEqual(C.quantile([1, 2, 3, 4], 0.5), 2.5)
        self.assertTrue(math.isnan(C.quantile([], 0.5)))
        s = C.summarize([100e6, 200e6, 300e6, 400e6], 220e6, [1.0, 0.9, 1.0, None])
        self.assertEqual(s["n"], 4)
        self.assertEqual(s["median_Bps"], 250e6)
        self.assertEqual(s["below_flip_share"], 0.5)
        self.assertEqual(s["device_share_median"], 1.0)
        self.assertEqual(C.summarize([], 220e6)["n"], 0)

    def test_the_cost_stays_inside_the_registration(self):
        p = C.plan()
        self.assertEqual(p["chunks_per_hit"], 18)
        self.assertEqual(p["read_set_bytes"], 40 * 264_241_152)
        self.assertEqual(p["need_free_gb"], 141)                       # 10.6 GB read set + 100 GB writer footprint + 30
        self.assertLessEqual(p["worst_min"], 45)
        self.assertLessEqual(p["worst_writes_gb"], 1500)
        self.assertLessEqual(p["write_budget_gb"], 1500)
        self.assertLess(p["typical_min"], p["worst_min"])
        self.assertLess(p["typical_writes_gb"], p["worst_writes_gb"])

    def test_plan_shell_lines(self):
        out = subprocess.run([sys.executable, PY, "plan", "--shell"], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        keys = dict(ln.split("=", 1) for ln in out.stdout.split())
        self.assertEqual(keys["NEED_FREE_GB"], "141")
        for k in ("WORST_MIN", "WORST_WRITES_GB", "TYPICAL_MIN", "TYPICAL_WRITES_GB"):
            self.assertRegex(keys[k], r"^\d+$")


@unittest.skipUnless(os.path.isdir(LMC), "the LMCache venv is not here")
class TheReadPatternIsLMCaches(unittest.TestCase):
    """A contract with the installed LMCache 0.5.4: the probe copies these lines; if they change, the probe is stale."""

    def setUp(self):
        self.disk = read(os.path.join(LMC, "storage_backend", "local_disk_backend.py"))

    def test_one_buffered_readinto_per_chunk_file(self):
        self.assertRegex(self.disk, r'with open\(path, "rb"\) as f:\s*\n\s*f\.readinto\(buffer\)')
        self.assertIn('self.use_odirect = config.extra_config.get("use_odirect", False)', self.disk)
        self.assertIn("self.use_odirect = False", self.disk)

    def test_a_hit_is_read_by_a_pool_of_four(self):
        self.assertIn("_DEFAULT_THREAD_COUNT = 4", self.disk)
        self.assertEqual(C.LMCACHE_READ_THREADS, 4)
        body = self.disk[self.disk.index("def batched_get_blocking"):self.disk.index("def _load_chunk_into_memory")]
        self.assertIn("self._read_thread_pool.map(", body)
        sm = read(os.path.join(LMC, "storage_backend", "storage_manager.py"))
        self.assertIn("storage_backend.batched_get_blocking(keys)", sm)
        eng = read(os.path.join(LMC, "cache_engine.py"))
        self.assertIn("self.storage_manager.batched_get(", eng)

    def test_the_file_is_the_raw_bytes(self):
        body = self.disk[self.disk.index("def async_save_bytes_to_disk"):self.disk.index("def batched_async_load_bytes_from_disk")]
        self.assertIn("buffer = memory_obj.byte_array", body)
        self.assertIn("self.write_file(buffer, path)", body)
        w = self.disk[self.disk.index("def write_file"):self.disk.index("def read_file")]
        self.assertIn('with open(path, "wb") as f:', w)
        self.assertIn("f.write(buffer)", w)

    def test_the_chunk_defaults(self):
        cfg = read(os.path.join(LMC, "config.py"))
        self.assertIn('"chunk_size": {"type": int, "default": 256', cfg)
        i = cfg.index('"save_unfull_chunk": {')
        self.assertIn('"default": False', cfg[i:i + 120])
        self.assertEqual(C.LMCACHE_CHUNK_TOKENS, 256)
        self.assertFalse(C.LMCACHE_SAVE_UNFULL_CHUNK)

    def test_the_runners_change_none_of_it(self):
        for name in ("t146_never_load.sh", "t149_terms.sh", "t152_prefetch_levers.sh"):
            p = _here_or_outdated("scripts", name)
            if not os.path.exists(p):
                continue
            for ln in code_lines(read(p)):
                for knob in ("LMCACHE_EXTRA_CONFIG", "use_odirect", "disk_io_threads", "LMCACHE_SAVE_UNFULL_CHUNK"):
                    self.assertNotIn(knob, ln, f"{name}: {ln.strip()[:100]}")
                if "LMCACHE_CHUNK_SIZE" in ln:
                    self.assertIn("kread", ln, f"{name} sets the chunk size for an engine: {ln.strip()[:100]}")


class TheRegisteredVerdict(unittest.TestCase):
    def test_pass(self):
        v, conds, why = C.verdict([phase("0", 1500), phase("250", 900), phase("500", 400), phase("max", 150),
                                   phase("0_after", 1400)])
        self.assertEqual(v, "PASS")
        self.assertEqual([c["ok"] for c in conds], [True, True])
        self.assertEqual(why, "")
        self.assertIn("max (150 MB/s)", conds[1]["text"])

    def test_void_when_the_drive_is_slow_alone(self):
        v, conds, why = C.verdict([phase("0", 400), phase("max", 100)])
        self.assertEqual(v, "VOID")
        self.assertIn("A_baseline failed", why)
        self.assertNotIn("B_drop failed", why)

    def test_void_when_no_writer_reaches_the_flip(self):
        v, _, why = C.verdict([phase("0", 1500), phase("250", 1000), phase("500", 600), phase("max", 230)])
        self.assertEqual(v, "VOID")
        self.assertIn("B_drop failed", why)
        self.assertNotIn("A_baseline failed", why)
        self.assertIn("max: median 230 MB/s", why)

    def test_void_names_both(self):
        _, _, why = C.verdict([phase("0", 300), phase("max", 250)])
        self.assertIn("A_baseline failed", why)
        self.assertIn("B_drop failed", why)

    def test_the_boundaries(self):
        self.assertEqual(C.verdict([phase("0", 440), phase("max", 219.9)])[0], "PASS")      # >= 2 x FLIP
        self.assertEqual(C.verdict([phase("0", 439.9), phase("max", 100)])[0], "VOID")
        self.assertEqual(C.verdict([phase("0", 1000), phase("max", 220)])[0], "VOID")       # < FLIP, strictly

    def test_flip_is_a_parameter(self):
        self.assertEqual(C.verdict([phase("0", 250), phase("max", 90)], flip_Bps=100e6)[0], "PASS")
        self.assertEqual(C.verdict([phase("0", 250), phase("max", 90)])[0], "VOID")

    def test_a_baseline_served_by_the_page_cache_is_not_valid(self):
        v, conds, why = C.verdict([phase("0", 6000, ds=0.1), phase("max", 100)])
        self.assertEqual(v, "VOID")
        self.assertFalse(conds[0]["ok"])
        self.assertIn("page cache", why)

    def test_an_invalid_writer_phase_does_not_count(self):
        for bad in (phase("max", 100, ds=0.5), phase("max", 100, n=7), phase("max", 100, capped=True)):
            v, _, why = C.verdict([phase("0", 1500), phase("250", 900), bad])
            self.assertEqual(v, "VOID", bad)
            self.assertIn("NOT VALID", why)
        self.assertEqual(C.verdict([phase("0", 1500), phase("max", 100, n=8)])[0], "PASS")

    def test_the_after_control_is_not_judged(self):
        self.assertEqual(C.verdict([phase("0", 1500), phase("250", 900), phase("0_after", 100)])[0], "VOID")
        self.assertEqual(C.verdict([phase("0", 1500), phase("max", 100), phase("0_after", 100)])[0], "PASS")

    def test_no_baseline_no_writer(self):
        v, _, why = C.verdict([phase("max", 100)])
        self.assertEqual(v, "VOID")
        self.assertIn("no no-writer phase", why)
        v, _, why = C.verdict([phase("0", 1500)])
        self.assertEqual(v, "VOID")
        self.assertIn("no writer phase", why)


class ThePacer(unittest.TestCase):
    def test_a_shared_schedule(self):
        now = [0.0]
        p = C.Pacer(100.0, burst_s=0.25, clock=lambda: now[0])
        self.assertEqual([round(p.delay(10), 6) for _ in range(3)], [0.0, 0.1, 0.2])

    def test_a_writer_that_fell_behind_catches_up_by_the_burst_only(self):
        now = [0.0]
        p = C.Pacer(100.0, burst_s=0.25, clock=lambda: now[0])
        p.delay(10)
        now[0] = 10.0
        got = [round(p.delay(10), 6) for _ in range(5)]
        self.assertEqual(got, [0.0, 0.0, 0.0, 0.05, 0.15])

    def test_unpaced(self):
        self.assertEqual(C.Pacer(None).delay(8 * MiB), 0.0)
        self.assertEqual(C.Pacer(0).delay(8 * MiB), 0.0)


@unittest.skipIf(NO_REAL_FS, "the test directory is on the tier, tmpfs or NFS")
class OnARealFilesystem(unittest.TestCase):
    """A few tens of MB on the test directory's own filesystem (never the tier)."""

    def setUp(self):
        os.makedirs(BASE, exist_ok=True)
        self.d = tempfile.mkdtemp(prefix="t155test_", dir=BASE)
        self.assertFalse(on_the_tier(self.d))
        self.addCleanup(shutil.rmtree, self.d, True)

    def test_the_writer_keeps_its_rate_its_footprint_and_no_file(self):
        wd = os.path.join(self.d, "w")
        stop = threading.Event()
        seen = []
        threading.Timer(1.5, stop.set).start()
        t0 = time.monotonic()
        final = C.run_writer(wd, 20e6, block=MiB, threads=2, footprint_bytes=6 * MiB, stop=stop,
                             report=lambda s: seen.append(s), report_every=0.05)
        dt = time.monotonic() - t0
        self.assertGreater(final["written"], 0.5 * 20e6 * dt)
        self.assertLess(final["written"], 1.5 * 20e6 * dt + 2 * MiB)
        self.assertLessEqual(max(s["files"] for s in seen), 6)
        self.assertEqual(final["errors"], 0, final["last_error"])
        self.assertEqual([n for n in os.listdir(wd) if n.startswith("w_")], [])

    def test_the_writer_stops_at_its_byte_budget(self):
        wd = os.path.join(self.d, "w")
        final = C.run_writer(wd, None, block=MiB, threads=2, footprint_bytes=4 * MiB, max_bytes=5 * MiB,
                             report_every=0.05)
        self.assertTrue(final["capped"])
        self.assertLessEqual(final["written"], 5 * MiB)
        self.assertEqual(os.listdir(wd), [])

    def test_the_reader_reads_every_byte_of_a_hit_from_the_device(self):
        paths, blobs = [], []
        for i in range(5):
            p = os.path.join(self.d, f"h000_c{i:02d}.pt")
            b = os.urandom(256 * 1024)
            with open(p, "wb") as fh:
                fh.write(b)
            paths.append(p)
            blobs.append(b)
        for p in paths:
            C.PE.evict(p, sync=True, mapped=False)
        res, unknown = C.evict_verified(paths)
        if unknown:
            self.skipTest("mincore cannot be asked here")
        self.assertEqual(res, 0)
        r = C.LMCacheStyleReader(256 * 1024, 5, threads=4)
        try:
            b0 = C.PE._device_bytes()
            dt, n = r.load(paths)
            b1 = C.PE._device_bytes()
            self.assertEqual(n, 5 * 256 * 1024)
            self.assertGreater(dt, 0)
            for v, b in zip(r.views, blobs):
                self.assertEqual(bytes(v), b)
            if b0 is not None and b1 is not None:
                self.assertGreaterEqual(b1 - b0, 0.8 * n)           # the loads were the device's
        finally:
            r.close()

    def _ns(self, d, **kw):
        ns = argparse.Namespace(cmd="run", hits=2, loads=2, rates="0,10", no_after_control=False, settle_s=0.3,
                                load_window_s=10, hit_tokens=64, chunk_tokens=16, bytes_per_token=16384,
                                writer_footprint_gb=0.02, write_budget_gb=0.06, dir=d, log=os.path.join(self.d, "p.log"),
                                json=None, run_id="test", writer_pidfile=os.path.join(self.d, "w.pid"), flip_mbps=220,
                                read_threads=4, writer_threads=1, seed=1, drive="test", serial="s", device="dev")
        for k, v in kw.items():
            setattr(ns, k, v)
        return ns

    def test_a_whole_run_in_miniature_cleans_up_after_itself(self):
        d = os.path.join(self.d, "probe")
        ns = self._ns(d)
        res = C.run_probe(ns, C._logger(ns.log), quiet_check=None, gpu_check=None, require_tier=False)
        self.assertIn(res["verdict"], ("PASS", "VOID"), res["why"])
        self.assertEqual([p["label"] for p in res["phases"]], ["0", "10", "0_after"])
        self.assertTrue(all(p["n"] == 2 for p in res["phases"]))
        self.assertIn("NOT VALID", res["why"])                         # 2 loads < 8
        self.assertFalse(os.path.exists(d))
        self.assertFalse(os.path.exists(ns.writer_pidfile))
        self.assertGreater(res["writes_bytes"], 2 * 4 * 16 * 16384)
        log = read(ns.log)
        for want in ("=== T155a START", "FLIP = 16,384 B/token", "ESTIMATE:", "PHASE       0 MB/s", "PHASE      10 MB/s",
                     "A_baseline:", "B_drop:", "VERDICT "):
            self.assertIn(want, log)
        json.dumps(res, default=str)

    def test_an_engine_appearing_stops_the_run_with_error(self):
        d = os.path.join(self.d, "probe")
        ns = self._ns(d)
        calls = [0]

        def engine_after_two_checks():
            calls[0] += 1
            return "an engine is alive (pid 1)" if calls[0] > 2 else None
        res = C.run_probe(ns, C._logger(ns.log), quiet_check=engine_after_two_checks, gpu_check=None, require_tier=False)
        self.assertEqual(res["verdict"], "ERROR")
        self.assertIn("an engine is alive", res["why"])
        self.assertFalse(os.path.exists(d))

    def test_a_sigterm_still_stops_the_writer_and_removes_the_files(self):
        d = os.path.join(self.d, "probe")
        out = os.path.join(self.d, "res.json")
        ns = self._ns(d, settle_s=60.0, rates="10")                # the first phase has the writer
        code = (f"import sys, json, argparse; sys.path.insert(0, {os.path.join(REPO, 'tools', 'cotenants')!r}); import cotenant_probe as C\n"
                f"ns = argparse.Namespace(**json.loads({json.dumps(json.dumps(vars(ns)))}))\n"
                f"C.install_stop_handlers()\n"
                f"res = C.run_probe(ns, C._logger(ns.log), quiet_check=None, gpu_check=None, require_tier=False)\n"
                f"json.dump(res, open({out!r}, 'w'), default=str)\n")
        p = subprocess.Popen([sys.executable, "-c", code])
        self.addCleanup(lambda: p.poll() is None and p.kill())
        t0 = time.time()
        while time.time() - t0 < 30 and not os.path.exists(ns.writer_pidfile):     # in the settle of the writer phase
            time.sleep(0.1)
        self.assertTrue(os.path.exists(ns.writer_pidfile), "the writer phase never started")
        with open(ns.writer_pidfile) as fh:
            wpid = int(fh.read())
        p.send_signal(signal.SIGTERM)
        self.assertEqual(p.wait(timeout=60), 0)
        with open(out) as fh:
            res = json.load(fh)
        self.assertEqual(res["verdict"], "ERROR")
        self.assertIn("stopped by signal", res["why"])
        self.assertFalse(os.path.exists(d))
        self.assertFalse(os.path.exists(ns.writer_pidfile))
        self.assertFalse(os.path.exists(f"/proc/{wpid}"), "the writer outlived the probe")

    def test_it_refuses_any_directory_but_the_probes(self):
        d = os.path.join(self.d, "elsewhere")
        ns = self._ns(d)
        res = C.run_probe(ns, C._logger(ns.log), quiet_check=None, gpu_check=None, require_tier=True)
        self.assertEqual(res["verdict"], "ERROR")
        self.assertIn(C.PROBE_DIR, res["why"])
        self.assertFalse(os.path.exists(d))
        self.assertEqual(C.PROBE_DIR, "/mnt/tier/ssd_tier/cotenant_probe")


class TheDetectors(unittest.TestCase):
    def test_the_engine_and_runner_patterns(self):
        self.assertRegex("/home/x/RL_KV/.venv_lmcache/bin/python3 .venv_lmcache/bin/vllm serve /m --port 8056", C.ENGINE_RE)
        self.assertRegex("vllm serve /m", C.ENGINE_RE)
        self.assertNotRegex("pgrep -f vllm serve", C.ENGINE_RE)
        self.assertNotRegex("grep vllm serve logs/x", C.ENGINE_RE)
        self.assertRegex("/bin/bash scripts/t152_prefetch_levers.sh llama r2 reverse", C.RUNNER_RE)
        self.assertNotRegex("bash scripts/gated_t154_launch.sh", C.RUNNER_RE)
        self.assertNotRegex("bash tools/cotenants/cotenant_probe.sh", C.RUNNER_RE)
        # 12-03: the runners moved to experiments/<what>/run_*.sh; their launchers (launch_*.sh) are not runners
        self.assertRegex("/bin/bash experiments/mooncake_traces_chat_and_agents/run_mooncake_traces.sh conv tc2 reverse 32k", C.RUNNER_RE)
        self.assertNotRegex("bash experiments/mooncake_traces_chat_and_agents/launch_mooncake_traces.sh", C.RUNNER_RE)
        self.assertIsNone(C.ENGINE_RE.search(" ".join(sys.argv)))


class TheShellScript(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = read(SH)
        cls.code = code_lines(cls.t)
        cls.body = "\n".join(cls.code)

    def test_it_parses(self):
        r = subprocess.run(["bash", "-n", SH], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_it_refuses_an_engine_and_a_busy_gpu(self):
        self.assertIn("V='vllm '", self.body)
        self.assertIn('pgrep -f "${V}serve" >/dev/null 2>&1 && refuse "an engine is running"', self.body)
        self.assertIn('[ "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null | grep -c .)" = 0 ] '
                      '|| refuse "the GPU has compute apps"', self.body)

    def test_it_refuses_a_runner_and_a_drive_hold_but_not_a_waiting_launcher(self):
        """10-12: its own launcher (gated_t155a) and T156's (waiting on its marker) are gated launchers; refusing them refused itself."""
        self.assertIn("R='bash scripts/'", self.body)
        self.assertIn('pgrep -f "${R}t[0-9][0-9a-z_]*\\.sh"', self.body)
        self.assertNotIn('pgrep -f "${R}gated_t', self.body)
        self.assertIn('[ -f logs/DRIVE_HOLD ] && refuse', self.body)
        runner = "bash scripts/" + "t[0-9][0-9a-z_]*\\.sh"
        self.assertRegex("/bin/bash scripts/t154_prefetch_v3.sh i1", runner)
        self.assertRegex("bash scripts/gated_t154_launch.sh", "bash scripts/" + "gated_t[0-9][0-9a-z_]*_launch\\.sh")

    def test_the_drive_must_be_the_crucial_by_serial(self):
        self.assertIn('bash tools/drive/tier_ident.sh "$SCRATCH_TIER"', self.body)
        self.assertIn('[ "${TIER_DRIVE:-}" = crucial ] || refuse', self.body)
        self.assertIn("['drives']['crucial']['serial']", self.body)
        self.assertIn('"$(echo "${TIER_SERIAL:-}" | tr', self.body)
        with open(os.path.join(REPO, "data", "arm_substrate.json")) as fh:
            self.assertTrue(json.load(fh)["drives"]["crucial"]["serial"])

    def test_the_scratch_directories_are_emptied_only_with_clear_dir(self):
        self.assertIn("SCRATCH_TIER=/mnt/tier/ssd_tier", self.body)
        self.assertIn("SCRATCH_LMC=/mnt/tier/lmcache_disk", self.body)
        self.assertIn('bash tools/drive/clear_dir.sh "$SCRATCH_TIER" "$SCRATCH_LMC" 2>&1 | tee -a "$LOG"', self.body)
        self.assertIn('[ "${PIPESTATUS[0]}" = 0 ] || refuse', self.body)
        b = self.body
        self.assertLess(b.index("tools/drive/clear_dir.sh \"$SCRATCH_TIER\""), b.index("tools/cotenants/cotenant_probe.py run"))
        for ln in self.code:                    # nothing else deletes in the scratch directories
            if re.search(r"\brm\b|-delete\b", ln):
                self.assertNotIn("$SCRATCH_TIER", ln, ln)
                self.assertNotIn("$SCRATCH_LMC", ln, ln)
                self.assertNotIn("lmcache_disk", ln, ln)
                self.assertNotRegex(ln, r"/\*", ln)
                self.assertTrue("PROBE_DIR" in ln or "logs/" in ln or "$PIDF" in ln, ln)
        self.assertIn("PROBE_DIR=/mnt/tier/ssd_tier/cotenant_probe", self.body)

    def test_it_never_names_the_models_directory(self):
        for ln in self.code:
            self.assertNotIn("/mnt/tier/models", ln)
            self.assertNotRegex(ln, r"\bmodels\b.*-delete|rm .*models")
        self.assertNotIn("models", "".join(ln for ln in read(PY).splitlines() if "unlink" in ln or "rmdir" in ln))

    def test_no_pkill_and_every_pgrep_literal_is_split(self):
        for ln in self.code:
            self.assertNotRegex(ln, r"\bpkill\b", ln)
            if "pgrep" in ln:
                for bad in ("vllm serve", "bench_client", "bash scripts/"):
                    self.assertNotIn(bad, ln, f"a bare literal in a detector: {ln.strip()}")
                self.assertRegex(ln, r'pgrep -f "\$\{[VR]\}', ln)

    def test_the_trap_cleans_up_and_writes_the_finished_line(self):
        self.assertIn("trap finish EXIT", self.body)
        fin = self.t[self.t.index("finish() {"):self.t.index("trap finish EXIT")]
        self.assertIn('echo "=== T155a FINISHED verdict=$VERDICT ===" >> "$LOG"', fin)
        self.assertIn('[ -n "$VERDICT" ] || VERDICT="ERROR $WHY"', fin)
        self.assertIn('kill -TERM "$PY"', fin)
        self.assertIn('grep -q "cotenant_probe.py writer"', fin)               # the writer by its own pid, checked first
        self.assertIn('[ "$MADE_HOLD" = 1 ] && rm -f logs/TRIM_HOLD', fin)
        self.assertLess(fin.index("rmdir \"$PROBE_DIR\""), fin.index("=== T155a FINISHED"))
        self.assertIn("0:PASS) VERDICT=PASS", self.body)
        self.assertIn("3:VOID) VERDICT=VOID", self.body)

    def test_the_guards_come_before_anything_touches_the_tier(self):
        b = self.body
        first_touch = b.index('bash tools/drive/clear_dir.sh "$SCRATCH_TIER"')
        for guard in ('pgrep -f "${V}serve"', "nvidia-smi --query-compute-apps", 'pgrep -f "${R}t[0-9]',
                      "logs/DRIVE_HOLD", '[ "${TIER_DRIVE:-}" = crucial ]'):
            self.assertLess(b.index(guard), first_touch, guard)
        self.assertLess(b.index("touch logs/TRIM_HOLD"), b.index("TOUCHED=1"))
        self.assertLess(b.index("TOUCHED=1"), b.index("tools/cotenants/cotenant_probe.py run"))
        self.assertIn('[ "${FREE:-0}" -ge "${NEED_FREE_GB:-999999}" ] || refuse', b)


class TheShellRunsItsRefusalsInASandbox(unittest.TestCase):
    """The script copied into a sandbox repo with stub tools on PATH: every refusal comes before anything touches the tier,
    and the EXIT trap writes the FINISHED line with the reason. (Only refusal paths: a run that got past the guards would
    look at the real /mnt/tier.)"""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="t155sh_")
        self.addCleanup(shutil.rmtree, self.root, True)
        for sub in ("tools", "tools/analysis", "tools/cotenants", "tools/drive", "tools/figures", "tools/guards", "tools/hooks", "tools/run", "data", "logs", ".venv/bin", "stub"):
            os.makedirs(os.path.join(self.root, sub))
        shutil.copy(SH, os.path.join(self.root, "tools", "cotenants", "cotenant_probe.sh"))
        os.symlink(sys.executable, os.path.join(self.root, ".venv", "bin", "python3"))
        with open(os.path.join(self.root, "data", "arm_substrate.json"), "w") as fh:
            json.dump({"drives": {"crucial": {"serial": "CRUCIAL123"}, "kingston": {"serial": "KING456"}}}, fh)
        self.stub("tools/drive/clear_dir.sh", 'touch "$(dirname "$0")/../CLEAR_CALLED"; exit 0')
        with open(os.path.join(self.root, "tools", "cotenants", "cotenant_probe.py"), "w") as fh:     # run by .venv/bin/python3
            fh.write("import os\nopen(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'PROBE_CALLED'), 'w')\n")
        self.stub("tools/drive/tier_ident.sh", 'echo "TIER_DEVICE=/dev/stub"; echo "TIER_SERIAL=${STUB_SERIAL}"; '
                                         "echo \"TIER_DRIVE=${STUB_DRIVE}\"; echo \"TIER_MODEL='STUB'\"")
        self.stub("stub/pgrep", 'case "$*" in *serve*) exit "${STUB_ENGINE:-1}";; *) exit "${STUB_RUNNER:-1}";; esac')
        self.stub("stub/nvidia-smi", 'printf "%s" "${STUB_GPU:-}"')
        self.stub("stub/findmnt", 'echo "${STUB_MOUNT:-/elsewhere}"')
        self.stub("stub/df", 'echo; echo 9999G')

    def stub(self, rel, body):
        p = os.path.join(self.root, rel)
        with open(p, "w") as fh:
            fh.write("#!/bin/bash\n" + body + "\n")
        os.chmod(p, 0o755)

    def run_sh(self, **env):
        e = dict(os.environ, PATH=os.path.join(self.root, "stub") + os.pathsep + os.environ["PATH"],
                 STUB_DRIVE="crucial", STUB_SERIAL="CRUCIAL123")
        e.update(env)
        r = subprocess.run(["bash", os.path.join(self.root, "tools", "cotenants", "cotenant_probe.sh")], capture_output=True,
                           text=True, env=e, timeout=60)
        log = read(os.path.join(self.root, "logs", "t155a_cotenant_probe.log")).strip().splitlines()
        return r.returncode, log

    def assertRefused(self, why, **env):
        rc, log = self.run_sh(**env)
        self.assertEqual(rc, 1)
        self.assertEqual(log[-1], f"=== T155a FINISHED verdict=ERROR refused: {why} ===")
        for marker in ("CLEAR_CALLED", "PROBE_CALLED"):
            self.assertFalse(os.path.exists(os.path.join(self.root, marker)), marker)
        self.assertFalse(os.path.exists(os.path.join(self.root, "logs", "TRIM_HOLD")))

    def test_an_engine(self):
        self.assertRefused("an engine is running", STUB_ENGINE="0")

    def test_a_busy_gpu(self):
        self.assertRefused("the GPU has compute apps", STUB_GPU="4242\n")

    def test_a_runner_or_a_launcher(self):
        self.assertRefused("a multi-arm runner is alive (it would start an engine under the probe)", STUB_RUNNER="0")

    def test_a_drive_hold(self):
        with open(os.path.join(self.root, "logs", "DRIVE_HOLD"), "w") as fh:
            fh.write("look at the drive")
        self.assertRefused("logs/DRIVE_HOLD present: look at the drive")

    def test_not_the_crucial(self):
        self.assertRefused("the tier is not the Crucial (tier_ident: drive 'kingston', serial 'KING456')",
                           STUB_DRIVE="kingston", STUB_SERIAL="KING456")

    def test_the_crucial_name_with_another_serial(self):
        self.assertRefused("the tier's serial 'OTHER' is not the Crucial's ('CRUCIAL123')", STUB_SERIAL="OTHER")

    def test_not_on_the_tier_mount(self):
        self.assertRefused("/mnt/tier/ssd_tier is not on the /mnt/tier mount", STUB_MOUNT="/elsewhere")

    def test_the_verdict_mapping(self):
        fn = read(SH)
        fn = fn[fn.index("map_verdict() {"):fn.index("\n}\n", fn.index("map_verdict() {")) + 3]
        for args, want in (("0 PASS ''", "V=PASS W="), ("3 VOID 'B_drop failed'", "V=VOID W="),
                           ("2 ERROR 'an engine is alive'", "V= W=an engine is alive"),
                           ("0 VOID ''", "V= W=the probe exited rc=0 without a verdict (see L)"),
                           ("137 '' ''", "V= W=the probe exited rc=137 without a verdict (see L)")):
            out = subprocess.run(["bash", "-c", f'LOG=L; VERDICT=""; WHY=""\n{fn}\nmap_verdict {args}; echo "V=$VERDICT W=$WHY"'],
                                 capture_output=True, text=True).stdout.strip()
            self.assertEqual(out, want, args)


if __name__ == "__main__":
    unittest.main()
