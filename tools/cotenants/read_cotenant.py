#!/usr/bin/env python3
"""Another job that keeps the tier SSD busy by READING (2026-12-16): random 1 MiB O_DIRECT reads from a data set of its own, as a
backup or another job loading a data set would. It writes nothing once its data set exists.

Why beside the writer (cotenant_probe.py writer): one unpaced writer does not make the T500 busy -- our loads keep 2,565 MB/s beside
it (break-even 270). Beside this job at 128 threads a load reads 34 MB/s (median), the level the writer gave on the drive of the
earlier runs; with the job stopped the drive is back at its quiet rate at once (docs/notes/ssd_busy_by_reads_2026-12-16.md).

It takes the writer's arguments, so tools/cotenants/cotenant_schedule.sh starts and stops it as the job of the letters s, b and y
(RLKV_COTENANT_SSD_JOB=reads), and ends with the writer's line: "DONE <bytes read> <capped 0|1> <errors> <last error>". --dir is the
folder the driver names for the job (made, left empty); the data set is --data.

  read_cotenant.py --prepare [--data DIR] [--data-gb 64]        make the data set (kept between runs; a partial one is completed)
  read_cotenant.py --preflight                                  --prepare, then 12 s of the job alone: "READJOB OK ..." at 3,000 MB/s or more
  read_cotenant.py --dir DIR [--threads 128] [--max-gb N] [--rate-mbps max] [--parent-pid PID] [--secs S]
"""
import argparse
import ctypes
import mmap
import os
import random
import signal
import sys
import threading
import time

MiB = 1 << 20
FILE_BYTES = 8 << 30
PREFLIGHT_S, PREFLIGHT_MBPS = 12.0, 3000.0      # calibrated 4,859 MB/s at 128 threads
DATA = "/mnt/tier/busy_drive_reads"


def files_of(gb):
    return max(1, int(round(gb * 1e9 / FILE_BYTES)))


def data_files(data, gb, file_bytes=FILE_BYTES):
    """The whole files of the data set, in order; [] unless every one of them is there at its full size."""
    n = max(1, int(round(gb * 1e9 / file_bytes)))
    out = [os.path.join(data, f"r{i:03d}") for i in range(n)]
    return out if all(os.path.isfile(p) and os.path.getsize(p) == file_bytes for p in out) else []


def prepare(data, gb, file_bytes=FILE_BYTES, direct=True, block=8 * MiB):
    """Write what is missing: incompressible bytes, O_DIRECT, one fsync a file; a file appears under its name only when whole."""
    os.makedirs(data, exist_ok=True)
    made = 0
    for i in range(max(1, int(round(gb * 1e9 / file_bytes)))):
        p = os.path.join(data, f"r{i:03d}")
        if os.path.isfile(p) and os.path.getsize(p) == file_bytes:
            continue
        buf = mmap.mmap(-1, block); buf.write(os.urandom(block))
        fd = os.open(p + ".part", os.O_CREAT | os.O_WRONLY | os.O_TRUNC | (os.O_DIRECT if direct else 0), 0o644)
        try:
            for _ in range(file_bytes // block):
                if os.write(fd, buf) != block:
                    raise OSError("short write")
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(p + ".part", p); made += 1
    return made


def _die_with_parent():
    try:
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)        # PR_SET_PDEATHSIG
    except OSError:
        pass


def run(files, threads, stop, max_bytes=None, block=MiB, direct=True, report=None, every=5.0):
    """Read until stop is set (or max_bytes); returns {'read', 'capped', 'errors', 'last_error'}."""
    cnt, err = [0] * threads, []
    cap = threading.Event()

    def work(i):
        rng = random.Random(i); buf = mmap.mmap(-1, block); fds = []
        try:
            fds = [os.open(f, os.O_RDONLY | (os.O_DIRECT if direct else 0)) for f in files]
            blocks = os.fstat(fds[0]).st_size // block
            while not stop.is_set() and not cap.is_set():
                got = os.preadv(rng.choice(fds), [buf], rng.randrange(blocks) * block)
                if got != block:
                    raise OSError(f"short read ({got} of {block})")
                cnt[i] += got
        except OSError as e:                                                       # an error ends the thread and is counted
            err.append(str(e))
        finally:
            for fd in fds:
                os.close(fd)
    threading.stack_size(MiB)
    ts = [threading.Thread(target=work, args=(i,), daemon=True) for i in range(threads)]
    for t in ts:
        t.start()
    last, t_last = 0, time.monotonic()
    while not stop.is_set() and any(t.is_alive() for t in ts):
        stop.wait(min(every, 0.2 if max_bytes else every))
        s = sum(cnt)
        if max_bytes is not None and s >= max_bytes:
            cap.set(); break
        now = time.monotonic()
        if report and now - t_last >= every:
            report(s, (s - last) / 1e6 / (now - t_last), len(err)); last, t_last = s, now
    for t in ts:
        t.join(timeout=10)
    return {"read": sum(cnt), "capped": cap.is_set(), "errors": len(err), "last_error": err[-1] if err else ""}


def preflight(data, gb, threads, secs=PREFLIGHT_S, floor=PREFLIGHT_MBPS, file_bytes=FILE_BYTES, direct=True):
    """The data set made and the job proven alone. Returns (ok, the line a runner logs)."""
    made = prepare(data, gb, file_bytes=file_bytes, direct=direct)
    stop = threading.Event(); threading.Timer(secs, stop.set).start(); t0 = time.monotonic()
    r = run(data_files(data, gb, file_bytes), threads, stop, direct=direct)
    mb = r["read"] / 1e6 / (time.monotonic() - t0); ok = r["errors"] == 0 and mb >= floor
    return ok, (f"READJOB {'OK' if ok else 'FAILED'} threads={threads} alone={mb:.0f} MB/s (at least {floor:.0f}) errors={r['errors']} "
                f"{r['last_error']} data={data} made={made}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prepare", action="store_true"); ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--data", default=os.environ.get("RLKV_COTENANT_READ_DATA", DATA))
    ap.add_argument("--data-gb", type=float, default=float(os.environ.get("RLKV_COTENANT_READ_DATA_GB", "64")))
    ap.add_argument("--dir"); ap.add_argument("--threads", type=int, default=int(os.environ.get("RLKV_COTENANT_READ_THREADS", "128")))
    ap.add_argument("--rate-mbps", default="max"); ap.add_argument("--max-gb", type=float, default=None)
    ap.add_argument("--parent-pid", type=int, default=0); ap.add_argument("--secs", type=float, default=0.0)
    a = ap.parse_args(argv)
    if a.prepare:
        made = prepare(a.data, a.data_gb); print(f"READJOB DATA {a.data} files={files_of(a.data_gb)} made={made}", flush=True)
        return 0
    if a.preflight:
        ok, line = preflight(a.data, a.data_gb, a.threads); print(line, flush=True)
        return 0 if ok else 1
    if a.rate_mbps.lower() != "max":
        print("read_cotenant.py: the job is not paced; --rate-mbps must be max", file=sys.stderr); return 2
    if a.threads < 1:
        print("read_cotenant.py: --threads must be at least 1", file=sys.stderr); return 2
    files = data_files(a.data, a.data_gb)
    if not files:
        print(f"read_cotenant.py: the data set in {a.data} is not whole ({a.data_gb:g} GB) -- run --prepare first", file=sys.stderr); return 2
    if a.dir:
        os.makedirs(a.dir, exist_ok=True)
    _die_with_parent()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    parent = a.parent_pid or os.getppid()

    def watch():
        t0 = time.monotonic()
        while not stop.wait(1.0):
            if os.getppid() != parent or (a.secs and time.monotonic() - t0 >= a.secs):
                stop.set()
    threading.Thread(target=watch, daemon=True).start()
    print(f"READJOB START threads={a.threads} data={a.data} files={len(files)}", flush=True)
    r = run(files, a.threads, stop, None if a.max_gb is None else int(a.max_gb * 1e9),
            report=lambda s, mb, e: print(f"R {s} {mb:.0f} {e}", flush=True))
    print(f"DONE {r['read']} {int(r['capped'])} {r['errors']} {r['last_error']!r}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
