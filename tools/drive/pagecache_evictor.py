#!/usr/bin/env python3
"""Keep a directory's files OUT of the page cache, so that reading them means reading the disk (T141, 2026-10-05).

Why. The pod's tier is 80 GB of LMCache chunk files; the pod's memory limit is 128 GiB. Left alone, every file the engine
writes stays in the page cache and every "disk" load is a memory copy -- which is what happened on the lab with Qwen (T137:
`device: read 0.0 GB` on every arm; results/notes/load_anatomy_2026-10-05.md). On the lab the engine's systemd scope bounds
the page cache (T96); the pod has no systemd. This does it per file instead: once a file has stopped growing its dirty pages
are written out (dirty pages cannot be dropped) and the kernel is told its pages will not be needed (posix_fadvise DONTNEED),
which drops them. No privilege is needed for one's own files.

The write-out goes by TWO routes (10-05, the pod's gate refused the first bundle). The pod's disk is an overlay mounted
`volatile`, and there fsync on a file is a no-op: a freshly written file stayed fully resident after fsync + DONTNEED. So after
os.fsync the file is also flushed through a shared mapping -- msync(MS_SYNC) -- whose file is the real one under the overlay.
And nothing is taken on trust: after the calls the kernel is asked again, and a file that is still resident is flushed and
advised again on the next pass (`stuck=` in the counters).

It never deletes, never writes into, and never touches anything outside the directory it was given (`--selftest` writes and
removes files of its OWN, in a directory of its own under the one it was given). Every pass asks the kernel which files have
pages in the cache (mincore) and evicts those -- a LOAD reads a file back into the cache, so once is not enough. A pass that
evicted something writes one line of counters.

    tools/drive/pagecache_evictor.py DIR [--period 1.0] [--settle 1.5] [--log FILE]
    tools/drive/pagecache_evictor.py DIR --once [--settle S] [--within 30]   passes until no settled file is resident; exit 3 if one stays
    tools/drive/pagecache_evictor.py DIR --verify                            how much of the directory is resident; evicts nothing
    tools/drive/pagecache_evictor.py DIR --selftest                          can a fresh file be got out of the cache HERE, and by which route
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import mmap
import os
import shutil
import sys
import time

MS_SYNC = 4
_LSB = bytes(b & 1 for b in range(256))        # mincore defines only the low bit of each byte: map every byte to it, then count
GONE_WITHIN = 30.0        # seconds of passes within which a settled file must be out of the cache (--once, --selftest, the tests)
RETRY = 0.25              # seconds between those passes

_LIBC = None


def _libc():
    global _LIBC
    if _LIBC is None:
        _LIBC = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        _LIBC.mmap.restype = ctypes.c_void_p
        _LIBC.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
        _LIBC.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        _LIBC.mincore.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_ubyte)]
        _LIBC.msync.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
    return _LIBC


def resident_bytes(path):
    """Bytes of `path` currently in the page cache (mincore over libc's own read-only mapping); -1 if it cannot be asked."""
    size = os.path.getsize(path)
    if size == 0:
        return 0
    libc, page = _libc(), mmap.PAGESIZE
    npages = (size + page - 1) // page
    fd = os.open(path, os.O_RDONLY)
    try:
        addr = libc.mmap(None, size, mmap.PROT_READ, mmap.MAP_SHARED, fd, 0)
        if addr in (None, ctypes.c_void_p(-1).value):
            return -1
        try:
            vec = (ctypes.c_ubyte * npages)()
            if libc.mincore(ctypes.c_void_p(addr), size, vec) != 0:
                return -1
            return min(size, bytes(vec).translate(_LSB).count(1) * page)
        finally:
            libc.munmap(ctypes.c_void_p(addr), size)
    finally:
        os.close(fd)


def flush_mapped(path):
    """Write the file's dirty pages out through a shared mapping and wait: msync(MS_SYNC). True if it ran.

    On an overlay mounted `volatile` (the pod's disk) fsync on the overlay's file returns at once and syncs nothing; a
    mapping's file is the real file under the overlay, so msync reaches it. The descriptor is opened for writing because a
    read-only one gives a mapping without VM_SHARED, which msync skips. NOTHING is written through it: the mapping is PROT_READ."""
    try:
        size = os.path.getsize(path)
        fd = os.open(path, os.O_RDWR)
    except OSError:
        return False                               # gone, or not ours to open for writing: fsync was the only route
    try:
        if size == 0:
            return True
        libc = _libc()
        addr = libc.mmap(None, size, mmap.PROT_READ, mmap.MAP_SHARED, fd, 0)
        if addr in (None, ctypes.c_void_p(-1).value):
            return False
        try:
            return libc.msync(ctypes.c_void_p(addr), size, MS_SYNC) == 0
        finally:
            libc.munmap(ctypes.c_void_p(addr), size)
    finally:
        os.close(fd)


def evict(path, sync=True, mapped=True):
    """(Write the dirty pages out by both routes, then) tell the kernel the file's pages are not needed. True if the calls
    succeeded -- which is not yet "the pages are gone": the caller asks the kernel again."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return False                               # gone between the listing and now: LMCache evicted it
    try:
        if sync:
            os.fsync(fd)                           # dirty pages cannot be dropped
            if mapped:
                flush_mapped(path)                 # ... and on a volatile overlay fsync wrote nothing
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def files_under(root):
    for d, _, names in os.walk(root):
        for n in names:
            yield os.path.join(d, n)


def one_pass(root, seen, settle, now=None, stats=None):
    """Evict every settled file that has pages in the cache. A file is flushed once per (size, mtime) and told DONTNEED on
    EVERY pass that finds it resident -- a load reads the file back into the cache, and the next hit on the same chunk would
    otherwise be a memory copy. A file that is STILL resident after the calls is not remembered as flushed: the next pass
    flushes and advises it again, and it is counted in stats["stuck"]. Returns (files that left the cache, files still
    settling, bytes dropped)."""
    now = time.time() if now is None else now
    done = skipped = nbytes = 0
    live = set()
    for p in files_under(root):
        try:
            st = os.stat(p)
        except OSError:
            continue
        live.add(p)
        if st.st_size == 0:
            continue
        if now - st.st_mtime < settle:
            skipped += 1
            continue
        key = (st.st_size, st.st_mtime_ns)
        try:
            res = resident_bytes(p)
        except OSError:
            continue
        if res == 0:
            seen[p] = key
            continue
        if not evict(p, sync=seen.get(p) != key):
            continue
        try:
            left = resident_bytes(p)
        except OSError:
            continue
        had = res if res > 0 else st.st_size
        if left <= 0:
            seen[p] = key; done += 1; nbytes += had
        else:
            nbytes += max(0, had - left)
            if stats is not None:
                stats["stuck"] = stats.get("stuck", 0) + 1
    for p in list(seen):
        if p not in live:
            del seen[p]
    return done, skipped, nbytes


def verify(root):
    """(total bytes, resident bytes) over the directory's files."""
    total = res = 0
    for p in files_under(root):
        try:
            total += os.path.getsize(p); res += max(0, resident_bytes(p))
        except OSError:
            continue
    return total, res


def _device_bytes():
    """What this process has made the kernel fetch from storage so far (/proc/self/io read_bytes); None if it cannot be read."""
    try:
        with open("/proc/self/io") as fh:
            for line in fh:
                if line.startswith("read_bytes:"):
                    return int(line.split()[1])
    except OSError:
        pass
    return None


def selftest(root, n=5, mb=8, within=GONE_WITHIN):
    """Can a freshly written file be got out of the cache on THIS filesystem, and by which route? (ok, one line).

    Writes n files of mb MiB into a directory of its own under root, twice: evicted the evictor's way (fsync + the mapped
    flush) and the plain way (fsync alone, the control). For each route: how many files were out of the cache right after the
    calls, and how long the slowest of the others took with DONTNEED repeated. Then the evicted files are read back and the
    kernel's own account says how much of that came from the device -- mincore is not taken on trust either. OK means the
    evictor's route got every file out within `within` seconds and the read-back came from the device."""
    d = os.path.join(root, f".evictor_selftest_{os.getpid()}")
    os.mkdir(d)
    try:
        routes = {}
        for route, mapped in (("flush", True), ("fsync", False)):
            first, slowest, out = 0, 0.0, 0
            for i in range(n):
                p = os.path.join(d, f"{route}_{i}.bin")
                with open(p, "wb") as fh:
                    fh.write(os.urandom(mb * 2 ** 20))
                t0 = time.time()
                evict(p, sync=True, mapped=mapped)
                if resident_bytes(p) == 0:
                    first += 1; out += 1
                    continue
                while time.time() - t0 < within:
                    time.sleep(RETRY)
                    evict(p, sync=True, mapped=mapped)   # as one_pass does with a file that stayed
                    if resident_bytes(p) == 0:
                        out += 1
                        break
                slowest = max(slowest, time.time() - t0)
                if resident_bytes(p) != 0:
                    break                          # one file that never leaves is the answer; do not wait n times
            routes[route] = (first, out, slowest)
        gone = [p for p in files_under(d) if os.path.basename(p).startswith("flush_") and resident_bytes(p) == 0]
        b0 = _device_bytes()
        for p in gone:
            with open(p, "rb") as fh:
                while fh.read(4 * 2 ** 20):
                    pass
        b1 = _device_bytes()
        want = len(gone) * mb
        from_device = None if b0 is None or b1 is None else (b1 - b0) // 2 ** 20
    finally:
        shutil.rmtree(d, ignore_errors=True)
    f_first, f_out, f_slow = routes["flush"]
    p_first, p_out, p_slow = routes["fsync"]
    ok = f_out == n and (from_device is None or from_device >= want // 2)
    said = lambda first, out, slow: (f"{first}/{n} files out at the first call" + ("" if first == n else       # noqa: E731
                                     (f", the rest within {slow:.1f} s" if out == n else f", {n - out}+ STILL RESIDENT after {slow:.0f} s")))
    return ok, (f"PAGECACHE SELFTEST {'OK' if ok else 'FAILED'} on {root}: the evictor's flush -- {said(f_first, f_out, f_slow)}; "
                f"fsync alone -- {said(p_first, p_out, p_slow)}; read back: the device gave "
                + ("n/a" if from_device is None else f"{from_device} of {want} MiB"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root")
    ap.add_argument("--period", type=float, default=1.0)
    ap.add_argument("--settle", type=float, default=1.5, help="seconds a file must be unchanged before it is evicted")
    ap.add_argument("--within", type=float, default=GONE_WITHIN, help="--once: seconds of passes before a resident file is called stuck")
    ap.add_argument("--log", default=None)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    root = os.path.realpath(a.root)
    if not os.path.isdir(root) or root in ("/", os.path.realpath(os.path.expanduser("~"))):
        print(f"refusing: {a.root!r} is not a directory of its own", file=sys.stderr); return 2
    if a.verify:
        total, res = verify(root)
        print(f"PAGECACHE {root}: {res / 2**30:.2f} GiB resident of {total / 2**30:.2f} GiB ({(100.0 * res / total) if total else 0:.0f} %)")
        return 0
    if a.selftest:
        ok, line = selftest(root)
        print(line)
        return 0 if ok else 1
    out = open(a.log, "a", buffering=1) if a.log else sys.stdout
    seen, tot_files, tot_bytes = {}, 0, 0
    print(f"PAGECACHE EVICTOR ACTIVE on {root} (period {a.period}s, settle {a.settle}s): fsync + msync on a shared mapping + POSIX_FADV_DONTNEED per settled file", file=out, flush=True)
    line = lambda done, skipped, nbytes, stuck, extra="": (                                                    # noqa: E731
        f"{time.strftime('%H:%M:%S')} evicted={done} waiting={skipped} stuck={stuck} bytes={nbytes} total_files={tot_files} total_gib={tot_bytes / 2**30:.2f}{extra}")
    if a.once:
        t0, passes, n_done, n_bytes = time.time(), 0, 0, 0
        while True:
            stats = {}
            done, skipped, nbytes = one_pass(root, seen, a.settle, stats=stats)
            passes += 1; n_done += done; n_bytes += nbytes; tot_files += done; tot_bytes += nbytes
            if not stats.get("stuck") or time.time() - t0 >= a.within:
                break
            time.sleep(RETRY)
        print(line(n_done, skipped, n_bytes, stats.get("stuck", 0), f" passes={passes}"), file=out, flush=True)
        return 3 if stats.get("stuck") else 0
    while True:
        stats = {}
        done, skipped, nbytes = one_pass(root, seen, a.settle, stats=stats)
        tot_files += done; tot_bytes += nbytes
        if done or stats.get("stuck"):
            print(line(done, skipped, nbytes, stats.get("stuck", 0)), file=out, flush=True)
        time.sleep(a.period)


if __name__ == "__main__":
    sys.exit(main())
