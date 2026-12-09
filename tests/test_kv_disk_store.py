"""experiments/network_tier/kv_disk_store.py: kv_server.py's chunks on a drive instead of in RAM (--disk-dir), 12-09.

In-process, with any Python (the store is standard library only): objects of awkward sizes byte-exact in every page-cache mode
(O_DIRECT, dropped pages, buffered), the LRU cap by bytes with the files really unlinked, CLEAR emptying the directory, the
refusal of a directory this server did not make, reads that reach the device (the process's own read_bytes in /proc), a slow
read not holding up other requests, many threads with no cross-talk. Then a real server process on localhost (needs
.venv_lmcache): the same protocol checks as tests/test_network_tier_kv_server.py runs against the memory store -- LMCache's raw
protocol and LMCache's own lm:// client -- several connections at once, the control port's new fields, the refusal at start,
and the memory store's STATS unchanged. Temporary directories only.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NET = os.path.join(REPO, "experiments", "network_tier")
sys.path.insert(0, NET); sys.path.insert(0, os.path.join(REPO, "tests"))
import kv_disk_store as DS  # noqa: E402
import kv_server_ctl as CTL  # noqa: E402
import test_network_tier_kv_server as KV  # noqa: E402

LM, HAVE_LM, ENV = KV.LM, KV.HAVE_LM, KV.ENV
SERVER = os.path.join(NET, "kv_server.py")
THROUGHPUT = os.path.join(NET, "kv_server_throughput.py")
MB = 1 << 20
SIZES = (0, 1, 4095, 4096, 4097, 16 * MB + 3)
MEMORY_STATS = {"puts", "bytes_in", "gets", "get_hits", "get_misses", "bytes_out", "exists", "exist_hits", "exist_misses", "health",
                "evictions", "evicted_bytes", "clears", "too_big", "keys", "bytes", "cap_bytes", "ok", "uptime_s"}
DISK_STATS = {"store", "disk_dir", "files", "disk_bytes", "bypass", "bypass_note", "io_threads", "read_count", "read_bytes",
              "read_seconds", "write_count", "write_bytes", "write_seconds", "slowest_read_ms", "slowest_write_ms", "read_errors",
              "write_errors", "drop_pending", "drop_pending_bytes", "last_error"}


def blob(tag, n):
    """n bytes that depend on tag and on the position (so a shifted or foreign object never compares equal)."""
    unit = (f"<{tag}>".encode() + bytes(range(256))) * 3
    return (unit * (n // len(unit) + 1))[:n]


def meta(key, n):
    return types.SimpleNamespace(key=key, length=n, fmt=1, dtype="bf16", shape=(n,))


def fetch(store, key, buf=None):
    """What a GET returns: the object's bytes, or None on a miss."""
    e = store.get(key)
    if e is None:
        return None
    own = buf or DS.ReadBuffer()
    try:
        v = store.read(key, e, own)
        return None if v is None else bytes(v)
    finally:
        if buf is None:
            own.close()


def settle(store, seconds=60):
    """Wait until every written object has been written out and its pages dropped."""
    t0 = time.time()
    while store.stats()["drop_pending"] and time.time() - t0 < seconds:
        time.sleep(0.02)
    return store.stats()["drop_pending"] == 0


def own_read_bytes():
    with open("/proc/self/io") as fh:
        return int([x for x in fh if x.startswith("read_bytes:")][0].split()[1])


class TmpDirs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="kv_disk_store_test_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.stores = []

    def store(self, name="s", cap=64 * MB, **kw):
        s = DS.DiskStore(os.path.join(self.tmp, name), cap, **kw)
        self.addCleanup(os.close, s.marker_fd)
        return s

    def data_files(self, s):
        return sorted(os.path.join(r, f) for r, _, fs in os.walk(s.dir) for f in fs if f != DS.MARKER)


class AwkwardSizesByteExact(TmpDirs):
    def round_trip(self, s):
        buf = DS.ReadBuffer()                      # one buffer for all, as one connection has: it grows and shrinking views are safe
        for n in SIZES:
            s.put(meta(f"k{n}", n), bytearray(blob(n, n)))
        for n in SIZES + tuple(reversed(SIZES)):
            got = fetch(s, f"k{n}", buf)
            self.assertIsNotNone(got, n)
            self.assertEqual(len(got), n)
            self.assertTrue(got == blob(n, n), f"object of {n} bytes differs")
            self.assertEqual(os.path.getsize(s.d[f"k{n}"].path), n)
        buf.close()
        st = s.stats()
        self.assertEqual((st["read_errors"], st["write_errors"], st["get_misses"]), (0, 0, 0), st)
        self.assertEqual(st["read_bytes"], 2 * sum(SIZES)); self.assertEqual(st["write_bytes"], sum(SIZES))

    def test_o_direct(self):
        s = self.store(cap=64 * MB)
        if s.bypass != "o_direct":
            self.skipTest(f"no O_DIRECT in {self.tmp}: {s.bypass_note}")
        self.assertTrue(s.read_flags & os.O_DIRECT)
        self.round_trip(s)

    def test_dropped_pages_when_o_direct_is_not_used(self):
        s = self.store(cap=64 * MB, o_direct=False)
        self.assertEqual(s.bypass, "fadvise"); self.assertIn("--no-o-direct", s.bypass_note)
        self.assertFalse(s.read_flags & os.O_DIRECT)
        self.round_trip(s)
        self.assertTrue(settle(s))
        self.assertEqual(s.stats()["drop_errors"], 0)

    def test_page_cache_mode(self):
        s = self.store(cap=64 * MB, page_cache=True)
        self.assertEqual(s.bypass, "off")
        self.round_trip(s)
        self.assertEqual(s.stats()["dropped_files"], 0)

    @unittest.skipUnless(os.path.isdir("/dev/shm") and DS.fs_type("/dev/shm") in DS.MEMORY_FS, "no tmpfs at /dev/shm")
    def test_on_tmpfs_it_falls_back_and_says_why(self):
        d = tempfile.mkdtemp(prefix="kv_disk_store_test_", dir="/dev/shm")
        self.addCleanup(shutil.rmtree, d, True)
        s = DS.DiskStore(os.path.join(d, "s"), 4 * MB)
        self.addCleanup(os.close, s.marker_fd)
        self.assertEqual(s.bypass, "fadvise")
        self.assertIn("tmpfs", s.bypass_note); self.assertIn("memory", s.bypass_note)
        for n in (1, 4097, MB + 3):
            s.put(meta(n, n), bytearray(blob(n, n)))
            self.assertTrue(fetch(s, n) == blob(n, n))

    def test_a_failing_o_direct_probe_falls_back_with_the_reason(self):
        d = os.path.join(self.tmp, "probe"); os.mkdir(d)
        real = os.open

        def no_direct(path, flags, *a, **k):
            if flags & os.O_DIRECT:
                raise OSError(22, "Invalid argument")
            return real(path, flags, *a, **k)

        DS.os.open = no_direct
        try:
            mode, note = DS.probe_bypass(d)
        finally:
            DS.os.open = real
        self.assertEqual(mode, "fadvise")
        self.assertIn("O_DIRECT does not work", note); self.assertIn("Invalid argument", note)
        self.assertEqual(os.listdir(d), [])            # the probe's file is gone


class ReadsComeFromTheDevice(TmpDirs):
    """The process's read_bytes (/proc/self/io) counts bytes fetched from the storage layer: a page-cache hit adds nothing."""
    N, SIZE = 8, 4 * MB

    def measure(self, **kw):
        s = self.store(cap=128 * MB, **kw)
        if DS.fs_type(s.dir) in DS.MEMORY_FS:
            self.skipTest("the temporary directory is on tmpfs: no device under it")
        for i in range(self.N):
            s.put(meta(i, self.SIZE), bytearray(blob(i, self.SIZE)))
        self.assertTrue(settle(s))
        r0 = own_read_bytes()
        for i in range(self.N):
            self.assertTrue(fetch(s, i) == blob(i, self.SIZE))
        return s, own_read_bytes() - r0

    def test_o_direct_reads_every_byte_from_the_device(self):
        s, read = self.measure()
        if s.bypass != "o_direct":
            self.skipTest(s.bypass_note)
        self.assertGreaterEqual(read, self.N * self.SIZE)

    def test_dropped_pages_make_the_next_read_a_device_read(self):
        s, read = self.measure(o_direct=False)
        self.assertEqual(s.stats()["dropped_files"], self.N)
        self.assertGreaterEqual(read, 0.9 * self.N * self.SIZE)
        r0 = own_read_bytes()                           # and again: the read itself left nothing behind
        for i in range(self.N):
            fetch(s, i)
        self.assertGreaterEqual(own_read_bytes() - r0, 0.9 * self.N * self.SIZE)

    def test_with_the_page_cache_the_same_reads_touch_no_device(self):
        """The contrast that makes the two tests above mean something: just-written objects are served from memory."""
        _s, read = self.measure(page_cache=True)
        self.assertLess(read, 0.1 * self.N * self.SIZE)


class LruCapByBytes(TmpDirs):
    def test_least_recently_used_files_are_unlinked(self):
        s = self.store(cap=int(2.5 * MB), page_cache=True)
        for i in range(3):
            s.put(meta(i, MB), bytearray(blob(i, MB)))
        self.assertFalse(s.contains(0)); self.assertTrue(s.contains(1)); self.assertTrue(s.contains(2))
        self.assertEqual(len(self.data_files(s)), 2)
        self.assertTrue(fetch(s, 1) == blob(1, MB))             # 1 is now the most recently used: 2 goes next
        s.put(meta(3, MB), bytearray(blob(3, MB)))
        self.assertTrue(s.contains(1)); self.assertFalse(s.contains(2)); self.assertIsNone(fetch(s, 2))
        files = self.data_files(s)
        self.assertEqual(sorted(files), sorted(e.path for e in s.d.values()))
        st = s.stats()
        self.assertEqual((st["evictions"], st["evicted_bytes"], st["files"], st["keys"]), (2, 2 * MB, 2, 2))
        self.assertEqual(st["disk_bytes"], 2 * MB); self.assertLessEqual(st["disk_bytes"], st["cap_bytes"])
        self.assertEqual(sum(os.path.getsize(f) for f in files), 2 * MB)

    def test_the_cap_counts_allocated_blocks(self):
        s = self.store(cap=3 * 4096, page_cache=True)
        for i in range(4):
            s.put(meta(i, 1), bytearray(b"x"))                  # one byte holds one 4 KiB block: only three fit
        st = s.stats()
        self.assertEqual((st["keys"], st["bytes"], st["disk_bytes"], st["evictions"]), (3, 3, 3 * 4096, 1))

    def test_a_second_put_of_a_key_replaces_its_file(self):
        s = self.store(cap=8 * MB, page_cache=True)
        s.put(meta("k", MB), bytearray(blob("old", MB)))
        first = s.d["k"].path
        s.put(meta("k", 2 * MB), bytearray(blob("new", 2 * MB)))
        self.assertTrue(fetch(s, "k") == blob("new", 2 * MB))
        self.assertFalse(os.path.exists(first)); self.assertEqual(len(self.data_files(s)), 1)
        st = s.stats()
        self.assertEqual((st["keys"], st["bytes"], st["disk_bytes"], st["evictions"]), (1, 2 * MB, 2 * MB, 0))

    def test_an_object_larger_than_the_cap_is_not_stored(self):
        s = self.store(cap=MB, page_cache=True)
        s.put(meta("small", 4096), bytearray(4096))
        s.put(meta("big", 2 * MB), bytearray(2 * MB))
        st = s.stats()
        self.assertEqual((st["too_big"], st["keys"], st["evictions"]), (1, 1, 0))
        self.assertEqual(len(self.data_files(s)), 1)

    def test_files_fan_out_under_hashed_names(self):
        s = self.store(cap=8 * MB, page_cache=True)
        for i in range(300):
            s.put(meta(f"some/key with spaces@{i}", 10), bytearray(10))
        dirs = {os.path.basename(os.path.dirname(f)) for f in self.data_files(s)}
        self.assertGreater(len(dirs), 100)                      # 300 keys over 256 directories
        self.assertTrue(all(len(d) == 2 and int(d, 16) < 256 for d in dirs))
        self.assertEqual(len([x for x in os.listdir(s.dir) if x != DS.MARKER]), DS.FANOUT)
        self.assertFalse(any("key" in os.path.basename(f) for f in self.data_files(s)))

    def test_a_file_evicted_between_the_index_and_the_open_is_a_miss(self):
        s = self.store(cap=8 * MB, page_cache=True)
        s.put(meta("k", MB), bytearray(MB))
        e = s.get("k")
        os.unlink(e.path)
        buf = DS.ReadBuffer()
        self.assertIsNone(s.read("k", e, buf)); buf.close()
        st = s.stats()
        self.assertEqual((st["get_gone"], st["get_hits"], st["get_misses"], st["bytes_out"], st["read_errors"]), (1, 0, 1, 0, 0))


class ClearAndTheDirectoryGuard(TmpDirs):
    def test_clear_empties_the_directory(self):
        s = self.store(cap=64 * MB)
        for i in range(40):
            s.put(meta(i, 100_000), bytearray(blob(i, 100_000)))
        self.assertEqual(len(self.data_files(s)), 40)
        self.assertEqual(s.clear(), 40)
        self.assertEqual(self.data_files(s), [])
        self.assertTrue(os.path.isfile(os.path.join(s.dir, DS.MARKER)))
        st = s.stats()
        self.assertEqual((st["keys"], st["bytes"], st["disk_bytes"], st["files"], st["clears"]), (0, 0, 0, 0, 1))
        s.put(meta("after", 5000), bytearray(blob("after", 5000)))     # and it works again
        self.assertTrue(fetch(s, "after") == blob("after", 5000))
        self.assertTrue(settle(s)); self.assertEqual(s.stats()["drop_errors"], 0)

    def test_an_object_being_written_during_a_clear_is_discarded(self):
        s = self.store(cap=64 * MB, page_cache=True)
        path, once = s._path, []

        def clear_then_path(key, seq):                          # the moment between the reservation and the write
            if not once:
                once.append(s.clear())
            return path(key, seq)

        s._path = clear_then_path
        s.put(meta("k", MB), bytearray(MB))
        st = s.stats()
        self.assertEqual((st["put_cleared"], st["keys"], st["disk_bytes"], st["writing_bytes"]), (1, 0, 0, 0))
        self.assertEqual(self.data_files(s), [])
        s.put(meta("k", MB), bytearray(MB))
        self.assertEqual(s.stats()["keys"], 1)

    def test_a_foreign_directory_that_is_not_empty_is_refused_and_untouched(self):
        d = os.path.join(self.tmp, "someones_data"); os.makedirs(os.path.join(d, "sub"))
        for rel in ("thesis.txt", os.path.join("sub", "results.json")):
            with open(os.path.join(d, rel), "w") as fh:
                fh.write("precious")
        with self.assertRaises(DS.StoreDirRefused) as cm:
            DS.DiskStore(d, MB)
        self.assertIn("not empty", str(cm.exception)); self.assertIn(DS.MARKER, str(cm.exception))
        self.assertEqual(sorted(os.listdir(d)), ["sub", "thesis.txt"])
        with open(os.path.join(d, "sub", "results.json")) as fh:
            self.assertEqual(fh.read(), "precious")

    def test_its_own_directory_is_emptied_at_start(self):
        s = self.store("own", cap=8 * MB)
        s.put(meta("k", MB), bytearray(MB))
        with open(os.path.join(s.dir, "00", "residue"), "w") as fh:
            fh.write("left by a killed server")
        os.makedirs(os.path.join(s.dir, "odd", "deeper"))
        os.symlink(self.tmp, os.path.join(s.dir, "odd", "link"))            # a link is removed, never followed
        os.close(s.marker_fd); s.marker_fd = os.open(os.devnull, os.O_RDONLY)   # "the server died": its lock is gone
        s2 = self.store("own", cap=8 * MB)
        self.assertEqual(self.data_files(s2), [])
        self.assertEqual(sorted(x for x in os.listdir(s2.dir) if x != DS.MARKER), [f"{i:02x}" for i in range(256)])
        self.assertTrue(os.path.isdir(self.tmp))

    def test_two_servers_cannot_share_a_directory(self):
        s = self.store("shared", cap=8 * MB)
        s.put(meta("k", MB), bytearray(MB))
        with self.assertRaises(DS.StoreDirRefused) as cm:
            DS.DiskStore(s.dir, 8 * MB)
        self.assertIn("in use", str(cm.exception))
        self.assertEqual(len(self.data_files(s)), 1)            # the refused start deleted nothing

    def test_a_cap_above_the_free_space_is_refused(self):
        with self.assertRaises(DS.StoreDirRefused) as cm:
            DS.DiskStore(os.path.join(self.tmp, "huge"), 10 ** 18)
        self.assertIn("free space", str(cm.exception))

    def test_the_clear_walks_the_directory_and_checks_it(self):
        with open(os.path.join(NET, "kv_disk_store.py")) as fh:
            text = fh.read()
        code = text.split('"""', 2)[2]
        for banned in ("shutil", "subprocess", "os.system", "glob"):
            self.assertNotIn(banned, code)
        self.assertIn("os.walk(path, topdown=False)", code); self.assertIn("is not empty after the clear", code)
        for mod in ("torch", "lmcache"):
            self.assertNotIn(f"import {mod}", text)


class ManyConnectionsAtOnce(TmpDirs):
    def test_a_slow_read_does_not_hold_up_other_requests(self):
        """File I/O runs outside the store's lock: while one GET's read takes 0.6 s, EXIST, a small PUT and a GET finish at once."""
        s = self.store(cap=64 * MB, page_cache=True)
        s.put(meta("big", 4 * MB), bytearray(blob("big", 4 * MB)))
        s.put(meta("small", 4096), bytearray(blob("small", 4096)))
        real, started, done = os.preadv, threading.Event(), {}

        def slow_preadv(fd, bufs, off):
            if len(bufs[0]) >= 4 * MB:
                started.set(); time.sleep(0.6)
            return real(fd, bufs, off)

        DS.os.preadv = slow_preadv
        try:
            t = threading.Thread(target=lambda: done.setdefault("big", fetch(s, "big")))
            t.start()
            self.assertTrue(started.wait(10))
            t0 = time.perf_counter()
            for _ in range(200):
                self.assertTrue(s.contains("small"))
            s.put(meta("other", 4096), bytearray(blob("other", 4096)))
            self.assertTrue(fetch(s, "small") == blob("small", 4096))
            quick = time.perf_counter() - t0
            self.assertTrue(t.is_alive(), "the slow read ended before the other requests were timed")
            t.join(20)
        finally:
            DS.os.preadv = real
        self.assertLess(quick, 0.3)
        self.assertTrue(done["big"] == blob("big", 4 * MB))
        self.assertGreaterEqual(s.stats()["slowest_read_ms"], 600)
        self.assertEqual(s.stats()["slowest_read_ms"], 0.0)     # "since the previous STATS"

    def test_io_threads_bounds_the_reads_in_flight(self):
        s = self.store(cap=64 * MB, page_cache=True, io_threads=2)
        for i in range(6):
            s.put(meta(i, 8192), bytearray(blob(i, 8192)))
        real, lock, state = os.preadv, threading.Lock(), {"now": 0, "peak": 0}

        def counted(fd, bufs, off):
            with lock:
                state["now"] += 1; state["peak"] = max(state["peak"], state["now"])
            time.sleep(0.05)
            with lock:
                state["now"] -= 1
            return real(fd, bufs, off)

        DS.os.preadv = counted
        try:
            ts = [threading.Thread(target=fetch, args=(s, i)) for i in range(6)]
            [t.start() for t in ts]; [t.join(20) for t in ts]
        finally:
            DS.os.preadv = real
        self.assertEqual(state["peak"], 2)
        self.assertEqual(s.stats()["read_count"], 6)

    def test_threads_putting_and_getting_under_eviction_never_see_anothers_bytes(self):
        size, per, threads = 64 * 1024, 40, 6
        s = self.store(cap=30 * size)                           # 240 objects through room for 30: evictions throughout
        bad, hits = [], [0]

        def worker(w):
            buf = DS.ReadBuffer()
            for r in range(3):
                for i in range(per):
                    key = f"w{w}/k{i}"
                    s.put(meta(key, size), bytearray(blob(f"{key}/{r}", size)))
                    for k, tag in ((key, f"{key}/{r}"), (f"w{w}/k{(i * 7) % per}", None)):
                        got = fetch(s, k, buf)
                        if got is None:
                            continue
                        hits[0] += 1
                        if not any(got == blob(f"{k}/{rr}", size) for rr in ((r,) if tag else range(3))):
                            bad.append(k)
                    s.contains(key)
            buf.close()

        ts = [threading.Thread(target=worker, args=(w,)) for w in range(threads)]
        [t.start() for t in ts]; [t.join(120) for t in ts]
        self.assertEqual(bad, [])
        self.assertGreater(hits[0], threads * per)
        self.assertTrue(settle(s))
        st = s.stats()
        self.assertEqual((st["read_errors"], st["write_errors"], st["drop_errors"], st["writing_bytes"]), (0, 0, 0, 0), st)
        self.assertGreater(st["evictions"], 100)
        self.assertLessEqual(st["disk_bytes"], st["cap_bytes"])
        files = self.data_files(s)
        self.assertEqual(sorted(files), sorted(e.path for e in s.d.values()))
        self.assertEqual(sum(os.path.getsize(f) for f in files), st["bytes"])


# ---- a real server process ---------------------------------------------------------------------------------------------------
CONCURRENT = r'''
import json, socket, sys, threading, time
import torch
from lmcache.utils import CacheEngineKey
from lmcache.v1.memory_management import MemoryFormat
from lmcache.v1.protocol import ClientCommand, ClientMetaMessage, ServerMetaMessage, ServerReturnCode

port = int(sys.argv[1]); MB = 1 << 20; SIZE = 8 * MB + 3; CONNS, OBJS, ROUNDS = 4, 4, 3
EMPTY = torch.Size([0, 0, 0, 0]); out = {"bad": [], "gets": 0, "exist_ms": [], "exist_wrong": 0}
lock = threading.Lock(); running = threading.Event(); running.set()

def conn():
    s = socket.create_connection(("127.0.0.1", port)); s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); return s
def recv_all(s, n):
    b = bytearray(n); v = memoryview(b); got = 0
    while got < n:
        k = s.recv_into(v[got:], n - got)
        if not k: raise EOFError
        got += k
    return b
def key(c, i): return CacheEngineKey("disktest", 2, c, i, torch.bfloat16)
def blob(c, i): return (bytes([c * 16 + i]) + bytes(range(251))) * (SIZE // 252 + 1)
def ask(s, cmd, k):
    s.sendall(ClientMetaMessage(cmd, k, 0, MemoryFormat(1), torch.float16, EMPTY).serialize())
    return ServerMetaMessage.deserialize(bytes(recv_all(s, ServerMetaMessage.packlength())))

def worker(c):
    s = conn(); mine = {i: blob(c, i)[:SIZE] for i in range(OBJS)}
    for r in range(ROUNDS):
        for i in range(OBJS):                   # PUT has no reply: the GET right behind it on this connection must see it
            s.sendall(ClientMetaMessage(ClientCommand.PUT, key(c, i), SIZE, MemoryFormat(1), torch.bfloat16, torch.Size([SIZE])).serialize())
            s.sendall(mine[i])
            for j in (i, (i * 3 + r) % (i + 1)):
                m = ask(s, ClientCommand.GET, key(c, j))
                ok = m.code == ServerReturnCode.SUCCESS and m.length == SIZE and recv_all(s, m.length) == mine[j]
                with lock:
                    out["gets"] += 1
                    if not ok: out["bad"].append([c, j, int(m.code)])
    s.close()

def prober():
    s = conn(); n = 0
    while running.is_set():
        t = time.perf_counter()
        hit = ask(s, ClientCommand.EXIST, key(9, 9)).code == ServerReturnCode.SUCCESS      # never stored
        ok = ask(s, ClientCommand.HEALTH, key(9, 9)).code == ServerReturnCode.SUCCESS
        out["exist_ms"].append((time.perf_counter() - t) * 500)                            # two requests: ms per request
        if hit or not ok: out["exist_wrong"] += 1
        time.sleep(0.002)
    s.close()

p = threading.Thread(target=prober); p.start()
ts = [threading.Thread(target=worker, args=(c,)) for c in range(CONNS)]
t0 = time.perf_counter(); [t.start() for t in ts]; [t.join() for t in ts]; wall = time.perf_counter() - t0
running.clear(); p.join()
ms = sorted(out["exist_ms"])
print("RESULT " + json.dumps({"bad": out["bad"][:5], "gets": out["gets"], "exist_wrong": out["exist_wrong"], "probes": len(ms),
      "exist_median_ms": ms[len(ms) // 2], "exist_max_ms": ms[-1], "wall_s": wall, "get_ms": wall * 1e3 / out["gets"]}))
'''


def start_server(*args):
    port = KV.free_pair()
    proc = subprocess.Popen([LM, SERVER, "--host", "127.0.0.1", "--port", str(port), *args], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, env=ENV)
    for _ in range(300):
        if proc.poll() is not None:
            break
        try:
            if CTL.call("ping", "127.0.0.1", port + 1).get("ok"):
                break
        except (OSError, ValueError):
            pass
        time.sleep(0.2)
    return port, proc


def stop_server(proc):
    proc.kill(); proc.wait(timeout=10)
    out = proc.stdout.read() if proc.stdout else ""
    if proc.stdout:
        proc.stdout.close()
    return out


def run_lm(script, port, timeout=300):
    r = subprocess.run([LM, "-c", script, str(port)], capture_output=True, text=True, timeout=timeout, env=ENV)
    line = [x for x in r.stdout.splitlines() if x.startswith("RESULT ")]
    return json.loads(line[-1][7:]) if line else {"_error": (r.stdout + r.stderr)[-2000:]}


def files_under(d):
    return [os.path.join(r, f) for r, _, fs in os.walk(d) for f in fs if f != DS.MARKER]


@unittest.skipUnless(HAVE_LM, "needs .venv_lmcache (LMCache's protocol module)")
class LMCachesProtocolOnTheDiskStore(unittest.TestCase):
    """tests/test_network_tier_kv_server.py's own client script (raw protocol, LRU, LMCache's lm:// connector), cap 2.5 MiB,
    against a server whose chunks are files."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="kv_disk_store_test_")
        cls.dir = os.path.join(cls.tmp, "store")
        cls.port, cls.proc = start_server("--disk-dir", cls.dir, "--disk-cap-gb", str(2.5 * MB / 1e9))
        cls.res = run_lm(KV.CHECK, cls.port, 180)
        cls.files_after_check = len(files_under(cls.dir))
        cls.stats = CTL.call("stats", "127.0.0.1", cls.port + 1)

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.proc); shutil.rmtree(cls.tmp, True)

    def test_every_check_of_the_memory_stores_test_holds(self):
        self.assertNotIn("_error", self.res, self.res)
        for k in ("health", "exist2", "get2_ok", "get0_fail", "exist0_evicted", "lru_kept2", "lru_evicted1", "conn_exists",
                  "conn_get_same", "conn_missing_none"):
            self.assertTrue(self.res.get(k), (k, self.res))

    def test_the_evicted_chunks_files_are_gone(self):
        st = self.stats                       # chunks 2 and 3 (1 MiB each) and the connector's (0.5 MiB) are what the cap holds
        self.assertEqual((st["keys"], st["files"], self.files_after_check), (3, 3, 3), st)
        self.assertEqual(st["evictions"], 2); self.assertEqual(st["disk_bytes"], int(2.5 * MB))
        self.assertLessEqual(st["disk_bytes"], st["cap_bytes"])

    def test_stats_carry_the_drives_counters_and_the_mode(self):
        st = self.stats
        self.assertTrue(MEMORY_STATS <= set(st), MEMORY_STATS - set(st))
        self.assertTrue(DISK_STATS <= set(st), DISK_STATS - set(st))
        self.assertEqual(st["store"], "disk"); self.assertEqual(st["disk_dir"], self.dir)
        self.assertIn(st["bypass"], ("o_direct", "fadvise")); self.assertTrue(st["bypass_note"])
        if DS.fs_type(self.dir) not in DS.MEMORY_FS and hasattr(os, "O_DIRECT"):
            self.assertEqual(st["bypass"], "o_direct", st["bypass_note"])
        self.assertEqual((st["read_errors"], st["write_errors"]), (0, 0), st["last_error"])
        self.assertGreaterEqual(st["read_count"], 2); self.assertGreaterEqual(st["read_bytes"], MB + MB // 2)
        self.assertEqual(st["write_count"], 5); self.assertEqual(st["write_bytes"], 4 * MB + MB // 2)
        self.assertGreater(st["read_seconds"], 0); self.assertGreater(st["write_seconds"], 0)

    def test_zz_clear_empties_the_directory(self):
        rc, cl = KV.ctl("clear", self.port)
        self.assertEqual(rc, 0, cl); self.assertEqual(cl["cleared_keys"], 3)
        self.assertEqual(files_under(self.dir), [])
        st = CTL.call("stats", "127.0.0.1", self.port + 1)
        self.assertEqual((st["keys"], st["bytes"], st["disk_bytes"], st["files"], st["clears"]), (0, 0, 0, 0, 1))


@unittest.skipUnless(HAVE_LM, "needs .venv_lmcache (LMCache's protocol module)")
class SeveralConnectionsToARealServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="kv_disk_store_test_")
        cls.dir = os.path.join(cls.tmp, "store")
        cls.port, cls.proc = start_server("--disk-dir", cls.dir, "--disk-cap-gb", "0.5", "--io-threads", "3")
        cls.res = run_lm(CONCURRENT, cls.port)
        cls.stats = CTL.call("stats", "127.0.0.1", cls.port + 1)

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.proc); shutil.rmtree(cls.tmp, True)

    def test_no_cross_talk_and_a_get_sees_the_put_before_it(self):
        self.assertNotIn("_error", self.res, self.res)
        self.assertEqual(self.res["bad"], [], self.res); self.assertEqual(self.res["gets"], 4 * 4 * 3 * 2)
        st = self.stats
        self.assertEqual((st["get_misses"], st["read_errors"], st["write_errors"], st["io_threads"]), (0, 0, 0, 3), st)
        self.assertEqual((st["keys"], len(files_under(self.dir))), (16, 16))

    def test_exist_and_health_stay_quick_while_large_gets_run(self):
        r = self.res
        self.assertNotIn("_error", r, r)
        self.assertEqual(r["exist_wrong"], 0); self.assertGreater(r["probes"], 20, r)
        self.assertLess(r["exist_median_ms"], 50, r)

    def test_rates_and_the_throughput_tool(self):
        r = subprocess.run([LM, THROUGHPUT, "--host", "127.0.0.1", "--port", str(self.port), "--mb", "0.25", "--objects", "6",
                            "--clients", "2"], capture_output=True, text=True, timeout=180, env=ENV)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-1500:])
        out = json.loads([x for x in r.stdout.splitlines() if x.startswith("{")][-1])
        self.assertEqual((out["put"]["bad"], out["get"]["bad"], out["store"]), (0, 0, "disk"), out)
        self.assertGreater(out["get"]["mb_s"], 0); self.assertIsNotNone(out["write_out_settled_s"])
        r = subprocess.run([sys.executable, os.path.join(NET, "kv_server_ctl.py"), "rates", "--host", "127.0.0.1", "--port",
                            str(self.port + 1), "--interval", "0.2"], capture_output=True, text=True, timeout=60, env=ENV)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rates = json.loads(r.stdout)
        for k in ("get_mb_s", "put_mb_s", "disk_read_mb_s", "disk_write_mb_s", "slowest_read_ms", "slowest_write_ms", "bypass",
                  "disk_bytes", "files", "drop_pending_bytes", "read_errors", "write_errors"):
            self.assertIn(k, rates)


@unittest.skipUnless(HAVE_LM, "needs .venv_lmcache (LMCache's protocol module)")
class TheServersCommandLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="kv_disk_store_test_")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_a_foreign_directory_stops_the_server_before_it_listens(self):
        with open(os.path.join(self.tmp, "notes.txt"), "w") as fh:
            fh.write("precious")
        port = KV.free_pair()
        r = subprocess.run([LM, SERVER, "--host", "127.0.0.1", "--port", str(port), "--disk-dir", self.tmp, "--disk-cap-gb", "1"],
                           capture_output=True, text=True, timeout=120, env=ENV)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("REFUSED", r.stderr); self.assertIn("kv_server refused", r.stdout); self.assertIn("not empty", r.stdout)
        self.assertEqual(os.listdir(self.tmp), ["notes.txt"])

    def test_the_disk_options_need_a_directory_and_a_cap(self):
        for args in (["--disk-dir", os.path.join(self.tmp, "s")], ["--disk-cap-gb", "1"], ["--page-cache"], ["--no-o-direct"]):
            r = subprocess.run([LM, SERVER, "--port", str(KV.free_pair()), *args], capture_output=True, text=True, timeout=120, env=ENV)
            self.assertEqual(r.returncode, 2, (args, r.stdout + r.stderr))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "s")))

    def test_without_a_disk_directory_stats_are_what_they_were(self):
        port, proc = start_server("--cap-gb", "0.01")
        try:
            st = CTL.call("stats", "127.0.0.1", port + 1)
        finally:
            up = stop_server(proc)
        self.assertEqual(set(st), MEMORY_STATS)
        first = json.loads([x for x in up.splitlines() if x.startswith("{")][0])
        self.assertEqual(set(first), {"event", "host", "port", "ctl_port", "cap_bytes", "t"})

    def test_page_cache_and_no_o_direct_reach_the_store(self):
        for flag, mode in (("--page-cache", "off"), ("--no-o-direct", "fadvise")):
            port, proc = start_server("--disk-dir", os.path.join(self.tmp, mode), "--disk-cap-gb", "0.01", flag)
            try:
                st = CTL.call("stats", "127.0.0.1", port + 1)
            finally:
                stop_server(proc)
            self.assertEqual(st.get("bypass"), mode, st)


class TheControlClient(unittest.TestCase):
    def test_rates_from_two_stats(self):
        a = {"ok": True, "bytes_out": 0, "bytes_in": 0, "gets": 0, "puts": 0, "evictions": 0, "keys": 0, "bytes": 0}
        b = dict(a, bytes_out=500_000_000, bytes_in=250_000_000, gets=30, puts=15, keys=15, bytes=250_000_000)
        r = CTL.rates(a, b, 2.0)
        self.assertEqual((r["get_mb_s"], r["put_mb_s"], r["gets"], r["puts"]), (250.0, 125.0, 30, 15))
        self.assertNotIn("disk_read_mb_s", r)                    # the memory store has no drive
        disk = {"store": "disk", "read_seconds": 0.0, "write_seconds": 0.0, "read_bytes": 0, "write_bytes": 0, "read_errors": 0,
                "write_errors": 0, "slowest_read_ms": 0.0, "slowest_write_ms": 0.0, "disk_bytes": 0, "files": 0,
                "drop_pending_bytes": 0, "bypass": "o_direct"}
        r = CTL.rates(dict(a, **disk), dict(b, **dict(disk, read_bytes=400_000_000, read_seconds=0.5, write_bytes=200_000_000,
                                                      write_seconds=0.1, slowest_read_ms=31.0)), 2.0)
        self.assertEqual((r["disk_read_mb_s"], r["disk_write_mb_s"]), (200.0, 100.0))
        self.assertEqual((r["disk_read_mb_s_per_request"], r["disk_write_mb_s_per_request"], r["slowest_read_ms"]), (800.0, 2000.0, 31.0))
        self.assertFalse(CTL.rates({"ok": False}, b, 2.0)["ok"])

    def test_clear_waits_longer_than_the_other_commands(self):
        with open(os.path.join(NET, "kv_server_ctl.py")) as fh:
            text = fh.read()
        self.assertIn('a.timeout or (300.0 if a.cmd == "clear" else 5.0)', text)
        for mod in ("torch", "lmcache"):
            self.assertNotIn(f"import {mod}", text)


if __name__ == "__main__":
    unittest.main()
