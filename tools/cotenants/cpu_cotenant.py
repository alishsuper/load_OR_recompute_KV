#!/usr/bin/env python3
"""T256 (2026-11-15): ANOTHER JOB THAT LOADS THE CPU, in place of the one that writes to the SSD. The user: "the one that we really
need now is the one when we make cpu busy instead of making ssd busy" -- chose cores + memory copies.

N worker processes, each copying a buffer of BUF_MB megabytes back and forth (numpy's memcpy: one core and its share of the memory
bus each), until SIGTERM or until the parent named by --parent-pid dies. One line a second on stdout:

    CPUJOB START t=<epoch> workers=<N> buf_mb=<M>
    CPUJOB t=<epoch> workers=<alive> gb_s=<GB copied in the last second, all workers>
    CPUJOB END t=<epoch> workers=<N> secs=<s> gb=<GB copied in all>

It is driven by tools/cotenants/cotenant_phases.sh through RLKV_COTENANT_WRITER, so it ACCEPTS AND IGNORES the writer's arguments (--dir,
--rate-mbps, --max-gb) and takes --parent-pid from it. It writes nothing to any drive. Workers die with this process
(PR_SET_PDEATHSIG), so a killed driver cannot leave 44 busy cores behind.

    tools/cotenants/cpu_cotenant.py --workers 44 --buf-mb 256 [--secs S] [--dir D --rate-mbps R --max-gb G --parent-pid P]
    tools/cotenants/cpu_cotenant.py foreign --secs 60 --pct 50      exit 1 and name it if another user's process used > pct % of a CPU
"""
import argparse
import ctypes
import multiprocessing as mp
import os
import pwd
import signal
import sys
import time


def _die_with_parent():
    try:
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGKILL)      # PR_SET_PDEATHSIG
    except OSError:
        pass


def _worker(buf_mb, counter, ppid):
    _die_with_parent()
    if os.getppid() != ppid:                       # the parent died before the prctl took effect
        os._exit(0)
    signal.signal(signal.SIGTERM, lambda *a: os._exit(0))
    import numpy as np
    a = np.ones(buf_mb * 1024 * 1024 // 8, dtype=np.float64); b = np.empty_like(a)
    n = 0
    while True:
        np.copyto(b, a); np.copyto(a, b); n += 2
        counter.value = n                          # copies done; the parent turns it into GB


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def run(workers, buf_mb, secs=None, parent_pid=None, out=sys.stdout):
    ctx = mp.get_context("fork")
    counters = [ctx.Value("q", 0, lock=False) for _ in range(workers)]
    me = os.getpid()
    procs = [ctx.Process(target=_worker, args=(buf_mb, c, me), daemon=True) for c in counters]
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *a: stop.__setitem__("now", True))
    signal.signal(signal.SIGINT, lambda *a: stop.__setitem__("now", True))
    t0 = time.time()
    for p in procs:
        p.start()
    print(f"CPUJOB START t={int(t0)} workers={workers} buf_mb={buf_mb}", file=out, flush=True)
    last = 0
    try:
        while not stop["now"]:
            time.sleep(1.0)
            done = sum(c.value for c in counters)
            alive = sum(1 for p in procs if p.is_alive())
            print(f"CPUJOB t={int(time.time())} workers={alive} gb_s={(done - last) * buf_mb / 1024:.1f}", file=out, flush=True)
            last = done
            if secs is not None and time.time() - t0 >= secs:
                break
            if parent_pid and not _alive(parent_pid):
                break
            if alive == 0:
                break
    finally:
        for p in procs:
            if p.is_alive():
                p.terminate()
        for p in procs:
            p.join(timeout=5)
            if p.is_alive():
                p.kill()
        total = sum(c.value for c in counters) * buf_mb / 1024
        print(f"CPUJOB END t={int(time.time())} workers={workers} secs={time.time() - t0:.0f} gb={total:.0f}", file=out, flush=True)
    return 0


def _cpu_ticks():
    """{pid: (user name, comm, utime + stime in ticks)} of every process of a user other than root and this one."""
    me = os.getuid(); out = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            uid = os.stat(f"/proc/{d}").st_uid
            if uid in (0, me):
                continue
            with open(f"/proc/{d}/stat") as fh:
                s = fh.read()
            comm = s[s.index("(") + 1:s.rindex(")")]; f = s[s.rindex(")") + 2:].split()
            out[int(d)] = (uid, comm, int(f[11]) + int(f[12]))
        except (OSError, ValueError, IndexError):
            continue
    return out


def foreign(secs, pct, sleep=time.sleep):
    """(pid, user, comm, percent of one CPU) of the other users' processes above pct over secs seconds; system accounts (uid < 1000) are
    not users."""
    hz = os.sysconf("SC_CLK_TCK"); a = _cpu_ticks(); sleep(secs); b = _cpu_ticks()
    hot = []
    for pid, (uid, comm, t) in b.items():
        if uid < 1000 or pid not in a:
            continue
        p = 100.0 * (t - a[pid][2]) / hz / max(secs, 1e-9)
        if p > pct:
            try:
                name = pwd.getpwuid(uid).pw_name
            except KeyError:
                name = str(uid)
            hot.append((pid, name, comm, round(p)))
    return hot


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "foreign":
        ap = argparse.ArgumentParser(); ap.add_argument("--secs", type=float, default=60); ap.add_argument("--pct", type=float, default=50)
        a = ap.parse_args(argv[1:])
        hot = foreign(a.secs, a.pct)
        for pid, user, comm, p in hot:
            print(f"FOREIGN pid={pid} user={user} comm={comm} cpu_pct={p}")
        print(f"foreign CPU check over {a.secs:.0f} s: {len(hot)} process(es) of other users above {a.pct:.0f} % of a CPU")
        return 1 if hot else 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 8) - 4))
    ap.add_argument("--buf-mb", type=int, default=256)
    ap.add_argument("--secs", type=float, default=None)
    ap.add_argument("--parent-pid", type=int, default=None)
    ap.add_argument("--dir"); ap.add_argument("--rate-mbps"); ap.add_argument("--max-gb")       # the writer's; accepted and ignored
    a = ap.parse_args(argv)
    if a.workers < 1 or a.buf_mb < 1:
        print("workers and buf-mb must be at least 1", file=sys.stderr); return 2
    return run(a.workers, a.buf_mb, a.secs, a.parent_pid)


if __name__ == "__main__":
    sys.exit(main())
