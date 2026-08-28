"""T22 v2 — replay the tier's REAL I/O pattern on a drive, with no vLLM (2026-08-29 01:30).

The first replay (fio, rate-capped random 128 kB O_DIRECT on preallocated files) ran the Kingston at
queue depth 3 and ~0 ms — nothing like the tier, which shows a ~1,600-deep queue and 120-230 ms
await. The tier's actual pattern (vllm/v1/kv_offload/tiering/fs/io.py + bounded_fs_tier.py):
  * many worker threads; each STORE creates a new 8 MB file (O_CREAT|O_EXCL|O_WRONLY|O_TRUNC|O_DIRECT)
    and writes it in one call; each LOAD opens an existing file O_RDONLY|O_DIRECT and readv's it whole;
  * a bounded footprint: evicted blocks are unlinked, so files churn continuously;
  * no rate cap: the engine offers as much as the drive absorbs; reads ~ writes in the hit phase.
This driver does exactly that: a write-only fill to the footprint, then a steady state of mixed
reads and writes with unlink-on-overflow, from N threads, and samples every `sample_s` seconds:
read/write MB/s, mean and p99 latency of the 8 MB operations. The state variable we care about is
the drive's delivered mixed throughput (fast ~1.5 GB/s, slow ~0.9 GB/s in the arms); sar keeps
sampling await in parallel, the instrument that separated the arms.

Usage: tier_replay.py --dir DIR [--footprint-gb 400] [--block-mb 8] [--threads 24]
                      [--read-ratio 0.5] [--duration-s 4500] [--sample-s 10] [--csv out.csv]
Analysis of a csv: tier_replay.py --analyze out.csv [--fast-gbps 1.3 --slow-gbps 1.0]
"""
from __future__ import annotations

import argparse
import csv
import mmap
import os
import random
import statistics as st
import sys
import threading
import time
from collections import deque

O_DIRECT = getattr(os, "O_DIRECT", 0)


class Replay:
    def __init__(self, d, footprint_bytes, block_bytes, threads, read_ratio, seed=0):
        self.dir = d
        self.footprint = footprint_bytes
        self.block = block_bytes
        self.n_threads = threads
        self.read_ratio = read_ratio
        self.files = deque()          # oldest first
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.seq = 0
        self.rng = random.Random(seed)
        self.ops = deque()            # (t_end, kind, nbytes, latency_s) since the last sample
        os.makedirs(d, exist_ok=True)

    # ---- one thread's buffer (page aligned, as the tier's) -------------------
    def _buf(self):
        b = mmap.mmap(-1, self.block)
        b.write(os.urandom(min(self.block, 1 << 20)) * (self.block // (1 << 20) or 1))
        return b

    def _record(self, kind, nbytes, lat):
        with self.lock:
            self.ops.append((time.monotonic(), kind, nbytes, lat))

    def _write_one(self, buf):
        with self.lock:
            self.seq += 1
            path = os.path.join(self.dir, f"blk_{self.seq:09d}")
        t0 = time.monotonic()
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_TRUNC | O_DIRECT, 0o644)
        try:
            os.writev(fd, [memoryview(buf)[: self.block]])
        finally:
            os.close(fd)
        lat = time.monotonic() - t0
        evict = None
        with self.lock:
            self.files.append(path)
            if len(self.files) * self.block > self.footprint:
                evict = self.files.popleft()
        if evict:
            try:
                os.unlink(evict)
            except FileNotFoundError:
                pass
        self._record("w", self.block, lat)

    def _read_one(self, buf):
        with self.lock:
            if not self.files:
                return False
            path = self.rng.choice(self.files)
        t0 = time.monotonic()
        try:
            fd = os.open(path, os.O_RDONLY | O_DIRECT)
        except FileNotFoundError:
            return False
        try:
            n = os.readv(fd, [memoryview(buf)[: self.block]])
        finally:
            os.close(fd)
        self._record("r", n, time.monotonic() - t0)
        return True

    def _worker(self, fill_until):
        buf = self._buf()
        rng = random.Random(threading.get_ident())
        while not self.stop.is_set():
            with self.lock:
                filling = len(self.files) * self.block < fill_until
            if filling or rng.random() >= self.read_ratio:
                self._write_one(buf)
            else:
                if not self._read_one(buf):
                    self._write_one(buf)

    def run(self, duration_s, sample_s, csv_path, fill_fraction=1.0, log=print):
        threads = [threading.Thread(target=self._worker, args=(self.footprint * fill_fraction,), daemon=True)
                   for _ in range(self.n_threads)]
        for t in threads:
            t.start()
        t_end = time.monotonic() + duration_s
        with open(csv_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["t", "files", "footprint_gb", "read_MBps", "write_MBps", "r_ops", "w_ops",
                        "r_lat_mean_ms", "r_lat_p99_ms", "w_lat_mean_ms", "w_lat_p99_ms"])
            last = time.monotonic()
            while time.monotonic() < t_end:
                time.sleep(sample_s)
                now = time.monotonic()
                with self.lock:
                    ops = [o for o in self.ops if o[0] > last]
                    self.ops.clear()
                    nfiles = len(self.files)
                dt = now - last
                last = now
                r = [o for o in ops if o[1] == "r"]; wr = [o for o in ops if o[1] == "w"]
                def lat(x, q=None):
                    if not x:
                        return 0.0
                    v = sorted(o[3] for o in x)
                    return 1000 * (v[int(q * (len(v) - 1))] if q else st.mean(v))
                row = [round(time.time()), nfiles, round(nfiles * self.block / 1e9, 2),
                       round(sum(o[2] for o in r) / dt / 1e6), round(sum(o[2] for o in wr) / dt / 1e6),
                       len(r), len(wr), round(lat(r), 1), round(lat(r, 0.99), 1), round(lat(wr), 1), round(lat(wr, 0.99), 1)]
                w.writerow(row); f.flush()
                log(f"{time.strftime('%H:%M:%S')} files={nfiles} {row[2]}GB r={row[3]}MB/s w={row[4]}MB/s "
                    f"r_lat {row[7]}/{row[8]}ms w_lat {row[9]}/{row[10]}ms")
        self.stop.set()
        for t in threads:
            t.join(timeout=30)

    def cleanup(self):
        for p in list(self.files):
            try:
                os.unlink(p)
            except FileNotFoundError:
                pass


def analyze(csv_path, fast_gbps=1.3, slow_gbps=1.0, warmup_rows=0):
    rows = list(csv.DictReader(open(csv_path)))[warmup_rows:]
    steady = [r for r in rows if float(r["r_ops"]) > 0]     # the hit phase: reads present
    if not steady:
        return {"n": 0}
    tot = [(float(r["read_MBps"]) + float(r["write_MBps"])) / 1000 for r in steady]
    fast = sum(1 for x in tot if x >= fast_gbps); slow = sum(1 for x in tot if x <= slow_gbps)
    runs, cur, ln = [], None, 0
    for x in tot:
        lvl = "F" if x >= fast_gbps else ("S" if x <= slow_gbps else "M")
        if lvl == cur:
            ln += 1
        else:
            if cur:
                runs.append((cur, ln))
            cur, ln = lvl, 1
    runs.append((cur, ln))
    return {"n": len(steady), "mean_gbps": st.mean(tot), "p25_gbps": sorted(tot)[len(tot) // 4],
            "p75_gbps": sorted(tot)[3 * len(tot) // 4], "fast_share": fast / len(steady),
            "slow_share": slow / len(steady), "runs": runs,
            "r_lat_mean_ms": st.mean(float(r["r_lat_mean_ms"]) for r in steady)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir"); ap.add_argument("--footprint-gb", type=float, default=400)
    ap.add_argument("--block-mb", type=float, default=8); ap.add_argument("--threads", type=int, default=24)
    ap.add_argument("--read-ratio", type=float, default=0.5); ap.add_argument("--duration-s", type=float, default=4500)
    ap.add_argument("--sample-s", type=float, default=10); ap.add_argument("--csv", default="logs/tier_replay/replay.csv")
    ap.add_argument("--analyze"); ap.add_argument("--fast-gbps", type=float, default=1.3); ap.add_argument("--slow-gbps", type=float, default=1.0)
    ap.add_argument("--keep-files", action="store_true")
    a = ap.parse_args(argv)
    if a.analyze:
        r = analyze(a.analyze, a.fast_gbps, a.slow_gbps)
        if not r["n"]:
            print("TIER REPLAY: no steady-state samples"); return 1
        print(f"TIER REPLAY: {r['n']} steady windows; mixed throughput mean {r['mean_gbps']:.2f} GB/s, p25 {r['p25_gbps']:.2f}, p75 {r['p75_gbps']:.2f}; read op latency mean {r['r_lat_mean_ms']:.0f} ms")
        print(f"  fast (>= {a.fast_gbps} GB/s): {100*r['fast_share']:.0f}%   slow (<= {a.slow_gbps} GB/s): {100*r['slow_share']:.0f}%")
        print("  level runs (windows): " + " ".join(f"{l}{k}" for l, k in r["runs"][:80]))
        both = r["slow_share"] >= 0.30 and r["fast_share"] >= 0.20
        print("  pre-registered: both levels, >= 30% slow and >= 20% fast.",
              "CONSISTENT: the drive switches levels under the tier's pattern with nothing else running" if both
              else "FALSIFIER TRIPPED: one level only -- the switching needs something beyond the I/O pattern")
        return 0
    if not a.dir:
        ap.error("--dir required")
    os.makedirs(os.path.dirname(a.csv) or ".", exist_ok=True)
    rp = Replay(a.dir, int(a.footprint_gb * 1e9), int(a.block_mb * 1e6), a.threads, a.read_ratio)
    try:
        rp.run(a.duration_s, a.sample_s, a.csv)
    finally:
        if not a.keep_files:
            rp.cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main())
