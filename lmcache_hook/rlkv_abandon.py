"""T273 (2026-11-26): stop a load from the SSD half-way when the drive turns out busy, and recompute the rest.

Why (T262 / T265's dives, ~/rlkv_ops/dive1126/phase_start_loads.py, load_rates.py): at the start of every SSD-busy phase decision 1
sends one or two loads from the SSD while its drive flag still reads quiet -- the request admitted as the writer starts is decided in
the last second before the flag (sampled every second) flips. That load then reads at 34-81 MB/s a worker for 5-7 s, and LMCache's
retrieve blocks the engine's step meanwhile, so every request in flight waits. That wait is the whole gap between the full system and
always recompute in the SSD-busy cells (Qwen3 +0.13 +- 0.17 s, its queue part +0.41 s).

What: while a multi-chunk load from the SSD is being read, every PIECE bytes the worker checks decision 1's two tests again, measured
on this load: (1) the load runs below the per-worker break-even rate RSTAR_MBPS (bytes a token / TP / p: past this, recomputing the
rest is cheaper), and (2) the drive itself reads busy -- the same test as decision 1's flag (rlkv_sched_rule.devq_step): read latency
over the load so far at or above LAT_MS with at least MIN_READS reads, or, with fewer reads, utilisation at or above UTIL. Both, after
T_MIN_S of reading: the load is ABANDONED -- the chunks not yet read come back empty, LMCache keeps the prefix that was read
(cache_engine._process_tokens_internal), the connector reports the rest as failed blocks, and vLLM recomputes them
(kv_load_failure_policy = "recompute", set by the runner). Test (1) alone would cut good loads when the CPU is busy (those run at
127-300 MB/s a worker on a quiet drive); test (2) alone would cut a fast load on a drive that is merely noisy. Neither happens to a
load on a quiet drive: over T262's 4,700 quiet and CPU-busy loads the drive's latency stayed far below LAT_MS.

Only loads of two or more chunks read through LocalDiskBackend.batched_get_blocking inside LMCacheEngine.retrieve are watched (the
single-chunk path, get_blocking, has no error handling in LMCache 0.5.4 and a single chunk is short). Preloads and stores are never
touched. Off (default): nothing is wrapped. Never raises into the host process except the one exception LMCache's reader catches.
"""
import os
import sys
import threading
import time

ABANDON = os.environ.get("RLKV_ABANDON", "0") == "1"
DEV = os.environ.get("RLKV_ABANDON_DEV", "") or os.environ.get("RLKV_SCHED_DEVQ_DEV", "")
LAT_MS = float(os.environ.get("RLKV_ABANDON_LAT_MS", "") or os.environ.get("RLKV_SCHED_DEVQ_LAT_MS", "") or 5.0)
UTIL = float(os.environ.get("RLKV_ABANDON_UTIL", "") or os.environ.get("RLKV_SCHED_DEVQ_UTIL", "") or 0.80)
MIN_READS = int(os.environ.get("RLKV_ABANDON_MIN_READS", "") or os.environ.get("RLKV_SCHED_DEVQ_MIN_READS", "") or 8)
RSTAR_MBPS = float(os.environ.get("RLKV_ABANDON_RSTAR_MBPS", "0") or 0)    # per worker; 0 = not set (install refuses)
T_MIN_S = float(os.environ.get("RLKV_ABANDON_T_MIN_S", "0.10") or 0.10)
CHECK_S = float(os.environ.get("RLKV_ABANDON_CHECK_S", "0.02") or 0.02)
PIECE = int(float(os.environ.get("RLKV_ABANDON_PIECE_MB", "2") or 2) * (1 << 20))

stats = {"abandon_loads": 0, "abandon_watched": 0, "abandon_checks": 0, "abandon_chunks_dropped": 0, "abandon_busy_slow_ms": 0}
_lock = threading.Lock()
_ctx_by_thread = {}      # retrieving thread -> the load being watched
_ctx_by_path = {}        # chunk file -> the load it belongs to (registered by batched_get_blocking in the retrieving thread)


class Abandoned(Exception):
    """Raised inside LocalDiskBackend.read_file for a chunk of an abandoned load; _load_chunk_into_memory catches it -> None."""


def _emit(msg):
    try:
        print(msg, file=sys.stderr, flush=True)
    except Exception:  # noqa: BLE001
        pass


def diskstats(dev, text=None):
    """(reads completed, ms spent reading, io_ticks) for `dev`, or None (rlkv_sched_rule.diskstats_reads' fields)."""
    try:
        if text is None:
            with open("/proc/diskstats") as fh:
                text = fh.read()
        for line in text.splitlines():
            f = line.split()
            if len(f) >= 13 and f[2] == dev:
                return int(f[3]), int(f[6]), int(f[12])
    except Exception:  # noqa: BLE001
        return None
    return None


def drive_busy(ds0, ds1, dt_s, lat_ms=None, util_at=None, min_reads=None):
    """Decision 1's flag test over one window (rlkv_sched_rule.devq_step): (busy?, latency ms or None, util). Unknown -> not busy."""
    lat_ms = LAT_MS if lat_ms is None else lat_ms; util_at = UTIL if util_at is None else util_at
    min_reads = MIN_READS if min_reads is None else min_reads
    if ds0 is None or ds1 is None or dt_s <= 0 or any(b < a for a, b in zip(ds0, ds1)):
        return False, None, None
    d_reads, d_ms, d_ticks = (b - a for a, b in zip(ds0, ds1))
    util = min(1.0, d_ticks / (dt_s * 1000.0))
    lat = (float(d_ms) / d_reads) if d_reads >= max(1, min_reads) else None
    return (lat is not None and lat >= lat_ms) or (lat is None and util >= util_at), lat, util


def should_abandon(ctx, now, ds_now, rstar_mbps=None, t_min_s=None):
    """Both of decision 1's tests, measured on this load so far. Returns (abandon?, rate MB/s, latency ms)."""
    rstar_mbps = RSTAR_MBPS if rstar_mbps is None else rstar_mbps; t_min_s = T_MIN_S if t_min_s is None else t_min_s
    t0 = ctx.get("t_read0")
    if t0 is None:
        return False, None, None
    el = now - t0
    if el < t_min_s:
        return False, None, None
    rate = ctx["bytes"] / el / 1e6
    if rate >= rstar_mbps:
        return False, rate, None
    busy, lat, _ = drive_busy(ctx.get("ds0"), ds_now, now - ctx["t_ds0"])
    return busy, rate, lat


def new_ctx(now, ds0, req=None):
    return {"t_ds0": now, "ds0": ds0, "t_read0": None, "bytes": 0, "abandoned": False, "last_check": 0.0, "req": req,
            "why": None, "chunks": 0, "dropped": 0}


def progress(ctx, nbytes, now=None, sample=None):
    """Account `nbytes` just read for the load; check the two tests at most every CHECK_S. Returns True if the load is abandoned."""
    now = time.monotonic() if now is None else now
    sample = (lambda: diskstats(DEV)) if sample is None else sample
    with _lock:
        ctx["bytes"] += nbytes
        if ctx["abandoned"]:
            return True
        if now - ctx["last_check"] < CHECK_S:
            return False
        ctx["last_check"] = now
        stats["abandon_checks"] += 1
    ab, rate, lat = should_abandon(ctx, now, sample())
    if ab:
        with _lock:
            if not ctx["abandoned"]:
                ctx["abandoned"] = True
                ctx["why"] = (now - ctx["t_read0"], rate, lat, ctx["bytes"])
    return ab


def read_pieces(f, buffer, ctx, now_fn=time.monotonic, sample=None, piece=None):
    """Read the open file `f` into `buffer` in pieces, accounting each to `ctx`; raise Abandoned once the load is abandoned with
    bytes still to read. Returns the bytes read."""
    piece = PIECE if piece is None else piece
    mv = memoryview(buffer).cast("B")
    size = len(mv); off = 0
    with _lock:
        if ctx["t_read0"] is None:
            ctx["t_read0"] = now_fn()
        if ctx["abandoned"]:
            raise Abandoned()
    while off < size:
        n = f.readinto(mv[off:off + piece])
        if not n:
            break
        off += n
        if progress(ctx, n, now=now_fn(), sample=sample) and off < size:
            raise Abandoned()
    return off


def stats_line():
    with _lock:
        return "RLKV-ABANDON-STATS " + " ".join(f"{k}={v}" for k, v in stats.items())


def install_abandon():
    """Wrap LMCacheEngine.retrieve, LocalDiskBackend.batched_get_blocking and LocalDiskBackend.read_file. Returns True if active."""
    if not ABANDON:
        return False
    if RSTAR_MBPS <= 0 or not DEV:
        _emit("RLKV: ABANDON NOT ACTIVE -- RLKV_ABANDON=1 needs RLKV_ABANDON_RSTAR_MBPS > 0 and a device (RLKV_ABANDON_DEV or "
              "RLKV_SCHED_DEVQ_DEV) (T273)")
        return False
    try:
        from lmcache.v1.cache_engine import LMCacheEngine
        from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend
    except Exception as exc:  # noqa: BLE001
        _emit(f"RLKV: ABANDON NOT ACTIVE -- LMCache not importable here ({exc!r})")
        return False
    if LMCacheEngine.__dict__.get("_rlkv_abandon", False):
        return True

    real_retrieve = LMCacheEngine.retrieve

    def retrieve(self, *a, **kw):
        tid = threading.get_ident()
        ctx = new_ctx(time.monotonic(), diskstats(DEV), kw.get("req_id"))
        with _lock:
            _ctx_by_thread[tid] = ctx
        try:
            return real_retrieve(self, *a, **kw)
        finally:
            with _lock:
                _ctx_by_thread.pop(tid, None)
                if ctx["chunks"]:
                    stats["abandon_watched"] += 1
                if ctx["abandoned"]:
                    stats["abandon_loads"] += 1
                    stats["abandon_chunks_dropped"] += ctx["dropped"]
                    stats["abandon_busy_slow_ms"] += int(ctx["why"][0] * 1000) if ctx["why"] else 0
            if ctx["abandoned"] and ctx["why"]:
                el, rate, lat, nb = ctx["why"]
                _emit("RLKV-ABANDON req=%s after_ms=%d rate_mbps=%.0f lat_ms=%s read_mb=%.1f chunks=%d dropped=%d" % (
                    ctx["req"], el * 1000, rate or 0, "-" if lat is None else "%.1f" % lat, nb / 1e6, ctx["chunks"], ctx["dropped"]))

    real_batched = LocalDiskBackend.batched_get_blocking

    def batched_get_blocking(self, keys):
        ctx = _ctx_by_thread.get(threading.get_ident())
        if ctx is None or len(keys) <= 1:
            return real_batched(self, keys)
        with self.disk_lock:
            paths = [getattr(self.dict.get(k), "path", None) for k in keys]
        paths = [p for p in paths if p]
        with _lock:
            for p in paths:
                _ctx_by_path[p] = ctx
            ctx["chunks"] += len(paths)
        try:
            out = real_batched(self, keys)
            with _lock:
                ctx["dropped"] += sum(1 for o in out if o is None)
            return out
        finally:
            with _lock:
                for p in paths:
                    if _ctx_by_path.get(p) is ctx:
                        _ctx_by_path.pop(p, None)

    real_read_file = LocalDiskBackend.read_file

    def read_file(self, key, buffer, path):
        ctx = _ctx_by_path.get(path)
        if ctx is None:
            return real_read_file(self, key, buffer, path)
        size = len(buffer)
        odirect = size % self.os_disk_bs == 0 and self.use_odirect
        try:
            if odirect:
                fd = os.open(path, os.O_RDONLY | os.O_DIRECT)
                f = os.fdopen(fd, "rb", buffering=0)
            else:
                f = open(path, "rb", buffering=0)
        except FileNotFoundError:
            return real_read_file(self, key, buffer, path)     # LMCache's own handling (warning + drop the entry)
        with f:
            read_pieces(f, buffer, ctx)                       # raises Abandoned -> _load_chunk_into_memory returns None

    LMCacheEngine.retrieve = retrieve
    LocalDiskBackend.batched_get_blocking = batched_get_blocking
    LocalDiskBackend.read_file = read_file
    LMCacheEngine._rlkv_abandon = True

    def reporter():
        while True:
            time.sleep(30)
            _emit(stats_line())
    threading.Thread(target=reporter, name="rlkv-abandon-stats", daemon=True).start()
    _emit("RLKV: ABANDON ACTIVE dev=%s rstar_mbps=%.0f (a worker) lat_ms=%.1f util=%.2f min_reads=%d t_min_s=%.2f piece_mb=%.0f -- a "
          "load of 2+ chunks from the SSD stops when it runs below break-even AND the drive reads busy; the rest is recomputed "
          "(kv_load_failure_policy=recompute) (T273)" % (DEV, RSTAR_MBPS, LAT_MS, UTIL, MIN_READS, T_MIN_S, PIECE / (1 << 20)))
    return True
