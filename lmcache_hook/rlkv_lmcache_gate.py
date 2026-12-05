"""Congestion-gated fetch for LMCache's local disk tier.

WHY THIS EXISTS
---------------
Our own three-tier stack (vLLM OffloadingConnector) showed that on MHA byte rates a
disk-tier hit costs more TTFT than recomputing the prefix: serving every hit made mean
TTFT 40% worse, because the transfer congests the engine and the delay is charged to
every other request (SSD tier: p50 -1.77 s but p95 +33.9 s). Gating the fetch on live
congestion beat every static configuration (+667 ms over the best, t=9.5).

If that is a property of multi-tier KV caching rather than of our implementation, the same
gate must help a *deployed* system. LMCache is the SOTA multi-tier KV cache, so this module
installs the identical rule into its local disk backend:

    LocalDiskBackend.contains(key) -> False   while in-flight disk-read bytes exceed a cap

Returning False is exactly "miss" to LMCache's caller, so the engine recomputes the prefix
instead of queueing another disk read. The KV data itself is untouched -- this is lossless,
like our own gate: it changes WHEN a hit is served, never WHAT is served.

Byte accounting wraps the read entry points. LMCache 0.5.3 read through `get_blocking` /
`batched_get_blocking`; LMCache 0.5.4 (found 2026-09-03 23:20, T44: 1,000 contains() calls, ZERO
reads seen) looks up through the ASYNC `batched_async_contains(lookup_id, keys, pin)` and retrieves
through the ASYNC `batched_get_non_blocking(lookup_id, keys)`, whose reads run serially inside the
storage manager's event loop. So on 0.5.4 the congestion signal is the bytes QUEUED for retrieval:
every batched_get_non_blocking adds its keys' bytes on entry and releases them on return, and
batched_async_contains reports 0 hit chunks while that queue exceeds the cap. All four entry points
are wrapped; whichever the installed version calls is the one that counts.

Enable with RLKV_LMCACHE_GATE_BYTES=<cap in bytes>; unset or 0 leaves LMCache untouched.
Loaded via `lmcache_hook/sitecustomize.py` by putting this directory on PYTHONPATH, so
nothing inside the LMCache package or its virtualenv is modified.

THE ADAPTIVE RULE (2026-09-03, T44). RLKV_LMCACHE_GATE_MODE=adaptive makes the cap the same
rule our own tier runs: cap = measured disk-read throughput x a wait budget, clipped, with the
fixed cap as the cold-start fallback and the last measured rate HELD across empty windows
(the 08-28 estimator fell back to the constant at 55-63% of decisions). Throughput is measured
from the wrapped reads themselves (bytes completed per window), so the cap is measured on
LMCache's own disk path, never nominal. The helpers mirror bounded_fs_tier.LoadRateWindow /
adaptive_cap (tests/test_lmcache_gate.py pins the parity); they are copied because this module
runs inside the LMCache virtualenv, where the tier module (and its vLLM) is not importable.
Every STATS_EVERY contains() calls the gate logs one "RLKV-LMCACHE gate stats:" line so the
arm can be verified by effect (cap moved, fallback share) from the serve log alone.
"""
from __future__ import annotations

import collections
import os
import threading
import time
from collections import OrderedDict, deque

CAP_BYTES = int(os.environ.get("RLKV_LMCACHE_GATE_BYTES", "0"))
MODE = os.environ.get("RLKV_LMCACHE_GATE_MODE", "fixed")
if MODE not in ("fixed", "adaptive", "wait", "mtds", "measure"):   # measure (09-23, T117): every wrap installs, nothing declines
    MODE = "fixed"
# T46 (2026-09-05): THE WAIT RULE ON LMCACHE. T44 l7 showed LMCache's disk tier costs +4,710 ms per request at 45% hit
# share because a disk hit is read as a serial chain of 64 MB files per rank (~3 GB per hit), slower than recomputing;
# a cap on bytes in flight fired 16-20 times in 1,000 requests (reads are serialised, bytes in flight stay small). The
# rule that passed on our stack (T30) prices the question directly: decline a disk hit iff
#     (bytes queued ahead + this hit's bytes) / measured per-read service rate  >  hit tokens x prefill s/token.
# The service rate is measured from the wrapped reads in THIS run; the prefill cost per token is the step-level value
# T30 MEASURED on this GPU pair (244-313 us/token on Llama-2; 208-405 on Qwen) -- the hook runs inside LMCache's worker
# and cannot see vLLM's scheduler, so it cannot re-measure it or the GPU backlog here (both are stated as limits).
PREFILL_US_PER_TOKEN = float(os.environ.get("RLKV_LMCACHE_PREFILL_US_PER_TOKEN", "300"))
CHUNK_TOKENS = int(os.environ.get("RLKV_LMCACHE_CHUNK_TOKENS", "256"))
# T82 (2026-09-11): MTDS's Eq. 9 INSIDE LMCACHE. T41/T58 beat their rule on our tier (+2,233 nominal, +925 measured);
# this runs it on the production system, beside plain disk and our wait rule, in one session. Eq. 9 declines a load
# iff V / B_w >= T_saved, i.e. own bytes / bandwidth >= hit tokens x c -- no queue term, no backlog term, which is the
# whole comparison. B_w is their nominal constant (T41's default: the tier drive's spec sequential read) or, "at their
# best", the SAME measured per-read service rate the wait rule uses. Because tokens cancels, each variant is a
# per-token constant; the prediction registered before the run is that both fetch every hit here, since the per-read
# rate on this backend is fast (T76 measured ~5 GB/s) while the QUEUE is the cost -- the term Eq. 9 does not have.
MTDS_BW_MODE = (os.environ.get("RLKV_LMCACHE_MTDS_BW_MODE", "nominal") or "nominal").strip().lower()
if MTDS_BW_MODE not in ("nominal", "measured"):
    MTDS_BW_MODE = "nominal"
MTDS_BW_BPS = float(os.environ.get("RLKV_LMCACHE_MTDS_BW_BPS", "3.5e9"))
_svc_bps = None                                   # EMA of bytes / wall time per wrapped read call
# T109 (09-20): THE BOUNDED PROBE. The rate above is sampled only by the reads the rule ALLOWS, so "decline" is an absorbing
#   state: T107's rule took ONE sample (13 reads against the opening write burst: 201 MB/s), declined 215 of the next 216 priced
#   hits and never measured again -- for thirty minutes, while the latch it had just triggered was changing the very regime the
#   sample came from. With RLKV_LMCACHE_WAIT_PROBE_STALE_S = S > 0: when the rule would decline AND its held rate is at least S
#   seconds old, it fetches that ONE hit anyway and lets the read refresh the rate -- at most one probe per S-second wall-clock
#   slot. Cost, bounded by construction: one possibly-losing load per S seconds. The slot is WALL-CLOCK so that tensor-parallel
#   ranks, which see the same lookup within milliseconds and do not talk to each other, probe the SAME hit: a chunk is loaded
#   only if every rank allows it, and a probe only one rank allows measures nothing. 0 = off: every arm banked before 09-20.
WAIT_PROBE_S = max(0.0, float(os.environ.get("RLKV_LMCACHE_WAIT_PROBE_STALE_S", "0") or 0))
_svc_last_sample = None                           # monotonic time of the last service-rate sample
_probe_slot = None                                # the wall-clock slot this rank last probed in
# T109: DO NOT WRITE WHAT IS ALREADY ON DISK. A declined hit reads as a MISS, so LMCache recomputes the chunks and offers them
#   to the store path AGAIN; LocalDiskBackend.submit_put_task skips only a put that is still IN FLIGHT, not a key it already
#   holds, so every declined hit was written again (T107: 15,617 of 24,949 offers stored, 2,105 GB; LMCache's own
#   min_retrieve_tokens path avoids this by keeping the hit count for the save-skip). RLKV_LMCACHE_SKIP_EXISTING_PUT=1 drops a
#   put whose key is in the backend's index. Off by default: every arm banked before 09-20.
SKIP_EXISTING_PUT = os.environ.get("RLKV_LMCACHE_SKIP_EXISTING_PUT", "0") == "1"
# T110 (2026-09-21): THE WAIT, MEASURED FROM FINISHED LOADS. T108 showed the rule under-measures the wait: it prices the bytes in
# flight, and one-document loads it priced as wins took 2.0 s against 1.0 s to recompute -- the wait a load suffers behind writes,
# behind the other rank and inside LMCache is not in "bytes in flight". With RLKV_LMCACHE_WAIT_FINISHED=1 the hook times every
# whole load (LMCacheEngine.retrieve: the span of LMCache's own "Retrieved ... cost" line), subtracts the transfer time of the
# disk bytes read inside it (bytes / the per-read service rate) and keeps an EMA of the rest: the wait. A hit is then priced with
# that wait + own bytes / rate wherever that is the larger price. Off by default: every banked arm stays reproducible.
WAIT_FINISHED = os.environ.get("RLKV_LMCACHE_WAIT_FINISHED", "0") == "1"
# T279 (12-05) THE NETWORK TIER: with RLKV_SCHED_NET_TIER = 1 the remote backend's reads (LMCache's lm:// RemoteBackend) are timed
# like the disk's -- into the per-read service rate and into the bytes of the load being timed -- so the finished-load wait above
# also measures a load served over the link (without it a remote load counts as "no disk" and yields no wait sample).
NET_TIER = os.environ.get("RLKV_SCHED_NET_TIER", "0") == "1"
_fin_wait_s = None                                # EMA of (a finished load's wall time - its disk bytes / service rate), seconds
_fin_wait_recent = collections.deque(maxlen=32)   # E2 (T233): the last finished-load waits, newest last -- a gate that re-opens at once
_fin_wait_timed = collections.deque(maxlen=256)   # T239: (wall time, wait) of the same samples, for the current-rate rule's window


def fin_wait_now(window_s, stale_s, now=None, samples=None):
    """T239: the mean finished-load wait (s) of the loads that finished within window_s; none: the last one while younger than
    stale_s; else None (the caller falls back to the EMA)."""
    now = time.time() if now is None else now
    samples = list(_fin_wait_timed) if samples is None else samples
    recent = [w for t, w in samples if now - t <= window_s]
    if recent:
        return sum(recent) / len(recent)
    if samples and now - samples[-1][0] <= stale_s:
        return samples[-1][1]
    return None


def fin_wait_recent(n):
    """E2: the largest of the last n finished-load waits (s), 0.0 before any. The EMA decays over minutes after a writer stops;
    the last few loads (the rule's probe refreshes them every 15 s) say whether the drive is quiet NOW."""
    r = list(_fin_wait_recent)[-max(1, int(n)):]
    return max(r) if r else 0.0
_fin = {"depth": 0, "bytes": 0, "cpu_bytes": 0, "overlap": False}  # the load in progress on this rank; overlapping loads are counted, not sampled
_fin_installed = False                            # True once LMCacheEngine.retrieve is timed
# T113 (2026-09-22): TIMERS FOR THE FIVE TERMS, and the first of them that a CONTROL arm can carry.
#   The professors asked on 09-21 what each of GPU / CPU / SSD / recompute / deciding costs, and the user's rule is that none may
#   be dismissed as small. Two things blocked measuring them from the arms we had (T112): (a) LMCache's own per-load line names no
#   backend, so a load served from DRAM and a load served from the drive are indistinguishable -- on Qwen a QUARTER of the loads in
#   a "disk tier" arm never touched the drive; and (b) the hook is installed only when the gate is on, so the seven control arms
#   print no counters at all and rule-vs-threshold BY LEVEL cannot be compared.
#   RLKV_TERM_TIMERS=1 fixes both. It installs ACCOUNTING ONLY -- no cap, no rule, no admission, nothing that can decline a hit --
#   so it is valid on a control arm, and sitecustomize installs it independently of RLKV_LMCACHE_GATE_BYTES. It adds:
#     * the CPU level: LocalCPUBackend.get_blocking wrapped for count, bytes and wall time (the disk level was already wrapped);
#     * a LEVEL STAMP PER LOAD -- a whole retrieve is classed cpu-only / disk / mixed from the bytes seen inside it, not inferred
#       from which counters moved in a stats window (on Qwen 9-17 loads share a window, so only 10 % could be typed that way);
#     * t_dec as the SCHEDULER experiences it: the lookup client's round trip to every worker, timed at the caller.
#   Off by default, so every banked arm stays reproducible.
TERM_TIMERS = os.environ.get("RLKV_TERM_TIMERS", "0") == "1"
WAIT_S = float(os.environ.get("RLKV_LMCACHE_GATE_WAIT_S", "0.5"))
WINDOW_S = float(os.environ.get("RLKV_LMCACHE_GATE_WINDOW_S", "2.0"))
HOLD = os.environ.get("RLKV_LMCACHE_GATE_HOLD", "1") == "1"
CAP_MIN = int(os.environ.get("RLKV_LMCACHE_GATE_CAP_MIN", str(64 * 1024 ** 2)))
CAP_MAX = int(os.environ.get("RLKV_LMCACHE_GATE_CAP_MAX", str(2 * 1024 ** 3)))
# T54 (2026-09-07): STORE ADMISSION ON LMCACHE'S WRITE PATH. T46 w9 left LMCache's disk tier +1,095 +/- 40 ms worse than
# no disk even with 90% of its reads declined by the wait rule, and that arm WROTE 2,966 GB per 1,000 requests (plain
# disk 1,799, cpu-only 0): LMCache stores every chunk, and a hit our rule declines is recomputed and stored AGAIN. C11's
# criterion prices the write: a generic cache write is worth P(reuse) x miss cost, a KV write is worth
# P(reuse) x (recompute - read), so on a tier whose read loses to recompute a write is worth less than nothing even if
# the block is reused. The rule is T21's, classical (Flashield line) and stated as such: admit a chunk on its Nth
# OFFER, recompute it before that. Offers, not lookups: a declined chunk is not stored, so the next request that wants
# the same prefix offers it again -- the counter reaches N exactly when N requests have asked for that chunk.
# 0 disables it (the default), so every arm before T54 is unchanged.
ADMIT_MIN_TOUCH = int(os.environ.get("RLKV_LMCACHE_ADMIT_MIN_TOUCH", "0"))
ADMIT_TRACK_MAX = int(os.environ.get("RLKV_LMCACHE_ADMIT_TRACK_MAX", "400000"))   # bounded: oldest keys fall out
# T102 (2026-09-19): GATED ADMISSION -- ONE CONFIGURATION FOR BOTH MODELS. The counter reaches parity on Llama-2 (T76 +20,
# T88 -44, writes -73%) and COSTS on Qwen (T53 +1,033, T87 +625), because there every read is already a win and a
# filtered write is a lost hit. C11 says so in a sentence -- admit by the counter only where a read loses to recompute --
# and until now that sentence was two per-model configurations. The sign is already measured here: every disk hit the
# wait rule prices is one sample of "does this load lose to its recompute" (queue included).
#   WHY A ONE-WAY LATCH AND NOT A LIVE SWITCH. The sign is measured in the state the admission itself creates. On
#   Llama the counter removes the write stream, the device recovers and the rule goes quiet (T76: 84% of hits declined
#   alone, 1% beside admission) -- so a gate that followed the CURRENT sign would switch admission off, the writes
#   would return, the reads would lose again, and it would oscillate. That is the policy footprint (T68/T89) in
#   miniature. So: start as LMCache ships (store everything, count offers), watch the last 2 x MIN priced hits, and
#   once at least MIN have been seen and half or more of that window lose, LATCH admission on for the rest of the run.
#   Qwen never latches and is plain disk + the (silent) rule; Llama latches as soon as the tier saturates. Offers are
#   counted from the first request, so a chunk already seen twice is admitted the moment the latch closes.
#   STATED LIMITS: needs the wait rule (it supplies the samples; without GATE_MODE=wait the gate is INERT and says so);
#   one-way per run -- it never re-opens if load falls; the lose share AFTER the latch is reported, not acted on.
ADMIT_GATED = os.environ.get("RLKV_LMCACHE_ADMIT_GATED", "0") == "1"
ADMIT_GATE_MIN = max(1, int(os.environ.get("RLKV_LMCACHE_ADMIT_GATE_MIN_DECISIONS", "30")))
_gate_window: "deque[bool]" = deque(maxlen=2 * ADMIT_GATE_MIN)
_gate_latched = False
#   T102b (09-20): ONE LATCH PER ENGINE, NOT PER WORKER. Under TP > 1 every rank runs this module in its own process and
#   prices its own reads. On the first gated Llama arm rank 1 latched at 81 priced hits; rank 0 -- its held rate frozen 1%
#   ABOVE the break-even (882 against 873 MB/s) where rank 1's froze 3% below (847) -- never lost a hit, never latched, and
#   went on writing every block of chunks the engine can only serve when BOTH ranks hold them: half the write stream, for
#   nothing. A latch is a fact about the tier, so the first rank to see it PUBLISHES it -- an empty marker named for the
#   ranks' common parent (the EngineCore process) and that parent's start time, so a recycled pid cannot hand a new engine
#   an old latch -- and every other rank ADOPTS it on its next offer or priced hit (one stat() per 0.25 s while open).
#   With TP = 1 there is no peer and the marker is simply its own. Markers of engines that no longer exist are swept at
#   import, because workers are reaped by signal and never run an exit hook.
GATE_LATCH_DIR = os.environ.get("RLKV_LMCACHE_ADMIT_GATE_LATCH_DIR", "/dev/shm")
GATE_PEER_PERIOD_S = float(os.environ.get("RLKV_LMCACHE_ADMIT_GATE_PEER_PERIOD_S", "0.25"))
_GATE_LATCH_PREFIX = "rlkv_admit_gate."
_gate_peer_checked = 0.0


def _proc_start(pid) -> str:
    """Field 22 of /proc/<pid>/stat (start time in jiffies since boot); '' if the process is gone. The comm field may
    hold spaces and parentheses, so the fields are counted after the LAST ')'."""
    try:
        with open("/proc/%d/stat" % int(pid)) as fh:
            return fh.read().rsplit(")", 1)[1].split()[19]
    except Exception:
        return ""


def _gate_latch_path() -> str:
    ppid = os.getppid()
    return os.path.join(GATE_LATCH_DIR, "%s%d.%s" % (_GATE_LATCH_PREFIX, ppid, _proc_start(ppid) or "0"))


_GATE_LATCH_FILE = os.environ.get("RLKV_LMCACHE_ADMIT_GATE_LATCH_FILE") or _gate_latch_path()


def _gate_sweep_stale() -> int:
    """Remove markers whose engine is gone (pid dead, or alive with another start time). Never touches a live engine's."""
    n = 0
    try:
        names = [f for f in os.listdir(GATE_LATCH_DIR) if f.startswith(_GATE_LATCH_PREFIX)]
    except OSError:
        return 0
    for f in names:
        parts = f[len(_GATE_LATCH_PREFIX):].split(".")
        if len(parts) != 2 or not parts[0].isdigit():
            continue
        if _proc_start(parts[0]) != parts[1]:
            try:
                os.unlink(os.path.join(GATE_LATCH_DIR, f)); n += 1
            except OSError:
                pass
    return n


def _gate_publish() -> None:
    """This rank latched: tell the others. A failure is counted, never raised -- the rank itself is latched either way."""
    try:
        os.close(os.open(_GATE_LATCH_FILE, os.O_CREAT | os.O_WRONLY, 0o644))
        stats["admit_gate_published"] = 1
    except OSError:
        stats["admit_gate_publish_failed"] = 1


def _gate_adopt():
    """Lock held, gate open: has a peer rank latched? Returns the message on the call that adopts it, else None."""
    global _gate_latched, _gate_peer_checked
    now = time.monotonic()
    if now - _gate_peer_checked < GATE_PEER_PERIOD_S:
        return None
    _gate_peer_checked = now
    if not os.path.exists(_GATE_LATCH_FILE):
        return None
    _gate_latched = True
    stats["admit_gate_latched"] = 1; stats["admit_gate_latched_by_peer"] = 1
    stats["admit_gate_latched_at"] = stats["admit_gate_shadow"]
    return ("RLKV: LMCACHE ADMISSION GATE LATCHED ON BY A PEER RANK after %d priced disk hits here (%d lost): one latch per "
            "engine -- a chunk is served only when every rank holds it" % (stats["admit_gate_shadow"], stats["admit_gate_lose"]))
STATS_EVERY = int(os.environ.get("RLKV_LMCACHE_GATE_STATS_EVERY", "200"))       # 09-03 22:30: 2000 was never reached -- the disk backend is asked only on CPU misses
STATS_PERIOD_S = float(os.environ.get("RLKV_LMCACHE_GATE_STATS_PERIOD_S", "30"))  # a timer line every 30 s and one at exit, so a quiet process still reports

_lock = threading.Lock()
_inflight_bytes = 0
_offer_counts: "OrderedDict[object, int]" = OrderedDict()      # key -> offers seen; bounded, oldest evicted


def _admits(key) -> bool:
    """T54: has this chunk been offered ADMIT_MIN_TOUCH times? Counts under the module lock; never raises on an
    unhashable key (LMCache's CacheEngineKey is hashable -- the backend uses it as a dict key -- but a future type
    change must degrade to 'admit', never to a crash inside someone else's store path)."""
    if ADMIT_MIN_TOUCH <= 0:
        return True
    adopted_msg = None
    try:
        with _lock:
            if ADMIT_GATED and not _gate_latched:
                adopted_msg = _gate_adopt()                # T102b: a peer rank's latch is this rank's latch
            n = _offer_counts.get(key, 0) + 1
            _offer_counts[key] = n
            _offer_counts.move_to_end(key)
            while len(_offer_counts) > ADMIT_TRACK_MAX:
                _offer_counts.popitem(last=False)
            stats["admit_offers"] += 1
            stats["admit_tracked"] = len(_offer_counts)
            if ADMIT_GATED and not _gate_latched:
                # T102: the gate is open -- reads have not been measured to lose, so this is LMCache's own policy
                # (store). The offer was still COUNTED above, so the counter is warm when the latch closes.
                stats["admit_gate_passthrough"] += 1
                stats["admit_stored"] += 1
                return True
            ok = n >= ADMIT_MIN_TOUCH
            stats["admit_stored" if ok else "admit_declined"] += 1
        if adopted_msg:
            _emit(adopted_msg)                             # outside the lock, like every other emit here
        return ok
    except TypeError:                                  # unhashable key: do not stand between LMCache and its disk
        with _lock:
            stats["admit_offers"] += 1
            stats["admit_stored"] += 1
        return True
stats = {"gate_deferred": 0, "gate_served": 0, "reads": 0, "read_bytes": 0,
         "gate_mode": MODE, "gate_cap_bytes": CAP_BYTES, "gate_cap_min": CAP_BYTES, "gate_cap_max": CAP_BYTES,
         "gate_cap_updates": 0, "gate_fallbacks": 0, "gate_rate_held": 0, "gate_calls": 0,
         "wait_decisions": 0, "wait_defer": 0, "wait_fetch": 0, "wait_cold_fetch": 0, "wait_svc_mbps": 0,
         "admit_min_touch": ADMIT_MIN_TOUCH, "admit_offers": 0, "admit_declined": 0, "admit_stored": 0, "admit_tracked": 0,
         "wait_last_wait_ms": 0, "wait_last_recompute_ms": 0, "wait_c_us": int(PREFILL_US_PER_TOKEN),
         "mtds_decisions": 0, "mtds_defer": 0, "mtds_fetch": 0, "mtds_cold_fetch": 0,
         "mtds_bw_mbps": int(MTDS_BW_BPS / 1e6) if MTDS_BW_MODE == "nominal" else 0,
         "mtds_last_load_ms": 0, "mtds_last_saved_ms": 0,
         "admit_gated": int(ADMIT_GATED), "admit_gate_min": ADMIT_GATE_MIN, "admit_gate_shadow": 0, "admit_gate_lose": 0,
         "admit_gate_latched": 0, "admit_gate_latched_at": 0, "admit_gate_passthrough": 0,
         "admit_gate_shadow_after": 0, "admit_gate_lose_after": 0,
         "admit_gate_latched_by_peer": 0, "admit_gate_published": 0, "admit_gate_publish_failed": 0, "admit_gate_swept": 0,
         "wait_probe_stale_s": int(WAIT_PROBE_S), "wait_probe": 0, "wait_rate_age_s": 0,
         "put_skip_existing_on": int(SKIP_EXISTING_PUT), "put_skip_existing": 0,
         "wait_fin_on": int(WAIT_FINISHED), "wait_fin_samples": 0, "wait_fin_wait_ms": 0, "wait_fin_last_wall_ms": 0,
         "wait_fin_priced": 0, "wait_fin_overlap": 0, "wait_fin_no_disk": 0,
         # T113: the five-term timers (accounting only; present whenever RLKV_TERM_TIMERS=1, gate or no gate)
         "term_timers_on": int(TERM_TIMERS),
         "term_cpu_reads": 0, "term_cpu_bytes": 0, "term_cpu_us": 0,          # the CPU level, its own entry point
         "term_load_cpu_only": 0, "term_load_disk": 0, "term_load_mixed": 0, "term_load_empty": 0,   # level per whole load
         "term_lookup_calls": 0, "term_lookup_us": 0, "term_lookup_us_max": 0}   # t_dec: the scheduler's round trip


class LoadRateWindow:
    """Mirror of bounded_fs_tier.LoadRateWindow (hold-last-rate variant)."""

    def __init__(self, window_s: float = 2.0, hold: bool = False):
        self.window_s = float(window_s)
        self.hold = bool(hold)
        self._done: deque = deque()
        self._last_rate = None
        self.held = False

    def _trim(self, now: float) -> None:
        cutoff = now - self.window_s
        while self._done and self._done[0][0] < cutoff:
            self._done.popleft()

    def add(self, now: float, nbytes: int) -> None:
        self._done.append((now, nbytes))
        self._trim(now)

    def rate_bps(self, now: float):
        self._trim(now)
        if not self._done:
            if self.hold and self._last_rate is not None:
                self.held = True
                return self._last_rate
            self.held = False
            return None
        self.held = False
        self._last_rate = sum(b for _, b in self._done) / self.window_s
        return self._last_rate


def adaptive_cap(rate_bps, wait_budget_s: float, fallback: int, lo: int, hi: int) -> int:
    """Mirror of bounded_fs_tier.adaptive_cap."""
    if rate_bps is None:
        return int(fallback)
    return int(min(hi, max(lo, rate_bps * wait_budget_s)))


_rate = LoadRateWindow(WINDOW_S, hold=HOLD)
_log = None


def _effective_cap(now: float) -> int:
    """The fixed cap, or the rule's cap from the measured disk-read rate. Caller holds _lock."""
    if MODE != "adaptive":
        return CAP_BYTES
    rate = _rate.rate_bps(now)
    cap = adaptive_cap(rate, WAIT_S, CAP_BYTES, CAP_MIN, CAP_MAX)
    stats["gate_cap_bytes"] = cap
    stats["gate_cap_min"] = min(stats["gate_cap_min"], cap)
    stats["gate_cap_max"] = max(stats["gate_cap_max"], cap)
    if rate is None:
        stats["gate_fallbacks"] += 1
    else:
        stats["gate_cap_updates"] += 1
        if _rate.held:
            stats["gate_rate_held"] += 1
    return cap


def _proc_cpu() -> dict:
    """T113: this PROCESS's CPU seconds and resident size, for the host-CPU term.

    The stats line already names the process that printed it (EngineCore at TP=1, Worker_TPn under tensor parallelism), so
    attaching CPU here gives the term per ROLE with no sampler and no extra process -- which is what the 08-27 A/B needs to be
    read properly: the CPU power state moved the tier's per-lookup wait 1.58x, and "the host CPU" was never resolved to a
    process. Read from /proc/self/stat (utime + stime in clock ticks) and /proc/self/statm. Never raises: a missing procfs
    entry just leaves the fields out."""
    try:
        with open("/proc/self/stat") as fh:
            f = fh.read().rsplit(") ", 1)[-1].split()
        ticks = os.sysconf("SC_CLK_TCK") or 100
        cpu_s = (int(f[11]) + int(f[12])) / ticks                     # utime + stime, fields 14 and 15 (1-based)
        with open("/proc/self/statm") as fh:
            rss_pages = int(fh.read().split()[1])
        return {"proc_cpu_s": round(cpu_s, 1),
                "proc_rss_mb": rss_pages * (os.sysconf("SC_PAGE_SIZE") or 4096) // (1024 ** 2)}
    except Exception:  # noqa: BLE001 -- accounting must never break serving
        return {}


def stats_line() -> str:
    return "RLKV-LMCACHE gate stats: " + " ".join(f"{k}={v}" for k, v in {**stats, **_proc_cpu()}.items())


_reporter_started = False


def _start_reporter() -> None:
    """A daemon thread that emits the stats line every STATS_PERIOD_S seconds, plus one line at exit.
    Added 09-03 22:30 after lm4_disk_gated banked with a banner and no stats line: with the disk backend
    consulted only on CPU misses, no process reached the 2,000-call threshold in a 1,000-request arm."""
    global _reporter_started
    if _reporter_started or STATS_PERIOD_S <= 0:
        return
    _reporter_started = True
    import atexit

    def loop():
        while True:
            time.sleep(STATS_PERIOD_S)
            with _lock:
                line = stats_line()
            _emit(line)

    threading.Thread(target=loop, name="rlkv-lmcache-gate-stats", daemon=True).start()
    atexit.register(lambda: _emit(stats_line() + " final=1"))


def _emit(msg: str) -> None:
    try:
        if _log is not None:
            _log.warning(msg)
            return
    except Exception:  # noqa: BLE001
        pass
    try:
        print(msg, flush=True)
    except (ValueError, OSError):  # T170 (10-18): stdout already closed -- a helper process at start-up, or interpreter exit
        pass


def _note_service(nbytes: int, dt: float) -> None:
    """Per-read service rate (bytes / wall) -- capacity as the reads experience it, not aggregate demand. Lock held."""
    global _svc_bps, _svc_last_sample
    if nbytes <= 0 or dt <= 0:
        return
    r = nbytes / dt
    _svc_bps = r if _svc_bps is None else 0.9 * _svc_bps + 0.1 * r
    _svc_last_sample = time.monotonic()
    stats["wait_svc_mbps"] = int(_svc_bps / 1e6)
    if _fin["depth"] > 0:
        _fin["bytes"] += nbytes                        # T110: this read belongs to the load being timed


def _objs_bytes(objs) -> int:
    """T279: the bytes of the memory objects a remote read returned. Never raises."""
    n = 0
    try:
        for m in objs or []:
            if m is None:
                continue
            n += int((m.get_size() if hasattr(m, "get_size") else getattr(m, "size", 0)) or 0)
    except Exception:  # noqa: BLE001 -- accounting must never break a read
        return 0
    return n


def _install_remote_reads() -> list:
    """T279: wrap RemoteBackend's two read entry points (batched_get_blocking: storage_manager.batched_get, the retrieve path;
    batched_get_non_blocking: the async prefetch path) for the service rate and the finished-load bytes. Returns what it wrapped."""
    done = []
    try:
        from lmcache.v1.storage_backend.remote_backend import RemoteBackend
    except Exception as exc:  # noqa: BLE001
        print(f"RLKV: NET TIER remote read timing install FAILED ({exc!r})", flush=True)
        return done
    if RemoteBackend.__dict__.get("_rlkv_gate_net", False):
        return ["RemoteBackend (already)"]
    stats.setdefault("net_reads", 0); stats.setdefault("net_read_bytes", 0)

    def _done(keys, res, dt):
        n = _objs_bytes(res)
        with _lock:
            stats["net_reads"] += len(keys); stats["net_read_bytes"] += n
            _note_service(n, dt)

    real_b = getattr(RemoteBackend, "batched_get_blocking", None)
    if real_b is not None:
        def batched_get_blocking(self, keys, *a, **kw):
            t0 = time.monotonic(); res = None
            try:
                res = real_b(self, keys, *a, **kw)
                return res
            finally:
                _done(keys, res, time.monotonic() - t0)
        RemoteBackend.batched_get_blocking = batched_get_blocking
        done.append("RemoteBackend.batched_get_blocking")
    real_nb = getattr(RemoteBackend, "batched_get_non_blocking", None)
    if real_nb is not None:
        async def batched_get_non_blocking(self, lookup_id, keys, *a, **kw):
            t0 = time.monotonic(); res = None
            try:
                res = await real_nb(self, lookup_id, keys, *a, **kw)
                return res
            finally:
                _done(keys, res, time.monotonic() - t0)
        RemoteBackend.batched_get_non_blocking = batched_get_non_blocking
        done.append("RemoteBackend.batched_get_non_blocking")
    RemoteBackend._rlkv_gate_net = True
    return done


def _fin_begin() -> None:
    """T110: a whole load starts on this rank. Loads on one rank are serial; if two ever overlap neither is a clean sample."""
    with _lock:
        _fin["depth"] += 1
        if _fin["depth"] == 1:
            _fin["bytes"] = 0; _fin["cpu_bytes"] = 0; _fin["overlap"] = False
        else:
            _fin["overlap"] = True


def _fin_end(wall_s: float) -> None:
    """T110: the load finished after wall_s. Its wait is what is left once its own disk bytes are moved at the service rate."""
    global _fin_wait_s
    with _lock:
        _fin["depth"] = max(0, _fin["depth"] - 1)
        if _fin["depth"] > 0:
            return
        nbytes = _fin["bytes"]; cpub = _fin["cpu_bytes"]; _fin["bytes"] = 0; _fin["cpu_bytes"] = 0
        if TERM_TIMERS:
            # T113: which LEVEL served this whole load. Measured from the bytes each backend actually moved inside it, so a
            # retrieve that touched both is "mixed" and is never apportioned. T112 could only type ~10 % of Qwen's loads from
            # stats windows; this types every one of them.
            if nbytes > 0 and cpub > 0:
                stats["term_load_mixed"] += 1
            elif nbytes > 0:
                stats["term_load_disk"] += 1
            elif cpub > 0:
                stats["term_load_cpu_only"] += 1
            else:
                stats["term_load_empty"] += 1
        if _fin["overlap"]:
            stats["wait_fin_overlap"] += 1
            return
        if nbytes <= 0 or not _svc_bps or wall_s <= 0:
            stats["wait_fin_no_disk"] += 1                 # served from DRAM, or nothing loaded: not a sample of the DISK wait
            return
        w = max(0.0, wall_s - nbytes / _svc_bps)
        _fin_wait_s = w if _fin_wait_s is None else 0.9 * _fin_wait_s + 0.1 * w
        _fin_wait_recent.append(w); _fin_wait_timed.append((time.time(), w))
        stats["wait_fin_samples"] += 1
        stats["wait_fin_wait_ms"] = int(_fin_wait_s * 1000); stats["wait_fin_last_wall_ms"] = int(wall_s * 1000)


def _gate_observe(loses: bool):
    """T102: one priced disk hit = one sample of the read-vs-recompute sign. Lock held. Returns the latch message on the
    call that closes the latch, else None. After the latch the samples are still counted (separately): the lose share
    falling once admission is on IS the footprint that makes the latch one-way, and the arm should show it."""
    global _gate_latched
    if not ADMIT_GATED:
        return None
    if not _gate_latched:
        adopted = _gate_adopt()                            # T102b: before this rank counts another open-gate sample
        if adopted:
            stats["admit_gate_shadow_after"] += 1
            if loses:
                stats["admit_gate_lose_after"] += 1
            return adopted
    if _gate_latched:
        stats["admit_gate_shadow_after"] += 1
        if loses:
            stats["admit_gate_lose_after"] += 1
        return None
    stats["admit_gate_shadow"] += 1
    if loses:
        stats["admit_gate_lose"] += 1
    _gate_window.append(bool(loses))
    n = len(_gate_window); lose = sum(_gate_window)
    if stats["admit_gate_shadow"] >= ADMIT_GATE_MIN and 2 * lose >= n:
        _gate_latched = True
        stats["admit_gate_latched"] = 1; stats["admit_gate_latched_at"] = stats["admit_gate_shadow"]
        _gate_publish()                                    # T102b: one latch per engine; a create on tmpfs, microseconds
        return ("RLKV: LMCACHE ADMISSION GATE LATCHED ON after %d priced disk hits (%d of the last %d lose to their "
                "recompute): admission by the counter (offer >= %d) from here to the end of the run"
                % (stats["admit_gate_shadow"], lose, n, ADMIT_MIN_TOUCH))
    return None


def _probe_due(now_mono: float, now_wall: float) -> bool:
    """T109. Lock held; called only when the rule is about to DECLINE. True at most once per WAIT_PROBE_S wall-clock slot, and
    only if the held rate is at least WAIT_PROBE_S old. Claims the slot when it returns True."""
    global _probe_slot
    if WAIT_PROBE_S <= 0 or _svc_last_sample is None:
        return False
    age = now_mono - _svc_last_sample
    stats["wait_rate_age_s"] = int(age)
    if age < WAIT_PROBE_S:
        return False
    slot = int(now_wall // WAIT_PROBE_S)
    if slot == _probe_slot:
        return False
    _probe_slot = slot
    return True


def _wait_declines(backend, hit_keys) -> bool:
    """T46: the wait rule for one lookup's hit chunks. Decline iff (queued + own bytes) / service rate > tokens x c."""
    own = sum(_meta_size(backend, k) for k in hit_keys)
    tokens = len(hit_keys) * CHUNK_TOKENS
    latched_msg = None
    with _lock:
        stats["wait_decisions"] += 1
        svc = _svc_bps
        if not svc or tokens <= 0:
            stats["wait_cold_fetch"] += 1; stats["wait_fetch"] += 1
            return False
        wait_s = (_inflight_bytes + own) / svc
        if WAIT_FINISHED and _fin_wait_s is not None:
            fin_s = _fin_wait_s + own / svc            # T110: the wait finished loads just suffered, then this hit's own bytes
            if fin_s > wait_s:
                wait_s = fin_s; stats["wait_fin_priced"] += 1
        rec_s = tokens * PREFILL_US_PER_TOKEN / 1e6
        priced_lose = wait_s > rec_s
        decline = priced_lose
        if decline and _probe_due(time.monotonic(), time.time()):
            decline = False                            # T109: fetch this ONE hit to refresh a rate nothing else will refresh
            stats["wait_probe"] += 1
        stats["wait_defer" if decline else "wait_fetch"] += 1
        stats["wait_last_wait_ms"] = int(wait_s * 1000); stats["wait_last_recompute_ms"] = int(rec_s * 1000)
        latched_msg = _gate_observe(priced_lose)       # T102: the PRICED sign is the sample -- a probe fetches a hit priced to lose
    if latched_msg:
        _emit(latched_msg)                             # outside the lock, like every other emit here
    return decline


def _mtds_declines(backend, hit_keys) -> bool:
    """T82: MTDS Eq. 9 for one lookup's hit chunks. Decline iff own bytes / B_w >= tokens x c -- no queue, no backlog."""
    own = sum(_meta_size(backend, k) for k in hit_keys)
    tokens = len(hit_keys) * CHUNK_TOKENS
    with _lock:
        stats["mtds_decisions"] += 1
        bw = MTDS_BW_BPS if MTDS_BW_MODE == "nominal" else _svc_bps
        if not bw or tokens <= 0:
            stats["mtds_cold_fetch"] += 1; stats["mtds_fetch"] += 1
            return False
        load_s = own / bw
        saved_s = tokens * PREFILL_US_PER_TOKEN / 1e6
        decline = load_s >= saved_s
        stats["mtds_defer" if decline else "mtds_fetch"] += 1
        stats["mtds_bw_mbps"] = int(bw / 1e6)
        stats["mtds_last_load_ms"] = int(load_s * 1000); stats["mtds_last_saved_ms"] = int(saved_s * 1000)
        return decline


def _declines(backend, hit_keys) -> bool:
    """The per-hit decision of the mode that has one; fixed and adaptive decide on the cap in contains()."""
    if MODE == "wait":
        return _wait_declines(backend, hit_keys)
    if MODE == "mtds":
        return _mtds_declines(backend, hit_keys)
    return False


def _meta_size(backend, key) -> int:
    """Bytes this key would move, or 0 if we cannot tell (never blocks on unknown)."""
    try:
        meta = backend.dict.get(key)
        return int(getattr(meta, "size", 0) or 0)
    except Exception:  # noqa: BLE001 - accounting must never break serving
        return 0


TERM_PERIOD_S = float(os.environ.get("RLKV_TERM_TIMERS_PERIOD_S", "30"))
_term_reporter_started = False


def term_stats_line() -> str:
    """One line carrying every term_* counter this process has, in `name=value` form."""
    keys = ("term_lookup_calls", "term_lookup_us", "term_lookup_us_max",
            "term_cpu_reads", "term_cpu_bytes", "term_cpu_us",
            "term_load_cpu_only", "term_load_disk", "term_load_mixed", "term_load_empty")
    parts = []
    for k in keys:
        if k in stats:
            parts.append(f"{k}={stats[k]}")
    return "RLKV-TERMS " + " ".join(parts)


def _start_term_reporter() -> None:
    """The timers' OWN reporter, deliberately not the gate's.

    09-23, found by the effect gate on T114's first arm: every counter above was being incremented correctly and NONE of
    them ever reached the log, so `term_lookup_calls=0` failed the anchor and would have failed all nine arms. The gate's
    reporter (_start_reporter) is started only when the GATE is on; T113's whole point is that the timers install
    independently of it, so an arm with RLKV_TERM_TIMERS=1 and no gate variables -- which is exactly what the GPU-load
    sweep runs -- wrapped everything, counted everything and printed nothing. Numbers that never leave the process are
    not measurements, and a unit test that checks the wrapping cannot see that.
    """
    global _term_reporter_started
    if _term_reporter_started or TERM_PERIOD_S <= 0:
        return
    _term_reporter_started = True
    import atexit

    def loop():
        while True:
            time.sleep(TERM_PERIOD_S)
            with _lock:
                line = term_stats_line()
            _emit(line)

    threading.Thread(target=loop, name="rlkv-term-timers-stats", daemon=True).start()
    # one line at exit too, so an arm shorter than the period still reports
    atexit.register(lambda: _emit(term_stats_line() + " final=1"))


def install_term_timers() -> bool:
    """T113: ACCOUNTING ONLY -- the CPU level's own reads, a level stamp per whole load, and t_dec as the scheduler pays it.

    Installs nothing that can change a decision: no cap, no rule, no admission. That is the point -- a CONTROL arm can carry it,
    which is what makes rule-vs-threshold comparable BY LEVEL (T112 found the controls carry no counters at all, because the hook
    is installed only when the gate is on). Returns True if anything was wrapped. Never raises into the host process.
    """
    if not TERM_TIMERS:
        return False
    wrapped = []

    try:
        from lmcache.v1.storage_backend.local_cpu_backend import LocalCPUBackend
        if not LocalCPUBackend.__dict__.get("_rlkv_termed", False):
            real_cpu_get = LocalCPUBackend.get_blocking

            def get_blocking(self, key):
                t0 = time.monotonic()
                obj = real_cpu_get(self, key)
                dt = time.monotonic() - t0
                n = 0
                try:
                    n = int(getattr(getattr(obj, "metadata", None), "length", 0) or 0) or int(getattr(obj, "size", 0) or 0)
                except Exception:  # noqa: BLE001 -- accounting must never break serving
                    n = 0
                with _lock:
                    stats["term_cpu_reads"] += 1
                    stats["term_cpu_bytes"] += n
                    stats["term_cpu_us"] += int(dt * 1e6)
                    if _fin["depth"] > 0:
                        _fin["cpu_bytes"] += max(n, 1)     # this read belongs to the load being timed; a hit with unknown size still types the load
                return obj

            LocalCPUBackend.get_blocking = get_blocking
            LocalCPUBackend._rlkv_termed = True
            wrapped.append("LocalCPUBackend.get_blocking")
    except Exception as exc:  # noqa: BLE001
        _emit(f"RLKV: TERM TIMERS could not wrap the CPU level ({exc!r}) -- the CPU column will be empty")

    try:
        from lmcache.v1.lookup_client.lmcache_lookup_client import LMCacheLookupClient
        if not LMCacheLookupClient.__dict__.get("_rlkv_termed", False):
            real_lookup = LMCacheLookupClient.lookup

            def lookup(self, *a, **kw):
                t0 = time.monotonic()
                try:
                    return real_lookup(self, *a, **kw)
                finally:
                    us = int((time.monotonic() - t0) * 1e6)
                    with _lock:
                        stats["term_lookup_calls"] += 1
                        stats["term_lookup_us"] += us
                        if us > stats["term_lookup_us_max"]:
                            stats["term_lookup_us_max"] = us

            LMCacheLookupClient.lookup = lookup
            LMCacheLookupClient._rlkv_termed = True
            wrapped.append("LMCacheLookupClient.lookup")
    except Exception as exc:  # noqa: BLE001
        _emit(f"RLKV: TERM TIMERS could not wrap the lookup client ({exc!r}) -- t_dec will be empty in this process")

    if wrapped:
        _emit("RLKV: TERM TIMERS ACTIVE -- " + ", ".join(wrapped)
              + " (accounting only: no cap, no rule, no admission; safe on a control arm)")
        _start_term_reporter()
    else:
        _emit("RLKV: TERM TIMERS INERT -- nothing was wrapped; the arm measures no level and no decision time")
    return bool(wrapped)


def install_crash_guard() -> bool:
    """Patch ONLY LMCache 0.5.4's eviction bug, in EVERY arm -- including an unmodified baseline that sets no RLKV variable.

    WHY THIS IS A SEPARATE FUNCTION (2026-09-08, T49 c10). The 09-07 guard lived inside install(), and sitecustomize calls
    install() only when the arm sets RLKV_LMCACHE_GATE_BYTES. The plain-disk BASELINE sets none, by design -- it must run
    unmodified LMCache -- so the guard was imported into that process and never applied. And the baseline is the ONLY arm
    that crashes: c9 and c10 both died at request ~892 of 1,000 with 0 RLKV lines in their serve logs, against 372 in the
    gated arm running beside them. A contract test proved the wrapper worked; nothing proved it was installed where the
    crash happens.

    WHAT IT DOES, and nothing more: LocalDiskBackend.remove swallows FileNotFoundError instead of killing the worker. A
    missing file is a finished eviction; the bookkeeping (usage, dict) was already updated, so no number moves. No gate,
    no admission, no change to what LMCache decides to keep or fetch. That is what makes it disclosable in one sentence
    where a baseline TTFT is reported.

    The count is itself a measurement -- how often LMCache 0.5.4 actually hits the bug under a bounded disk -- so
    evict_missing_file must be reported wherever a guarded arm's number appears.
    """
    try:
        from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend
    except Exception:                                    # noqa: BLE001  no lmcache in this venv: the vLLM-tier arms
        return False
    if LocalDiskBackend.__dict__.get("_rlkv_crash_guard", False):
        return True                                      # own attribute only, as install() does for _rlkv_gated
    real_remove = getattr(LocalDiskBackend, "remove", None)   # the unit tests' stub backend has no remove(); the real class does
    if real_remove is None:
        return False

    def remove(self, key, force: bool = True):
        try:
            return real_remove(self, key, force)
        except FileNotFoundError:
            with _lock:
                stats["evict_missing_file"] = stats.get("evict_missing_file", 0) + 1
            return False

    LocalDiskBackend.remove = remove
    LocalDiskBackend._rlkv_crash_guard = True
    print("RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file and counts it in "
          "evict_missing_file; upstream 0.5.4 raises FileNotFoundError there and kills the worker). This is the ONLY "
          "change made to an ungated baseline arm.", flush=True)
    # T73 (10-11): the count is a measurement and it was printed ONLY on the gate's stats line, which a plain-LMCache arm (no
    # gate, no stats thread) never emits -- 197 guarded arms banked with the count unknown. One line at exit, from the guard
    # itself, in every guarded process; tools/t73_tabulate.py reads it (summed over the ranks).
    try:
        import atexit
        # through _emit, as the stats line goes: the gate's logger when installed (the probes in tests/test_lmcache_hook_real.py
        # parse the process's LAST stdout line as JSON), plain print in an ungated arm (no logger there; the worker's stdout
        # is the serve log). tools/t73_tabulate.py matches the sentence wherever it lands on the line.
        atexit.register(lambda: _emit(f"RLKV: crash guard final evict_missing_file={stats.get('evict_missing_file', 0)}"))
    except Exception:  # noqa: BLE001  a missing exit line costs a count, never the engine
        pass
    return True


def install() -> bool:
    """Patch LocalDiskBackend in place. Returns True if the gate is active."""
    if CAP_BYTES <= 0:
        return False
    from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend

    if LocalDiskBackend.__dict__.get("_rlkv_gated", False):   # own attribute only: a subclass of a patched class still needs its own patch
        return True

    real_contains = LocalDiskBackend.contains
    real_get = LocalDiskBackend.get_blocking
    real_batched = LocalDiskBackend.batched_get_blocking
    real_async_contains = getattr(LocalDiskBackend, "batched_async_contains", None)
    real_get_nb = getattr(LocalDiskBackend, "batched_get_non_blocking", None)

    def contains(self, key, pin: bool = False) -> bool:
        global _inflight_bytes
        with _lock:
            cap = _effective_cap(time.monotonic())
            congested = _inflight_bytes > cap
            if congested and MODE not in ("wait", "mtds", "measure"):     # T46: in wait mode the per-key cap never declines; batched_contains decides per hit
                stats["gate_deferred"] += 1
            stats["gate_calls"] += 1
            emit = STATS_EVERY > 0 and stats["gate_calls"] % STATS_EVERY == 0
            line = stats_line() if emit else None
        if line:
            _emit(line)
        if congested and MODE not in ("wait", "mtds", "measure"):
            # Report MISS: the block is on disk, but fetching it now would queue
            # behind in-flight reads and charge that delay to everyone else.
            # Deliberately does NOT pin -- a deferred hit must stay evictable.
            return False
        hit = real_contains(self, key, pin)
        if hit:
            with _lock:
                stats["gate_served"] += 1
        return hit

    def _account(delta: int) -> None:
        global _inflight_bytes
        with _lock:
            _inflight_bytes = max(0, _inflight_bytes + delta)

    def get_blocking(self, key):
        n = _meta_size(self, key)
        _account(n)
        t0 = time.monotonic()
        try:
            return real_get(self, key)
        finally:
            _account(-n)
            with _lock:
                _note_service(n, time.monotonic() - t0)
            with _lock:
                stats["reads"] += 1
                stats["read_bytes"] += n
                _rate.add(time.monotonic(), n)          # a completed read feeds the measured rate

    def batched_get_blocking(self, keys):
        n = sum(_meta_size(self, k) for k in keys)
        _account(n)
        t0 = time.monotonic()
        try:
            return real_batched(self, keys)
        finally:
            _account(-n)
            with _lock:
                _note_service(n, time.monotonic() - t0)
            with _lock:
                stats["reads"] += len(keys)
                stats["read_bytes"] += n
                _rate.add(time.monotonic(), n)

    LocalDiskBackend.contains = contains

    real_batched_contains = getattr(LocalDiskBackend, "batched_contains", None)
    if real_batched_contains is not None:
        def batched_contains(self, keys, pin: bool = False) -> int:
            """T46 (09-06): the SYNC lookup path. LMCache 0.5.4's lookup server calls cache_engine.lookup ->
            storage_manager.batched_contains -> backend.batched_contains (prefix hit count). The wait rule decides per HIT here."""
            n = real_batched_contains(self, keys, pin)
            if n and MODE in ("wait", "mtds") and _declines(self, keys[:n]):
                if pin:
                    for k in keys[:n]:
                        try:
                            self.unpin(k)
                        except Exception:  # noqa: BLE001
                            pass
                with _lock:
                    stats["gate_deferred"] += 1
                return 0
            return n
        LocalDiskBackend.batched_contains = batched_contains
    LocalDiskBackend.get_blocking = get_blocking
    LocalDiskBackend.batched_get_blocking = batched_get_blocking

    # 09-07 06:39 (T49 c9): LMCache 0.5.4's disk eviction called os.remove on a chunk file that was already gone and the
    # worker died (FileNotFoundError in LocalDiskBackend.remove via submit_put_task -> batched_remove; once in four disk
    # arms, under the tighter 2 x 200 GB cap where evictions are ~2x more frequent). A missing file is a finished eviction:
    # swallow it, count it, keep the engine up. No number changes -- the bookkeeping (usage, dict) was already updated.
    # T54: the WRITE side. submit_put_task is the single funnel -- batched_submit_put_task loops over it -- so one
    # wrapper covers both. A decline simply does not call the real method: the real one ref_count_up()s the memory
    # object and hands it to the disk worker, so skipping it leaks nothing (the caller still owns its reference).
    real_submit = getattr(LocalDiskBackend, "submit_put_task", None)
    if real_submit is not None and (ADMIT_MIN_TOUCH > 0 or SKIP_EXISTING_PUT):
        def submit_put_task(self, key, memory_obj, on_complete_callback=None):
            if SKIP_EXISTING_PUT:
                try:
                    with self.disk_lock:
                        held = key in self.dict
                except Exception:  # noqa: BLE001 -- never stand between LMCache and its disk over a bookkeeping question
                    held = False
                if held:
                    with _lock:
                        stats["put_skip_existing"] += 1
                    return None                  # already on disk: a second write of the same bytes buys nothing
            if ADMIT_MIN_TOUCH > 0 and not _admits(key):
                return None                      # not stored: this chunk will be recomputed, and offered again
            return real_submit(self, key, memory_obj, on_complete_callback=on_complete_callback)
        LocalDiskBackend.submit_put_task = submit_put_task

    install_crash_guard()          # idempotent; a gated arm needs the same upstream bugfix the baseline does

    if real_async_contains is not None:
        async def batched_async_contains(self, lookup_id, keys, pin: bool = False):
            with _lock:
                cap = _effective_cap(time.monotonic())
                congested = _inflight_bytes > cap
                stats["gate_calls"] += 1
                stats["async_lookups"] = stats.get("async_lookups", 0) + 1
                if congested:
                    stats["gate_deferred"] += 1
                emit = STATS_EVERY > 0 and stats["gate_calls"] % STATS_EVERY == 0
                line = stats_line() if emit else None
            if line:
                _emit(line)
            if congested and MODE not in ("wait", "mtds", "measure"):
                # 0 hit chunks = a miss to the storage manager: the engine recomputes; nothing pinned.
                return 0
            n = await real_async_contains(self, lookup_id, keys, pin)
            if n and MODE in ("wait", "mtds") and _declines(self, keys[:n]):
                if pin:
                    for k in keys[:n]:
                        try:
                            self.unpin(k)
                        except Exception:  # noqa: BLE001
                            pass
                with _lock:
                    stats["gate_deferred"] += 1
                return 0
            if n:
                with _lock:
                    stats["gate_served"] += 1
            return n
        LocalDiskBackend.batched_async_contains = batched_async_contains

    if real_get_nb is not None:
        async def batched_get_non_blocking(self, lookup_id, keys, *args, **kwargs):
            n = sum(_meta_size(self, k) for k in keys)
            _account(n)
            with _lock:
                stats["inflight_max"] = max(stats.get("inflight_max", 0), _inflight_bytes)
            t0 = time.monotonic()
            try:
                return await real_get_nb(self, lookup_id, keys, *args, **kwargs)
            finally:
                _account(-n)
                with _lock:
                    stats["reads"] += len(keys)
                    stats["read_bytes"] += n
                    stats["batches"] = stats.get("batches", 0) + 1
                    _rate.add(time.monotonic(), n)
                    _note_service(n, time.monotonic() - t0)
        LocalDiskBackend.batched_get_non_blocking = batched_get_non_blocking

    if NET_TIER:                                                     # T279: the remote tier's reads feed the service rate and the wait
        _net = _install_remote_reads()
        if _net:
            print("RLKV: LMCACHE GATE NET TIER ACTIVE -- the remote backend's reads are timed into the service rate and the finished-"
                  "load wait (%s) (T279)" % ", ".join(_net), flush=True)

    global _fin_installed
    if WAIT_FINISHED and MODE in ("wait", "measure"):
        try:
            from lmcache.v1.cache_engine import LMCacheEngine
            if not LMCacheEngine.__dict__.get("_rlkv_fin_timed", False):
                real_retrieve = LMCacheEngine.retrieve

                def retrieve(self, *args, **kwargs):
                    _fin_begin()
                    t0 = time.monotonic()
                    try:
                        return real_retrieve(self, *args, **kwargs)
                    finally:
                        _fin_end(time.monotonic() - t0)
                LMCacheEngine.retrieve = retrieve
                LMCacheEngine._rlkv_fin_timed = True
            _fin_installed = True
        except Exception as exc:  # noqa: BLE001 -- degrade the EXPERIMENT (the INERT banner fails the arm), never the engine
            _fin_installed = False
            print(f"RLKV: finished-load timing install FAILED ({exc!r})", flush=True)

    LocalDiskBackend._rlkv_gated = True
    _start_reporter()

    global _log
    try:
        from lmcache.logging import init_logger
        _log = init_logger(__name__)
    except Exception:  # noqa: BLE001
        _log = None
    _emit("RLKV: LMCACHE CONGESTION GATE ACTIVE (cap %.0f MB in-flight disk reads; "
          "over cap -> contains() reports MISS and the engine recomputes)" % (CAP_BYTES / 1e6))
    if MODE == "measure":
        # 09-24, found by the live smoke's effect gate: this banner sat INSIDE `if MODE == "wait"` and was never printed, so the
        # gate read a measure arm as "priced as bytes/rate only" while the sampler was in fact installed (wait_fin_samples=180).
        _emit("RLKV: LMCACHE MEASURE MODE ACTIVE (T117: every measurement wrap of the wait rule is installed -- per-read "
              "service rate, the finished-load wait, the level stamp -- and NOTHING is declined here; the decision is the "
              "scheduler's, see RLKV: SCHED RULE)")
    if MODE == "wait":
        _emit("RLKV: LMCACHE WAIT RULE ACTIVE (decline a disk hit iff (queued + own bytes) / measured per-read service rate > "
              "hit tokens x %.0f us/token, the prefill cost T30 measured on this GPU pair; cold start = fetch; no GPU-backlog "
              "term here -- the hook cannot see vLLM's scheduler)" % PREFILL_US_PER_TOKEN)
    if MODE == "mtds":
        _emit("RLKV: LMCACHE MTDS RULE ACTIVE (T82: MTDS Eq. 9 per lookup -- decline a disk hit iff own bytes / B_w >= hit "
              "tokens x %.0f us/token; B_w = %s; NO queue term and NO backlog term, which is the comparison; cold start = "
              "fetch)" % (PREFILL_US_PER_TOKEN, ("nominal %.2f GB/s" % (MTDS_BW_BPS / 1e9)) if MTDS_BW_MODE == "nominal"
                          else "the measured per-read service rate, their rule at its best"))
    if ADMIT_MIN_TOUCH > 0:
        _emit("RLKV: LMCACHE STORE ADMISSION ACTIVE (T54: admit a chunk on offer %d, recompute it before that -- C11's "
              "criterion, a KV write is worth P(reuse) x (recompute - read) and on this tier the read loses to the "
              "recompute; the mechanism is classical, the price is ours; tracking at most %d keys)"
              % (ADMIT_MIN_TOUCH, ADMIT_TRACK_MAX))
    if WAIT_PROBE_S > 0 and MODE == "wait" and CAP_BYTES > 0:
        _emit("RLKV: LMCACHE WAIT RULE PROBE ACTIVE (T109: when the rule would decline and its held rate is >= %d s old, fetch that one "
              "hit and let the read refresh the rate; at most one probe per %d s wall-clock slot, so TP ranks probe the same hit)"
              % (int(WAIT_PROBE_S), int(WAIT_PROBE_S)))
    elif WAIT_PROBE_S > 0:
        _emit("RLKV: LMCACHE WAIT RULE PROBE INERT (RLKV_LMCACHE_WAIT_PROBE_STALE_S is set without GATE_MODE=wait: nothing to probe for)")
    if WAIT_FINISHED and _fin_installed:
        _emit("RLKV: LMCACHE WAIT RULE FINISHED-LOAD WAIT ACTIVE (T110: every whole load is timed; its wait = wall time - its disk "
              "bytes / the per-read service rate, kept as an EMA; a hit is priced with that wait + own bytes / rate where that is "
              "the larger price -- T108: bytes in flight priced 2.0 s loads as wins)")
    elif WAIT_FINISHED:
        _emit("RLKV: LMCACHE WAIT RULE FINISHED-LOAD WAIT INERT (RLKV_LMCACHE_WAIT_FINISHED=1 needs GATE_MODE=wait and a timed "
              "LMCacheEngine.retrieve: the arm would run as the bytes-in-flight rule under this name)")
    if SKIP_EXISTING_PUT:
        _emit("RLKV: LMCACHE SKIP-EXISTING PUT ACTIVE (T109: a put whose key the disk backend already holds is dropped -- a declined "
              "hit is recomputed and re-offered, and upstream skips only a put still in flight)")
    if ADMIT_GATED and ADMIT_MIN_TOUCH > 0 and MODE == "wait":
        _emit("RLKV: LMCACHE GATED ADMISSION ACTIVE (T102: store everything, as LMCache ships, until the wait rule's own "
              "priced hits say reads LOSE -- at least %d seen and half or more of the last %d losing -- then LATCH "
              "admission by the counter on for the rest of the run; one-way, because admission itself makes the reads "
              "win again; offers are counted from the first request)" % (ADMIT_GATE_MIN, 2 * ADMIT_GATE_MIN))
        stats["admit_gate_swept"] = _gate_sweep_stale()
        _emit("RLKV: LMCACHE GATED ADMISSION: ONE LATCH PER ENGINE (T102b: the first rank to latch publishes %s and every "
              "rank adopts it; %d stale marker(s) of dead engines swept)" % (_GATE_LATCH_FILE, stats["admit_gate_swept"]))
    elif ADMIT_GATED:
        _emit("RLKV: LMCACHE GATED ADMISSION INERT (RLKV_LMCACHE_ADMIT_GATED=1 needs GATE_MODE=wait and "
              "ADMIT_MIN_TOUCH > 0: the wait rule supplies the read-vs-recompute samples; without them the gate never "
              "latches and every offer is stored)")
    if MODE == "adaptive":
        _emit("RLKV: LMCACHE ADAPTIVE GATE ACTIVE (cap = measured disk-read rate x %.2fs wait budget over a %.1fs window, "
              "clipped to %.0f..%.0fMB; fallback %.0fMB until reads complete; hold last rate across empty windows: %s)"
              % (WAIT_S, WINDOW_S, CAP_MIN / 1e6, CAP_MAX / 1e6, CAP_BYTES / 1e6, "ON" if HOLD else "OFF"))
    return True


def inflight_bytes() -> int:
    with _lock:
        return _inflight_bytes
