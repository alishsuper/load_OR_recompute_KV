"""The disk-backed store of kv_server.py (--disk-dir): one file per chunk on a drive, the index in memory, reads from the device.

kv_server.py's own store keeps every chunk in RAM (45 GB in the runs so far). This one keeps the chunks on a drive behind the
cache server, so the remote cache can hold hundreds of GB; the server's memory then holds only the index (key -> file, size,
LRU position, the reply's metadata). Standard library only (no torch, no LMCache): the server hands it the protocol's key
object and metadata and it never looks inside them, so it is tested in-process with any Python.

THE DIRECTORY belongs to the server. It starts EMPTY and is emptied at start and on CLEAR, by walking it (never a shell glob:
`rm -rf dir/*` fails silently past ARG_MAX), and the clear verifies that nothing is left. So that a wrong path can never delete
someone's data, a directory that is not empty is accepted only if it carries the marker file `.rlkv_kv_server_store`; the marker is
also held under flock, so two servers cannot share one directory. A cap larger than the file system's free space is refused too.

THE FILES. sha1(key) names the file: `<2 hex>/<38 hex>.<sequence>` -- 256 subdirectories, so 400 GB of 16 MB chunks is ~100
files a directory and 1 MB chunks ~1,600. The sequence number makes every stored object its own, never rewritten file: a re-PUT
writes a new file and unlinks the old one, an eviction unlinks, and a GET that already holds the file open finishes on the bytes
it started with. No rename, no partial file ever visible through the index (a file enters the index after its last byte).

THE CAP (--disk-cap-gb) counts allocated bytes (sizes rounded up to 4 KiB). Space is RESERVED before a write: the least recently
used chunks are evicted (unlinked) until the new object fits beside everything resident and everything being written, so the
directory never exceeds the cap, not even for the length of a write. A GET or a re-PUT refreshes a chunk.

READS MUST COME FROM THE DEVICE. The host has > 100 GB of free RAM; Linux would keep every chunk it wrote in the page cache and
serve most GETs from memory, and the "drive behind the cache" would never be read. Three modes (STATS says which, `bypass`):
  * o_direct (the default): files are opened O_DIRECT for reading and read into a page-aligned buffer; the request is the size
    rounded up to 4 KiB and the kernel returns the true length at the end of the file, so the unaligned tail needs no second
    read. An O_DIRECT read of a chunk whose pages are still dirty first writes them out, then reads the device.
  * fadvise: where O_DIRECT cannot be opened (the probe at start says so and why), or with --no-o-direct: buffered reads,
    and the file's pages dropped (posix_fadvise DONTNEED) after every write-out and every read. On tmpfs this is chosen with a note:
    there the data lives in memory and no mode reaches a device.
  * off (--page-cache): plain buffered I/O, the page cache serves what it holds.
WRITES are buffered, with no fdatasync in the request path: a sync per object would hold stores to the drive's synchronous
rate, far below what LMCache's own disk tier (buffered writes) does, and a PUT has no reply that could wait for it anyway.
Instead, background threads (two) take each written object in turn, write it out (sync_file_range: the data only, no journal
commit and no device cache flush, unlike fdatasync), wait for that, and drop its pages from the page cache (DONTNEED drops only
clean pages, hence the wait). So written chunks do not pile up in host memory -- the engine runs on the same machine -- and, in
fadvise mode, a later GET is a device read. The write-out is NOT started from the request path either: on 12-09 that held PUTs
to the device's queue (sync_file_range blocks once the queue is full), and a PUT that blocks holds up the GETs behind it on
LMCache's one connection per worker. If the drive is slower than the stores arriving, the backlog (`drop_pending_bytes` in
STATS) grows in the page cache until the kernel's own dirty-page limit slows the writes down, as it does for any disk tier.

CONCURRENCY. kv_server.py runs one thread per connection, so requests on one connection are answered in order and a slow read on
one connection does not hold up another: file I/O happens outside the store's lock (held only for index updates), and the
system calls release the interpreter lock. --io-threads bounds how many connections read (and, separately, write) files at once.

COUNTERS for the caller (a drive guard reads them; no policy here): read / write count, bytes and seconds (seconds are summed
over threads: bytes over the wall-clock interval is the throughput, bytes over seconds the per-request rate; write seconds time
the buffered write, not the device), the slowest read and write since the previous STATS, errors, files, allocated bytes.
"""
import ctypes
import fcntl
import hashlib
import mmap
import os
import queue
import stat
import threading
import time
from collections import OrderedDict

MARKER = ".rlkv_kv_server_store"
MARKER_TEXT = "kv_server.py's disk store: everything else in this directory is deleted when the server starts and on CLEAR\n"
BLOCK = 4096          # O_DIRECT alignment: a multiple of every logical block size in use (512, 4096) and the page size
FANOUT = 256
DROPPERS = 2          # threads writing stored objects out and dropping their pages
MEMORY_FS = ("tmpfs", "ramfs")
SYNC_FILE_RANGE_WAIT_BEFORE, SYNC_FILE_RANGE_WRITE, SYNC_FILE_RANGE_WAIT_AFTER = 1, 2, 4
COUNTERS = ("puts", "bytes_in", "gets", "get_hits", "get_misses", "bytes_out", "exists", "exist_hits", "exist_misses", "health",
            "evictions", "evicted_bytes", "clears", "too_big", "put_no_room", "put_cleared", "read_count", "read_bytes",
            "write_count", "write_bytes", "read_errors", "write_errors", "get_gone", "dropped_files", "drop_errors")


class StoreDirRefused(Exception):
    """The directory cannot be used as the store (the message says why); nothing in it was touched."""


def round_up(n):
    return (n + BLOCK - 1) // BLOCK * BLOCK


def _sync_file_range():
    try:
        fn = ctypes.CDLL(None, use_errno=True).sync_file_range
    except (OSError, AttributeError):
        return None
    fn.argtypes = (ctypes.c_int, ctypes.c_int64, ctypes.c_int64, ctypes.c_uint); fn.restype = ctypes.c_int
    return fn


def fs_type(path):
    """The file system type of the mount holding path (from /proc/self/mountinfo), or '' if it cannot be told."""
    real, best, kind = os.path.realpath(path), -1, ""
    try:
        with open("/proc/self/mountinfo") as fh:
            for line in fh:
                left, _, right = line.partition(" - ")
                mnt = left.split()[4].replace("\\040", " ")
                if (real == mnt or real.startswith(mnt.rstrip("/") + "/")) and len(mnt) > best:
                    best, kind = len(mnt), right.split()[0]
    except (OSError, IndexError):
        return ""
    return kind


def claim_dir(path):
    """Make path the store's directory or raise StoreDirRefused; returns the marker's locked fd (kept open for the server's life).

    Accepted: a directory that does not exist yet, an empty one, or one carrying our marker. Nothing is deleted here."""
    try:
        os.makedirs(path, exist_ok=True)
        names = os.listdir(path)
    except OSError as e:
        raise StoreDirRefused(f"{path}: {e}") from e
    marker = os.path.join(path, MARKER)
    if names and MARKER not in names:
        raise StoreDirRefused(f"{path} is not empty ({len(names)} entries) and does not carry {MARKER}: this is not a directory "
                              f"this server made, and starting would delete what is in it. Give an empty or a new directory.")
    if MARKER in names and not stat.S_ISREG(os.lstat(marker).st_mode):
        raise StoreDirRefused(f"{marker} is not a regular file")
    try:
        fd = os.open(marker, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as e:
        raise StoreDirRefused(f"{marker}: {e}") from e
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        os.close(fd)
        raise StoreDirRefused(f"{path} is in use by another kv_server.py (its marker is locked)") from e
    os.ftruncate(fd, 0); os.pwrite(fd, MARKER_TEXT.encode(), 0)
    return fd


def empty_dir(path):
    """Delete everything under path except the marker, by walking it; raise OSError if anything is left. Returns files deleted."""
    n = 0
    for root, dirs, files in os.walk(path, topdown=False):
        for f in files:
            if root == path and f == MARKER:
                continue
            os.unlink(os.path.join(root, f)); n += 1
        for d in dirs:
            p = os.path.join(root, d)
            if os.path.islink(p):
                os.unlink(p)
            else:
                os.rmdir(p)
    left = [x for x in os.listdir(path) if x != MARKER]
    if left:
        raise OSError(f"{path} is not empty after the clear: {len(left)} entries left ({left[:3]})")
    return n


def probe_bypass(path, page_cache=False, o_direct=True):
    """(mode, note): how reads will avoid the page cache in this directory -- 'o_direct', 'fadvise' or 'off'."""
    if page_cache:
        return "off", "--page-cache: buffered I/O, the page cache serves what it holds"
    kind = fs_type(path)
    if kind in MEMORY_FS:
        return "fadvise", (f"{path} is on {kind}: file data lives in memory there, so no read reaches a device whatever the mode "
                           f"(O_DIRECT is not used; DONTNEED has no effect)")
    if not o_direct:
        return "fadvise", "--no-o-direct: buffered reads, pages dropped after every write-out and every read"
    if not hasattr(os, "O_DIRECT"):
        return "fadvise", "this platform has no O_DIRECT: buffered reads, pages dropped after every write-out and every read"
    p = os.path.join(path, f".probe.{os.getpid()}")
    try:
        with open(p, "wb") as fh:
            fh.write(b"x" * (BLOCK + 1))
        fd = os.open(p, os.O_RDONLY | os.O_DIRECT)
        try:
            buf = mmap.mmap(-1, 2 * BLOCK)
            try:
                got = os.preadv(fd, [buf], 0)
            finally:
                buf.close()
        finally:
            os.close(fd)
        if got != BLOCK + 1:
            raise OSError(f"an O_DIRECT read of {BLOCK + 1} bytes returned {got}")
    except OSError as e:
        return "fadvise", (f"O_DIRECT does not work on {path} ({kind or 'unknown file system'}: {e}): buffered reads, pages dropped "
                           f"after every write-out and every read")
    finally:
        try:
            os.unlink(p)
        except OSError:
            pass
    return "o_direct", f"reads are O_DIRECT in {BLOCK}-byte blocks ({kind or 'unknown file system'})"


class ReadBuffer:
    """One connection's page-aligned read buffer (an anonymous mapping), grown to the largest object the connection has read."""

    def __init__(self):
        self.m, self.size, self.base, self.out = None, 0, None, None

    def view(self, n):
        """A writable view of at least round_up(n) aligned bytes; the view handed out before it is released."""
        self.release()
        need = max(BLOCK, round_up(n))
        if need > self.size:
            if self.m is not None:
                self.m.close()
            self.m, self.size = mmap.mmap(-1, need), need
        self.base = memoryview(self.m)
        return self.base

    def keep(self, out):
        self.out = out
        return out

    def release(self):
        for v in (self.out, self.base):
            if v is not None:
                v.release()
        self.out = self.base = None

    def close(self):
        self.release()
        if self.m is not None:
            self.m.close()
        self.m, self.size = None, 0


class DiskEntry:
    __slots__ = ("path", "size", "alloc", "length", "fmt", "dtype", "shape")

    def __init__(self, path, size, alloc, length, fmt, dtype, shape):
        self.path, self.size, self.alloc, self.length, self.fmt, self.dtype, self.shape = path, size, alloc, length, fmt, dtype, shape


class DiskStore:
    """An LRU of chunk files bounded by allocated bytes; thread-safe; the same calls as kv_server.Store plus read()."""

    def __init__(self, path, cap_bytes, page_cache=False, o_direct=True, io_threads=8):
        self.dir = os.path.abspath(path)
        self.cap = int(cap_bytes)
        self.marker_fd = claim_dir(self.dir)
        try:
            empty_dir(self.dir)
            self._fan_out()
            vfs = os.statvfs(self.dir)
            free = vfs.f_bavail * vfs.f_frsize
            if self.cap > free:
                raise StoreDirRefused(f"the cap ({self.cap / 1e9:.1f} GB) is larger than the free space on {self.dir} "
                                      f"({free / 1e9:.1f} GB): the store would fill the file system before it evicts")
            self.bypass, self.bypass_note = probe_bypass(self.dir, page_cache, o_direct)
        except OSError as e:
            os.close(self.marker_fd)
            raise StoreDirRefused(f"{self.dir}: {e}") from e
        except StoreDirRefused:
            os.close(self.marker_fd)
            raise
        self.read_flags = os.O_RDONLY | (os.O_DIRECT if self.bypass == "o_direct" else 0)
        self.io_threads = max(1, int(io_threads))
        self.read_slots = threading.BoundedSemaphore(self.io_threads)
        self.write_slots = threading.BoundedSemaphore(self.io_threads)
        self.d = OrderedDict()
        self.bytes = self.alloc = self.reserved = 0     # data bytes resident; allocated bytes resident; allocated bytes being written
        self.gen = self.seq = 0                         # gen: one per CLEAR; seq: one per stored file, never reused
        self.lock = threading.Lock()
        self.c = {k: 0 for k in COUNTERS}
        self.cb = {"batch_exists": 0, "batch_keys": 0, "batch_hits": 0}     # T284: in STATS only once a batched query was served
        self.read_s = self.write_s = 0.0
        self.slow_read = self.slow_write = 0.0
        self.last_error = ""
        self.drop_pending = self.drop_pending_bytes = 0
        self.sync_range = _sync_file_range()
        self.dropq = queue.SimpleQueue()
        if self.bypass != "off":
            for i in range(DROPPERS):
                threading.Thread(target=self._dropper, daemon=True, name=f"kv-drop-{i}").start()

    # ---- the directory -------------------------------------------------------------------------------------------------------
    def _fan_out(self):
        for i in range(FANOUT):
            os.mkdir(os.path.join(self.dir, f"{i:02x}"), 0o700)

    def _path(self, key, seq):
        text = key.to_string() if hasattr(key, "to_string") else str(key)
        h = hashlib.sha1(text.encode()).hexdigest()
        return os.path.join(self.dir, h[:2], f"{h[2:]}.{seq}")

    @staticmethod
    def _unlink(paths):
        for p in paths:
            try:
                os.unlink(p)
            except OSError:
                pass

    # ---- PUT -----------------------------------------------------------------------------------------------------------------
    def put(self, meta, data):
        n = len(data); alloc = round_up(n); key = meta.key
        victims = []
        with self.lock:
            self.c["puts"] += 1; self.c["bytes_in"] += n
            if alloc > self.cap:
                self.c["too_big"] += 1
                return
            while self.alloc + self.reserved + alloc > self.cap and self.d:
                _, ev = self.d.popitem(last=False)
                self.alloc -= ev.alloc; self.bytes -= ev.size
                self.c["evictions"] += 1; self.c["evicted_bytes"] += ev.size
                victims.append(ev.path)
            fits = self.alloc + self.reserved + alloc <= self.cap     # False only if objects being written hold the whole cap
            if fits:
                self.reserved += alloc; self.seq += 1
                gen, seq = self.gen, self.seq
            else:
                self.c["put_no_room"] += 1
        self._unlink(victims)
        if not fits:
            return
        path, err = self._path(key, seq), None
        with self.write_slots:
            t0 = time.perf_counter()
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                try:
                    view, off = memoryview(data), 0
                    while off < n:
                        off += os.write(fd, view[off:])
                finally:
                    os.close(fd)
            except OSError as e:
                err = e
            dt = time.perf_counter() - t0
        old = None
        with self.lock:
            if gen != self.gen:                     # a CLEAR came while this object was being written: it is not stored
                self.c["put_cleared"] += 1
                stale = True
            else:
                stale = False
                self.reserved -= alloc
                if err is not None:
                    self.c["write_errors"] += 1; self.last_error = f"write {path}: {err}"
                else:
                    old = self.d.pop(key, None)
                    if old is not None:
                        self.alloc -= old.alloc; self.bytes -= old.size
                    self.d[key] = DiskEntry(path, n, alloc, meta.length, meta.fmt, meta.dtype, meta.shape)
                    self.alloc += alloc; self.bytes += n
                    self.c["write_count"] += 1; self.c["write_bytes"] += n; self.write_s += dt
                    self.slow_write = max(self.slow_write, dt)
                    if self.bypass != "off" and n:
                        self.drop_pending += 1; self.drop_pending_bytes += n
        if stale or err is not None:
            self._unlink([path])
            return
        if old is not None:
            self._unlink([old.path])
        if self.bypass != "off" and n:
            self.dropq.put((path, n, gen))

    def _dropper(self):
        """Wait for each written file's write-out, then drop its pages from the page cache (DONTNEED drops only clean pages)."""
        while True:
            path, n, gen = self.dropq.get()
            ok = True
            try:
                if gen == self.gen:                 # after a CLEAR the file is gone: nothing to write out
                    fd = os.open(path, os.O_RDONLY)
                    try:
                        if self.sync_range is not None:
                            if self.sync_range(fd, 0, 0, SYNC_FILE_RANGE_WAIT_BEFORE | SYNC_FILE_RANGE_WRITE | SYNC_FILE_RANGE_WAIT_AFTER):
                                raise OSError(ctypes.get_errno(), "sync_file_range")
                        else:
                            os.fdatasync(fd)
                        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                    finally:
                        os.close(fd)
            except FileNotFoundError:
                pass                                # evicted or replaced before its turn
            except OSError as e:
                ok = False
                with self.lock:
                    self.last_error = f"drop {path}: {e}"
            with self.lock:
                self.drop_pending -= 1; self.drop_pending_bytes -= n
                self.c["dropped_files" if ok else "drop_errors"] += 1

    # ---- GET / EXIST ---------------------------------------------------------------------------------------------------------
    def get(self, key):
        """The index entry (and the LRU refresh), as kv_server.Store.get; the bytes come from read()."""
        with self.lock:
            self.c["gets"] += 1
            e = self.d.get(key)
            if e is None:
                self.c["get_misses"] += 1
                return None
            self.d.move_to_end(key)
            self.c["get_hits"] += 1; self.c["bytes_out"] += e.length
            return e

    def read(self, key, e, buf):
        """The object's bytes from its file, in buf (a ReadBuffer): a view of e.size bytes, or None if the file cannot be read
        (the GET is then a miss: evicted between the index and the open, or an I/O error, which is counted and kept in STATS)."""
        n, got, err, gone = e.size, 0, None, False
        with self.read_slots:
            t0 = time.perf_counter()
            try:
                fd = os.open(e.path, self.read_flags)
                try:
                    view, span = buf.view(n), round_up(n)
                    while got < n:
                        k = os.preadv(fd, [view[got:span]], got)
                        if k <= 0:
                            break
                        got += k
                    if self.bypass == "fadvise":
                        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                finally:
                    os.close(fd)
            except FileNotFoundError:
                gone = True
            except OSError as x:
                err = x
            dt = time.perf_counter() - t0
        with self.lock:
            if not gone and err is None and got >= n:
                self.c["read_count"] += 1; self.c["read_bytes"] += n; self.read_s += dt
                self.slow_read = max(self.slow_read, dt)
                return buf.keep(view[:n])
            self.c["get_hits"] -= 1; self.c["bytes_out"] -= e.length; self.c["get_misses"] += 1
            if gone:
                self.c["get_gone"] += 1
            else:
                self.c["read_errors"] += 1; self.last_error = f"read {e.path}: {err or f'{got} of {n} bytes'}"
                if self.d.get(key) is e:            # an unreadable file leaves the index (and the cap's account)
                    del self.d[key]
                    self.alloc -= e.alloc; self.bytes -= e.size
        if not gone:
            self._unlink([e.path])
        return None

    def contains(self, key):
        with self.lock:
            self.c["exists"] += 1
            hit = key in self.d
            self.c["exist_hits" if hit else "exist_misses"] += 1
            return hit

    def contains_many(self, keys):
        """T284 (kv_server.py's batched existence query on the control port): which of the keys are in the index -- one lock,
        no LRU refresh, no file opened (as contains); counted apart from the EXISTs."""
        with self.lock:
            out = [k in self.d for k in keys]
            self.cb["batch_exists"] += 1; self.cb["batch_keys"] += len(out); self.cb["batch_hits"] += sum(out)
            return out

    # ---- CLEAR / STATS -------------------------------------------------------------------------------------------------------
    def clear(self):
        """Empty the index and the directory (walked, then checked empty); objects being written at this moment are discarded
        when their write ends. The lock is held throughout, so no new file is made while the directory is walked."""
        with self.lock:
            n = len(self.d)
            self.d.clear(); self.bytes = self.alloc = self.reserved = 0
            self.gen += 1; self.c["clears"] += 1
            try:
                empty_dir(self.dir)
                self._fan_out()
            except OSError as e:
                self.last_error = f"clear: {e}"
                raise
            return n

    def files_on_disk(self):
        """Count the chunk files by walking the directory (for checks; STATS reports the index's count)."""
        return sum(len(files) for root, _, files in os.walk(self.dir) if root != self.dir)

    def stats(self):
        with self.lock:
            out = dict(self.c, keys=len(self.d), bytes=self.bytes, cap_bytes=self.cap, store="disk", disk_dir=self.dir,
                       files=len(self.d), disk_bytes=self.alloc, writing_bytes=self.reserved, bypass=self.bypass,
                       bypass_note=self.bypass_note, io_threads=self.io_threads, read_seconds=round(self.read_s, 6),
                       write_seconds=round(self.write_s, 6), slowest_read_ms=round(self.slow_read * 1e3, 3),
                       slowest_write_ms=round(self.slow_write * 1e3, 3), drop_pending=self.drop_pending,
                       drop_pending_bytes=self.drop_pending_bytes, last_error=self.last_error)
            self.slow_read = self.slow_write = 0.0      # "since the previous STATS"
            if self.cb["batch_exists"]:                 # T284: unchanged for every run without a batched query
                out.update(self.cb)
            return out
