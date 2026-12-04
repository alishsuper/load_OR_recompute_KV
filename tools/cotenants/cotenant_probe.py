#!/usr/bin/env python3
"""T155 step a, THE CO-TENANT PROBE (registered 2026-10-12: docs/notes/t155a_cotenant_probe_2026-10-12.md). No engine, no GPU.

THE QUESTION. Can a second writer on the tier SSD (a co-tenant) slow the reads of an LMCache disk hit for Qwen2.5-7B below
the rate at which recomputing the hit would be faster? A Qwen2.5-7B token's KV is 57,344 B (K and V x 28 layers x 4 KV heads
x 128 x 2 B); recomputing one costs ~260 us under load (measured), so a load beats recompute only while it delivers more than
57,344 B / 260 us = 220 MB/s: THE FLIP RATE. If no co-tenant can push a load below it, the fetch-or-recompute rule (C10) has
nothing to decide on Qwen2.5 and step b (a GPU run) is not worth building.

WHAT THE READER COPIES (LMCache 0.5.4, .venv_lmcache/lib/python3.12/site-packages/lmcache/v1/storage_backend/local_disk_backend.py).
  * The live path is LMCacheEngine.retrieve -> StorageManager.batched_get -> LocalDiskBackend.batched_get_blocking (:452). It
    reads all of a hit's chunk files through ONE ThreadPoolExecutor of `disk_io_threads` workers (:167; default
    _DEFAULT_THREAD_COUNT = 4 at :38; the runners pass no extra_config): `self._read_thread_pool.map(...)` (:486).
  * Each chunk is ONE buffered read of the whole file, read_file (:743), non-O_DIRECT branch (:755-756):
        with open(path, "rb") as f:
            f.readinto(buffer)
    O_DIRECT is used only when extra_config sets use_odirect (no runner does), so the page cache is in the path.
  * A chunk file is the raw KV bytes with no header: write_file (:722-727) writes memory_obj.byte_array (the logical size,
    memory_management.py:867-872) with a buffered open(path, "wb").write. 256 tokens (chunk_size default, config.py:90; no
    runner sets LMCACHE_CHUNK_SIZE) x 57,344 B = 14,680,064 B = 14 MiB per file for Qwen2.5-7B.
  * Only full chunks are stored (save_unfull_chunk defaults to False, config.py:385; token_database.py:347-353), so the hit
    of a 4,800-token prompt is 18 files, 264.2 MB.
  * The retrieve is blocking: a request's load runs to its end before the next one starts.
So a probe LOAD is: one hit's 18 files, 4 threads, one open()+readinto() per file into a pre-touched buffer, one load at a
time, after the hit's files were dropped from the page cache (posix_fadvise DONTNEED, then checked with mincore). The
process's /proc/self/io read_bytes says how much of each load the device served (the "device share").

THE CO-TENANT. A separate process (`writer` below) writing 8 MiB files with O_DIRECT (create, write, close; the oldest file
unlinked past a 100 GB footprint), from 4 threads, paced by one shared schedule to 250 or 500 MB/s, or unpaced ("max"). It
stops at SIGTERM, when its parent dies, or at its byte budget, and removes its own files.

THE RUN. Read set: 40 hits (10.6 GB), fsynced and dropped from the page cache. Then for each writer rate in 0, 250, 500,
max MB/s, and 0 again (the after-control, reported and not judged): start the writer, wait 30 s, time 40 loads (each hit
once per phase, seeded order; at most 240 s of loads per phase), stop the writer. One log line per phase: median, p25,
p75 MB/s, the share of loads below the flip rate, the writer's achieved rate, the device share.

THE REGISTERED VERDICT (verdict() below). PASS ("step b is worth building") iff
  (A) the no-writer median >= 2 x FLIP (440 MB/s at the default FLIP of 220 MB/s), AND
  (B) at some writer rate the median < FLIP;
VOID otherwise, naming which condition failed. A phase counts only if it is VALID: >= 8 loads, its median device share
>= 0.8 (the loads were the device's, not the page cache's), and its writer did not stop at the byte budget before its loads
ended. ERROR when the probe could not finish (an engine or a runner appeared, the writer died, an exception).

    cotenant_probe.py plan [--shell]      the estimates (duration, writes, free space needed); touches nothing
    cotenant_probe.py run --dir /mnt/tier/ssd_tier/cotenant_probe --log L --json J --run-id ID [...]
                                          the probe (tools/cotenants/cotenant_probe.sh runs it behind its guards; never run it bare)
    cotenant_probe.py writer --dir D --rate-mbps R|max [...]    the co-tenant (started by `run`)
Exit codes of `run`: 0 PASS, 3 VOID, 2 ERROR.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import json
import math
import mmap
import os
import random
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
from collections import deque
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if os.path.dirname(HERE) not in sys.path:   # tools/ (12-04: tools/ is in subfolders)
    sys.path.insert(1, os.path.dirname(HERE))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import pagecache_evictor as PE  # noqa: E402  (resident_bytes: mincore; evict: fsync + DONTNEED; _device_bytes: /proc/self/io)

TASK = "T155a"
MB = 1_000_000
MiB = 1 << 20
GB = 1_000_000_000
PAGE = mmap.PAGESIZE
O_DIRECT = getattr(os, "O_DIRECT", 0)

# --- the model and the price -------------------------------------------------------------------------------------------
QWEN25_7B = {"layers": 28, "kv_heads": 4, "head_dim": 128, "dtype_bytes": 2}
RECOMPUTE_S_PER_TOKEN = 260e-6          # Qwen2.5-7B recompute price under load, measured
DEFAULT_FLIP_BPS = 220e6                # 57,344 B / 260 us = 220.55 MB/s, registered as 220 MB/s
BASE_FACTOR = 2.0                       # (A): the no-writer median must be at least twice the flip rate

# --- LMCache 0.5.4's read of a disk hit (see the docstring for file:line) ----------------------------------------------
LMCACHE_CHUNK_TOKENS = 256
LMCACHE_READ_THREADS = 4
LMCACHE_SAVE_UNFULL_CHUNK = False
HIT_TOKENS = 4800

# --- the probe's defaults ----------------------------------------------------------------------------------------------
PROBE_DIR = "/mnt/tier/ssd_tier/cotenant_probe"
N_HITS = 40
LOADS_PER_PHASE = 40
RATES = "0,250,500,max"                 # MB/s; "max" = an unpaced writer
SETTLE_S = 30.0
LOAD_WINDOW_S = 240.0                   # at most this long of loads per phase
WRITER_BLOCK = 8 * MiB
WRITER_THREADS = 4
WRITER_FOOTPRINT_GB = 100.0
WRITE_BUDGET_GB = 1400.0                # hard cap on everything the probe writes (read set + every writer)
MAX_WRITE_ASSUMED_BPS = 3.5e9           # for the worst-case estimate only: the Crucial P5's sequential write spec is 3.0 GB/s
FREE_MARGIN_GB = 30
WRITER_STOP_S = 120.0                   # the writer's own clean-up (unlinking up to 100 GB of files) gets this long
MIN_LOADS = 8
MIN_DEVICE_SHARE = 0.8
SEED = 155

ENGINE_RE = re.compile(r"(^|/)vllm serve\b")
RUNNER_RE = re.compile(r"\bbash (scripts/t[0-9][0-9a-z_]*|experiments/[a-z0-9_]+/run_[a-z0-9_]+)\.sh")   # 12-03: runners moved to experiments/<what>/run_*.sh


# ======================================================================================================================
# pure arithmetic
# ======================================================================================================================
def kv_bytes_per_token(layers, kv_heads, head_dim, dtype_bytes=2):
    """K and V, every layer, every KV head: 2 x L x H x D x b."""
    return 2 * layers * kv_heads * head_dim * dtype_bytes


QWEN_BYTES_PER_TOKEN = kv_bytes_per_token(**QWEN25_7B)       # 57,344


def flip_rate(bytes_per_token=QWEN_BYTES_PER_TOKEN, recompute_s_per_token=RECOMPUTE_S_PER_TOKEN):
    """The load rate (B/s) at which loading a hit and recomputing it cost the same: bytes per token / seconds per token."""
    return bytes_per_token / recompute_s_per_token


def chunk_file_bytes(chunk_tokens=LMCACHE_CHUNK_TOKENS, bytes_per_token=QWEN_BYTES_PER_TOKEN):
    """One LMCache chunk file: the raw KV bytes, no header."""
    return chunk_tokens * bytes_per_token


def hit_chunks(hit_tokens=HIT_TOKENS, chunk_tokens=LMCACHE_CHUNK_TOKENS, save_unfull_chunk=LMCACHE_SAVE_UNFULL_CHUNK):
    """How many chunk files LMCache holds for a prompt of hit_tokens (only full chunks unless save_unfull_chunk)."""
    full, rest = divmod(int(hit_tokens), int(chunk_tokens))
    return full + (1 if (save_unfull_chunk and rest) else 0)


def parse_rates(spec):
    """'0,250,500,max' -> [0.0, 250e6, 500e6, None] (B/s; None = unpaced)."""
    out = []
    for tok in str(spec).split(","):
        tok = tok.strip().lower()
        if not tok:
            continue
        out.append(None if tok in ("max", "inf", "unlimited") else float(tok) * MB)
    return out


def phase_list(rates, after_control=True):
    """[(label, rate_Bps)]: the first no-writer phase is '0' (the baseline), the after-control is '0_after'."""
    out, seen = [], set()
    for r in rates:
        label = "max" if r is None else f"{r / MB:g}"
        if label in seen:
            label = f"{label}_rep{sum(1 for lab, _ in out if lab.startswith(label))}"
        seen.add(label)
        out.append((label, r))
    if after_control:
        out.append(("0_after", 0.0))
    return out


def quantile(xs, q):
    """Linear interpolation between order statistics (numpy's default)."""
    v = sorted(xs)
    if not v:
        return float("nan")
    pos = q * (len(v) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def summarize(rates_Bps, flip_Bps=DEFAULT_FLIP_BPS, device_shares=()):
    """Per-phase numbers from the per-load rates (B/s)."""
    n = len(rates_Bps)
    if not n:
        return {"n": 0, "median_Bps": None, "p25_Bps": None, "p75_Bps": None, "below_flip_share": None,
                "device_share_median": None}
    ds = [d for d in device_shares if d is not None]
    return {"n": n, "median_Bps": quantile(rates_Bps, 0.5), "p25_Bps": quantile(rates_Bps, 0.25),
            "p75_Bps": quantile(rates_Bps, 0.75), "min_Bps": min(rates_Bps), "max_Bps": max(rates_Bps),
            "below_flip_share": sum(1 for r in rates_Bps if r < flip_Bps) / n,
            "device_share_median": quantile(ds, 0.5) if ds else None}


def phase_problems(ph, min_loads=MIN_LOADS, min_device_share=MIN_DEVICE_SHARE):
    """Why a phase cannot be read ([] = valid)."""
    out = []
    n = ph.get("n") or 0
    if n < min_loads:
        out.append(f"{n} loads < {min_loads}")
    ds = ph.get("device_share_median")
    if ds is None:
        out.append("no device share")
    elif ds < min_device_share:
        out.append(f"device share {ds:.2f} < {min_device_share:g} (the page cache served the loads)")
    if ph.get("writer_capped"):
        out.append("the writer stopped at the write budget before the loads ended")
    return out


def _mbs(x):
    return "n/a" if x is None else f"{x / MB:,.0f}"


def verdict(phases, flip_Bps=DEFAULT_FLIP_BPS, base_factor=BASE_FACTOR, min_loads=MIN_LOADS,
            min_device_share=MIN_DEVICE_SHARE):
    """THE REGISTERED VERDICT. `phases`: dicts with label ('0' = the first no-writer phase, the baseline; '0_after' = the
    after-control, never judged; anything else = a writer phase), n, median_Bps, device_share_median, writer_capped.

    PASS iff (A) the baseline is valid and its median >= base_factor x flip, AND (B) some valid writer phase has a median
    < flip. VOID otherwise. Returns (verdict, conditions, why): conditions = [{"name", "ok", "text"}], why = the failed
    conditions in words ('' on PASS)."""
    base = next((p for p in phases if p.get("label") == "0"), None)
    writers = [p for p in phases if p.get("label") not in ("0", "0_after")]
    bar = base_factor * flip_Bps
    if base is None:
        ok_a, text_a = False, "there is no no-writer phase"
    else:
        probs = phase_problems(base, min_loads, min_device_share)
        if probs:
            ok_a, text_a = False, "the no-writer phase is not valid: " + "; ".join(probs)
        else:
            ok_a = base["median_Bps"] >= bar
            text_a = (f"no-writer median {_mbs(base['median_Bps'])} MB/s {'>=' if ok_a else '<'} "
                      f"{base_factor:g} x flip = {_mbs(bar)} MB/s")
    valid = [p for p in writers if not phase_problems(p, min_loads, min_device_share)]
    below = [p for p in valid if p["median_Bps"] < flip_Bps]
    if below:
        ok_b = True
        text_b = "median below the flip rate (" + _mbs(flip_Bps) + " MB/s) at writer rate " + ", ".join(
            f"{p['label']} ({_mbs(p['median_Bps'])} MB/s)" for p in below)
    else:
        ok_b = False
        if not writers:
            text_b = "there is no writer phase"
        else:
            parts = []
            for p in writers:
                probs = phase_problems(p, min_loads, min_device_share)
                parts.append(f"{p['label']}: " + ("NOT VALID, " + "; ".join(probs) if probs
                                                  else f"median {_mbs(p['median_Bps'])} MB/s"))
            text_b = f"no valid writer phase has a median below the flip rate ({_mbs(flip_Bps)} MB/s): " + "; ".join(parts)
    conds = [{"name": "A_baseline", "ok": ok_a, "text": text_a}, {"name": "B_drop", "ok": ok_b, "text": text_b}]
    v = "PASS" if ok_a and ok_b else "VOID"
    why = "" if v == "PASS" else " | ".join(f"{c['name']} failed: {c['text']}" for c in conds if not c["ok"])
    return v, conds, why


def plan(n_hits=N_HITS, loads=LOADS_PER_PHASE, rates=RATES, after_control=True, settle_s=SETTLE_S,
         load_window_s=LOAD_WINDOW_S, hit_tokens=HIT_TOKENS, chunk_tokens=LMCACHE_CHUNK_TOKENS,
         bytes_per_token=QWEN_BYTES_PER_TOKEN, footprint_gb=WRITER_FOOTPRINT_GB, write_budget_gb=WRITE_BUDGET_GB,
         typical_load_Bps=1.0e9, typical_max_write_Bps=2.0e9):
    """The cost, before anything runs: read-set size, free space needed, duration and writes (typical and worst)."""
    cb = chunk_file_bytes(chunk_tokens, bytes_per_token)
    nc = hit_chunks(hit_tokens, chunk_tokens)
    hit_b = cb * nc
    read_set = n_hits * hit_b
    phases = phase_list(parse_rates(rates), after_control)
    prep_worst_s = read_set / 0.5e9
    prep_typ_s = read_set / 1.5e9
    worst_s = prep_worst_s + 60.0
    typ_s = prep_typ_s + 30.0
    worst_w = typ_w = float(read_set)
    for _label, r in phases:
        worst_s += settle_s + load_window_s + (WRITER_STOP_S if r != 0 else 0)
        loads_s = min(load_window_s, loads * (hit_b / typical_load_Bps + 0.05))
        typ_s += settle_s + loads_s + (15 if r != 0 else 0)
        if r != 0:
            worst_w += (settle_s + load_window_s) * (MAX_WRITE_ASSUMED_BPS if r is None else r)
            typ_w += (settle_s + loads_s * 3) * (typical_max_write_Bps if r is None else r)   # loads 3x slower under a writer
    budget = write_budget_gb * GB
    return {"chunk_file_bytes": cb, "chunks_per_hit": nc, "hit_bytes": hit_b, "read_set_bytes": read_set,
            "phases": [lab for lab, _ in phases], "need_free_gb": int(math.ceil(read_set / GB + footprint_gb + FREE_MARGIN_GB)),
            "typical_min": typ_s / 60, "worst_min": worst_s / 60,
            "typical_writes_gb": min(typ_w, budget) / GB, "worst_writes_gb": min(worst_w, budget) / GB,
            "write_budget_gb": write_budget_gb}


# ======================================================================================================================
# the co-tenant writer
# ======================================================================================================================
class Pacer:
    """One schedule shared by every writer thread: the k-th write may start at t0 + k x block / rate. A writer that falls
    behind (the drive is slower than the rate) may catch up by at most `burst_s` of credit, never by a long burst."""

    def __init__(self, rate_Bps, burst_s=0.25, clock=time.monotonic):
        self.rate = rate_Bps
        self.burst = burst_s
        self.clock = clock
        self.next = None
        self.lock = threading.Lock()

    def delay(self, nbytes):
        """Seconds this write must wait before it starts (0.0 for an unpaced writer)."""
        if not self.rate:
            return 0.0
        with self.lock:
            now = self.clock()
            if self.next is None:
                self.next = now
            self.next = max(self.next, now - self.burst)
            start = self.next
            self.next += nbytes / self.rate
        return max(0.0, start - now)


def _filled_buffer(nbytes):
    """A page-aligned buffer (O_DIRECT needs one) of incompressible bytes, every page touched."""
    buf = mmap.mmap(-1, nbytes)
    seed = os.urandom(min(nbytes, MiB))
    reps = -(-nbytes // len(seed))
    buf.write((seed * reps)[:nbytes])
    return buf


def run_writer(d, rate_Bps, block=WRITER_BLOCK, threads=WRITER_THREADS, footprint_bytes=int(WRITER_FOOTPRINT_GB * GB),
               max_bytes=None, stop=None, report=None, report_every=0.25, direct=True):
    """Write `block`-byte files into d from `threads` threads at rate_Bps (None or 0 = unpaced) until `stop` is set or
    max_bytes have been written; unlink the oldest past footprint_bytes; remove every file at the end. `report(state)` is
    called every report_every seconds and once at the end. Returns the final state dict."""
    os.makedirs(d, exist_ok=True)
    stop = stop or threading.Event()
    pacer = Pacer(rate_Bps)
    files = deque()
    lock = threading.Lock()
    st = {"written": 0, "reserved": 0, "files": 0, "seq": 0, "capped": False, "errors": 0, "last_error": ""}
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_TRUNC | (O_DIRECT if direct else 0)

    def worker():
        buf = _filled_buffer(block)
        try:
            while not stop.is_set():
                with lock:
                    if max_bytes is not None and st["reserved"] + block > max_bytes:
                        st["capped"] = True
                        stop.set()
                        break
                    st["reserved"] += block
                    st["seq"] += 1
                    path = os.path.join(d, f"w_{st['seq']:09d}")
                wait = pacer.delay(block)
                if wait > 0 and stop.wait(wait):
                    with lock:
                        st["reserved"] -= block
                    break
                try:
                    fd = os.open(path, flags, 0o644)
                    try:
                        n = os.write(fd, buf)
                    finally:
                        os.close(fd)
                except OSError as e:
                    with lock:
                        st["reserved"] -= block
                        st["errors"] += 1
                        st["last_error"] = f"{type(e).__name__}: {e}"
                        too_many = st["errors"] >= 20
                    try:
                        os.unlink(path)
                    except OSError:
                        pass
                    if too_many:
                        stop.set()
                        break
                    stop.wait(0.05)
                    continue
                evict = None
                with lock:
                    st["written"] += n
                    files.append(path)
                    if len(files) * block > footprint_bytes:
                        evict = files.popleft()
                    st["files"] = len(files)
                if evict:
                    try:
                        os.unlink(evict)
                    except FileNotFoundError:
                        pass
        finally:
            buf.close()

    ts = [threading.Thread(target=worker, name=f"cotenant-w{i}", daemon=True) for i in range(threads)]
    for t in ts:
        t.start()
    try:
        while not stop.is_set():
            stop.wait(report_every)
            if report:
                with lock:
                    report(dict(st))
    finally:
        stop.set()
        for t in ts:
            t.join(timeout=60)
        with lock:
            left = list(files)
            files.clear()
        for p in left:
            try:
                os.unlink(p)
            except FileNotFoundError:
                pass
        try:
            names = os.listdir(d)
        except OSError:
            names = []                              # the directory is gone already (someone cleared the scratch tier)
        for name in names:                          # a write that failed mid-way left its own name behind
            if name.startswith("w_"):
                try:
                    os.unlink(os.path.join(d, name))
                except OSError:
                    pass
        with lock:
            st["files"] = 0
            final = dict(st)
        if report:
            report(final)
    return final


def _set_parent_death_signal(sig=signal.SIGTERM):
    """Linux: the kernel sends `sig` to this process when its parent dies (prctl PR_SET_PDEATHSIG)."""
    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        libc.prctl(1, int(sig), 0, 0, 0)
    except (OSError, AttributeError):
        pass


def writer_main(a):
    """The `writer` subcommand: a separate process, so the reader's timing never shares a GIL with it."""
    _set_parent_death_signal()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    parent = a.parent_pid or os.getppid()

    def watch_parent():
        while not stop.wait(1.0):
            if os.getppid() != parent:
                stop.set()
    threading.Thread(target=watch_parent, daemon=True).start()

    def report(s):
        print(f"W {s['written']} {s['files']} {int(s['capped'])} {s['errors']}", flush=True)
    rate = None if a.rate_mbps.lower() in ("max", "inf", "unlimited") else float(a.rate_mbps) * MB
    final = run_writer(a.dir, rate, block=int(a.block_mib * MiB), threads=a.threads,
                       footprint_bytes=int(a.footprint_gb * GB),
                       max_bytes=None if a.max_gb is None else int(a.max_gb * GB), stop=stop, report=report,
                       direct=not a.no_direct)
    print(f"DONE {final['written']} {int(final['capped'])} {final['errors']} {final['last_error']!r}", flush=True)
    return 0


class WriterProc:
    """The parent's handle on the writer process: start, sample (bytes written so far), stop."""

    def __init__(self, d, rate_Bps, max_bytes, log_path=None, pidfile=None, threads=WRITER_THREADS,
                 footprint_gb=WRITER_FOOTPRINT_GB, block=WRITER_BLOCK, direct=True):
        cmd = [sys.executable, os.path.abspath(__file__), "writer", "--dir", d,
               "--rate-mbps", "max" if rate_Bps is None else f"{rate_Bps / MB:g}",
               "--threads", str(threads), "--footprint-gb", f"{footprint_gb:g}", "--block-mib", f"{block / MiB:g}",
               "--max-gb", f"{max(0, max_bytes) / GB:.6f}", "--parent-pid", str(os.getpid())]
        if not direct:
            cmd.append("--no-direct")
        self.err = open(log_path, "a") if log_path else subprocess.DEVNULL
        self.p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=self.err, text=True, bufsize=1)
        self.pidfile = pidfile
        if pidfile:
            with open(pidfile, "w") as fh:
                fh.write(f"{self.p.pid}\n")
        self.lock = threading.Lock()
        self.samples = deque(maxlen=8)              # (parent monotonic, written)
        self.written = 0
        self.capped = False
        self.errors = 0
        self.done = None
        self.t_start = time.monotonic()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for line in self.p.stdout:
            parts = line.split()
            if not parts:
                continue
            with self.lock:
                if parts[0] == "W" and len(parts) >= 5:
                    self.written = int(parts[1])
                    self.capped = parts[3] == "1"
                    self.errors = int(parts[4])
                    self.samples.append((time.monotonic(), self.written))
                elif parts[0] == "DONE":
                    self.done = line.strip()
                    self.written = int(parts[1])
                    self.capped = parts[2] == "1"
                    self.errors = int(parts[3])

    def alive(self):
        return self.p.poll() is None

    def ended_by_budget(self):
        """After the process has exited: True if it stopped at its byte budget (a clean end), False if it died."""
        self.p.wait()
        self.reader.join(timeout=5)
        with self.lock:
            return self.capped and self.p.returncode == 0

    def sample(self):
        """(monotonic time, bytes written) as of the latest report."""
        with self.lock:
            return self.samples[-1] if self.samples else (self.t_start, 0)

    def stop(self, timeout=WRITER_STOP_S):
        if self.alive():
            self.p.send_signal(signal.SIGTERM)
            try:
                self.p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.p.kill()                       # our own child, past its clean-up budget
                self.p.wait(timeout=30)
        self.reader.join(timeout=10)
        if self.p.stdout is not None:
            self.p.stdout.close()
        if self.err is not subprocess.DEVNULL:
            self.err.close()
        if self.pidfile:
            try:
                os.unlink(self.pidfile)
            except FileNotFoundError:
                pass
        with self.lock:
            return {"written": self.written, "capped": self.capped, "errors": self.errors, "done": self.done,
                    "rc": self.p.returncode}


# ======================================================================================================================
# the reader: LMCache 0.5.4's batched_get_blocking, without LMCache
# ======================================================================================================================
class LMCacheStyleReader:
    """A hit's chunk files through one persistent pool of `threads` workers, one buffered open()+readinto() per file, into
    buffers allocated and touched once (LMCache reads into pinned staging buffers that are already resident)."""

    def __init__(self, chunk_bytes, max_chunks, threads=LMCACHE_READ_THREADS):
        self.pool = ThreadPoolExecutor(max_workers=threads, thread_name_prefix="disk-read")
        self.maps = [_filled_buffer(chunk_bytes) for _ in range(max_chunks)]
        self.views = [memoryview(m) for m in self.maps]

    @staticmethod
    def read_file(path, buffer):
        # local_disk_backend.py:755-756, the branch every runner's LMCache takes (use_odirect is off)
        with open(path, "rb") as f:
            return f.readinto(buffer)

    def load(self, paths):
        """Read every file of one hit; returns (wall seconds, bytes read)."""
        t0 = time.perf_counter()
        got = list(self.pool.map(self.read_file, paths, self.views[:len(paths)]))
        return time.perf_counter() - t0, sum(got)

    def close(self):
        self.pool.shutdown(wait=True)
        for v in self.views:
            v.release()
        for m in self.maps:
            m.close()


def drop_from_cache(paths):
    for p in paths:
        fd = os.open(p, os.O_RDONLY)
        try:
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        finally:
            os.close(fd)


def evict_verified(paths, tries=6, pause=0.05):
    """Drop the files' pages and ask the kernel again (mincore). Returns (resident bytes left, files it could not ask about)."""
    res = unknown = 0
    for _ in range(tries):
        drop_from_cache(paths)
        res = unknown = 0
        for p in paths:
            r = PE.resident_bytes(p)
            if r < 0:
                unknown += 1
            else:
                res += r
        if res == 0:
            break
        time.sleep(pause)
    return res, unknown


def prepare_read_set(d, n_hits, chunks_per_hit, chunk_bytes, log=print):
    """Write n_hits hits of chunks_per_hit files of chunk_bytes the way LMCache's write_file does (buffered), fsync each,
    drop each from the page cache. Every file differs (its first page is fresh random bytes). Returns ([[paths]], bytes)."""
    os.makedirs(d, exist_ok=False)
    buf = bytearray(_filled_buffer_bytes(chunk_bytes))      # one incompressible chunk; each file gets a fresh first page
    hits, nbytes, t0 = [], 0, time.monotonic()
    for h in range(n_hits):
        paths = []
        for c in range(chunks_per_hit):
            p = os.path.join(d, f"h{h:03d}_c{c:02d}.pt")
            buf[:PAGE] = os.urandom(PAGE)
            with open(p, "wb") as f:            # local_disk_backend.py:726-727 (write_file, use_odirect off)
                f.write(buf)
            PE.evict(p, sync=True, mapped=False)   # fsync, then DONTNEED
            paths.append(p)
            nbytes += chunk_bytes
        hits.append(paths)
    dt = time.monotonic() - t0
    allp = [p for ps in hits for p in ps]
    res, unknown = evict_verified(allp)
    log(f"read set written: {n_hits} hits x {chunks_per_hit} files x {chunk_bytes:,} B = {nbytes / GB:.2f} GB in {dt:.0f} s "
        f"({nbytes / max(dt, 1e-9) / MB:,.0f} MB/s with fsync); resident after eviction: {res:,} B"
        + (f" ({unknown} files could not be asked)" if unknown else ""))
    return hits, nbytes


def _filled_buffer_bytes(nbytes):
    seed = os.urandom(min(nbytes, MiB))
    reps = -(-nbytes // len(seed))
    return (seed * reps)[:nbytes]


# ======================================================================================================================
# the host checks
# ======================================================================================================================
def foreign_activity(me=None):
    """The first process that makes this probe somebody else's problem: an engine or a multi-arm runner (None = quiet)."""
    me = me or os.getpid()
    skip = {me, os.getppid()}
    for name in os.listdir("/proc"):
        if not name.isdigit() or int(name) in skip:
            continue
        try:
            with open(f"/proc/{name}/cmdline", "rb") as fh:
                cmd = fh.read().replace(b"\0", b" ").decode(errors="ignore").strip()
        except OSError:
            continue
        if ENGINE_RE.search(cmd):
            return f"an engine is alive (pid {name})"
        if RUNNER_RE.search(cmd):
            return f"a multi-arm runner is alive (pid {name}: {cmd[:80]})"
    return None


def gpu_compute_apps():
    """How many compute apps the GPUs have (None = nvidia-smi could not say)."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid", "--format=csv,noheader"], capture_output=True,
                             text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return sum(1 for line in out.stdout.splitlines() if line.strip())


def nvme_temps():
    """The last row of logs/nvme_temp.csv (the host's sampler), as a dict; {} if there is none."""
    p = os.path.join(REPO, "logs", "nvme_temp.csv")
    try:
        with open(p) as fh:
            head = fh.readline().strip().split(",")
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 4096))
            last = fh.read().strip().splitlines()[-1].split(",")
        return dict(zip(head, last)) if len(last) == len(head) else {}
    except (OSError, IndexError):
        return {}


class ProbeAbort(RuntimeError):
    pass


def install_stop_handlers():
    """SIGTERM, SIGINT and SIGHUP become a ProbeAbort in the main thread, so run_probe's finally stops the writer and
    removes the probe's files (Python's default SIGTERM ends the process without running any finally). Once only: a second
    signal during the clean-up is ignored, and the shell's SIGKILL after 180 s is the backstop."""
    sigs = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)

    def stop(signum, _frame):
        for s in sigs:
            signal.signal(s, signal.SIG_IGN)
        raise ProbeAbort(f"stopped by signal {signum}")
    for s in sigs:
        signal.signal(s, stop)


# ======================================================================================================================
# the probe
# ======================================================================================================================
def run_probe(a, log, quiet_check=foreign_activity, gpu_check=gpu_compute_apps, require_tier=True, direct=True):
    """Run the probe described by the namespace `a`; return the result dict (it carries the verdict). Never raises."""
    flip = a.flip_mbps * MB
    cb = chunk_file_bytes(a.chunk_tokens, a.bytes_per_token)
    nc = hit_chunks(a.hit_tokens, a.chunk_tokens)
    hit_b = cb * nc
    phases_spec = phase_list(parse_rates(a.rates), not a.no_after_control)
    est = plan(a.hits, a.loads, a.rates, not a.no_after_control, a.settle_s, a.load_window_s, a.hit_tokens,
               a.chunk_tokens, a.bytes_per_token, a.writer_footprint_gb, a.write_budget_gb)
    budget = int(a.write_budget_gb * GB)
    res = {"task": TASK, "run_id": a.run_id, "host": socket.gethostname(), "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "drive": {"name": a.drive, "serial": a.serial, "device": a.device},
           "params": {k: v for k, v in vars(a).items() if k not in ("cmd", "func")},
           "flip_Bps": flip, "flip_arithmetic": {"bytes_per_token": a.bytes_per_token,
                                                  "recompute_s_per_token": RECOMPUTE_S_PER_TOKEN,
                                                  "flip_exact_Bps": flip_rate(a.bytes_per_token, RECOMPUTE_S_PER_TOKEN)},
           "pass_bar_baseline_Bps": BASE_FACTOR * flip,
           "read_pattern": {"chunk_file_bytes": cb, "chunks_per_hit": nc, "hit_bytes": hit_b, "threads": a.read_threads,
                            "call": 'open(path, "rb").readinto(buffer), buffered, one per chunk file'},
           "plan": est, "phases": [], "writes_bytes": 0, "verdict": "ERROR", "why": "", "conditions": []}
    d = os.path.abspath(a.dir)
    hits_dir, writer_dir = os.path.join(d, "hits"), os.path.join(d, "writer")
    hits, reader, writer, made_dir = [], None, None, False
    written = 0
    try:
        if require_tier and os.path.realpath(d) != PROBE_DIR:
            raise ProbeAbort(f"--dir must be {PROBE_DIR} (got {d})")
        if os.path.exists(d) and os.listdir(d):
            raise ProbeAbort(f"{d} exists and is not empty (residue of an earlier run?)")
        why = quiet_check() if quiet_check else None
        if why:
            raise ProbeAbort(f"{why} -- not starting")
        g = gpu_check() if gpu_check else 0
        if g:
            raise ProbeAbort(f"the GPU has {g} compute app(s) -- not starting")
        log(f"=== {TASK} START run {a.run_id} on {res['host']} ===")
        log(f"question: can a co-tenant writer push an LMCache disk hit's load for Qwen2.5-7B below the flip rate?")
        log(f"FLIP = {a.bytes_per_token:,} B/token / {RECOMPUTE_S_PER_TOKEN * 1e6:.0f} us/token = "
            f"{flip_rate(a.bytes_per_token, RECOMPUTE_S_PER_TOKEN) / MB:.1f} MB/s; registered FLIP parameter {flip / MB:g} MB/s")
        log(f"VERDICT RULE: PASS iff (A) no-writer median >= {BASE_FACTOR:g} x FLIP = {BASE_FACTOR * flip / MB:g} MB/s AND "
            f"(B) some writer rate's median < FLIP = {flip / MB:g} MB/s; VOID otherwise. A phase counts only with "
            f">= {MIN_LOADS} loads, device share >= {MIN_DEVICE_SHARE:g}, and its writer not stopped by the budget")
        log(f"drive: {a.drive or '?'} serial {a.serial or '?'} on {a.device or '?'}; probe dir {d}")
        log(f"read pattern (LMCache 0.5.4 batched_get_blocking): {a.read_threads} threads, one buffered open()+readinto() "
            f"per chunk file; chunk {a.chunk_tokens} tokens x {a.bytes_per_token:,} B = {cb:,} B, no header; hit "
            f"{a.hit_tokens:,} tokens -> {nc} full chunks = {hit_b / MB:.1f} MB; one load at a time")
        log(f"read set {a.hits} hits = {est['read_set_bytes'] / GB:.2f} GB; {a.loads} loads per phase (each hit once, "
            f"page cache dropped and checked before each); phases {', '.join(est['phases'])} (MB/s; '0_after' reported, "
            f"not judged); settle {a.settle_s:g} s; at most {a.load_window_s:g} s of loads per phase")
        log(f"writer: separate process, {a.writer_threads} threads x {WRITER_BLOCK // MiB} MiB O_DIRECT create+write, oldest "
            f"unlinked past {a.writer_footprint_gb:g} GB; paced by one shared schedule, or unpaced at 'max'")
        log(f"ESTIMATE: duration ~{est['typical_min']:.0f} min typical, <= {est['worst_min']:.0f} min worst; writes "
            f"~{est['typical_writes_gb']:,.0f} GB typical, <= {est['worst_writes_gb']:,.0f} GB worst (max writer taken at "
            f"<= {MAX_WRITE_ASSUMED_BPS / GB:g} GB/s); hard write cap {a.write_budget_gb:,.0f} GB")
        os.makedirs(d, exist_ok=True)
        made_dir = True
        hits, prep_b = prepare_read_set(hits_dir, a.hits, nc, cb, log)
        written += prep_b
        res["read_set"] = {"hits": a.hits, "bytes": prep_b}
        reader = LMCacheStyleReader(cb, nc, a.read_threads)
        rng = random.Random(a.seed)
        for label, rate in phases_spec:
            why = quiet_check() if quiet_check else None
            if why:
                raise ProbeAbort(f"{why} before phase {label}")
            g = gpu_check() if gpu_check else 0
            if g:
                raise ProbeAbort(f"the GPU has {g} compute app(s) before phase {label}")
            temps0 = nvme_temps()
            if rate != 0:
                left = budget - written
                if left < WRITER_BLOCK * 4:
                    raise ProbeAbort(f"the write budget is spent before phase {label}")
                writer = WriterProc(writer_dir, rate, left, log_path=a.log, pidfile=a.writer_pidfile,
                                    threads=a.writer_threads, footprint_gb=a.writer_footprint_gb, direct=direct)
            t_settle = time.monotonic() + a.settle_s
            last_q = 0.0
            while time.monotonic() < t_settle:
                time.sleep(min(0.5, max(0.0, t_settle - time.monotonic())))
                if writer is not None and not writer.alive() and not writer.ended_by_budget():
                    raise ProbeAbort(f"the writer died during the settle of phase {label} (rc {writer.p.returncode})")
                if quiet_check and time.monotonic() - last_q >= 2.0:
                    last_q = time.monotonic()
                    why = quiet_check()
                    if why:
                        raise ProbeAbort(f"{why} during the settle of phase {label}")
            w0 = writer.sample() if writer else None
            order = []
            while len(order) < a.loads:
                order += rng.sample(range(len(hits)), len(hits))
            loads, t0, time_capped = [], time.monotonic(), False
            for j in range(a.loads):
                if time.monotonic() - t0 > a.load_window_s:
                    time_capped = True
                    break
                why = quiet_check() if quiet_check else None
                if why:
                    raise ProbeAbort(f"{why} during phase {label}")
                if writer is not None and not writer.alive() and not writer.ended_by_budget():
                    raise ProbeAbort(f"the writer died during phase {label} (rc {writer.p.returncode})")
                # a writer that stopped at the byte budget is a clean end: the phase goes on and is marked NOT VALID
                h = order[j]
                paths = hits[h]
                resident, unknown = evict_verified(paths)
                b0 = PE._device_bytes()
                dt, nbytes = reader.load(paths)
                b1 = PE._device_bytes()
                drop_from_cache(paths)
                share = None if (b0 is None or b1 is None or not nbytes) else (b1 - b0) / nbytes
                loads.append({"hit": h, "s": dt, "bytes": nbytes, "Bps": nbytes / dt if dt > 0 else float("inf"),
                              "device_share": share, "resident_before": resident, "unknown_before": unknown})
                if nbytes != hit_b:
                    raise ProbeAbort(f"a load read {nbytes:,} B where the hit holds {hit_b:,} B (phase {label})")
            t1 = time.monotonic()
            phase = {"label": label, "target_Bps": rate, "settle_s": a.settle_s, "load_window_s": t1 - t0,
                     "time_capped": time_capped, "nvme_before": temps0}
            if writer is not None:
                w1 = writer.sample()
                span = w1[0] - w0[0]
                phase["writer_Bps_during_loads"] = (w1[1] - w0[1]) / span if span > 0.5 else None
                phase["writer_Bps_whole"] = w1[1] / max(1e-9, w1[0] - writer.t_start)
                phase["writer_capped"] = writer.capped
                ws = writer.stop()
                writer = None
                written += ws["written"]
                phase["writer_bytes"] = ws["written"]
                phase["writer_errors"] = ws["errors"]
                phase["writer_exit"] = ws["rc"]
            else:
                phase["writer_Bps_during_loads"] = 0.0
                phase["writer_capped"] = False
            phase["nvme_after"] = nvme_temps()
            phase.update(summarize([x["Bps"] for x in loads], flip, [x["device_share"] for x in loads]))
            phase["loads"] = loads
            res["phases"].append(phase)
            res["writes_bytes"] = written
            probs = phase_problems(phase)
            wr = phase.get("writer_Bps_during_loads")
            log(f"PHASE {label:>7} MB/s | writer {('%.0f MB/s' % (wr / MB)) if wr is not None else 'n/a'} during the loads | "
                f"loads n={phase['n']}{' (time cap)' if time_capped else ''} median {_mbs(phase['median_Bps'])} MB/s "
                f"(p25 {_mbs(phase['p25_Bps'])}, p75 {_mbs(phase['p75_Bps'])}) | below flip "
                f"{100 * (phase['below_flip_share'] or 0):.0f}% | device share "
                f"{'n/a' if phase['device_share_median'] is None else '%.2f' % phase['device_share_median']}"
                + (f" | NOT VALID: {'; '.join(probs)}" if probs else "")
                + f" | writes so far {written / GB:,.1f} GB")
        v, conds, why = verdict(res["phases"], flip)
        res.update(verdict=v, conditions=conds, why=why)
        for c in conds:
            log(f"  {c['name']}: {'met' if c['ok'] else 'NOT met'} -- {c['text']}")
        after = next((p for p in res["phases"] if p["label"] == "0_after"), None)
        if after and after.get("median_Bps") is not None:
            note = ("below the flip rate: the slowdown outlived the writer (drive state, not concurrent writing)"
                    if after["median_Bps"] < flip else "above the flip rate: the drive recovered once the writer stopped")
            res["after_control_note"] = note
            log(f"  after-control (not judged): median {_mbs(after['median_Bps'])} MB/s, {note}")
        log(f"VERDICT {v}" + (f": {why}" if why else ": step b is worth building"))
    except ProbeAbort as e:
        res.update(verdict="ERROR", why=str(e))
        log(f"PROBE ERROR: {e}")
    except Exception as e:                                      # noqa: BLE001 -- recorded, the shell writes ERROR
        res.update(verdict="ERROR", why=f"{type(e).__name__}: {e}")
        log(f"PROBE ERROR: {type(e).__name__}: {e}\n{traceback.format_exc()}")
    finally:
        if writer is not None:
            try:
                ws = writer.stop()
                written += ws["written"]
            except Exception as e:                              # noqa: BLE001
                log(f"writer stop failed: {e}")
        if reader is not None:
            reader.close()
        if made_dir:
            left = _remove_own_files(d, hits)
            if left:
                log(f"WARNING: {left} entries left under {d} after the clean-up")
        res["writes_bytes"] = written
        res["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    return res


def _remove_own_files(d, hits):
    """Remove the read set, any writer file a killed writer left, and the directories; nothing else. Returns entries left."""
    for ps in hits:
        for p in ps:
            try:
                os.unlink(p)
            except FileNotFoundError:
                pass
    for sub, prefix in (("hits", "h"), ("writer", "w_")):
        sd = os.path.join(d, sub)
        if os.path.isdir(sd):
            for name in os.listdir(sd):
                if name.startswith(prefix):
                    try:
                        os.unlink(os.path.join(sd, name))
                    except OSError:
                        pass
            try:
                os.rmdir(sd)
            except OSError:
                pass
    try:
        os.rmdir(d)
        return 0
    except FileNotFoundError:
        return 0
    except OSError:
        return sum(len(fs) + len(ds) for _, ds, fs in os.walk(d))


def _logger(path):
    def log(msg):
        line = "\n".join(f"{time.strftime('%m-%d %H:%M:%S')} [t155a] {m}" for m in str(msg).splitlines())
        if path:
            with open(path, "a") as fh:
                fh.write(line + "\n")
        else:
            print(line, flush=True)
    return log


def _add_probe_args(ap):
    ap.add_argument("--hits", type=int, default=N_HITS)
    ap.add_argument("--loads", type=int, default=LOADS_PER_PHASE)
    ap.add_argument("--rates", default=RATES, help="MB/s, comma separated; 'max' = unpaced")
    ap.add_argument("--no-after-control", action="store_true", help="skip the closing no-writer phase")
    ap.add_argument("--settle-s", type=float, default=SETTLE_S)
    ap.add_argument("--load-window-s", type=float, default=LOAD_WINDOW_S)
    ap.add_argument("--hit-tokens", type=int, default=HIT_TOKENS)
    ap.add_argument("--chunk-tokens", type=int, default=LMCACHE_CHUNK_TOKENS)
    ap.add_argument("--bytes-per-token", type=int, default=QWEN_BYTES_PER_TOKEN)
    ap.add_argument("--writer-footprint-gb", type=float, default=WRITER_FOOTPRINT_GB)
    ap.add_argument("--write-budget-gb", type=float, default=WRITE_BUDGET_GB)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_plan = sub.add_parser("plan", help="print the estimates; touches nothing")
    _add_probe_args(p_plan)
    p_plan.add_argument("--shell", action="store_true", help="KEY=VALUE lines for the shell")
    p_run = sub.add_parser("run", help="run the probe (behind tools/cotenants/cotenant_probe.sh's guards)")
    _add_probe_args(p_run)
    p_run.add_argument("--dir", default=PROBE_DIR)
    p_run.add_argument("--log", default=None)
    p_run.add_argument("--json", default=None)
    p_run.add_argument("--run-id", default=time.strftime("t155a_%Y%m%d_%H%M%S"))
    p_run.add_argument("--writer-pidfile", default=None)
    p_run.add_argument("--flip-mbps", type=float, default=DEFAULT_FLIP_BPS / MB)
    p_run.add_argument("--read-threads", type=int, default=LMCACHE_READ_THREADS)
    p_run.add_argument("--writer-threads", type=int, default=WRITER_THREADS)
    p_run.add_argument("--seed", type=int, default=SEED)
    p_run.add_argument("--drive", default="")
    p_run.add_argument("--serial", default="")
    p_run.add_argument("--device", default="")
    p_w = sub.add_parser("writer", help="the co-tenant writer (started by run)")
    p_w.add_argument("--dir", required=True)
    p_w.add_argument("--rate-mbps", required=True)
    p_w.add_argument("--threads", type=int, default=WRITER_THREADS)
    p_w.add_argument("--block-mib", type=float, default=WRITER_BLOCK / MiB)
    p_w.add_argument("--footprint-gb", type=float, default=WRITER_FOOTPRINT_GB)
    p_w.add_argument("--max-gb", type=float, default=None)
    p_w.add_argument("--parent-pid", type=int, default=0)
    p_w.add_argument("--no-direct", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "writer":
        return writer_main(a)
    if a.cmd == "plan":
        est = plan(a.hits, a.loads, a.rates, not a.no_after_control, a.settle_s, a.load_window_s, a.hit_tokens,
                   a.chunk_tokens, a.bytes_per_token, a.writer_footprint_gb, a.write_budget_gb)
        if a.shell:
            print(f"NEED_FREE_GB={est['need_free_gb']}")
            print(f"WORST_MIN={est['worst_min']:.0f}")
            print(f"WORST_WRITES_GB={est['worst_writes_gb']:.0f}")
            print(f"TYPICAL_MIN={est['typical_min']:.0f}")
            print(f"TYPICAL_WRITES_GB={est['typical_writes_gb']:.0f}")
        else:
            print(json.dumps(est, indent=1))
        return 0
    install_stop_handlers()
    log = _logger(a.log)
    res = run_probe(a, log)
    if a.json:
        tmp = a.json + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(res, fh, indent=1, default=str)
        os.replace(tmp, a.json)
    return {"PASS": 0, "VOID": 3}.get(res["verdict"], 2)


if __name__ == "__main__":
    sys.exit(main())
