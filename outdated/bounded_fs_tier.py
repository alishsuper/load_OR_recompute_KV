"""Capacity-bounded filesystem secondary tier.

WHY THIS EXISTS
---------------
vLLM's `FileSystemTierManager` has no capacity and no eviction: grep
`capacity|max_bytes|evict` in `vllm/v1/kv_offload/tiering/fs/manager.py`
returns nothing. It is a write-through store that grows without limit. One
100-request run leaves 23GB / 26,183 files on disk against a 26,203-block
unique working set -- the SSD ends up holding 99.9% of everything the workload
ever touches.

The consequence is the root cause of every null result in Phase 1: **a DRAM
eviction never causes a recompute**, it only demotes a hit from DRAM speed to
SSD speed. Every policy comparison we ran was contesting hit LATENCY, not hit
RATE, which is why LRU / PCR / Bayesian all landed within 0.003s of each other.

`sim_tier_bound.py` prices the fix. At >=16.8GB of total tier capacity, LRU and
clairvoyant Belady score IDENTICALLY on this workload (gap exactly zero) -- no
policy can differ from any other. Bound the tier to ~4GB and the gap opens to
9,067 blocks = 162ms/request, versus a 26ms adapter overhead and a +/-0.004s
noise floor. That is the headroom this class exists to create.

SAFETY CONTRACT (read before changing eviction)
-----------------------------------------------
Eviction MUST NOT race a lookup or a load. vLLM does not tolerate a failed
transfer -- `offloading/worker.py:341` is literally

    # we currently do not support job failures
    assert transfer_result.success

so "let the load fail and recompute" is NOT available as a fallback; it takes
down EngineCore. A file may therefore only be deleted when no live request
could still act on it. Three pin sources, all enforced in `_pinned()`:

  1. in-flight store jobs   -- file is mid-write (`store_block` writes a temp
     file then atomically replaces, so a partial block is never visible, but
     the key must not be considered resident-and-evictable yet either);
  2. in-flight load jobs    -- the file is being read right now;
  3. keys in the async lookup manager's `_lookup_state` -- vLLM caches lookup
     results there for as long as some live request references the key
     (`async_lookup.py:175 cleanup()` clears them on request completion). A
     cached True that we then delete behind is exactly the stale-hit bug.

Capacity is enforced BEST-EFFORT: if everything over the limit is pinned we go
over rather than break the contract, and count it in `evict_short`. This
mirrors the atomicity rule the DRAM policy already follows (`evict(n)` returns
None rather than partially evicting). A persistently high `evict_short` means
concurrency is too high for the configured capacity -- lower `--max-num-seqs`,
do not relax the pinning.
"""
from __future__ import annotations

import json
import math
import os
import threading
import random
import time
from collections import Counter, OrderedDict, deque
from collections.abc import Collection, Iterable

from vllm.logger import init_logger
from vllm.v1.kv_offload.base import OffloadKey, ReqContext
from vllm.v1.kv_offload.tiering.base import JobResult, LookupResult
from vllm.v1.kv_offload.tiering.fs.manager import FileSystemTierManager

logger = init_logger(__name__)

# Ranking callback: (candidates_coldest_first, n_needed) -> ordered victims.
# Defaults to LRU (identity on a coldest-first list). PCR / Bayesian / the RL
# agent plug in here, mirroring `rank_eviction` on the DRAM side.
_rank_victims = None

# Live tier instances, so the RLKV-STATS daemon in rlkv_engine_ext can emit SSD
# counters on the same timer as the DRAM ones. The tier is constructed deep
# inside vLLM's factory, so there is no other handle on it.
INSTANCES: list["BoundedFileSystemTierManager"] = []

# How many of the coldest resident blocks a policy may rank per eviction pass.
# Env-overridable because it is a headroom knob, not just a cost guard:
# `sim_tier_bound.windowed_belady_misses` shows a 256-block window leaves only
# 28.8% of the full Belady gain reachable (46.9 of 162.5 ms/request), rising to
# 80.1% at 2048. Widening it costs hot-path time -- ranking every resident key
# is what stalled the engine in bug #1 -- so the default stays conservative and
# a sweep raises it deliberately. Kept in sync with
# rlkv_engine_ext._EVICT_WINDOW, which does the same job for the DRAM tier.
_EVICT_WINDOW = int(os.environ.get("RLKV_EVICT_WINDOW", "256"))

# -- decision log (RLKV_DECISION_LOG=path) ---------------------------------
# Records what the evictor actually SAW and CHOSE, so live decisions can be
# diffed against the simulator's decision-by-decision. Exists because offline
# capture of 38-55% became ~11% live and the simulator predicted the wrong
# SIGN for both learned arms: the policies demonstrably decide differently in
# the engine, and aggregate counters cannot say where.
#
# One compact line per evict call (need/scanned/pinned/victims); the full
# pin-filtered candidate window every 50th call. `pinned` is the count the
# simulator cannot see at all -- blocks held by in-flight jobs or the async
# lookup state are removed from the window BEFORE the policy ranks it, and
# CacheEnv has no concept of either.
_DECLOG_PATH = os.environ.get("RLKV_DECISION_LOG")
_declog_file = None
_declog_calls = 0


def _hex16(key) -> str:
    """Stripped-key hex prefix, matching the adapter/sim key space (the
    4-byte group suffix is removed exactly as PolicyBackedCachePolicy._k
    does), truncated for log size. 16 hex chars = 64 bits; collisions within
    a 10k-block tier are negligible."""
    if isinstance(key, bytes):
        return (key[:-4] if len(key) > 4 else key).hex()[:16]
    return str(key)[:16]


def _declog(rec: dict) -> None:
    global _declog_file
    try:
        if _declog_file is None:
            # Line-buffered: one small write per evict call (~50/s), and no
            # tail loss on SIGTERM beyond a partial final line.
            _declog_file = open(_DECLOG_PATH, "a", buffering=1)
        _declog_file.write(json.dumps(rec, separators=(",", ":")) + "\n")
    except Exception:  # noqa: BLE001
        logger.exception("RLKV: decision log failed; continuing")


def set_victim_ranker(fn) -> None:
    """Install a policy ranking function for SSD eviction. None restores LRU."""
    global _rank_victims
    _rank_victims = fn


# Residency observers. Without these the TierTracker only ever learns about
# DRAM, and `on_evict` DELETES a block's history once it is resident nowhere
# (tier_tracker.py:160). A block demoted from DRAM to SSD would therefore lose
# its hit counts, every SSD eviction candidate would look brand new, and any
# score-based policy would tie and silently fall back to LRU -- the exact
# failure mode already found and fixed once in the Bayesian predictor.
_on_store = None
_on_evict = None


def _req_id_of(job_metadata) -> str | None:
    """Storing request's id, or None. `JobMetadata.req_context` is typed as
    non-optional upstream, but this runs on the engine hot path and a missing
    attribute must degrade the FEATURE, not the engine."""
    ctx = getattr(job_metadata, "req_context", None)
    return None if ctx is None else getattr(ctx, "req_id", None)


# ---------------------------------------------------------------------------
# T26 (08-30): the decision's OWN cost, measured on both arms. The scheduler side of the connector
# (rlkv_engine_ext, same EngineCore process) records each request's prompt length when it is first
# looked up and its prefill wall time when its prompt is fully computed; the tier turns those into
# the recompute cost of the blocks it declined (prefill_s x declined_tokens / computed_tokens) and
# pairs it with the measured load delay of the requests it fetched for.
# ---------------------------------------------------------------------------
REQ_INFO: dict = {}                 # req_id -> {"prompt_tokens": int, "t": monotonic}
PREFILL_DONE: "deque" = deque()     # (req_id, prefill_s, computed_tokens)


def record_request(req_id, prompt_tokens: int) -> None:
    REQ_INFO[req_id] = {"prompt_tokens": int(prompt_tokens), "t": time.monotonic()}
    if len(REQ_INFO) > 8192:                      # bounded: drop the oldest
        for k in list(REQ_INFO)[:2048]:
            REQ_INFO.pop(k, None)


GPU_BACKLOG: dict = {"tokens": 0, "t": 0.0}   # T30 (09-04 23:10): prefill tokens queued for the GPU (waiting + running-remaining), per step


def record_backlog(tokens: int) -> None:
    """Scheduler side (rlkv_engine_ext), once per step: prompt tokens still to be prefilled by the GPU."""
    GPU_BACKLOG["tokens"] = int(tokens); GPU_BACKLOG["t"] = time.monotonic()


def online_policy_state(eps: float, nmin: int, window: int, warmup: int, seed: int, forget: int = 0) -> dict:
    """T80's whole state, built here so __init__ and the treatment preflight's build() construct the SAME thing.

    stats[q] = [n_followed, sum_ttft_followed, sumsq_followed, n_inverted, sum_ttft_inverted, sumsq_inverted]
    pending[req_id] = (quintile, inverted, t_decided) -- rewarded when the client's feed reports that request's TTFT."""
    return {"eps": float(eps), "nmin": int(nmin), "window": deque(maxlen=int(window)), "warmup": int(warmup),
            "seed": int(seed), "rng": random.Random(int(seed)), "stats": {}, "pending": {},
            "forget": int(forget)}   # T68's lesson: a policy that acts changes the state it measured; older rewards fade


def online_policy_estimate(stats_row, nmin: int):
    """(mean TTFT followed - mean TTFT inverted, t) for one quintile, or None until both actions have nmin rewards.
    Positive = inverting the rule is faster there."""
    nf, sf, qf, ni, si, qi = stats_row
    if nf < nmin or ni < nmin:
        return None
    mf, mi = sf / nf, si / ni
    vf = max(qf / nf - mf * mf, 0.0); vi = max(qi / ni - mi * mi, 0.0)
    se = math.sqrt(vf / nf + vi / ni)
    est = mf - mi
    return est, (est / se if se > 0 else (float("inf") if est > 0 else float("-inf") if est < 0 else 0.0))


def record_prefill(req_id, prefill_s: float, computed_tokens: int) -> None:
    PREFILL_DONE.append((req_id, float(prefill_s), int(computed_tokens)))
    while len(PREFILL_DONE) > 8192:
        PREFILL_DONE.popleft()


def set_tier_observer(on_store=None, on_evict=None) -> None:
    """Install residency callbacks: on_store(keys, req_id), on_evict(key)."""
    global _on_store, _on_evict
    _on_store, _on_evict = on_store, on_evict


# ---------------------------------------------------------------------------
# BYTE-DOSE INSTRUMENT (RLKV_TIER_PAD_FACTOR=N)
# ---------------------------------------------------------------------------
# Claim 1 says the fetch-vs-recompute decision is set by bytes moved per block.
# The evidence so far is two points from two MODELS (Llama 8.4MB/block costs
# 4.4s; Qwen 0.92MB/block pays 1.7s) -- so "bytes caused the flip" is inference,
# not measurement: the models differ in more than bytes.
#
# This instrument makes bytes a knob on ONE model. On store we write the real
# block followed by (N-1) blocks of filler; on load we read the WHOLE padded
# object and hand back only the real block. The engine therefore receives
# byte-identical KV -- outputs stay bit-identical, no accuracy risk -- while the
# tier moves N x the bytes. Everything else (model, prefill cost, workload,
# schedule, hit rate, tier capacity IN BLOCKS) is unchanged, so a sign flip as N
# rises is caused by bytes alone, and the crossing point is the threshold the
# analytical model must predict.
#
# Honest scope, stated in the paper: this inflates the TRANSFER term only. It
# does not change GPU memory pressure, block count, or add quantise/dequantise
# compute. That is the point -- exactly one term moves.
#
# Implementation notes:
#  * The filler is DISTINCT bytes at distinct offsets, not a re-read of the same
#    block, so the drive cannot serve it from an internal cache and the device
#    genuinely moves N x the bytes.
#  * vLLM's io.store_block/load_block use O_DIRECT, so the buffer address, file
#    offset and length must be 512-byte aligned. Padding by an integer multiple
#    of an already-aligned block keeps every read aligned, and the scratch
#    buffer is mmap-backed (page aligned).
#  * Patching targets the names as bound in vLLM's manager module, because
#    submit_store/submit_load look them up there via functools.partial.
_PAD_FACTOR = int(os.environ.get("RLKV_TIER_PAD_FACTOR", "1"))
_pad_scratch = threading.local()


def _aligned_scratch(nbytes: int):
    """Per-worker page-aligned buffer, grown on demand (O_DIRECT needs it)."""
    buf = getattr(_pad_scratch, "buf", None)
    if buf is None or len(buf) < nbytes:
        import mmap as _mmap
        buf = _mmap.mmap(-1, nbytes)          # anonymous => page aligned
        _pad_scratch.buf = buf
    return buf


def install_pad_instrument() -> None:
    """Multiply bytes moved per block by RLKV_TIER_PAD_FACTOR, losslessly."""
    if _PAD_FACTOR <= 1:
        return
    from vllm.v1.kv_offload.tiering.fs import io as _io
    from vllm.v1.kv_offload.tiering.fs import manager as _mgr

    _real_store, _real_load = _mgr.store_block, _mgr.load_block
    _O_DIRECT = _io.O_DIRECT

    filler_cache: dict[int, bytes] = {}

    def _filler(block_size: int) -> bytes:
        """(N-1) blocks of distinct bytes, built ONCE per block size.

        Distinct per 4 KiB page so neither the page cache nor the drive's own
        cache can serve the padding cheaply; built once because this runs on
        the store hot path and generating ~1 MB per call in Python would
        dominate the very transfer cost we are trying to measure."""
        cached = filler_cache.get(block_size)
        if cached is None:
            page = 4096
            # 8 distinct 4 KiB pages, then rotated per slot so that no two pad
            # slots hold the same bytes -- identical slots could be deduped or
            # served from the drive's cache, and the arm would move fewer bytes
            # than it reports (test_padding_is_not_a_repeat_of_the_block).
            pages = [bytes(((p * 37 + i) & 0xFF) for i in range(page))
                     for p in range(8)]
            slots = []
            for slot in range(1, _PAD_FACTOR):
                rot = pages[slot % 8:] + pages[:slot % 8]
                body = b"".join(rot)
                one = (body * ((block_size // len(body)) + 1))[:block_size]
                # Stamp the slot index so even a same-rotation collision differs.
                one = bytes([slot & 0xFF]) + one[1:]
                slots.append(one)
            cached = b"".join(slots)
            filler_cache[block_size] = cached
        return cached

    def padded_store(dest_path, buffer, offset, block_size):
        if os.path.exists(dest_path):
            return
        _real_store(dest_path, buffer, offset, block_size)
        # Append (N-1) blocks of filler so the object on disk is N x block_size.
        with open(dest_path, "r+b") as f:
            f.seek(0, os.SEEK_END)
            f.write(_filler(block_size))

    def padded_load(source_path, view, offset, block_size):
        total = block_size * _PAD_FACTOR
        scratch = _aligned_scratch(total)
        fd = None
        try:
            fd = os.open(source_path, os.O_RDONLY | _O_DIRECT)
            got = os.readv(fd, [memoryview(scratch)[:total]])
            if got < block_size:
                raise OSError(f"Short read: expected >={block_size}, read {got}")
        except Exception:
            try:
                os.remove(source_path)
            except OSError:
                pass
            raise
        finally:
            if fd is not None:
                os.close(fd)
        # Only the real block reaches the engine; the filler is discarded.
        view.cast("B")[offset:offset + block_size] = \
            memoryview(scratch)[:block_size]

    _mgr.store_block, _mgr.load_block = padded_store, padded_load
    logger.warning("RLKV: BYTE-DOSE PAD INSTRUMENT ACTIVE (factor %dx; tier "
                   "moves %dx bytes per block, KV data unchanged)",
                   _PAD_FACTOR, _PAD_FACTOR)


# ---------------------------------------------------------------------------
# ADAPTIVE FETCH GATE (learned-controller lane, step 1; 2026-08-28). The fixed
# gate defers a fetch when more than RLKV_FETCH_GATE_BYTES of loads are in
# flight. That constant is right at one operating point only: the same bytes
# take 120 ms per request on a fast drive and 230 ms on a slow one (sar, 08-28),
# and the gate loses at 74% load and pays at 84% (open-loop sweep). The adaptive
# rule keeps the SAME decision -- defer when the expected queueing delay of a
# fetch is too long -- but computes the cap from the MEASURED load throughput:
#     cap_bytes = rate_bps * wait_budget_s, clipped to [cap_min, cap_max],
# where rate_bps is the bytes of loads completed over the last window. Slow
# drive -> lower rate -> smaller cap -> more recomputes; fast drive -> the
# reverse. Measured, never nominal (the sentence that separates this from
# MTDS Eq. 9). Until the first loads complete the fixed cap is the fallback.
# ---------------------------------------------------------------------------


class LoadRateWindow:
    """Aggregate load throughput: bytes completed over the last `window_s`.

    hold=True (2026-09-03): when the window is EMPTY -- no load completed in the last window_s -- keep
    reporting the last rate that had completions instead of None. Measured on every banked adaptive arm
    (Kingston and Crucial, three models): with hold=False the rule fell back to the fixed 256 MB cap at
    55-63% of its decisions, because loads complete in bursts and a 2 s window is empty between them,
    so "the adaptive rule" was the constant more than half the time. Holding the last measured rate
    keeps the cap measured, never nominal; `held` says whether the last answer was a hold.
    """

    def __init__(self, window_s: float = 2.0, hold: bool = False):
        self.window_s = float(window_s)
        self.hold = bool(hold)
        self._done: deque = deque()  # (t_finish, nbytes)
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
        """Bytes per second over the window; None before any completion.

        With hold=True an empty window returns the last non-empty rate (held=True); the first-ever
        call before any completion is still None, so the fixed cap remains the cold-start fallback.
        """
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
    """Cap on in-flight load bytes so that a new fetch waits at most ~wait_budget_s."""
    if rate_bps is None:
        return int(fallback)
    return int(min(hi, max(lo, rate_bps * wait_budget_s)))


def gate_config_from_env(env=None) -> dict:
    """Everything the gate reads from the environment, in one testable place."""
    env = os.environ if env is None else env
    mode = env.get("RLKV_FETCH_GATE_MODE")
    if mode not in ("fixed", "adaptive", "bandit", "ttft", "cost", "wait", "mtds"):
        mode = "adaptive" if env.get("RLKV_FETCH_GATE_ADAPTIVE") == "1" else "fixed"
    return {
        "cap_bytes": int(env.get("RLKV_FETCH_GATE_BYTES", "0")),
        "mode": mode,
        "adaptive": mode in ("adaptive", "bandit", "ttft", "cost"),   # the bandits' cold-start fallback is the adaptive rule; "wait"/"mtds" use no cap at all
        "mtds_bw_bps": float(env.get("RLKV_MTDS_BW_BPS", "3.5e9")),   # T41: MTDS Eq. 9's NOMINAL bandwidth (their B_w); default = the tier drive's spec sequential read
        # T58 (09-08): "measured" gives their FORM our own in-run per-load service rate instead of a constant. T41 beat
        # their rule at its nominal constant, which a reviewer answers in one line -- you beat a badly chosen number,
        # not a bad design -- and fairly so, since Eq. 9's B_w is the PCIe bandwidth and we apply it to an SSD. With the
        # constant equalised, what remains between their arm and ours is the FORM: theirs has no queue term and does
        # not price the wait. See docs/analysis/mtds_eq9_fidelity.md.
        "mtds_bw_mode": (env.get("RLKV_MTDS_BW_MODE", "nominal") or "nominal").strip().lower(),
        # T66 stage B (09-09): the WRITE side's randomised counterfactual, mirroring T37b on the fetch side. A share
        # of store-admission decisions is flipped at random (seeded) and every decision is logged with the features
        # stage A's feasible policy uses, so stage C can evaluate a learned admitter OFF-POLICY with real propensities
        # instead of replaying a deterministic rule against itself.
        "admit_flip_frac": float(env.get("RLKV_STORE_ADMIT_FLIP_FRAC", "0") or 0),
        "admit_flip_seed": int(env.get("RLKV_STORE_ADMIT_FLIP_SEED", "66") or 66),
        "admit_log": env.get("RLKV_STORE_ADMIT_LOG", ""),
        # T65 (09-09): the LEARNED admitter, live. A json of thresholds replaces the touch rule at store time. Stage A
        # fitted "touch>=2 & gap<=128,000, tightened to 32,000 once occupancy >= 0.9" and captured 30.3% of the
        # oracle-minus-rule gap on held-out data; stage C refits it on stage B's log, and this is what runs it.
        "admit_policy": env.get("RLKV_STORE_ADMIT_POLICY", ""),
        "admit_price": env.get("RLKV_STORE_ADMIT_PRICE", ""),
        "wait_floor": mode == "ttft" and env.get("RLKV_TTFT_FLOOR", "") == "wait",   # T24 (09-05): the TTFT learner overrides the WAIT rule, not the cap rule
        # T56 (2026-09-07): the GPU-backlog term's COEFFICIENT. T37b priced lane 4 and found 2,548 ms of headroom whose
        # sign is monotone in the rule's own margin: the rule's DEFERS are right (flipping costs 4-9 s) and its FETCHES
        # are wrong in the three lowest margin quintiles (flipping gains 1.4-6.7 s). That is this term subtracting too
        # much -- it credits a fetch with fully overlapping the GPU queue, which on a saturated drive it does not.
        # alpha scales it: 1.0 is the rule as shipped since 09-04 23:10, 0.0 removes the term (the pre-09-04 rule that
        # collapsed to never-fetch on w5), and the sweep asks whether one constant recovers the headroom.
        "wait_backlog_alpha": float(env.get("RLKV_WAIT_BACKLOG_ALPHA", "1.0") or 1.0),
        "wait_flip_frac": float(env.get("RLKV_WAIT_FLIP_FRAC", "0") or 0),     # T37b (09-06): randomised counterfactual -- flip this share of priced sticky decisions
        "wait_flip_seed": int(env.get("RLKV_WAIT_FLIP_SEED", "43") or 43),     # T37b: seeded so the flip set is reproducible from the log
        # T68 (09-10): THE RESTRICTED POLICY. T37b/T61 priced lane 4 and stage 1 found the headroom is
        # CONTEXT-shaped on Llama -- the rule is right in the top two margin quintiles and wrong in the
        # bottom three -- so a policy that inverts the rule ONLY there, and follows it elsewhere, captures
        # +2,796 ms of a 2,795 ms bound. The bucket is computable at decision time from the rule's own
        # margin, which is what makes this implementable rather than an oracle.
        "wait_policy": env.get("RLKV_WAIT_POLICY", ""),
        # T79 (09-10): THE SAME POLICY, SELF-CALIBRATING. T68's arm carried four quintile cut points fitted offline
        # on flip_w8l's margins; the live distribution moved and it inverted 82% of decisions where it was fitted
        # to invert ~60%, pushing the rule from 51% to 95% deferral. A fitted quantile boundary is only a quantile
        # of the distribution it was fitted on. Here the cut points are DERIVED in-run from the trailing window
        # of margins, the way the wait rule derives its service rate -- so the policy carries no fitted magnitude
        # at all, only k (an integer stage 1 chose on held-out evidence) and a smoothing window.
        "wait_policy_live": int(env.get("RLKV_WAIT_POLICY_LIVE", "0") or 0),        # k: invert the bottom k of 5 LIVE quintiles; 0 = off
        "wait_policy_window": int(env.get("RLKV_WAIT_POLICY_WINDOW", "500") or 500),   # trailing margins the quintiles are taken from
        "wait_policy_warmup": int(env.get("RLKV_WAIT_POLICY_WARMUP", "100") or 100),   # follow the rule until the window holds this many
        # T80 (09-11): THE RULE-ANCHORED CAUSAL BANDIT. T79 derives the strata in-run but still carries k=3 -- a
        # fitted choice of WHICH strata to invert, made offline on flip_w8l. Here nothing is fitted. Within each live
        # margin quintile the engine randomises a small share of its own decisions (T37b's flip, now the learner's
        # exploration), keeps the mean TTFT of followed and inverted decisions per quintile from the client's feed,
        # and inverts the rule in a quintile iff its own estimate says inverting is faster. Within a quintile the
        # action depends on nothing but the coin, so both means are unbiased -- the confound T77 found in every
        # off-policy reward on this system cannot arise. The rule is the prior; the learner owns the residual; its
        # worst case is bounded by eps times the cost of a random flip.
        "wait_policy_online": int(env.get("RLKV_WAIT_POLICY_ONLINE", "0") or 0),      # 1 = on; 0 = off
        "wait_policy_eps": float(env.get("RLKV_WAIT_POLICY_EPS", "0.2") or 0.2),      # exploration share of post-warm-up decisions
        "wait_policy_nmin": int(env.get("RLKV_WAIT_POLICY_NMIN", "10") or 10),        # rewards per action per quintile before it may invert
        "wait_policy_seed": int(env.get("RLKV_WAIT_POLICY_SEED", "80") or 80),        # the exploration coin's seed (reproducible from the log)
        "wait_policy_forget": int(env.get("RLKV_WAIT_POLICY_FORGET", "0") or 0),    # effective memory in rewards per quintile; 0 = remember everything
        # T89 (09-11): THE PRICE OF A DEFERRAL. T68 and T80 both lost on requests they never decided -- the extra
        # deferrals a policy makes add prefill to the GPU queue that everyone waits behind. Measured on those two arms
        # the externality is -4.35 and -4.48 s per excess deferral, but both sit at LARGE excess (44 and 20 points of
        # deferral share) and nothing is known below that. This knob forces a SEEDED share of the decisions the rule
        # wanted to FETCH to defer instead, so the excess can be dialled to +5, +10 and +20 points in one session and
        # the externality curve measured near the rule's own operating point. It changes no decision the rule makes:
        # rule_defer keeps the rule's answer and the forced ones are logged as such.
        "wait_force_defer_frac": float(env.get("RLKV_WAIT_FORCE_DEFER_FRAC", "0") or 0),
        "wait_force_defer_seed": int(env.get("RLKV_WAIT_FORCE_DEFER_SEED", "89") or 89),
        # T90 (09-11): THE CONGESTION PRICE the online learner must clear. T80's learner inverted wherever its own
        # causal estimate was positive (est > 0) and lost 511 ms: its private gain per inversion was worth less than
        # the queue time each extra deferral imposed on everyone else. This raises the bar from 0 to a MEASURED price
        # (T89's, read from its banked output by the runner -- never typed in), so the learner inverts only where the
        # gain exceeds the externality. 0 keeps T80's behaviour exactly.
        "wait_policy_price_ms": float(env.get("RLKV_WAIT_POLICY_PRICE_MS", "0") or 0),
        # T90: the exploration rate once a stratum is estimating (has >= nmin rewards on both sides); -1 keeps eps.
        "wait_policy_eps_locked": float(env.get("RLKV_WAIT_POLICY_EPS_LOCKED", "-1") or -1),
        # T91 (09-13): THE LEARNER PRICES ITS OWN FOOTPRINT. T89 measured the externality as a convex curve (~1 s per excess
        # deferral within ~10 points of the rule, ~4.4 s beyond 20) and T90 showed a FIXED bar bounds nothing: every stratum
        # clears it and the learner walks onto the steep part. Here a deferring inversion must clear a bar that RISES while the
        # learner's excess deferral over the rule (its deferrals minus the rule's own, over its priced decisions) exceeds the
        # budget and falls back toward 0 while it is under -- a Lagrangian price on the footprint, set by the learner itself.
        # -1 = off (T80/T90 behaviour). ETA is seconds of bar per unit of excess per decision (0.5: an overshoot of 5 points
        # raises the bar ~2.5 s over 100 decisions).
        "wait_policy_excess_budget": float(env.get("RLKV_WAIT_POLICY_EXCESS_BUDGET", "-1") or -1),
        "wait_policy_excess_eta": float(env.get("RLKV_WAIT_POLICY_EXCESS_ETA", "0.5") or 0.5),
        "wait_log": env.get("RLKV_WAIT_DECISION_LOG", ""),                         # T37 (09-05): per-decision jsonl (wait_s, backlog_s, rec_s, defer) for the lane-4 bound
        "tokens_per_block": int(env.get("RLKV_TOKENS_PER_BLOCK", "16")),
        "ttft_feed": env.get("RLKV_TTFT_FEED") or None,
        "wait_s": float(env.get("RLKV_FETCH_GATE_WAIT_S", "0.5")),
        "window_s": float(env.get("RLKV_FETCH_GATE_WINDOW_S", "2.0")),
        # hold the last measured rate across empty windows (default ON since 2026-09-03; 0 restores the
        # 08-28 behaviour that fell back to the fixed cap at 55-63% of decisions)
        "hold": env.get("RLKV_FETCH_GATE_HOLD", "1") == "1",
        "cap_min": int(env.get("RLKV_FETCH_GATE_CAP_MIN", str(64 * 1024**2))),
        "cap_max": int(env.get("RLKV_FETCH_GATE_CAP_MAX", str(2 * 1024**3))),
    }


class BoundedFileSystemTierManager(FileSystemTierManager):
    """FileSystemTierManager with a byte capacity and an eviction policy."""

    def __init__(self, *args, capacity_bytes: int | None = None, **kwargs):
        super().__init__(*args, **kwargs)

        # `_block_size` comes from the primary KV view stride and is one block
        # of KV for this model (917,504 B for Qwen2.5-7B: 28 layers x 4 KV
        # heads x 128 dim x 2 x 2B x 16 tokens). Verified against the actual
        # on-disk file size, which is exactly that.
        self._capacity_blocks = (
            max(1, int(capacity_bytes) // self._block_size)
            if capacity_bytes else 0          # 0 = unbounded (stock behaviour)
        )

        # Resident keys in eviction order, coldest first.
        self._resident: OrderedDict[OffloadKey, None] = OrderedDict()
        # job_id -> (kind, keys); we cannot ask vLLM which finished job was a
        # store vs a load, and `_store_job_keys` upstream is only populated
        # when KV events are enabled.
        self._jobs: dict[object, tuple[str, list[OffloadKey], str | None]] = {}
        self._job_pins: Counter[OffloadKey] = Counter()

        # get_finished_jobs() runs on the scheduler thread; the stats reader is
        # a daemon thread. Only the counters are shared.
        self._lock = threading.Lock()
        self.stats = {
            "stores": 0, "store_failed": 0, "loads": 0,
            "evicted": 0, "evict_bytes": 0, "evict_short": 0,
            "unlink_failed": 0, "resident_peak": 0,
        }

        INSTANCES.append(self)
        # Byte-dose instrument: patch the tier's block I/O before any job runs.
        install_pad_instrument()

        # In-memory async lookups (2026-08-16). The stock FsAsyncLookupManager
        # answers batch_lookup with per-key os.path.exists against a disk this
        # tier is simultaneously hammering with 1.4 GB/s of writes+unlinks;
        # under that contention each stat costs milliseconds, the worker
        # thread's service rate falls below the scheduler's batch arrival
        # rate, and the backlog grows without bound -- requests then sit in
        # 'deferred' admission forever (the 4A wedge; upstream's exception
        # fence never fires because nothing raises, it just drowns).
        # `_resident` already IS the answer: complete, maintained on
        # store-complete/evict, and correctly excludes in-flight stores.
        # Membership reads race benignly with scheduler-thread mutations
        # (single dict ops are GIL-atomic; the just-evicted-key window is
        # identical to the one os.path.exists always had).
        lm = getattr(self, "_lookup_manager", None)
        if lm is not None:
            tier = self

            # RLKV_TIER_READ_BYPASS=1 makes every membership answer False, so
            # a block that IS resident is reported missing and the engine
            # recomputes it instead of loading it. Stores, evictions and byte
            # traffic are untouched -- only the READ side is disabled.
            #
            # WHY: the pre-2026-08-16 arm banked as `4a_none_deadssd` was 2.163s
            # FASTER than the post-fix baseline. It ran with the old per-key
            # os.path.exists lookup and a 60s guard that avalanched into ~202k
            # forced misses -- i.e. it accidentally recomputed instead of
            # fetching. That suggests fetching may cost more than recomputing at
            # MHA byte rates, but the comparison is confounded by two commits
            # (0e3dce9 in-memory lookups, 6c1c57c timeout 60->180s) that landed
            # between the two runs. This flag makes the same condition a
            # DELIBERATE control, against a baseline on identical code.
            read_bypass = os.environ.get("RLKV_TIER_READ_BYPASS") == "1"

            def _batch_lookup_resident(keys, req_context):
                res = tier._resident
                out = [False] * len(keys) if read_bypass else [k in res for k in keys]
                with tier._lock:
                    tier.stats["mem_lookups"] = (
                        tier.stats.get("mem_lookups", 0) + len(out))
                    if read_bypass:
                        tier.stats["read_bypass_suppressed"] = (
                            tier.stats.get("read_bypass_suppressed", 0)
                            + sum(1 for k in keys if k in res))
                return out

            lm.batch_lookup = _batch_lookup_resident
            if read_bypass:
                logger.warning(
                    "RLKV: TIER READ BYPASS ACTIVE -- all tier lookups report "
                    "MISS; hits are recomputed. Stores/evictions unchanged.")
        # ---- SUBSTRATE v4 --------------------------------------------------
        # (1) SYNCHRONOUS LOOKUP. The shipped async lookup protocol defers a
        # request at least one scheduler step per new key, and under load its
        # worker starves: guard #3 measured lookups pending >180s ~29x per
        # request in EVERY arm -- each firing threw away a real tier hit and
        # recomputed it. Membership lives in `_resident` (in-memory, O(1)), so
        # the machinery is pure overhead: answer HIT/MISS immediately, never
        # RETRY. RLKV_SYNC_LOOKUP=0 restores the async path for A/B.
        # (2) STORE BACKPRESSURE. The write pool's queue is unbounded; a warm
        # enqueues ~3.2GB instantly and jobs buried there are the "stuck
        # transfers" of guards #4/#4b. Past RLKV_STORE_BACKLOG_CAP_BYTES of
        # in-flight store bytes, submit_store SKIPS the enqueue and reports
        # the job as failed (upstream's store_failed path -- decline semantics
        # with a reason).
        self._sync_lookup = os.environ.get("RLKV_SYNC_LOOKUP", "1") == "1"
        # The read-bypass control must hold on the sync path too. It did not in
        # v4.0: bypass_v4 (08-22) reported sync_hits == loads == baseline -- the
        # flag only lived in the async _batch_lookup_resident override, so the
        # arm was an A/A' of none_v4. Caught by the hit==load invariant check.
        self._read_bypass = os.environ.get("RLKV_TIER_READ_BYPASS") == "1"
        # CONGESTION-GATED FETCH (the method claim, 2026-08-24). A tier hit is
        # served by moving bytes over a shared path; under congestion that
        # transfer delays OTHER requests far more than it saves this one -- the
        # externality measured in the per-tier accounting (SSD on MHA: p50
        # -1.77s but p95 +33.9s). The gate keeps the median win and drops the
        # tail cost: answer HIT while the load path is quiet, MISS (recompute)
        # once in-flight load bytes exceed the cap. Local signal only.
        # Cap default = 256 MB ~ 30 Llama blocks ~ one burst of concurrent
        # loads; RLKV_FETCH_GATE_BYTES=0 disables the gate (always fetch).
        _g = gate_config_from_env()
        self._fetch_gate_bytes = _g["cap_bytes"]
        self._inflight_load_bytes = 0
        self._fetch_gate_adaptive = _g["adaptive"] and self._fetch_gate_bytes > 0
        self._fetch_gate_wait_s = _g["wait_s"]
        self._fetch_gate_cap_lo = _g["cap_min"]
        self._fetch_gate_cap_hi = _g["cap_max"]
        self._load_rate = LoadRateWindow(_g["window_s"], hold=_g["hold"])
        if self._fetch_gate_bytes:
            logger.warning("RLKV: CONGESTION-GATED FETCH ACTIVE (cap %.0fMB "
                           "in-flight load bytes; over cap -> recompute)",
                           self._fetch_gate_bytes / 1e6)
        self._bandit = None
        self._bandit_ctx: dict = {}       # key -> context recorded at the HIT decision
        self._bandit_job: dict = {}       # load job_id -> (t_submit, context)
        if _g["mode"] == "bandit" and self._fetch_gate_bytes > 0:
            from bandit_gate import FetchDelayBandit, config_from_env as _bandit_cfg
            _bc = _bandit_cfg()
            self._bandit = FetchDelayBandit(**_bc)
            logger.warning("RLKV: BANDIT FETCH GATE ACTIVE (Thompson-sampled fetch-delay model; "
                           "fetch iff sampled delay <= %.2fs recompute cost; sigma %.2f, epsilon %.2f, "
                           "adaptive-rule fallback for the first %d observations)",
                           _bc["recompute_s"], _bc["sigma"], _bc["epsilon"], _bc["min_updates"])
        # T20: the TTFT-reward bandit (two arms, reward = the request's own TTFT fed back by the client).
        self._ttft = None
        self._req_decision: dict = {}     # req_id -> (arm, context, t_decided)
        self._ttft_feed = _g["ttft_feed"]
        self._ttft_feed_pos = 0
        self._ttft_ema = None
        self._ttft_sticky_s = 120.0
        self._ttft_feed_err = 0
        if _g["mode"] == "ttft" and self._fetch_gate_bytes > 0:
            from bandit_gate import TTFTBandit, ttft_config_from_env as _tcfg
            _tc = _tcfg()
            self._ttft = TTFTBandit(**_tc)
            logger.warning("RLKV: TTFT-REWARD BANDIT ACTIVE (two-arm Thompson-sampled TTFT model, one decision "
                           "per request, reward fed back from %s; sigma %.2f, epsilon %.2f, adaptive-rule "
                           "fallback until %d observations per arm)",
                           self._ttft_feed or "<no feed: RLKV_TTFT_FEED unset -- the learner will stay cold>",
                           _tc["sigma"], _tc["epsilon"], _tc["min_updates"])
            if _tc["margin_s"] > 0:
                logger.warning("RLKV: CONSERVATIVE LEARNER ACTIVE (the adaptive rule decides; the learner overrides "
                               "only with a posterior-mean gap >= %.2fs, override share <= %.0f%%, self-check revert "
                               "window %d / hold %d)", _tc["margin_s"], 100 * _tc["override_cap"],
                               _tc["revert_window"], _tc["revert_hold"])
        # T26: the cost-reward learner (reuses the two-arm TTFTBandit machinery with the cost context).
        self._cost = None
        self._cost_tokens_per_block = _g["tokens_per_block"]
        self._cost_req_keys: dict = {}     # req_id -> number of resident keys seen (declined or fetched)
        self._cost_job_req: dict = {}      # load job_id -> (t_submit, req_id)
        if _g["mode"] == "cost" and self._fetch_gate_bytes > 0:
            from bandit_gate import TTFTBandit, ttft_config_from_env as _tcfg, D_COST
            _tc = _tcfg()
            self._cost = TTFTBandit(dim=D_COST, prefix="cost", **_tc)
            self._req_decision = self._req_decision if hasattr(self, "_req_decision") else {}
            self._ttft_ema = None; self._ttft_sticky_s = 120.0
            logger.warning("RLKV: COST-REWARD LEARNER ACTIVE (two-arm model of the decision's OWN cost: fetch = "
                           "measured load delay, recompute = prefill time x declined share, both per request; one "
                           "decision per request; %d tokens/block; sigma %.2f, epsilon %.2f, adaptive-rule fallback "
                           "until %d observations per arm)", self._cost_tokens_per_block, _tc["sigma"], _tc["epsilon"],
                           _tc["min_updates"])
            if _tc["margin_s"] > 0:
                logger.warning("RLKV: CONSERVATIVE LEARNER ACTIVE (the adaptive rule decides; the learner overrides "
                               "only with a posterior-mean gap >= %.2fs, override share <= %.0f%%, self-check revert "
                               "window %d / hold %d)", _tc["margin_s"], 100 * _tc["override_cap"],
                               _tc["revert_window"], _tc["revert_hold"])
        if self._fetch_gate_adaptive:
            logger.warning("RLKV: ADAPTIVE FETCH GATE ACTIVE (cap = measured load "
                           "rate x %.2fs wait budget over a %.1fs window, clipped "
                           "to %.0f..%.0fMB; fallback %.0fMB until loads complete; "
                           "hold last rate across empty windows: %s)",
                           self._fetch_gate_wait_s, _g["window_s"],
                           self._fetch_gate_cap_lo / 1e6, self._fetch_gate_cap_hi / 1e6,
                           self._fetch_gate_bytes / 1e6, "ON" if _g["hold"] else "OFF")
        # T30 (2026-09-04): THE ZERO-CONSTANT RULE. The adaptive rule's cap = delivered rate x a 0.5 s budget read
        # Qwen's lightly used tier as a slow tier (rate 100-300 MB/s -> cap at the 64 MB floor) and deferred 263
        # fetches that would have been fast: it lost 144 +/- 18 ms to always-fetch. Delivered throughput is DEMAND on
        # an idle tier, not capacity. The zero-constant form asks the only question that matters, per request, from
        # measured quantities only: would waiting for the tier take longer than recomputing?
        #     expected_wait = (in-flight load bytes + this request's bytes) / measured load rate   [held across gaps]
        #     recompute     = this request's prompt tokens x measured prefill seconds per token   [EMA from PREFILL_DONE]
        #     defer iff expected_wait > recompute; cold start (no rate or no prefill estimate yet) = fetch.
        # Nothing here is tuned per drive or model; on an idle tier expected_wait ~ 0 and the rule never defers.
        self._wait_mode = _g["mode"] == "wait" and self._fetch_gate_bytes > 0
        # T24 (09-05): the hybrid -- the TTFT-reward learner's floor is the wait rule; the wait machinery runs under ttft too.
        self._wait_floor = bool(_g.get("wait_floor")) and self._fetch_gate_bytes > 0
        # T37 (09-05): every wait decision is logged with its priced inputs so a within-run lane-4 bound can be computed
        # from ONE run (never min() across runs): {t, req_id, tokens, inflight, rate, backlog, wait_s, backlog_s, rec_s, defer}.
        self._wait_log_path = _g.get("wait_log") or ""
        self._wait_log_buf: list = []
        # T37b (09-06): THE RANDOMISED COUNTERFACTUAL. A share of priced, sticky wait decisions is flipped at random (seeded),
        # logged with rule_defer/flipped/margin, and the request follows the flipped branch. Flipped and followed requests in
        # the same context bucket are exchangeable, so their TTFT difference is an unbiased price of the other branch; the
        # positive part summed over buckets bounds what ANY context rule could gain over the wait rule. Off by default (0).
        self._wait_backlog_alpha = float(_g.get("wait_backlog_alpha", 1.0))
        self._wait_flip_frac = float(_g.get("wait_flip_frac") or 0.0)
        self._wait_flip_rng = random.Random(int(_g.get("wait_flip_seed") or 43))
        # T41 (09-04): THE MTDS RULE, their Eq. 9 verbatim as a comparison arm -- load iff T_saved > V / B_w with B_w a NOMINAL
        # bandwidth (they use the PCIe/device figure and say the model ignores setup and chunking). No in-flight term, no
        # measured rate: under congestion it decides exactly as it does on an idle tier. T_saved is our measured prefill
        # estimate (the generous reading of their profiled compute model); V is this request's bytes as in the wait mode.
        self._mtds_mode = _g["mode"] == "mtds" and self._fetch_gate_bytes > 0
        self._mtds_bw_bps = _g["mtds_bw_bps"]
        self._mtds_bw_mode = _g["mtds_bw_mode"] if _g["mtds_bw_mode"] in ("nominal", "measured") else "nominal"
        self._wait_tokens_per_block = _g["tokens_per_block"]
        self._wait_prefill_s_per_token = None      # EMA of prefill_s / computed_tokens, from the scheduler side
        # T68: the restricted policy, or None. Loaded here so a bad file stops the arm before an engine
        # exists -- an arm that silently runs the RULE under the policy's name is the failure this project
        # has hit four times, and it is why T65's admitter raises rather than falling back.
        self._wait_policy = None
        _wp = _g.get("wait_policy") or ""
        if _wp:
            with open(_wp) as _fh:
                _pol = json.load(_fh)
            for _k in ("margin_quintiles", "token_split", "invert_buckets"):
                if _k not in _pol:
                    raise RuntimeError(f"RLKV: wait policy {_wp} has no {_k!r}; refusing to start")
            _pol["invert_buckets"] = {tuple(b) for b in _pol["invert_buckets"]}
            if not _pol["invert_buckets"]:
                raise RuntimeError(f"RLKV: wait policy {_wp} inverts nothing -- it IS the rule, so the arm "
                                   "would be an A/A pair wearing a treatment's name")
            self._wait_policy = _pol
        self._wait_policy_live = None
        _lk = int(_g.get("wait_policy_live") or 0)
        if _lk:
            if not 1 <= _lk <= 4:
                raise RuntimeError(f"RLKV: RLKV_WAIT_POLICY_LIVE={_lk}: k must be 1..4 -- k=5 inverts every decision and "
                                   "k=0 is the rule, and neither is a policy")
            if self._wait_policy is not None:
                raise RuntimeError("RLKV: both a fitted policy (RLKV_WAIT_POLICY) and a live one (RLKV_WAIT_POLICY_LIVE) "
                                   "are set; an arm must carry exactly one treatment")
            _win = int(_g.get("wait_policy_window") or 500); _wu = int(_g.get("wait_policy_warmup") or 100)
            if _wu < 5 or _wu > _win:
                raise RuntimeError(f"RLKV: wait policy warmup {_wu} must be in 5..window({_win})")
            self._wait_policy_live = {"k": _lk, "window": deque(maxlen=_win), "warmup": _wu}
        # T80: the online policy, or None. Every refusal here is a refusal to run the RULE under a policy's name.
        self._wait_policy_online = None
        if int(_g.get("wait_policy_online") or 0):
            if self._wait_policy is not None or self._wait_policy_live is not None:
                raise RuntimeError("RLKV: the online policy (RLKV_WAIT_POLICY_ONLINE) cannot run beside a fitted (RLKV_WAIT_POLICY) "
                                   "or a live-k (RLKV_WAIT_POLICY_LIVE) policy; an arm must carry exactly one treatment")
            _eps = float(_g.get("wait_policy_eps") or 0.0); _nmin = int(_g.get("wait_policy_nmin") or 0)
            if not 0.0 < _eps <= 0.5:
                raise RuntimeError(f"RLKV: RLKV_WAIT_POLICY_EPS={_eps}: the exploration share must be in (0, 0.5] -- at 0 the "
                                   "learner never sees the other action, above 0.5 the coin is the policy")
            if _nmin < 2:
                raise RuntimeError(f"RLKV: RLKV_WAIT_POLICY_NMIN={_nmin}: a quintile needs at least 2 rewards per action before "
                                   "its mean means anything")
            _win = int(_g.get("wait_policy_window") or 500); _wu = int(_g.get("wait_policy_warmup") or 100)
            if _wu < 5 or _wu > _win:
                raise RuntimeError(f"RLKV: wait policy warmup {_wu} must be in 5..window({_win})")
            if not _g.get("ttft_feed"):
                raise RuntimeError("RLKV: RLKV_WAIT_POLICY_ONLINE needs RLKV_TTFT_FEED: without the client's TTFT feed the learner "
                                   "has no reward, and an arm that never learns is the rule wearing a policy's name")
            _fg = int(_g.get("wait_policy_forget") or 0)
            if _fg and _fg < _nmin:
                raise RuntimeError(f"RLKV: RLKV_WAIT_POLICY_FORGET={_fg} is below nmin={_nmin}: the memory could never hold enough rewards to decide")
            self._wait_policy_online = online_policy_state(_eps, _nmin, _win, _wu, int(_g.get("wait_policy_seed") or 80), _fg)
            _price = float(_g.get("wait_policy_price_ms") or 0.0)
            if _price < 0:
                raise RuntimeError(f"RLKV: RLKV_WAIT_POLICY_PRICE_MS={_price}: a congestion price cannot be negative")
            self._wait_policy_online["price_s"] = _price / 1000.0
            _el = float(_g.get("wait_policy_eps_locked") if _g.get("wait_policy_eps_locked") is not None else -1)
            if _el > 1.0:
                raise RuntimeError(f"RLKV: RLKV_WAIT_POLICY_EPS_LOCKED={_el}: a probability")
            self._wait_policy_online["eps_locked"] = _el if _el >= 0 else None
            _bud = float(_g.get("wait_policy_excess_budget") if _g.get("wait_policy_excess_budget") is not None else -1)
            if _bud > 0.9:
                raise RuntimeError(f"RLKV: RLKV_WAIT_POLICY_EXCESS_BUDGET={_bud}: a fraction of decisions, not points")
            _eta = float(_g.get("wait_policy_excess_eta") if _g.get("wait_policy_excess_eta") is not None else 0.5)
            if _eta < 0:
                raise RuntimeError(f"RLKV: RLKV_WAIT_POLICY_EXCESS_ETA={_eta}: cannot be negative")
            self._wait_policy_online["budget"] = _bud if _bud >= 0 else None
            self._wait_policy_online["eta"] = _eta
            self._wait_policy_online["bar_s"] = 0.0
            self._wait_policy_online["n_dec"] = 0; self._wait_policy_online["n_defer_learner"] = 0; self._wait_policy_online["n_defer_rule"] = 0
        # T89: the forced-deferral knob. Refused above 0.9 -- at 1.0 every fetch becomes a defer and the arm is the
        # never-fetch constant under a measurement's name, which is the failure T56's alpha-0 arm already covers.
        self._wait_force_defer_frac = float(_g.get("wait_force_defer_frac") or 0.0)
        if not 0.0 <= self._wait_force_defer_frac <= 0.9:
            raise RuntimeError(f"RLKV: RLKV_WAIT_FORCE_DEFER_FRAC={self._wait_force_defer_frac}: must be in 0..0.9 "
                               "(1.0 is the never-fetch constant, not a dose)")
        if self._wait_force_defer_frac > 0 and _g["mode"] != "wait":
            raise RuntimeError("RLKV: RLKV_WAIT_FORCE_DEFER_FRAC needs the wait rule (mode=wait): it doses the rule's "
                               "own fetch decisions, and there are none in another mode")
        self._wait_force_defer_rng = random.Random(int(_g.get("wait_force_defer_seed") or 89))
        # Capacity, not demand: the aggregate window rate is what the tier DELIVERED, which on a lightly used tier is
        # just the demand (T34b's failure). Each load's own service rate (bytes / its wall time) is what the drive can
        # do right now; on an idle tier it is the device speed, under saturation it falls to aggregate/concurrency.
        # The rule prices the wait with max(aggregate delivered, per-load service EMA) -- both measured.
        self._wait_load_t0: dict = {}
        self._wait_svc_bps = None
        if self._mtds_mode:
            self._req_decision = self._req_decision if hasattr(self, "_req_decision") else {}
            self._ttft_sticky_s = getattr(self, "_ttft_sticky_s", 120.0)
            logger.warning("RLKV: MTDS NOMINAL-BANDWIDTH RULE ACTIVE (their Eq. 9: load iff T_saved > V / B_w, B_w = %.2f GB/s "
                           "NOMINAL; no in-flight term, no measured rate; T_saved = prompt tokens x measured prefill s/token; "
                           "cold start = fetch)", self._mtds_bw_bps / 1e9)
            if self._mtds_bw_mode == "measured":
                # 09-09: this was logger.info while its NOMINAL sibling three lines up is logger.warning, and INFO
                # does not survive into the serve log. So the banner never appeared, the runner's verify_arms greps
                # for it, and T58 x3 printed "T58 FAILED" over a session in which every substantive check passed and
                # the measured branch demonstrably ran (mtds_bw_mbps=835, written nowhere else). A banner a verifier
                # greps for must be logged at the level the verifier can see; the two sibling banners must match.
                logger.warning("RLKV: MTDS BANDWIDTH = MEASURED (T58: Eq. 9's form, but B_w is this run's per-load "
                               "service rate rather than a nominal constant -- what remains against our rule is the form)")
        if self._wait_floor:
            logger.warning("RLKV: TTFT LEARNER FLOOR = WAIT RULE (T24 hybrid: the learner may override the zero-constant rule's "
                           "decision within its margin / override cap / revert window)")
        if self._wait_log_path:
            logger.warning("RLKV: WAIT DECISION LOG -> %s", self._wait_log_path)
        if getattr(self, "_wait_backlog_alpha", 1.0) != 1.0:
            logger.warning("RLKV: WAIT RULE BACKLOG ALPHA = %.2f (T56: the GPU-queue term is scaled; 1.00 is the rule as "
                           "shipped, 0.00 removes it. T37b priced 2,548 ms of headroom and localised it here)",
                           self._wait_backlog_alpha)
        if self._wait_flip_frac > 0:
            logger.warning("RLKV: WAIT RULE RANDOMISED COUNTERFACTUAL ACTIVE (T37b: %.0f%% of priced sticky decisions flipped at "
                           "random, seed %d, logged as rule_defer/flipped/margin)", self._wait_flip_frac * 100, int(_g.get("wait_flip_seed") or 43))
        if self._wait_mode:
            self._req_decision = self._req_decision if hasattr(self, "_req_decision") else {}
            self._ttft_sticky_s = getattr(self, "_ttft_sticky_s", 120.0)
            logger.warning("RLKV: WAIT-VS-RECOMPUTE GATE ACTIVE (zero-constant: defer iff (in-flight load bytes + this "
                           "request's bytes) / measured capacity - GPU backlog wait > this request's prompt tokens x measured "
                           "prefill s/token; cold start = fetch; %d tokens/block)", self._wait_tokens_per_block)
            if self._wait_policy is not None:
                logger.warning("RLKV: RESTRICTED WAIT POLICY ACTIVE (T68: the rule is INVERTED in %d of its own "
                               "margin buckets and followed in the rest; fitted on %s over %s decisions, expected "
                               "capture %.0f ms against a permutation null p95 of %.0f. Bucket is the rule's own "
                               "margin quintile x token class, computed at decision time.)",
                               len(self._wait_policy["invert_buckets"]),
                               self._wait_policy.get("fitted_from", {}).get("arm", "?"),
                               self._wait_policy.get("fitted_from", {}).get("decisions", "?"),
                               float(self._wait_policy.get("expected_capture_ms") or 0),
                               float(self._wait_policy.get("null_p95_ms") or 0))
            if self._wait_policy_live is not None:
                logger.warning("RLKV: RESTRICTED WAIT POLICY ACTIVE (T79 LIVE: the rule is INVERTED in the bottom %d of 5 "
                               "margin quintiles computed IN-RUN over the trailing %d decisions and followed elsewhere. "
                               "No fitted cut points: the quantiles are derived from this run the way the service rate "
                               "is. The first %d decisions follow the rule while the window fills.)",
                               self._wait_policy_live["k"], self._wait_policy_live["window"].maxlen,
                               self._wait_policy_live["warmup"])
            if self._wait_policy_online is not None:
                _o = self._wait_policy_online
                logger.warning("RLKV: RESTRICTED WAIT POLICY ACTIVE (T80 ONLINE: a rule-anchored causal bandit. Each priced decision "
                               "is ranked into one of 5 margin quintiles computed IN-RUN over the trailing %d decisions. Within a "
                               "quintile the rule is INVERTED iff the mean TTFT of this run's own inverted decisions there beats "
                               "the mean of its followed ones (>= %d rewards each, from the client's TTFT feed); %.0f%% of "
                               "post-warm-up decisions take the opposite action at random (seed %d) so both means stay "
                               "unbiased. Nothing is fitted: no cut points, no k. The first %d decisions follow the rule "
                               "while the window fills. Memory per quintile: %s rewards.)",
                               _o["window"].maxlen, _o["nmin"], _o["eps"] * 100, _o["seed"], _o["warmup"],
                               _o["forget"] or "all")
                if _o.get("price_s"):
                    logger.warning("RLKV: ONLINE POLICY CONGESTION PRICE ACTIVE (T90: the learner inverts only where its own "
                                   "causal estimate exceeds %.0f ms -- the price of one extra deferral, MEASURED by T89 and "
                                   "read from its banked output, not chosen. At 0 this is T80's rule (invert wherever the "
                                   "estimate is positive), which lost 511 ms to exactly this externality.)",
                                   _o["price_s"] * 1000)
                if _o.get("budget") is not None:
                    logger.warning("RLKV: ONLINE POLICY EXCESS BUDGET ACTIVE (T91: the learner prices its own footprint -- a deferring "
                                   "inversion must clear a bar that rises while the learner's excess deferral over the rule exceeds "
                                   "%.1f points and falls while it is under; eta %.2f s per unit excess per decision. T89 measured the "
                                   "externality at ~1 s per deferral within 10 points of the rule and ~4.4 s beyond 20; T90's fixed bar "
                                   "bounded nothing.)", _o["budget"] * 100, _o["eta"])
                if _o.get("eps_locked") is not None:
                    logger.warning("RLKV: ONLINE POLICY EXPLORATION LOCKS at %.0f%% once a stratum is estimating (T90; T80 held %.0f%% throughout)",
                                   _o["eps_locked"] * 100, _o["eps"] * 100)
            if getattr(self, "_wait_force_defer_frac", 0.0) > 0:
                logger.warning("RLKV: FORCED DEFERRAL DOSE ACTIVE (T89: %.0f%% of the decisions the wait rule wanted to FETCH "
                               "are deferred instead, seeded %d. The rule's own answer is untouched and still logged as "
                               "rule_defer; this dials the excess deferral share so the price of a deferral can be measured "
                               "near the rule's operating point.)",
                               self._wait_force_defer_frac * 100, int(_g.get("wait_force_defer_seed") or 89))
        self._recent_hits: OrderedDict[OffloadKey, float] = OrderedDict()
        self._recent_hits_ttl = float(os.environ.get("RLKV_HIT_PIN_TTL_S", "60"))
        self._store_backlog_cap = int(os.environ.get(
            "RLKV_STORE_BACKLOG_CAP_BYTES", str(4 * 1024**3)))
        # T21 STORE ADMISSION (write less). The tier stores EVERY evicted block while fetching
        # few of them (v9: 777k stores vs 129k loads), and that write volume is what destroyed the
        # Kingston: 172.5 TB in 4.9 days = 17.5 DWPD, 71x its own lifetime rate (09-01 ledger).
        # Reuse-gated admission is the flash-cache answer (Flashield/CacheLib are prior art for the
        # MECHANISM -- our angle is the recompute asymmetry, never the mechanism itself): a block
        # earns SSD residency by being asked for more than once. A block seen exactly once has been
        # computed and evicted without anyone wanting it again, and storing it costs a write for a
        # read that never comes.
        #   RLKV_STORE_ADMIT_SEEN=0  -> off, store everything (DEFAULT: nothing changes)
        #   RLKV_STORE_ADMIT_SEEN=2  -> store only keys looked up at least twice
        self._admit_min_seen = int(os.environ.get("RLKV_STORE_ADMIT_SEEN", "0"))
        # T66 stage B: the REUSE GAP -- how many lookups ago this key was last asked for. Stage A's feasible policy
        # is "touch >= 2 AND last seen within 128,000 references, tightened to 32,000 once the tier is 90% full",
        # and the gap is the signal a touch counter throws away. Kept in a parallel dict rather than folded into
        # _seen, whose values are read as plain counts in the admit test and in three tests.
        self._admit_refs = 0                 # monotonic lookup counter
        self._admit_seen_at: OrderedDict = OrderedDict()   # key -> the ref index when it was last looked up
        self._admit_flip_frac = float(_g.get("admit_flip_frac") or 0.0)
        self._admit_flip_rng = random.Random(int(_g.get("admit_flip_seed") or 66))
        self._admit_log_path = _g.get("admit_log") or ""
        self._admit_log_buf: list = []
        self._admit_policy = None
        _pp = _g.get("admit_policy") or ""
        if _pp:
            try:
                with open(_pp) as _fh:
                    self._admit_policy = json.load(_fh)
                logger.warning("RLKV: LEARNED STORE ADMITTER ACTIVE (T65: %s -- touch>=%s, gap<=%s, tightened to %s "
                               "once occupancy >= %.2f). The shipped touch rule is REPLACED, not floored.",
                               _pp, self._admit_policy.get("min_touch"), self._admit_policy.get("max_gap"),
                               self._admit_policy.get("max_gap_when_full"),
                               float(self._admit_policy.get("occ_threshold", 0.9)))
            except Exception:
                # A policy arm that silently falls back to the rule is an A/A pair wearing a treatment's name, and
                # that is the failure this whole week has been about. Refuse to start instead.
                logger.exception("RLKV: LEARNED STORE ADMITTER FAILED TO LOAD from %s", _pp)
                raise
        # T55 (09-10): THE PRICED CRITERION -- the form C11 states and the code has never run.
        # C11 claims blocks are admitted when the expected recompute they save exceeds the write they
        # cost; what shipped is `touch >= N`, a constant. That gap IS risk 20, the highest open risk on
        # the board. Priced:   admit iff P(reuse | touch) x (recompute - read) > write
        # Dividing through gives a threshold on the reuse probability, theta = write / (recompute - read),
        # so nothing here is tuned -- every term is measured by the engine while it serves:
        #   recompute  prefill seconds per token (the EMA the wait rule already keeps) x this run's tokens
        #   read/write bytes / the measured service rate of this drive
        #   P(reuse|k) counted online from the engine's own sightings, the way the simulator does it
        # A key at touch k is "reused" when it is asked for again, so num[k] counts keys that went from k
        # to k+1 and den[k] counts keys that ever reached k. That is the simulator's definition, kept
        # identical on purpose so the off-engine number and the live arm mean the same thing.
        self._admit_price = str(_g.get("admit_price") or "").strip() not in ("", "0", "false", "False")
        self._reuse_num: dict = {}
        self._reuse_den: dict = {}
        self._admit_price_min_n = int(os.environ.get("RLKV_STORE_ADMIT_PRICE_MIN_N", "200"))
        # Bounded: the sighting table must not outgrow the tier it guards.
        self._admit_track = int(os.environ.get("RLKV_STORE_ADMIT_TRACK", "500000"))
        self._seen: OrderedDict = OrderedDict()
        self._inflight_store_bytes = 0
        self._synthetic_finished: list = []
        if self._sync_lookup:
            logger.warning("RLKV: SYNC LOOKUP ACTIVE (async lookup machine "
                           "bypassed); store backlog cap %.1fGB",
                           self._store_backlog_cap / 1e9)
        if self._admit_min_seen > 0:
            logger.warning("RLKV: STORE ADMISSION ACTIVE (reuse-gated: a key is stored only "
                           "after >= %d lookups; tracking %d keys)",
                           self._admit_min_seen, self._admit_track)
            if self._admit_flip_frac > 0:
                logger.warning("RLKV: STORE ADMISSION RANDOMISED COUNTERFACTUAL ACTIVE (T66 stage B: %.0f%% of "
                               "admission decisions flipped at random, seed %d; logged with touch/gap/full and the "
                               "propensity stage C needs)", self._admit_flip_frac * 100,
                               int(_g.get("admit_flip_seed") or 66))
            if self._admit_log_path:
                logger.warning("RLKV: STORE ADMISSION DECISION LOG -> %s", self._admit_log_path)
            if self._admit_price:
                if self._admit_policy is not None:
                    # Two admitters cannot both replace the touch rule; an arm that silently ran one of them
                    # under the other's name is the failure this week has been about.
                    raise RuntimeError("RLKV: RLKV_STORE_ADMIT_PRICE and RLKV_STORE_ADMIT_POLICY are both set; "
                                       "each REPLACES the touch rule, so the arm's treatment would be ambiguous")
                logger.warning("RLKV: PRICED STORE ADMISSION ACTIVE (T55: admit iff P(reuse|touch) x "
                               "(recompute - read) > write, i.e. P > theta = write/(recompute-read). Every term "
                               "MEASURED while serving -- prefill s/token, this drive's service rate, and "
                               "P(reuse|k) counted online over >= %d samples per bucket. The touch>=%d rule is "
                               "REPLACED, not floored.)", self._admit_price_min_n, self._admit_min_seen)
        logger.warning(
            "RLKV: bounded fs tier '%s' capacity=%s blocks (%.1fGB), "
            "block=%.2fMB",
            self.tier_type,
            self._capacity_blocks or "unbounded",
            self._capacity_blocks * self._block_size / 1e9,
            self._block_size / 1e6,
        )

    def _effective_gate_cap(self) -> int:
        """The fixed cap, or the adaptive one from the measured load rate."""
        if not getattr(self, "_fetch_gate_adaptive", False):
            return self._fetch_gate_bytes
        now = time.monotonic()
        rate = self._load_rate.rate_bps(now)
        cap = adaptive_cap(rate, self._fetch_gate_wait_s, self._fetch_gate_bytes,
                           self._fetch_gate_cap_lo, self._fetch_gate_cap_hi)
        st = self.stats
        st["fetch_gate_cap_bytes"] = cap
        st["fetch_gate_cap_min"] = min(st.get("fetch_gate_cap_min", cap), cap)
        st["fetch_gate_cap_max"] = max(st.get("fetch_gate_cap_max", cap), cap)
        if rate is not None:
            st["fetch_gate_rate_bps"] = int(rate)
            st["fetch_gate_cap_updates"] = st.get("fetch_gate_cap_updates", 0) + 1
            if self._load_rate.held:
                st["fetch_gate_rate_held"] = st.get("fetch_gate_rate_held", 0) + 1
        else:
            st["fetch_gate_fallbacks"] = st.get("fetch_gate_fallbacks", 0) + 1
        return cap

    def _wait_poll_prefill(self) -> None:
        """Drain the scheduler side's prefill records into the per-token prefill EMA (measured, never nominal)."""
        while PREFILL_DONE:
            rid, prefill_s, computed = PREFILL_DONE.popleft()
            REQ_INFO.pop(rid, None)
            if computed > 0 and prefill_s > 0:
                c = prefill_s / float(computed)
                self._wait_prefill_s_per_token = c if self._wait_prefill_s_per_token is None else 0.9 * self._wait_prefill_s_per_token + 0.1 * c

    @property
    def _times_loads(self) -> bool:
        """WHO NEEDS LOADS TIMED (T58, 09-09).

        This lived inline at both call sites as `_wait_mode or _wait_floor`, and `_wait_mode` is False in mtds mode --
        so the MEASURED MTDS arm, whose entire point is dividing by this measured rate, never had a single load timed.
        `_wait_svc_bps` stayed None for the whole run and every decision took the "no measurement yet -> fetch"
        escape: 120 decisions, 120 cold fetches, on two separate nights, while the arm reported itself as the
        measured variant.

        It is a PROPERTY, not a flag set in __init__, for a reason found immediately after the first fix: as a stored
        attribute read through `getattr(self, "_times_loads", False)`, every object that does not run the full
        __init__ silently stops timing loads -- which is how a wait-mode test started failing. Derived from the modes
        themselves, it cannot go stale and cannot be missing.
        """
        return bool(getattr(self, "_wait_mode", False) or getattr(self, "_wait_floor", False)
                    # T55: the priced admitter divides by this drive's measured service rate, so it needs loads
                    # timed exactly as the measured-MTDS arm does. Left out, _wait_svc_bps stays None, every
                    # decision takes the cold-start branch, and the arm runs a constant under a price's name --
                    # which is precisely how T58's measured arm ran twice without executing its own rule.
                    or getattr(self, "_admit_price", False)
                    or (getattr(self, "_mtds_mode", False)
                        and getattr(self, "_mtds_bw_mode", "nominal") == "measured"))

    def _wait_note_service(self, nbytes: int, dt: float) -> None:
        if dt <= 0 or nbytes <= 0:
            return
        r = nbytes / dt
        self._wait_svc_bps = r if self._wait_svc_bps is None else 0.9 * self._wait_svc_bps + 0.1 * r
        self.stats["wait_svc_mbps"] = int(self._wait_svc_bps / 1e6)

    def _reuse_estimate(self, touch: int, min_n: int):
        """P(reuse) for THIS touch count, from the smallest reference class around it that has enough data.

        WHY THIS EXISTS (09-10 16:44). The first version read only the exact bucket `touch` and, when it held
        fewer than min_n sightings, took the cold-start branch and ADMITTED. That is fine for a warm-up and
        ruinous as a steady state -- and it was a steady state. Tracing t55_priced_p2q's own counters, the
        marginal cold share fell 100% -> 65% -> 53% and then FLATTENED near 47%, with the number of buckets over
        the floor stuck at 16 from decision 2,845 onward. Touch counts have a long tail: plenty of blocks are seen
        many times, but each individual high count is rare, so those buckets never reach 200 and every decision in
        the tail admitted by default. Half the arm was a constant wearing a price's name, which is exactly what
        the effect gate is for -- it aborted the arm at request 1,500 and it was right to.

        The fix is not a smaller floor (a 20-sample rate is noise) and not a global average (P(reuse) rises with
        touch, so pooling a rare high count with the mass of once-seen blocks understates it). It is the smallest
        window CONTAINING this touch count that clears the floor: start at {k >= touch}, the correct reference
        class for a block seen at least this often, and widen the lower edge one step at a time only when that is
        still short. Every term stays measured; nothing is defaulted.

        Returns (num, den, width), width = how many steps the lower edge moved (0 = the exact bucket sufficed).
        """
        den = self._reuse_den.get(touch, 0)
        if den >= min_n:
            return self._reuse_num.get(touch, 0), den, 0
        lo = touch
        # {k >= touch} first, then walk the lower edge down; stop at the full pool.
        floor = min(self._reuse_den) if self._reuse_den else touch
        width = 0
        while True:
            num = sum(v for k, v in self._reuse_num.items() if k >= lo)
            den = sum(v for k, v in self._reuse_den.items() if k >= lo)
            if den >= min_n or lo <= floor:
                return num, den, width
            lo -= 1
            width += 1

    def _priced_admit(self, touch: int, nbytes: int) -> bool:
        """T55: admit iff P(reuse | touch) x (recompute - read) > write, every term measured while serving.

        Records WHY as well as what, because the failure this arm can actually have is not a wrong threshold --
        it is running a CONSTANT under a price's name. A cold start that never warms admits everything; a
        degenerate margin declines everything; both look like a policy from the outside and neither is one. The
        verify refuses the arm on either, which it can only do if the counters exist.
        """
        # The wait rule's own paths drain this; in priced-admission mode nothing else would, and an undrained
        # EMA stays None, which is the cold branch forever.
        self._wait_poll_prefill()
        st = self.stats
        st["admit_price_decisions"] = st.get("admit_price_decisions", 0) + 1
        c = self._wait_prefill_s_per_token
        svc = self._wait_svc_bps
        min_n = getattr(self, "_admit_price_min_n", 200)
        num, den, width = self._reuse_estimate(touch, min_n)
        if width:
            st["admit_price_pooled"] = st.get("admit_price_pooled", 0) + 1
            st["admit_price_pool_width"] = width
        if c is None or not svc or den < min_n:
            # COLD START: some term is not measured yet. Admit -- the permissive direction admission already takes
            # by design, since a needless store costs one write and a dropped block costs a recompute on the
            # critical path.
            st["admit_price_cold"] = st.get("admit_price_cold", 0) + 1
            return True
        tpb = float(getattr(self, "_wait_tokens_per_block", 16) or 16)
        tokens = (nbytes / float(self._block_size)) * tpb
        rec_s = c * tokens
        read_s = nbytes / float(svc)
        write_s = nbytes / float(svc)
        margin = rec_s - read_s
        if margin <= 0:
            # The Llama-2 case the simulator found off-engine: reading a block back costs more than recomputing
            # it, so the price says do not write the tier at all. A real answer, counted rather than hidden.
            st["admit_price_degenerate"] = st.get("admit_price_degenerate", 0) + 1
            return False
        p = num / float(den)
        st["admit_price_theta_milli"] = int(round((write_s / margin) * 1000))
        st["admit_price_p_milli"] = int(round(p * 1000))
        st["admit_price_buckets"] = sum(1 for _k, _d in self._reuse_den.items() if _d >= min_n)
        return (p * margin) > write_s

    def _wait_rate_bps(self, now: float):
        agg = self._load_rate.rate_bps(now)
        svc = self._wait_svc_bps
        if not agg and not svc:
            return None
        return max(agg or 0.0, svc or 0.0)

    def _wait_log(self, row: dict) -> None:
        path = getattr(self, "_wait_log_path", "")
        if not path:
            return
        buf = getattr(self, "_wait_log_buf", None)
        if buf is None:
            buf = self._wait_log_buf = []
        buf.append(json.dumps(row, separators=(",", ":")))
        if len(buf) >= 20:
            try:
                with open(path, "a") as f:
                    f.write("\n".join(buf) + "\n")
            except OSError:
                pass
            self._wait_log_buf = []

    def _wait_defers(self, req_id, sticky: bool = True) -> bool:
        """T30: one decision per request (sticky), from measured wait vs measured recompute. Zero constants.
        sticky=False (T24: the learner's floor) prices without recording, so the learner owns the request's record."""
        now = time.monotonic()
        self._wait_poll_prefill()
        rec = self._req_decision.get(req_id) if (sticky and req_id is not None) else None
        if rec is not None and now - rec[2] < self._ttft_sticky_s:
            return rec[0] == "defer"
        info = REQ_INFO.get(req_id) if req_id is not None else None
        tokens = int(info["prompt_tokens"]) if info else 0
        rate = self._wait_rate_bps(now)
        c = self._wait_prefill_s_per_token
        st = self.stats
        st["wait_decisions"] = st.get("wait_decisions", 0) + 1
        if not rate or c is None or tokens <= 0:
            st["wait_cold_fetch"] = st.get("wait_cold_fetch", 0) + 1
            defer = False; wait_s = 0.0; rec_s = 0.0; priced = False
        else:
            priced = True
            bytes_per_token = float(self._block_size) / float(self._wait_tokens_per_block)
            wait_s = (self._inflight_load_bytes + tokens * bytes_per_token) / float(rate)
            rec_s = tokens * c
            # THE GPU-QUEUE TERM (09-04 23:10, after Llama w5 deferred 35 of 36): a fetch overlaps with this request's wait
            # for the GPU, a recompute joins that queue. TTFT_fetch = max(tier wait, GPU backlog) + rest; TTFT_recompute =
            # GPU backlog + own tokens x c. So defer iff tier wait exceeds the backlog wait by more than the compute it
            # would replace. Without this term the rule compared tier time against pure compute and, since this drive
            # serves KV slower than the GPU recomputes it per token, converged to never-fetch on Llama-2.
            backlog = GPU_BACKLOG["tokens"] if now - GPU_BACKLOG["t"] < 5.0 else 0
            # T56: alpha (RLKV_WAIT_BACKLOG_ALPHA, default 1.0 = the shipped rule) scales how much of the GPU queue a
            # fetch is credited with overlapping. T37b's bound says 1.0 is too generous on this drive.
            alpha = getattr(self, "_wait_backlog_alpha", 1.0)
            backlog_s = backlog * c * alpha
            defer = max(wait_s - backlog_s, 0.0) > rec_s
            st["wait_last_backlog_ms"] = int(round(backlog_s * 1000)); st["wait_backlog_tokens"] = int(backlog)
        rule_defer = defer; flipped = False
        # T68: THE RESTRICTED POLICY, applied before the counterfactual flip so the two never interact. The margin
        # is recomputed by the SAME expression the decision log records, so the quantity stage 1 fitted on and the
        # quantity the engine buckets by cannot drift apart -- they are one line of code, not two that agree today.
        inverted = False
        _pol = getattr(self, "_wait_policy", None)
        if _pol is not None and priced:
            _m = wait_s - st.get("wait_last_backlog_ms", 0) / 1000.0 - rec_s
            _q = sum(1 for _x in _pol["margin_quintiles"] if _m >= _x)
            _t = 0 if tokens < _pol["token_split"] else 1
            st["wait_policy_decisions"] = st.get("wait_policy_decisions", 0) + 1
            if (_q, _t) in _pol["invert_buckets"]:
                defer = not defer
                inverted = True
                st["wait_policy_inverted"] = st.get("wait_policy_inverted", 0) + 1
            rule_defer = defer          # the policy IS this arm's rule; the flip below is measured against it
        _live = getattr(self, "_wait_policy_live", None)
        if _live is not None and priced:
            _m = wait_s - st.get("wait_last_backlog_ms", 0) / 1000.0 - rec_s      # identical to the fitted block above
            _w = _live["window"]
            st["wait_policy_decisions"] = st.get("wait_policy_decisions", 0) + 1
            if len(_w) >= _live["warmup"]:
                # rank THIS margin among the trailing window; the window does not yet contain it
                _rank = sum(1 for _x in _w if _x <= _m)
                _q = min(4, (5 * _rank) // len(_w))
                _s = sorted(_w)
                for _i, _nm in enumerate(("q20", "q40", "q60", "q80"), 1):
                    st[f"wait_policy_live_{_nm}_milli"] = int(_s[min(len(_s) - 1, (_i * len(_s)) // 5)] * 1000)
                if _q < _live["k"]:
                    defer = not defer
                    inverted = True
                    st["wait_policy_inverted"] = st.get("wait_policy_inverted", 0) + 1
            else:
                st["wait_policy_warmup"] = st.get("wait_policy_warmup", 0) + 1
            _w.append(_m)               # AFTER ranking: a decision is never ranked against itself
            rule_defer = defer
        # T80: THE ONLINE POLICY. Same margin, same line, same live quintiles as T79; what differs is that the
        # action in a quintile comes from this run's own rewards, and a share of decisions is randomised so those
        # rewards identify the effect. rule_defer is left as the RULE's decision, so the log's policy_inverted is
        # "the engine did the opposite of the rule", whether the estimate or the coin said so (explored says which).
        _stratum = None; explored = False; _est_ms = None
        _onl = getattr(self, "_wait_policy_online", None)
        if _onl is not None and priced:
            _m = wait_s - st.get("wait_last_backlog_ms", 0) / 1000.0 - rec_s      # identical to the two blocks above
            _w = _onl["window"]
            st["wait_policy_decisions"] = st.get("wait_policy_decisions", 0) + 1
            if len(_w) >= _onl["warmup"]:
                _rank = sum(1 for _x in _w if _x <= _m)                            # ranked before it is appended
                _stratum = min(4, (5 * _rank) // len(_w))
                _greedy = False
                _row = _onl["stats"].get(_stratum)
                _e = online_policy_estimate(_row, _onl["nmin"]) if _row is not None else None
                if _e is not None:
                    _est_ms = int(round(_e[0] * 1000))
                    st[f"wait_policy_online_q{_stratum}_est_milli"] = _est_ms
                    st[f"wait_policy_online_q{_stratum}_t_deci"] = int(round(max(-99.0, min(99.0, _e[1])) * 10))
                    # T90: the bar is the congestion PRICE where inverting would ADD a deferral (the rule said fetch);
                    # an inversion that fetches relieves the queue and keeps T80's bar of 0.
                    # T91: the self-priced bar. Only a DEFERRING inversion (the rule said fetch) pays it; the bar is the larger of
                    # the fixed price (T90) and the learner's own running price of its excess (T91).
                    _bar = _onl.get("price_s", 0.0)
                    if _onl.get("budget") is not None:
                        _n = max(_onl.get("n_dec", 0), 1)
                        _excess = (_onl.get("n_defer_learner", 0) - _onl.get("n_defer_rule", 0)) / _n
                        _onl["bar_s"] = max(0.0, _onl.get("bar_s", 0.0) + _onl["eta"] * (_excess - _onl["budget"]))
                        st["wait_policy_excess_milli"] = int(round(_excess * 1000))
                        st["wait_policy_bar_milli"] = int(round(_onl["bar_s"] * 1000))
                        _bar = max(_bar, _onl["bar_s"])
                    _greedy = _e[0] > (0.0 if defer else _bar)
                _act = _greedy
                # T90: once a stratum has an estimate on both sides the coin only maintains it -- T80 kept exploring at
                # 20% for 2,200 decisions after its strata had locked (by ~400), and that randomisation cost -1,413 s.
                _eps = _onl["eps"] if (_e is None or _onl.get("eps_locked") is None) else _onl["eps_locked"]
                if sticky and req_id is not None and _onl["rng"].random() < _eps:
                    _act = not _greedy; explored = True
                    st["wait_policy_explored"] = st.get("wait_policy_explored", 0) + 1
                _rule_said_defer = defer
                if _act:
                    defer = not defer; inverted = True
                    st["wait_policy_inverted"] = st.get("wait_policy_inverted", 0) + 1
                # T91: the running excess is counted on every sticky priced decision, inverted or not.
                if _onl.get("budget") is not None and sticky and req_id is not None:
                    _onl["n_dec"] = _onl.get("n_dec", 0) + 1
                    _onl["n_defer_rule"] = _onl.get("n_defer_rule", 0) + int(bool(_rule_said_defer))
                    _onl["n_defer_learner"] = _onl.get("n_defer_learner", 0) + int(bool(defer))
                st["wait_policy_online_inverting_strata"] = sum(
                    1 for _r in _onl["stats"].values()
                    if (online_policy_estimate(_r, _onl["nmin"]) or (0.0, 0.0))[0] > 0.0)
            else:
                st["wait_policy_warmup"] = st.get("wait_policy_warmup", 0) + 1
            _w.append(_m)               # AFTER ranking: a decision is never ranked against itself
        # T89: THE FORCED DEFERRAL DOSE. Applied after the rule and any policy, before the counterfactual flip, and only
        # to priced sticky decisions the rule wanted to FETCH -- so it only ever ADDS deferrals, never removes one, and
        # the excess is exactly the dose. rule_defer is left alone: the log keeps the rule's own answer beside the dosed one.
        forced = False
        _fd = getattr(self, "_wait_force_defer_frac", 0.0)
        if _fd > 0 and priced and sticky and req_id is not None and not defer:
            _rng = getattr(self, "_wait_force_defer_rng", None)
            if _rng is None:
                _rng = self._wait_force_defer_rng = random.Random(89)
            if _rng.random() < _fd:
                defer = True; forced = True
                st["wait_forced_defer"] = st.get("wait_forced_defer", 0) + 1
        flip_frac = getattr(self, "_wait_flip_frac", 0.0)
        if priced and sticky and req_id is not None and flip_frac > 0:
            rng = getattr(self, "_wait_flip_rng", None)
            if rng is None:
                rng = self._wait_flip_rng = random.Random(43)
        if priced and sticky and req_id is not None and flip_frac > 0 and rng.random() < flip_frac:
            flipped = True; defer = not defer
            st["wait_flipped"] = st.get("wait_flipped", 0) + 1
            st["wait_flip_to_defer" if defer else "wait_flip_to_fetch"] = st.get("wait_flip_to_defer" if defer else "wait_flip_to_fetch", 0) + 1
        st["wait_defer" if defer else "wait_fetch"] = st.get("wait_defer" if defer else "wait_fetch", 0) + 1
        st["wait_last_wait_ms"] = int(wait_s * 1000); st["wait_last_recompute_ms"] = int(rec_s * 1000)
        if c is not None:
            st["wait_prefill_us_per_token"] = int(c * 1e6)
        self._wait_log({"t": round(now, 3), "req_id": str(req_id), "tokens": tokens, "inflight": int(self._inflight_load_bytes),
                        "rate": int(rate or 0), "backlog": int(st.get("wait_backlog_tokens", 0)), "wait_s": round(wait_s, 4),
                        "backlog_s": round(st.get("wait_last_backlog_ms", 0) / 1000.0, 4), "rec_s": round(rec_s, 4),
                        "c_us": int(c * 1e6) if c is not None else None, "defer": bool(defer), "sticky": bool(sticky),
                        "rule_defer": bool(rule_defer), "flipped": bool(flipped),
                        "policy_inverted": bool(inverted),
                        "stratum": _stratum, "explored": bool(explored), "online_est_milli": _est_ms,
                        "forced": bool(forced),
                        "margin": round(wait_s - st.get("wait_last_backlog_ms", 0) / 1000.0 - rec_s, 4) if priced else None})
        if sticky and req_id is not None:
            self._req_decision[req_id] = ("defer" if defer else "fetch", None, now, None)
            if _onl is not None and _stratum is not None:
                _onl["pending"][req_id] = (_stratum, bool(inverted), now)
            if len(self._req_decision) > 4096:
                for k in [k for k, v in self._req_decision.items() if now - v[2] > 900.0]:
                    self._req_decision.pop(k, None)
        return defer

    def _mtds_defers(self, req_id) -> bool:
        """T41: MTDS Eq. 9 per request (sticky): decline the load iff V / B_nominal >= T_saved. No congestion input at all."""
        now = time.monotonic()
        self._wait_poll_prefill()
        rec = self._req_decision.get(req_id) if req_id is not None else None
        if rec is not None and now - rec[2] < self._ttft_sticky_s:
            return rec[0] == "defer"
        info = REQ_INFO.get(req_id) if req_id is not None else None
        tokens = int(info["prompt_tokens"]) if info else 0
        c = self._wait_prefill_s_per_token
        st = self.stats
        st["mtds_decisions"] = st.get("mtds_decisions", 0) + 1
        if c is None or tokens <= 0:
            st["mtds_cold_fetch"] = st.get("mtds_cold_fetch", 0) + 1
            defer = False; load_s = 0.0; saved_s = 0.0
        else:
            bytes_per_token = float(self._block_size) / float(self._wait_tokens_per_block)
            # T58: their FORM with our MEASUREMENT. The nominal arm divides by a constant; the measured arm divides by
            # the same per-load service rate the wait rule computes, so the only thing left between this arm and ours
            # is that Eq. 9 has no queue term and never prices the wait.
            bw = float(self._mtds_bw_bps)
            if getattr(self, "_mtds_bw_mode", "nominal") == "measured":
                if self._wait_svc_bps is None:                 # no load has been timed yet: their cold start is a fetch
                    st["mtds_cold_fetch"] = st.get("mtds_cold_fetch", 0) + 1
                    st["mtds_fetch"] = st.get("mtds_fetch", 0) + 1
                    if req_id is not None:
                        self._req_decision[req_id] = ("fetch", None, now, None)
                    return False
                bw = float(self._wait_svc_bps)
                st["mtds_bw_mbps"] = int(bw / 1e6)
            load_s = tokens * bytes_per_token / bw
            saved_s = tokens * c
            defer = load_s >= saved_s
        st["mtds_defer" if defer else "mtds_fetch"] = st.get("mtds_defer" if defer else "mtds_fetch", 0) + 1
        st["mtds_last_load_ms"] = int(load_s * 1000); st["mtds_last_saved_ms"] = int(saved_s * 1000)
        if c is not None:
            st["wait_prefill_us_per_token"] = int(c * 1e6)
        if req_id is not None:
            self._req_decision[req_id] = ("defer" if defer else "fetch", None, now, None)
            if len(self._req_decision) > 4096:
                for k in [k for k, v in self._req_decision.items() if now - v[2] > 900.0]:
                    self._req_decision.pop(k, None)
        return defer

    def _gate_defers(self, key, req_id=None) -> bool:
        """The gate's answer for a resident key: True = MISS (recompute), False = fetch."""
        if getattr(self, "_mtds_mode", False):
            return self._mtds_defers(req_id)
        if getattr(self, "_wait_mode", False):
            return self._wait_defers(req_id)
        over_cap = self._inflight_load_bytes > self._effective_gate_cap()
        if getattr(self, "_cost", None) is not None:
            return self._cost_defers(req_id, over_cap)
        if getattr(self, "_ttft", None) is not None:
            base = self._wait_defers(req_id, sticky=False) if getattr(self, "_wait_floor", False) else over_cap
            return self._ttft_defers(req_id, base)
        bandit = getattr(self, "_bandit", None)
        if bandit is None:
            return over_cap
        from bandit_gate import context as _ctx
        x = _ctx(self._inflight_load_bytes,
                 sum(1 for v in self._jobs.values() if v[0] == "load"),
                 self._load_rate.rate_bps(time.monotonic()),
                 self._inflight_store_bytes)
        defer = bandit.decide(x, fallback_defer=over_cap)
        if not defer:
            self._bandit_ctx[key] = x
        with self._lock:
            self.stats.update(bandit.stats())
        return defer

    def _ttft_defers(self, req_id, over_cap: bool) -> bool:
        """One decision per request (sticky for _ttft_sticky_s), rewarded later by that request's TTFT."""
        now = time.monotonic()
        rec = self._req_decision.get(req_id) if req_id is not None else None
        if rec is not None and now - rec[2] < self._ttft_sticky_s:
            defer = rec[0] == "defer"
        else:
            from bandit_gate import context_ttft as _ctx
            x = _ctx(self._inflight_load_bytes,
                     sum(1 for v in self._jobs.values() if v[0] == "load"),
                     self._load_rate.rate_bps(now), self._inflight_store_bytes, self._ttft_ema)
            defer = self._ttft.decide(x, fallback_defer=over_cap)
            if req_id is not None:
                self._req_decision[req_id] = ("defer" if defer else "fetch", x, now, self._ttft.last_decision)
        with self._lock:
            self.stats.update(self._ttft.stats())
        return defer

    def _cost_defers(self, req_id, over_cap: bool) -> bool:
        """T26: one decision per request; every resident key of the request is counted so the recompute
        cost can be attributed to the declined share later."""
        now = time.monotonic()
        if req_id is not None:
            self._cost_req_keys[req_id] = self._cost_req_keys.get(req_id, 0) + 1
        rec = self._req_decision.get(req_id) if req_id is not None else None
        if rec is not None and now - rec[2] < self._ttft_sticky_s:
            defer = rec[0] == "defer"
        else:
            from bandit_gate import context_cost as _ctx
            info = REQ_INFO.get(req_id) if req_id is not None else None
            x = _ctx(self._inflight_load_bytes,
                     sum(1 for v in self._jobs.values() if v[0] == "load"),
                     self._load_rate.rate_bps(now), self._inflight_store_bytes, self._ttft_ema,
                     info["prompt_tokens"] if info else 0)
            defer = self._cost.decide(x, fallback_defer=over_cap)
            if req_id is not None:
                self._req_decision[req_id] = ("defer" if defer else "fetch", x, now, self._cost.last_decision)
        with self._lock:
            self.stats.update(self._cost.stats())
        return defer

    def _cost_reward_fetch(self, req_id, delay_s: float) -> None:
        rec = self._req_decision.get(req_id)
        if rec is None or rec[0] != "fetch":
            return
        self._cost.update("fetch", rec[1], delay_s, rec[3])
        self._ttft_ema = delay_s if self._ttft_ema is None else 0.9 * self._ttft_ema + 0.1 * delay_s
        with self._lock:
            self.stats.update(self._cost.stats()); self.stats["cost_last_fetch_ms"] = int(delay_s * 1000)

    def _poll_prefill_done(self) -> int:
        """Drain the scheduler side's prefill records; reward the recompute decisions with the declined share."""
        n = 0
        now = time.monotonic()
        while PREFILL_DONE:
            rid, prefill_s, computed = PREFILL_DONE.popleft()
            rec = self._req_decision.pop(rid, None)
            keys = self._cost_req_keys.pop(rid, 0)
            REQ_INFO.pop(rid, None)
            if rec is None or rec[0] != "defer" or computed <= 0:
                continue
            share = min(1.0, keys * self._cost_tokens_per_block / float(computed))
            cost = prefill_s * share
            self._cost.update("defer", rec[1], cost, rec[3])
            n += 1
            with self._lock:
                self.stats["cost_last_recompute_ms"] = int(cost * 1000)
        if n:
            with self._lock:
                self.stats.update(self._cost.stats())
        if len(self._req_decision) > 4096:
            for k in [k for k, v in self._req_decision.items() if now - v[2] > 900.0]:
                self._req_decision.pop(k, None); self._cost_req_keys.pop(k, None)
        return n

    @staticmethod
    def _online_reward(onl: dict, rid: str, ttft: float) -> int:
        """T80: credit one client TTFT to the (quintile, action) that decided its request. The client's rid is a
        fixed-width token the scheduler's id contains, so the pending record matches by substring, as the TTFT
        bandit's does. Returns 1 if a record was rewarded."""
        pend = onl["pending"]
        hit = rid if rid in pend else next((k for k in pend if rid in str(k)), None)
        if hit is None:
            return 0
        q, inv, _t0 = pend.pop(hit)
        row = onl["stats"].setdefault(q, [0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        o = 3 if inv else 0
        fg = onl.get("forget") or 0
        if fg:                                   # exponential forgetting on THIS action's sums: memory ~ fg rewards
            d = 1.0 - 1.0 / fg
            row[o] *= d; row[o + 1] *= d; row[o + 2] *= d
        row[o] += 1; row[o + 1] += ttft; row[o + 2] += ttft * ttft
        return 1

    def _poll_ttft_feed(self) -> int:
        """Read new `{"rid","ttft"}` lines from the client's feed; reward the matching decisions.
        The client's rid is a fixed-width token (rlkv000123) that vLLM embeds in its request id, so a
        decision keyed by the scheduler's id matches by substring. Never raises on the hot path."""
        feed = getattr(self, "_ttft_feed", None)
        _onl = getattr(self, "_wait_policy_online", None)
        if not feed or (getattr(self, "_ttft", None) is None and _onl is None):
            return 0
        n = 0; n_on = 0
        try:
            with open(feed, "rb") as f:
                f.seek(self._ttft_feed_pos)
                data = f.read()
                if not data:
                    return 0
                lines = data.split(b"\n")
                if not data.endswith(b"\n"):
                    lines, tail = lines[:-1], lines[-1]
                    self._ttft_feed_pos += len(data) - len(tail)
                else:
                    self._ttft_feed_pos += len(data)
            now = time.monotonic()
            for raw in lines:
                if not raw.strip():
                    continue
                try:
                    rec = json.loads(raw)
                    rid, ttft = str(rec["rid"]), float(rec["ttft"])
                except (ValueError, KeyError, TypeError):
                    continue
                self._ttft_ema = ttft if self._ttft_ema is None else 0.9 * self._ttft_ema + 0.1 * ttft
                if _onl is not None:
                    n_on += self._online_reward(_onl, rid, ttft)
                if getattr(self, "_ttft", None) is None:
                    continue
                hit = rid if rid in self._req_decision else next(
                    (k for k in self._req_decision if rid in str(k)), None)
                if hit is None:
                    continue
                rec = self._req_decision.pop(hit)
                arm, x = rec[0], rec[1]
                self._ttft.update(arm, x, ttft, rec[3] if len(rec) > 3 else None)
                n += 1
            if len(self._req_decision) > 4096:
                for k in [k for k, v in self._req_decision.items() if now - v[2] > 900.0]:
                    self._req_decision.pop(k, None)
            if n_on:
                with self._lock:
                    self.stats["wait_policy_rewards"] = self.stats.get("wait_policy_rewards", 0) + n_on
                    for _q, _r in _onl["stats"].items():
                        self.stats[f"wait_policy_online_q{_q}_n_follow"] = int(_r[0])
                        self.stats[f"wait_policy_online_q{_q}_n_invert"] = int(_r[3])
                if len(_onl["pending"]) > 4096:
                    for k in [k for k, v in _onl["pending"].items() if now - v[2] > 900.0]:
                        _onl["pending"].pop(k, None)
            if n:
                with self._lock:
                    self.stats.update(self._ttft.stats())
                    self.stats["ttft_ema_ms"] = int((self._ttft_ema or 0.0) * 1000)
        except OSError:
            self._ttft_feed_err += 1
        return n + n_on

    # ---- pinning ---------------------------------------------------------

    def _ensure_admit_state(self) -> None:
        """T66 stage B state, initialised on first use.

        __init__ sets all of this, but the test fixtures build the manager with __new__ and populate it by hand
        (make_tier), and that fixture has already drifted behind __init__ once -- its own comment records every
        lookup() in three suites erroring on _note_seen for exactly this reason. Mutable counters cannot be derived
        properties the way _times_loads is, so they initialise themselves instead of trusting the constructor to
        have run."""
        if not hasattr(self, "_admit_refs"):
            self._admit_refs = 0
            self._admit_seen_at = OrderedDict()
        # T55: the fourth attribute to be added here rather than only to __init__. _times_loads became a derived
        # property for this exact reason, but counters cannot be derived, so they self-initialise.
        if not hasattr(self, "_admit_price"):
            self._admit_price = False
        if not hasattr(self, "_reuse_num"):
            self._reuse_num = {}
            self._reuse_den = {}
            self._admit_price_min_n = int(os.environ.get("RLKV_STORE_ADMIT_PRICE_MIN_N", "200"))
        if not hasattr(self, "_admit_flip_frac"):
            self._admit_flip_frac = 0.0
            self._admit_flip_rng = random.Random(66)
            self._admit_log_path = ""
            self._admit_log_buf = []
        if not hasattr(self, "_admit_policy"):
            # 09-09: added when T65's learned admitter went in and this guard was NOT extended with it, which broke
            # every stage B test at once. That is the third instance today of a stored attribute read on an object
            # that skipped __init__ (_times_loads, then stage B's counters, now this). The guard exists so a fixture
            # never has to track a new attribute; a new attribute that skips the guard defeats it.
            self._admit_policy = None

    def _admit_log(self, rec: dict) -> None:
        """Buffered jsonl of every store-admission decision. Never raises: a logging failure must not take the
        serving path with it -- the arm's result matters more than its trace."""
        try:
            self._admit_log_buf.append(rec)
            if len(self._admit_log_buf) >= 256:
                with open(self._admit_log_path, "a") as fh:
                    for r in self._admit_log_buf:
                        fh.write(json.dumps(r, separators=(",", ":")) + "\n")
                self._admit_log_buf.clear()
        except Exception:  # noqa: BLE001
            logger.exception("RLKV: store-admission log failed; continuing")

    def _note_seen(self, key) -> int:
        """Count how many times the engine has ASKED for this key. Bounded LRU.

        Counted on lookup, hit or miss: a miss is still demand. A block's first store follows the
        miss that caused it to be computed, so an unreused block sits at exactly 1 sighting and
        admission declines it; a block asked for a second time reaches the threshold and is kept."""
        if self._admit_min_seen <= 0:
            return 0
        with self._lock:
            n = self._seen.get(key, 0) + 1
            self._seen[key] = n
            # getattr, not a bare attribute: the test fixtures build this manager with __new__ and populate it by
            # hand, so anything __init__ alone sets is absent here. That has now bitten four separate additions to
            # this path (_times_loads, stage B's counters, the learned policy, and this), which is why the state
            # below self-initialises rather than trusting the constructor to have run.
            if getattr(self, "_admit_price", False):
                if not hasattr(self, "_reuse_num"):
                    self._reuse_num = {}
                    self._reuse_den = {}
                # P(reuse | k) = (keys at k that were asked for AGAIN) / (keys that ever reached k). Reaching n
                # means this key had reached n-1 and has now come back, so it is one reuse for bucket n-1 and one
                # more observation of bucket n. Same definition as tools/sim_priced_admission.py, deliberately, so
                # the off-engine number and the live arm are the same quantity.
                self._reuse_den[n] = self._reuse_den.get(n, 0) + 1
                if n >= 2:
                    self._reuse_num[n - 1] = self._reuse_num.get(n - 1, 0) + 1
            self._seen.move_to_end(key)
            while len(self._seen) > self._admit_track:
                self._seen.popitem(last=False)
            self.stats["admit_tracked"] = len(self._seen)
            self._ensure_admit_state()
            # T66 stage B: stamp the reference index so a later store decision can price the reuse GAP.
            self._admit_refs += 1
            self._admit_seen_at[key] = self._admit_refs
            self._admit_seen_at.move_to_end(key)
            while len(self._admit_seen_at) > self._admit_track:
                self._admit_seen_at.popitem(last=False)
        return n

    def lookup(self, key: OffloadKey, req_context: ReqContext) -> LookupResult:
        self._note_seen(key)
        if not self._sync_lookup:
            return super().lookup(key, req_context)
        import time as _t
        if self._read_bypass:
            # Deliberate control: report MISS even for resident keys so the
            # engine recomputes instead of loading. Stores/evictions unchanged.
            with self._lock:
                self.stats["sync_misses"] = self.stats.get("sync_misses", 0) + 1
                if key in self._resident:
                    self.stats["read_bypass_suppressed"] = (
                        self.stats.get("read_bypass_suppressed", 0) + 1)
            return LookupResult.MISS
        if key in self._resident and self._fetch_gate_bytes:
            # Congestion gate: the block IS resident, but fetching it now would
            # queue behind in-flight loads and charge the delay to everyone.
            if self._gate_defers(key, getattr(req_context, "req_id", None)):
                with self._lock:
                    self.stats["sync_misses"] = self.stats.get("sync_misses", 0) + 1
                    self.stats["fetch_gate_deferred"] = (
                        self.stats.get("fetch_gate_deferred", 0) + 1)
                return LookupResult.MISS
        if key in self._resident:
            # Pin the hit briefly: the async protocol's _lookup_state pinning
            # protected the window between a HIT answer and the load's
            # submit-time pin; the TTL set replaces it.
            now = _t.monotonic()
            self._recent_hits[key] = now
            self._recent_hits.move_to_end(key)
            while self._recent_hits:
                k0, t0 = next(iter(self._recent_hits.items()))
                if now - t0 > self._recent_hits_ttl:
                    del self._recent_hits[k0]
                else:
                    break
            with self._lock:
                self.stats["sync_hits"] = self.stats.get("sync_hits", 0) + 1
            return LookupResult.HIT
        with self._lock:
            self.stats["sync_misses"] = self.stats.get("sync_misses", 0) + 1
        return LookupResult.MISS

    def _lookup_pinned(self) -> Collection[OffloadKey]:
        """Keys some live request has asked about.

        Reaches into `AsyncLookupManager._lookup_state` deliberately. That dict
        is exactly "keys referenced by at least one unfinished request" and
        vLLM already maintains its lifecycle; replicating the bookkeeping here
        would duplicate logic that can silently drift out of sync. Guarded so a
        vLLM upgrade that renames it degrades to "pin nothing extra" -- which
        is caught by `test_bounded_fs_tier.py`, not discovered in production.
        """
        state = getattr(self._lookup_manager, "_lookup_state", None)
        if state is None:
            logger.warning("RLKV: _lookup_state missing -- vLLM internals "
                           "changed; SSD eviction may race a cached lookup")
            return ()
        return state

    def _pinned(self, key: OffloadKey, lookup_state: Collection) -> bool:
        if self._job_pins[key] > 0 or key in lookup_state:
            return True
        t0 = self._recent_hits.get(key)
        if t0 is None:
            return False
        import time as _t
        return (_t.monotonic() - t0) <= self._recent_hits_ttl

    # ---- job tracking ----------------------------------------------------

    def submit_store(self, job_metadata) -> None:
        keys = list(job_metadata.keys)
        # `JobMetadata.req_context` identifies the STORING request. It is not
        # the same as the block's provenance request (the one that first put it
        # there) and must not be conflated: provenance answers "where does this
        # block sit in a prompt", req_id answers "who touched it just now",
        # which is what drives prev_interval and n_requests.
        nbytes = len(keys) * self._block_size
        # T21: decline a store whose keys nobody has asked for twice. A store job's keys are a
        # contiguous prefix run, so ANY key reaching the threshold admits the run -- deliberately
        # permissive, because storing a block we did not need costs one write while dropping a
        # block we did need costs a recompute on the critical path. The measured write reduction is
        # therefore a LOWER bound on what a per-key rule could achieve.
        if self._admit_min_seen > 0:
            self._ensure_admit_state()
            with self._lock:
                touch = max((self._seen.get(k, 0) for k in keys), default=0)
                admit = touch >= self._admit_min_seen
                # T66 stage B: the two extra signals stage A's feasible policy uses. The gap is measured from the
                # MOST RECENTLY seen key in the run, matching the permissive "any key admits the run" rule above.
                last = max((self._admit_seen_at.get(k, 0) for k in keys), default=0)
                gap = (self._admit_refs - last) if last else -1        # -1 = never seen (a first store)
                full = (len(self._resident) / self._capacity_blocks) if self._capacity_blocks else 0.0
                refs = self._admit_refs
            rule_admit = admit
            if self._admit_policy is not None:
                # T65: the learned admitter decides instead. gap < 0 means the key left the bounded sighting table,
                # so the gap is UNKNOWN rather than large -- fall back to the touch test alone, which is the
                # permissive direction the admission rule already takes by design (a needless store costs one write;
                # a dropped block costs a recompute on the critical path).
                pol = self._admit_policy
                lim = (pol.get("max_gap_when_full", pol.get("max_gap"))
                       if full >= float(pol.get("occ_threshold", 0.9)) else pol.get("max_gap"))
                admit = touch >= int(pol.get("min_touch", self._admit_min_seen)) and (gap < 0 or gap <= int(lim))
                rule_admit = admit
            if getattr(self, "_admit_price", False):
                # T55: the priced criterion REPLACES the touch test, the same way T65's policy does. Both cannot
                # be on -- __init__ refuses that -- so the arm's treatment is never ambiguous.
                counter_admit = admit                    # what touch>=N would have said, on THIS decision
                admit = self._priced_admit(touch, nbytes)
                rule_admit = admit
                # THE REGISTERED GATE lives here rather than across two runs. T55 is INCONCLUSIVE below 10%
                # disagreement -- if the price and the counter choose the same blocks, the pair is an A/A and no
                # TTFT difference could mean anything. Measured on the same decisions by the same engine, this is
                # the disagreement itself; comparing two runs' totals would only be a proxy for it.
                self.stats["admit_price_agree" if admit == counter_admit else "admit_price_disagree"] = (
                    self.stats.get("admit_price_agree" if admit == counter_admit else "admit_price_disagree", 0) + 1)
            flipped = False
            if self._admit_flip_frac > 0 and self._admit_flip_rng.random() < self._admit_flip_frac:
                # THE RANDOMISED COUNTERFACTUAL. The request follows the FLIPPED branch, so the log contains
                # decisions the rule would never have taken -- which is the only way an off-policy estimator can
                # price an action the logging policy avoids. Propensity is 1-f for the rule's action and f for the
                # flip, and stage C needs both to weight correctly.
                admit = not admit
                flipped = True
            if self._admit_log_path:
                # 09-09, found while building stage C: without a key there is NO WAY to join a store decision to
                # whether the block was later loaded -- and that outcome IS the reward. An off-policy estimator
                # with no realised outcome computes nothing, so tonight's arm would have produced an unusable log.
                # _hex16 is the same 64-bit prefix the evictor's decision log already uses.
                self._admit_log({"t": "store", "key": _hex16(keys[0]) if keys else "",
                                 "refs": refs, "touch": touch, "gap": gap, "full": round(full, 4),
                                 "nbytes": nbytes, "nkeys": len(keys),
                                 "rule_admit": bool(rule_admit), "flipped": flipped, "admit": bool(admit),
                                 "p": (self._admit_flip_frac if flipped else 1.0 - self._admit_flip_frac)
                                      if self._admit_flip_frac > 0 else 1.0})
            with self._lock:
                self.stats["admit_offers"] = self.stats.get("admit_offers", 0) + 1
                if flipped:
                    self.stats["admit_flipped"] = self.stats.get("admit_flipped", 0) + 1
                self.stats["admit_stored" if admit else "admit_declined"] = (
                    self.stats.get("admit_stored" if admit else "admit_declined", 0) + 1)
            if not admit:
                with self._lock:
                    self.stats["store_declined_admission"] = (
                        self.stats.get("store_declined_admission", 0) + 1)
                    self.stats["store_declined_admission_bytes"] = (
                        self.stats.get("store_declined_admission_bytes", 0) + nbytes)
                self._synthetic_finished.append(
                    JobResult(job_id=job_metadata.job_id, success=False))
                return
        with self._lock:
            over = self._inflight_store_bytes > self._store_backlog_cap
            if not over:
                self._inflight_store_bytes += nbytes
        if over:
            # Backpressure: decline instead of burying the job in the
            # unbounded write queue. Upstream treats it as a failed store.
            with self._lock:
                self.stats["store_declined_backpressure"] = (
                    self.stats.get("store_declined_backpressure", 0) + 1)
            self._synthetic_finished.append(
                JobResult(job_id=job_metadata.job_id, success=False))
            return
        self._jobs[job_metadata.job_id] = ("store", keys, _req_id_of(job_metadata))
        self._job_pins.update(keys)
        super().submit_store(job_metadata)

    def submit_load(self, job_metadata) -> None:
        keys = list(job_metadata.keys)
        self._jobs[job_metadata.job_id] = ("load", keys, _req_id_of(job_metadata))
        self._job_pins.update(keys)
        with self._lock:
            self._inflight_load_bytes += len(keys) * self._block_size
        if self._times_loads:
            self._wait_load_t0[job_metadata.job_id] = time.monotonic()
        # T66 stage C: the OUTCOME side of the join. A store decision's reward is whether the block it admitted was
        # later asked for; these rows are what make that computable. Written only when the admission log is on, so
        # no banked arm changes.
        if getattr(self, "_admit_log_path", ""):
            self._ensure_admit_state()
            for _k in keys:
                self._admit_log({"t": "load", "key": _hex16(_k), "refs": self._admit_refs})
        if getattr(self, "_cost", None) is not None:
            self._cost_job_req[job_metadata.job_id] = (time.monotonic(), _req_id_of(job_metadata))
        if getattr(self, "_bandit", None) is not None:
            x = next((self._bandit_ctx.pop(k) for k in keys if k in self._bandit_ctx), None)
            for k in keys:
                self._bandit_ctx.pop(k, None)
            if x is not None:
                self._bandit_job[job_metadata.job_id] = (time.monotonic(), x)
        super().submit_load(job_metadata)

    def get_finished_jobs(self) -> Iterable:
        if getattr(self, "_ttft", None) is not None or getattr(self, "_wait_policy_online", None) is not None:
            self._poll_ttft_feed()
        if getattr(self, "_cost", None) is not None:
            self._poll_prefill_done()
        results = list(super().get_finished_jobs())
        if self._synthetic_finished:
            results.extend(self._synthetic_finished)
            self._synthetic_finished = []
        for result in results:
            entry = self._jobs.pop(result.job_id, None)
            if entry is None:
                continue
            kind, keys, req_id = entry
            if kind == "store":
                with self._lock:
                    self._inflight_store_bytes = max(
                        0, self._inflight_store_bytes - len(keys) * self._block_size)
            elif kind == "load":
                with self._lock:
                    self._inflight_load_bytes = max(
                        0, self._inflight_load_bytes - len(keys) * self._block_size)
                    self._load_rate.add(time.monotonic(), len(keys) * self._block_size)
                t0 = self._wait_load_t0.pop(result.job_id, None) if self._times_loads else None
                if t0 is not None:
                    self._wait_note_service(len(keys) * self._block_size, time.monotonic() - t0)
                bandit = getattr(self, "_bandit", None)
                if bandit is not None:
                    rec = self._bandit_job.pop(result.job_id, None)
                    if rec is not None:
                        bandit.update(rec[1], time.monotonic() - rec[0])
                if getattr(self, "_cost", None) is not None:
                    cj = self._cost_job_req.pop(result.job_id, None)
                    if cj is not None and cj[1] is not None:
                        self._cost_reward_fetch(cj[1], time.monotonic() - cj[0])
            for key in keys:
                self._job_pins[key] -= 1
                if self._job_pins[key] <= 0:
                    del self._job_pins[key]
            if kind == "store":
                with self._lock:
                    if result.success:
                        self.stats["stores"] += len(keys)
                        for key in keys:
                            self._resident[key] = None
                            self._resident.move_to_end(key)
                        self._notify(_on_store, keys, req_id)
                    else:
                        # No file was produced; make sure we do not account for
                        # or later try to unlink one.
                        self.stats["store_failed"] += len(keys)
                        for key in keys:
                            self._resident.pop(key, None)
            else:
                with self._lock:
                    self.stats["loads"] += len(keys)
        self._enforce_capacity()
        return results

    def touch(self, keys: Collection[OffloadKey], req_context: ReqContext):
        """Recency signal: a hit makes a block the most-recently-used."""
        for key in keys:
            if key in self._resident:
                self._resident.move_to_end(key)
        super().touch(keys, req_context)

    # ---- eviction --------------------------------------------------------

    def _enforce_capacity(self) -> None:
        if not self._capacity_blocks:
            return
        with self._lock:
            self.stats["resident_peak"] = max(
                self.stats["resident_peak"], len(self._resident))
        over = len(self._resident) - self._capacity_blocks
        if over <= 0:
            return

        lookup_state = self._lookup_pinned()
        # `_resident` is coldest-first, so this is already LRU order; a policy
        # ranker may reorder it. Only scan a bounded prefix: the DRAM side
        # learned the hard way that ranking every resident key on the
        # scheduler's hot path stalls the engine (bug #1).
        prefix = list(self._resident)[:max(over * 4, _EVICT_WINDOW)]
        window = [k for k in prefix if not self._pinned(k, lookup_state)]
        if _rank_victims is not None:
            window = list(_rank_victims(window, over))

        freed = 0
        chosen: list = []
        for key in window:
            if freed >= over:
                break
            if self._unlink(key):
                freed += 1
                if _DECLOG_PATH:
                    chosen.append(key)
        if freed < over:
            with self._lock:
                self.stats["evict_short"] += over - freed

        if _DECLOG_PATH:
            global _declog_calls
            _declog_calls += 1
            rec = {"c": _declog_calls, "need": over, "scanned": len(prefix),
                   "pinned": len(prefix) - len(window),
                   "victims": [_hex16(k) for k in chosen]}
            if _declog_calls % 50 == 1:
                rec["window"] = [_hex16(k) for k in window]
            _declog(rec)

    def _unlink(self, key: OffloadKey) -> bool:
        path = self.file_mapper.get_file_name(key)
        try:
            os.remove(path)
        except FileNotFoundError:
            # Already gone (e.g. a failed store). Drop the bookkeeping entry
            # but do not count it as reclaimed space.
            self._resident.pop(key, None)
            return False
        except OSError as exc:
            with self._lock:
                self.stats["unlink_failed"] += 1
            logger.warning("RLKV: could not unlink %s: %s", path, exc)
            return False
        self._resident.pop(key, None)
        with self._lock:
            self.stats["evicted"] += 1
            self.stats["evict_bytes"] += self._block_size
        self._notify(_on_evict, key)
        return True

    @staticmethod
    def _notify(fn, arg, *extra) -> None:
        """Observer dispatch that can never take down the engine.

        These run on the scheduler thread inside get_finished_jobs(); an
        exception here would propagate into vLLM's step loop.
        """
        if fn is None:
            return
        try:
            fn(arg, *extra)
        except Exception:  # noqa: BLE001
            logger.exception("RLKV: tier observer failed; continuing")

    # ---- observability ---------------------------------------------------

    def stats_line(self) -> str:
        with self._lock:
            s = dict(self.stats)
        return (f"RLKV-SSD tier={self.tier_type} "
                f"resident={len(self._resident)}/{self._capacity_blocks} "
                f"pinned={len(self._job_pins)} "
                + " ".join(f"{k}={v}" for k, v in s.items()))
