"""
rlkv_engine_ext.py -- run our tiering policies INSIDE vLLM's EngineCore.

Loaded via `kv_connector_extra_config.spec_module_path` (see the Phase 1
architecture decision in the spec: EngineCore is always a subprocess, so this
import is the only foothold we have inside it).

Two integration points, both of which are supported extension surfaces in
vLLM 0.26.0 rather than reaching into private state:

1. `Scheduler.schedule` is wrapped by queue_inspector, giving PCR-style
   look-ahead over the pending queue.
2. `vllm.v1.kv_offload.cpu.manager._CACHE_POLICIES` is a mutable registry of
   `CachePolicy` implementations (vLLM ships "lru" and "arc"). We register
   "rlkv" and select it with `eviction_policy: "rlkv"` in the connector
   config. `CachePolicy.evict()` is where the policy's ranking is applied.

3. `TieringOffloadingManager.on_schedule_end` is wrapped to issue proactive,
   policy-chosen promotions from SSD into DRAM before its own
   `_flush_pending_promotions()` runs, so prefetches ride the existing
   per-step batching path. This is PCR's technique 3.

SCOPE. `CachePolicy` governs EVICTION only; the tiering manager promotes a
block solely after a request misses on it. That made promotion purely
reactive, so PCR's queue-based prefetching and the Bayesian predictor's
proactive promotion were both inert -- a PCR-vs-LRU comparison measured about
a third of PCR. Hook 3 above closes that gap. Still NOT reproduced: PCR's
technique 2 (layer-wise overlapping of transfer with compute), which is a
transfer-scheduling optimization rather than a policy decision. So these
numbers cover PCR's two policy techniques but remain short of the full
system -- do not present them as a complete PCR reproduction.

Selection is by environment variable so one server command can run any policy:
    RLKV_POLICY=pcr_lookahead_lru|bayesian_reuse|standard_lru|none
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections import OrderedDict

from vllm.v1.kv_offload.tiering.spec import TieringOffloadingSpec

import baselines
import belady_oracle
import bounded_fs_tier
import queue_inspector
from tier_tracker import Tier, TierTracker

logger = logging.getLogger("rlkv.ext")
logger.setLevel(logging.INFO)

MARKER = "RLKV"
DEFAULT_POLICY = os.environ.get("RLKV_POLICY", "standard_lru")

# Block size is uniform for a given model/config; the tracker needs *a* size
# for occupancy accounting and the ratios only matter relative to capacity.
_NOMINAL_BLOCK_BYTES = 1

# -- GPU telemetry ---------------------------------------------------------
# WHY THIS IS LOGGED. Mean TTFT on this box rises ~114ms over the first hour of
# a session and then plateaus -- measured three times, twice at |t|>6. The
# mechanism is not thermal throttling but POWER CAPPING: at 83C the card sits
# at 349.4W against a 350W limit with SM clocks at 1740 of 2100 MHz, because
# silicon leakage rises with temperature so a fixed power budget buys fewer
# MHz. That drift is LARGER than every policy effect this project chases
# (Belady's whole edge is ~98ms), and it is non-linear, so it cannot be
# corrected for after the fact by interpolating between anchor arms.
#
# Recording clocks per stats line turns drift from something INFERRED from
# anchors into something OBSERVED, and makes "was this arm measured at
# equilibrium?" a checkable property of the run rather than an assumption.
_NVML = None


def _gpu_telemetry() -> str:
    """`gpu_temp gpu_sm_mhz gpu_watt`, or `?` markers if NVML is unavailable.

    Called ONLY from the stats daemon thread. An NVML query is ~1ms and the
    scheduler hot-path budget is measured in microseconds, so this must never
    move onto the eviction path.

    Reads device 0. Correct while this project runs single-GPU; revisit if an
    arm is ever scheduled onto GPU 1 or under CUDA_VISIBLE_DEVICES remapping.
    """
    global _NVML
    try:
        if _NVML is None:
            import pynvml
            pynvml.nvmlInit()
            _NVML = (pynvml, pynvml.nvmlDeviceGetHandleByIndex(0))
        nv, h = _NVML
        return (f"gpu_temp={nv.nvmlDeviceGetTemperature(h, 0)} "
                f"gpu_sm_mhz={nv.nvmlDeviceGetClockInfo(h, 1)} "
                f"gpu_watt={nv.nvmlDeviceGetPowerUsage(h) / 1000:.0f}")
    except Exception:  # noqa: BLE001
        # Telemetry must never take down a run; a missing reading is a
        # diagnosis problem, an exception here would be an outage.
        return "gpu_temp=? gpu_sm_mhz=? gpu_watt=?"

# How many of the coldest evictable blocks a policy may rank per evict() call.
# Bounds hot-path cost: without this, ranking was O(all cached blocks) with a
# hex conversion each, ~40k allocations per eviction (see evict()).
# Also a headroom knob -- see the matching constant in bounded_fs_tier, which
# reads the same env var so a sweep moves both tiers together.
_EVICT_WINDOW = int(os.environ.get("RLKV_EVICT_WINDOW", "256"))

# Cap on the key->hex memo. Bounded so a long run cannot grow it without limit.
_KEY_CACHE_MAX = 200_000

# Bound on the "recently evicted from DRAM" set used for regret accounting.
# FIFO-trimmed, so an unbounded run cannot grow it without limit.
_EVICTED_SET_MAX = 200_000

# Seconds between RLKV-STATS emissions. A daemon timer thread does the
# emitting, so nothing about this touches the scheduler hot path.
_STATS_INTERVAL_S = 30.0


class PolicyBackedCachePolicy:
    """
    vLLM `CachePolicy` whose eviction order comes from a `TieringPolicy`.

    Mirrors LRUCachePolicy's data structures exactly (an OrderedDict of
    evictable keys plus a key->BlockStatus map) because those are what the
    surrounding manager assumes; only the *ordering decision* inside evict()
    is ours.
    """

    def __init__(self, cache_capacity: int) -> None:
        self.cache_capacity = cache_capacity
        self.evictable_blocks: "OrderedDict[bytes, None]" = OrderedDict()
        self.blocks: dict[bytes, object] = {}

        self.tracker = TierTracker({Tier.DRAM: max(cache_capacity, 1)})
        name = DEFAULT_POLICY
        self.policy = (None if name == "none"
                       else baselines.make_policy(name, self.tracker))
        self.stats = {"evict_calls": 0, "evicted": 0, "touches": 0,
                      "inserts": 0, "evict_short": 0, "observe_calls": 0,
                      "regret": 0, "reinsert": 0}
        self._key_cache: dict[bytes, str] = {}
        # Keys this policy evicted from DRAM, FIFO-bounded. A later insert() of
        # one is an eviction MISTAKE: the block was wanted again and had to be
        # brought back from SSD (or recomputed). This is the only DRAM-vs-SSD
        # signal visible at the CachePolicy interface -- vLLM's "External prefix
        # cache hit rate" aggregates both tiers, so it is constant across
        # policies by construction and cannot discriminate them.
        self._evicted: "OrderedDict[bytes, None]" = OrderedDict()
        self._lock = threading.Lock()
        logger.warning("%s: cache policy %r active (capacity=%d blocks)",
                       MARKER, name, cache_capacity)
        # The prefetcher is installed on the manager class before any adapter
        # exists, so it cannot be handed a policy at install time.
        PREFETCHER.policy = self.policy
        PREFETCHER.adapter = self
        # A fresh policy has observed no queue yet, so the shared sync gate
        # must not still be holding a version from a previous policy.
        global _queue_sync_version
        _queue_sync_version = -1
        self._install_ssd_hooks()
        self._start_stats_thread()

    # -- SSD tier integration -------------------------------------------
    def _install_ssd_hooks(self) -> None:
        """Give the policy control of SSD eviction, and the tracker sight of it.

        WHY THIS MATTERS. The DRAM tier decides fast-hit vs slow-hit, worth a
        measured 0.003s across all policies. The SSD tier -- once bounded --
        decides hit vs RECOMPUTE, worth up to 162ms/request (sim_tier_bound.py).
        Wiring policies only to DRAM, as Phase 1 did, aims them at the small
        prize. This points them at the large one.
        """
        if self.policy is None:
            # policy=none is the pure-LRU control arm; leave the tier's own LRU
            # in place rather than routing through a no-op.
            bounded_fs_tier.set_victim_ranker(None)
            bounded_fs_tier.set_tier_observer(None, None)
            return

        policy = self.policy

        def rank(candidates, n_needed):
            # Candidates are OffloadKeys (bytes), coldest-first. Policies work
            # in the queue_inspector key space, so strip the group suffix and
            # map back afterwards.
            by_str: dict[str, bytes] = {}
            for key in candidates:
                by_str.setdefault(self._k_cached(key), key)
            ordered = policy.rank_eviction(Tier.SSD, candidates=list(by_str))
            out = [by_str[s] for s in ordered if s in by_str]
            # A policy that drops or dedupes candidates must not shrink the
            # victim pool -- that would silently turn a capacity overshoot into
            # an unfixable one. Anything unranked follows in coldest-first
            # order.
            ranked = set(ordered)
            out.extend(v for s, v in by_str.items() if s not in ranked)
            return out

        def on_ssd_store(keys, req_id=None) -> None:
            for key in keys:
                sk = self._k_cached(key)
                idx, n = self._provenance(sk)
                self.tracker.on_store(sk, Tier.SSD, _NOMINAL_BLOCK_BYTES,
                                      block_idx=idx, req_blocks=n,
                                      req_id=req_id)

        def on_ssd_evict(key) -> None:
            sk = self._k_cached(key)
            policy.on_evicted(sk, Tier.SSD)
            self.tracker.on_evict(sk, Tier.SSD)

        bounded_fs_tier.set_victim_ranker(rank)
        bounded_fs_tier.set_tier_observer(on_ssd_store, on_ssd_evict)
        logger.warning("%s: policy %r now drives SSD eviction", MARKER,
                       getattr(policy, "name", "?"))

    # -- provenance ----------------------------------------------------
    def _provenance(self, sk: str) -> tuple[int | None, int | None]:
        """(block_idx, req_blocks) from the queue inspector, or (None, None).

        NOT `enumerate(store_keys)` -- see `queue_inspector.BlockProvenance`
        for why that is wrong under vLLM's default BLOCK_LEVEL offload policy.
        None leaves TierTracker's defaults in place rather than inventing a
        position, so an unseen block reads as `block_pos` 1.0 (the same value
        `rl_env.extract_features` gives an untracked candidate) instead of a
        plausible-looking lie.
        """
        got = queue_inspector.INSPECTOR.provenance.get(sk)
        if got is None:
            return None, None
        idx, n, _req_id = got
        return idx, n

    # -- key mapping ---------------------------------------------------
    def _k_cached(self, key: bytes) -> str:
        """Memoized _k. touch() converts ~420 keys per request and evict()
        converts a window per call; recomputing hex every time was a
        meaningful slice of the hot-path cost."""
        s = self._key_cache.get(key)
        if s is None:
            s = self._k(key)
            if len(self._key_cache) < _KEY_CACHE_MAX:
                self._key_cache[key] = s
        return s

    @staticmethod
    def _k(key: bytes) -> str:
        """Map an OffloadKey into the SAME key space queue_inspector uses.

        CRITICAL: OffloadKey is `block_hash + group_idx.to_bytes(4)` (see
        vllm.v1.kv_offload.base.make_offload_key), while Request.block_hashes
        are raw BlockHash bytes with no group suffix. Hashing the full
        OffloadKey here made the two spaces disjoint, so PCR's look-ahead set
        never matched a single cached block and PCR silently degenerated into
        plain LRU -- a null result with no visible error. Strip the 4-byte
        group suffix so both sides agree.
        """
        if not isinstance(key, bytes):
            return str(key)
        return (key[:-4] if len(key) > 4 else key).hex()

    # -- CachePolicy interface ----------------------------------------
    def get(self, key):
        return self.blocks.get(key)

    def insert(self, key, block) -> None:
        self.blocks[key] = block
        if getattr(block, "ref_cnt", 0) == 0:
            self.evictable_blocks[key] = None
        self.stats["inserts"] += 1
        if self._evicted.pop(key, "miss") != "miss":
            # We evicted this block and it came back -> the eviction was wrong.
            self.stats["regret"] += 1
        sk = self._k_cached(key)
        idx, n = self._provenance(sk)
        # No req_context on CachePolicy.insert -- vLLM does not pass one. The
        # DRAM store therefore contributes position but not request identity;
        # `touch` and the SSD observer supply the latter, and both fire for
        # every block that matters (a block is touched on every reuse, which
        # is what prev_interval and n_requests are measured over).
        self.tracker.on_store(sk, Tier.DRAM, _NOMINAL_BLOCK_BYTES,
                              block_idx=idx, req_blocks=n)

    def remove(self, key) -> None:
        self.blocks.pop(key, None)
        self.evictable_blocks.pop(key, None)
        self.tracker.on_evict(self._k(key), Tier.DRAM)

    def touch(self, keys, req_context) -> None:
        req_id = getattr(req_context, "req_id", None)
        for key in reversed(list(keys)):
            if key in self.evictable_blocks:
                self.evictable_blocks.move_to_end(key)
            sk = self._k_cached(key)
            self.tracker.lookup(sk, record=True, req_id=req_id)
            if self.policy is not None:
                self.policy.on_hit(sk)
            self.stats["touches"] += 1

    def clear(self) -> None:
        self.evictable_blocks.clear()
        self.blocks.clear()

    def mark_evictable(self, key) -> None:
        self.evictable_blocks[key] = None

    def mark_non_evictable(self, key) -> None:
        self.evictable_blocks.pop(key, None)

    def evict(self, n: int, protected: set):
        """Evict exactly n blocks or return None. MUST be atomic."""
        if n == 0:
            return []
        self.stats["evict_calls"] += 1

        # Authoritative candidate set: evictable, not protected. Ranking
        # anything outside this would propose blocks the engine cannot evict.
        candidates = [k for k in self.evictable_blocks if k not in protected]
        if len(candidates) < n:
            # Atomicity contract: no state changes when we cannot satisfy n.
            self.stats["evict_short"] += 1
            return None

        if self.policy is not None:
            # Rank only a BOUNDED WINDOW of the coldest candidates.
            #
            # This was the real stall. The previous version converted EVERY
            # evictable key to hex and built several 9,362-element dicts/sets
            # per evict() call -- ~40k allocations to choose ~5 victims, on the
            # scheduler's hot path. Every policy failed identically (32/100 ok,
            # 193.6 MB loaded, 1.7% external hit rate) including standard_lru,
            # whose ranking is a no-op reorder -- while policy=none, which
            # skips this block entirely, matched stock exactly (100/100,
            # 4062.7 MB). The cost was the plumbing, not any policy.
            #
            # evictable_blocks is already coldest-first, so the victims can
            # only come from the coldest slice; ranking beyond it is wasted
            # work that cannot change the outcome for any sane policy.
            window = candidates[:max(n * 8, _EVICT_WINDOW)]
            # Refresh look-ahead ONLY when the queue actually changed.
            #
            # evict() runs on the scheduler's hot path. observe_queue()
            # rebuilds a dict over the whole lookahead window -- up to 32
            # queued requests x ~420 blocks each (6.8k tokens / 16 tokens per
            # block) ~= 13k operations. Calling it per eviction starved the
            # scheduler: GPU dropped to 0% util with 44 requests stuck in
            # Deferred and prompt throughput at 0 tok/s, while the same
            # adapter with policy=none ran 100/100 clean. Version-gating makes
            # it once-per-scheduler-step instead of once-per-eviction.
            #
            # Shared with the prefetch pass -- see _sync_policy_queue. Keeping
            # a private gate here meant eviction and prefetch could each hold a
            # different idea of what the queue contained.
            qver, qreqs = queue_inspector.INSPECTOR.current_versioned()
            _sync_policy_queue(self.policy, qver, qreqs)
            # str -> [keys], NOT str -> key. The key space is many-to-one:
            # _k() strips the group suffix, so the same block hash in two KV
            # cache groups yields two distinct OffloadKeys mapping to one
            # string. A str->key dict silently dropped all but one, and the
            # rebuilt order then contained the SAME key n times -- evict()
            # deleted it once and raised KeyError on the repeat, crashing the
            # engine. Qwen2.5-7B has a single group so this never fired in our
            # runs; any multi-group model would have hit it.
            by_str: dict[str, list] = {}
            for k in window:
                by_str.setdefault(self._k_cached(k), []).append(k)
            ranked = self.policy.rank_eviction(
                Tier.DRAM, candidates=list(by_str.keys()))
            ordered: list = []
            seen: set = set()
            for s in ranked:
                for k in by_str.get(s, ()):
                    if k not in seen:
                        seen.add(k)
                        ordered.append(k)
            # Never let a ranking bug drop candidates: append anything the
            # policy failed to return, preserving LRU order, so we can still
            # satisfy n. Window first, then the untouched tail.
            ordered.extend(k for k in window if k not in seen)
            ordered.extend(candidates[len(window):])
        else:
            ordered = candidates

        chosen = ordered[:n]
        out = []
        for key in chosen:
            block = self.blocks[key]
            out.append((key, block))
        for key, _ in out:
            del self.evictable_blocks[key]
            del self.blocks[key]
            sk = self._k_cached(key)
            if self.policy is not None:
                self.policy.on_evicted(sk, Tier.DRAM)
            self.tracker.on_evict(sk, Tier.DRAM)
            self._evicted[key] = None
        while len(self._evicted) > _EVICTED_SET_MAX:
            self._evicted.popitem(last=False)
        self.stats["evicted"] += len(out)
        return out

    # -- instrumentation ------------------------------------------------
    def _start_stats_thread(self) -> None:
        """Emit RLKV-STATS on a wall-clock timer, off the hot path.

        This was originally driven from evict(), which made the sample window
        depend on eviction cadence: a 32-request probe reached the emission
        gate exactly once, very early, and reported q_busy=0.081 measured over
        the run's first 135 scheduler steps while the queue was still filling.
        The counters are cumulative, so an early final sample silently
        understates the whole run. A timer covers the run regardless of what
        eviction is doing, and takes the cost out of evict() entirely.
        """
        def loop() -> None:
            while True:
                time.sleep(_STATS_INTERVAL_S)
                try:
                    self._emit_stats()
                except Exception:  # noqa: BLE001
                    logger.exception("stats emission failed; continuing")

        threading.Thread(target=loop, daemon=True, name="rlkv-stats").start()

    def _emit_stats(self) -> None:
        """One-line snapshot of what the policy actually did.

        Exists because the DRAM/SSD split is invisible from outside the engine:
        vLLM reports a single "External prefix cache hit rate" covering both
        tiers, so an evicted-then-reloaded block still counts as a hit and all
        policies report the same number. `regret_rate` is the discriminating
        metric -- what fraction of this policy's evictions had to be undone.
        """
        s = self.stats
        evicted = s["evicted"] or 1
        # Queue occupancy travels with the policy counters: a queue-aware
        # comparison where q_busy is ~0 is invalid regardless of what the
        # latency numbers say, and separating the two invites reading one
        # without the other.
        q = queue_inspector.INSPECTOR.stats()
        calls = q.schedule_calls or 1
        logger.warning(
            "RLKV-STATS policy=%s resident=%d/%d evictable=%d "
            "evict_calls=%d evicted=%d regret=%d regret_rate=%.3f "
            "inserts=%d touches=%d evict_short=%d "
            "sched_calls=%d q_busy=%.3f q_mean=%.2f q_max=%d "
            "pf_scans=%d pf_qb=%d pf_indram=%d pf_ranked=%d "
            "pf_cands=%d pf_issued=%d pf_full=%d pf_unknown=%d %s %s",
            DEFAULT_POLICY, len(self.blocks), self.cache_capacity,
            len(self.evictable_blocks), s["evict_calls"], s["evicted"],
            s["regret"], s["regret"] / evicted, s["inserts"], s["touches"],
            s["evict_short"],
            q.schedule_calls, q.nonempty_calls / calls, q.waiting_sum / calls,
            q.max_waiting_seen,
            PREFETCHER.stats["scans"], PREFETCHER.stats["qblocks"],
            PREFETCHER.stats["in_dram"], PREFETCHER.stats["ranked"],
            PREFETCHER.stats["candidates"], PREFETCHER.stats["issued"],
            PREFETCHER.stats["full"], PREFETCHER.stats["unknown"],
            # prov_cov is the run-validity check for the learned policy the
            # way q_busy is for PCR: block_pos is our strongest feature, and
            # if coverage is low it is defaulting rather than measuring.
            queue_inspector.INSPECTOR.provenance.stats_line(),
            # Clocks travel with the counters for the same reason q_busy does:
            # an arm measured on a cold card is not comparable to one measured
            # at equilibrium, and separating the two invites reading the
            # latency without the condition it was produced under.
            _gpu_telemetry())

        # SSD tier counters, when the bounded tier is in use. Emitted on the
        # same timer so a run's DRAM and SSD behaviour are always read from the
        # same window -- `evict_short` here is the signal that concurrency has
        # outgrown the configured capacity and pins are blocking eviction.
        for tier in bounded_fs_tier.INSTANCES:
            try:
                logger.warning("%s", tier.stats_line())
            except Exception:  # noqa: BLE001
                logger.exception("ssd stats emission failed; continuing")

        # Oracle trace health. A key-space mismatch between the recording and
        # replay passes does not raise -- it just makes every lookup miss and
        # turns the oracle into LRU. Surfacing coverage on the 30s timer means
        # that shows up in the log almost immediately instead of as another
        # inexplicable null an hour later.
        if belady_oracle.TRACE is not None or belady_oracle.ARRIVALS.recorded:
            try:
                logger.warning("%s", belady_oracle.ARRIVALS.stats_line())
                if belady_oracle.TRACE is not None:
                    logger.warning("%s", belady_oracle.TRACE.stats_line())
                    ok, msg = belady_oracle.check_trace_alignment()
                    if not ok:
                        # A DISTINCT, GREPPABLE MARKER, not just an error line.
                        # A blind oracle does not crash -- it silently ranks by
                        # LRU and produces a result file that looks entirely
                        # normal, which is how this project produced three
                        # nulls before the cause was found. The engine is not
                        # torn down here (that would abort mid-run from a stats
                        # thread); instead the run scripts grep for this marker
                        # and refuse to keep the arm's result.
                        #
                        # Most likely trigger going forward: tensor-parallel
                        # changes the KV sharding, and if block hashes stop
                        # reproducing across the record/replay passes the two
                        # runs land in disjoint key spaces.
                        logger.error("%s-FATAL ORACLE-BLIND %s", MARKER, msg)
            except Exception:  # noqa: BLE001
                logger.exception("oracle stats emission failed; continuing")


# -- Prefetch (PCR technique 3) -----------------------------------------
#
# Promotions issued per scheduler step. Prefetch runs on the same hot path the
# eviction stall taught us to respect, and every promoted block costs PCIe
# bandwidth AND a DRAM slot. In this config DRAM sits pinned full, so each
# prefetch forces an eviction -- the budget is the knob that decides how much
# the speculation is allowed to disturb the cache. Env-tunable so it can be
# swept without editing code.
_PREFETCH_PER_STEP = int(os.environ.get("RLKV_PREFETCH_PER_STEP", "32"))
# How many queued requests to look ahead over. Each carries ~420 block hashes
# at 6.8k tokens, so scanning the whole 32-request window every step is the
# same mistake as ranking all evictable blocks.
_PREFETCH_LOOKAHEAD_REQS = 4
# Cap on residency checks per step. The policy ranks first and we only pay for
# checks on the top candidates, so an expensive filter never runs over the full
# ~1,700-block lookahead window.
_PREFETCH_RANK_LIMIT = 128
# Keys already promoted, so we do not re-issue them. Bounded FIFO.
_PREFETCH_SEEN_MAX = 200_000


class _Prefetcher:
    """Issues policy-chosen promotions from secondary tiers into DRAM.

    WHY THIS IS SEPARATE FROM THE CACHE POLICY. vLLM's `CachePolicy` governs
    eviction only; loads are driven by the tiering manager's lookup path, which
    promotes a block only AFTER a request misses on it. That makes promotion
    purely reactive, so PCR's technique 3 (queue-based prefetching) and the
    Bayesian predictor's proactive promotion were both inert -- the documented
    SCOPE LIMIT at the top of this file. This hooks
    `TieringOffloadingManager.on_schedule_end`, which already flushes deferred
    promotions once per scheduler step, so prefetches ride the existing
    batching path rather than opening a second one.
    """

    def __init__(self) -> None:
        self.policy = None          # set by the adapter once it is constructed
        self.adapter = None         # ditto; used for side-effect-free DRAM checks
        # Per-STAGE counters. A single "candidates" count could not say which
        # filter emptied the set, and the first live run reported
        # pf_cands=0 over 71 scans with no way to tell whether the queue
        # blocks were already in DRAM, absent from SSD, or still pending an
        # async lookup. Each stage is counted separately now.
        self.stats = {"scans": 0, "qblocks": 0, "in_dram": 0, "ranked": 0,
                      "candidates": 0, "issued": 0, "full": 0, "unknown": 0}
        self._seen: "OrderedDict[bytes, None]" = OrderedDict()
        self._queue_version = -1

    @staticmethod
    def _tier_holds(tier, key) -> bool | None:
        """Is `key` resident on this secondary tier? None if unknowable safely.

        MUST NOT call `tier.lookup()`. That path runs through
        `AsyncLookupManager`, which caches its answer in `_lookup_state[key]`
        FOREVER and never re-queries. Prefetch asks about blocks before they
        have been computed and cascaded to SSD, so the honest answer at that
        moment is "absent" -- and that answer then sticks. Worse, the cache is
        shared with the engine: our speculative entries also registered our
        req_id in `_req_keys`, and cleanup is refcounted per request and only
        runs for requests registered via `on_new_request`, which a speculative
        prefetch never is. So the poisoned entries leaked for the whole run and
        the ENGINE's own later lookups for those keys would return the stale
        miss and skip a promotion they should have made. A live probe showed
        the symptom: 5,908 distinct keys asked, 0 hits, 70 scans, 0 prefetches.

        `os.path.exists` on the mapped path is the exact predicate vLLM's own
        worker uses (`FileSystemTierManager.batch_lookup`), with no shared
        state. `store_block` writes to a temp file and atomically replaces, so
        the path never exists for a half-written block.
        """
        mapper = getattr(tier, "file_mapper", None)
        if mapper is None:
            return None     # non-filesystem tier: no safe check available
        try:
            return os.path.exists(mapper.get_file_name(key))
        except Exception:   # noqa: BLE001
            return None

    def install(self) -> bool:
        from vllm.v1.kv_offload.tiering.manager import TieringOffloadingManager

        if getattr(TieringOffloadingManager, "_rlkv_prefetch_hooked", False):
            return False
        original = TieringOffloadingManager.on_schedule_end
        prefetcher = self

        def on_schedule_end_with_prefetch(mgr_self, context):
            try:
                prefetcher._maybe_prefetch(mgr_self)
            except Exception:  # noqa: BLE001
                # Instrumentation and speculation must never take down the
                # engine; a failed prefetch is a lost opportunity, not a bug
                # the request path should feel.
                logger.exception("prefetch pass failed; continuing")
            # Original runs AFTER, so anything queued above is flushed by its
            # own _flush_pending_promotions() in the same step.
            return original(mgr_self, context)

        TieringOffloadingManager.on_schedule_end = on_schedule_end_with_prefetch
        TieringOffloadingManager._rlkv_prefetch_hooked = True
        logger.warning("%s: prefetch hook installed on "
                       "TieringOffloadingManager.on_schedule_end", MARKER)
        return True

    def _maybe_prefetch(self, mgr) -> None:
        policy = self.policy
        if policy is None:
            return
        qver, qreqs = queue_inspector.INSPECTOR.current_versioned()
        if not qreqs or qver == self._queue_version:
            # Nothing queued, or the queue has not changed since the last scan.
            return
        self._queue_version = qver
        self.stats["scans"] += 1
        # Rank against THIS queue, not whatever eviction last happened to see.
        _sync_policy_queue(policy, qver, qreqs)

        from vllm.v1.kv_offload.base import ReqContext

        # 1. Collect queue blocks not already in DRAM and not yet promoted.
        #    str -> (key, req_id); str is the policy's key space.
        #
        # DRAM residency is read straight off the adapter's own block map. It
        # IS the primary tier's cache policy, so `key in blocks` is exact --
        # and unlike `primary_tier.lookup()` it mutates nothing (that path
        # updates the store-threshold `counts` tracker). Blocks with a write in
        # flight are in `blocks` too, and skipping them is correct.
        in_dram = getattr(self.adapter, "blocks", None)
        if in_dram is None:
            return
        cands: dict[str, tuple[bytes, str]] = {}
        for req in qreqs[:_PREFETCH_LOOKAHEAD_REQS]:
            for bh in req.block_hashes:
                try:
                    raw = bytes.fromhex(bh)
                except ValueError:
                    continue
                key = raw + (0).to_bytes(4, "big", signed=False)
                if key in self._seen:
                    continue
                self.stats["qblocks"] += 1
                if key in in_dram:
                    self.stats["in_dram"] += 1
                    continue
                cands.setdefault(bh, (key, req.req_id))
        if not cands:
            return

        # One-shot key-space diagnostic. pf_indram=0 over 10,128 lookups is
        # either a key mismatch or a genuinely cold cache, and the counters
        # alone cannot tell those apart -- so print the actual bytes once
        # rather than infer. MUST come after the empty-cands guard: reading a
        # sample from an empty dict raises StopIteration, which the hook's
        # except-clause swallows, so a broken diagnostic would look like a
        # working one.
        if self.stats["scans"] <= 3:
            sample_ours = next(iter(cands.values()))[0]
            sample_dram = next(iter(in_dram), b"")
            logger.warning(
                "%s: PF-KEYDIAG scan=%d dram_blocks=%d cands=%d "
                "ours=%s(len=%d) dram=%s(len=%d) intersect=%d",
                MARKER, self.stats["scans"], len(in_dram), len(cands),
                sample_ours.hex(), len(sample_ours),
                bytes(sample_dram).hex(), len(sample_dram),
                len({k for k, _ in cands.values()} & set(in_dram)))

        # 2. RANK FIRST, then check residency. The policy scores on queue
        #    position / predicted reuse, neither of which needs to know where a
        #    block lives, so ranking is free of I/O. Only the top candidates
        #    are then checked against the tier, which bounds the syscalls to
        #    _PREFETCH_RANK_LIMIT instead of the full ~1,700-block window.
        #    StandardLRU returns nothing here -- declining to prefetch is its
        #    defining contrast against PCR, and it costs it zero checks.
        ranked = policy.rank_prefetch(list(cands), _PREFETCH_RANK_LIMIT)
        self.stats["ranked"] += len(ranked)

        issued = 0
        for bh in ranked:
            if issued >= _PREFETCH_PER_STEP:
                break
            entry = cands.get(bh)
            if entry is None:
                continue
            key, req_id = entry
            tier = None
            for t in mgr.secondary_tiers:
                held = self._tier_holds(t, key)
                if held is None:
                    self.stats["unknown"] += 1
                    continue
                if held:
                    tier = t
                    break
            if tier is None:
                # Not on any tier we can check. NOT marked seen: the block may
                # be written later in the run and become prefetchable then.
                continue
            self.stats["candidates"] += 1
            self._seen[key] = None
            if not mgr._initiate_promotion(tier, key, ReqContext(req_id=req_id)):
                # Primary tier full -- stop, do not thrash. Evicting a live
                # block to make room for a speculative one is a bad trade.
                self.stats["full"] += 1
                break
            self.stats["issued"] += 1
            issued += 1
        while len(self._seen) > _PREFETCH_SEEN_MAX:
            self._seen.popitem(last=False)


PREFETCHER = _Prefetcher()


# Last queue version pushed into the policy. Module-level because eviction and
# prefetch are separate objects sharing one policy, and the refresh must happen
# at most once per scheduler step no matter which of them gets there first.
_queue_sync_version = -1


def _sync_policy_queue(policy, qver: int, qreqs) -> None:
    """Refresh the policy's look-ahead view, at most once per scheduler step.

    `observe_queue` OVERWRITES the policy's needed-set, so whoever calls it
    last wins. That is why this must be shared: it used to be called only from
    `evict()`, and eviction fires when DRAM needs space, which is uncorrelated
    with the queue being non-empty. With q_busy=0.054 nearly every evict() saw
    an empty queue, wrote an empty needed-set, and left PCR's look-ahead blind
    -- prefetch then ranked 0 of 5,064 candidates.

    Cost is why it is version-gated rather than called freely: the pass is
    O(queued requests x blocks per request) ~= 13k operations, and calling it
    per eviction (not per step) is what starved the scheduler in Phase 1.
    """
    global _queue_sync_version
    if policy is None or qver == _queue_sync_version:
        return
    _queue_sync_version = qver
    policy.observe_queue(qreqs)


def _register_cache_policy() -> None:
    from vllm.v1.kv_offload.cpu import manager as cpu_manager

    registry = getattr(cpu_manager, "_CACHE_POLICIES", None)
    if registry is None:
        logger.error("%s: _CACHE_POLICIES registry not found -- vLLM internals "
                     "changed; policy injection is INACTIVE", MARKER)
        return
    if "rlkv" not in registry:
        registry["rlkv"] = PolicyBackedCachePolicy
        logger.warning("%s: registered cache policy 'rlkv' (policy=%r)",
                       MARKER, DEFAULT_POLICY)


def _register_bounded_tier() -> None:
    """Register the capacity-bounded filesystem tier as type 'rlkv_fs'.

    vLLM's stock 'fs' tier is unbounded, which makes DRAM eviction cost a
    slower hit instead of a recompute and collapses the difference between
    every policy (see bounded_fs_tier.py for the full argument). Selected via
    `"secondary_tiers":[{"type":"rlkv_fs","capacity_bytes":N,...}]`.
    """
    from vllm.v1.kv_offload.tiering.factory import SecondaryTierFactory

    # register_tier raises on a duplicate, and this module can be imported
    # more than once in a process.
    if "rlkv_fs" in getattr(SecondaryTierFactory, "_registry", {}):
        return
    SecondaryTierFactory.register_tier(
        "rlkv_fs", "bounded_fs_tier", "BoundedFileSystemTierManager")
    logger.warning("%s: registered secondary tier type 'rlkv_fs'", MARKER)


def _install_prepare_store_guard() -> None:
    """Stop CPU-pool exhaustion from killing the engine (vLLM 0.26 bug).

    Under sustained pool pressure the scheduler's "cannot store chunks" path
    calls _maybe_cleanup_finished_req(), which can drop a request from
    TieringOffloadingManager._req_state while later store batches for the SAME
    request are still being built; the next prepare_store then hits a bare
    `self._req_state[req_context.req_id]` (tiering/manager.py:542,546),
    KeyErrors, and takes down the engine (observed: Llama-2 TP=2 smoke4,
    KeyError 'cmpl-...' at 85% with kv_offload_cpu_cache_usage_perc=1.0).

    Declining the store is safe and already a supported outcome: the caller
    (kv_connector/v1/offloading/scheduler.py:1006) treats a None return as an
    allocation failure and skips the chunk. Worst case is a future cache miss,
    never corruption. Only KeyError is caught -- anything else should still
    crash loudly.

    Installed at class level before any manager instance exists, which also
    covers the `self.prepare_write = self.prepare_store` alias the manager
    binds at construction time (tiering/manager.py:109).
    """
    from vllm.v1.kv_offload.tiering.manager import TieringOffloadingManager

    if getattr(TieringOffloadingManager, "_rlkv_store_guarded", False):
        return
    original = TieringOffloadingManager.prepare_store
    hits = {"n": 0}

    def prepare_store_guarded(mgr_self, keys, req_context):
        try:
            return original(mgr_self, keys, req_context)
        except KeyError:
            hits["n"] += 1
            if hits["n"] == 1 or hits["n"] % 100 == 0:
                logger.exception(
                    "%s: prepare_store KeyError for req %r (occurrence #%d); "
                    "declining store instead of crashing", MARKER,
                    getattr(req_context, "req_id", "?"), hits["n"])
            return None

    TieringOffloadingManager.prepare_store = prepare_store_guarded
    TieringOffloadingManager._rlkv_store_guarded = True
    logger.warning("%s: prepare_store guard installed on "
                   "TieringOffloadingManager", MARKER)


def _install_transfer_stuck_guard(stuck_s: float | None = None) -> None:
    """GUARD #4: requests deferring on stuck transfer jobs (the 600s stalls).

    MECHANISM (traced 2026-08-21). `get_num_new_matched_tokens` returns
    (None, False) while `req_status.transfer_jobs` is nonempty ("delaying
    request ... in-flight transfers", scheduler.py:746). When a store job's
    completion never arrives from the worker side, the owning request defers
    on EVERY scheduler pass -- engine idles at Running:0/Deferred:8 -- until
    the client's 600s timeout reaps it. In a 1-worker schedule segment that
    is a 10-minute whole-run stall; trough_fx accumulated 267min of such
    stalls vs 67min for its baseline, and the resulting traversal divergence
    is what contaminated per-index pairing in both directions.

    THE GUARD. Track how long each request has been deferring on the same
    job set. Past RLKV_TRANSFER_STUCK_S (default 60s -- store jobs normally
    complete in seconds; the 60s lookup-guard avalanche does not apply here
    because clearing affects only the stuck request's own jobs), force-release:
    drop the job ids from transfer_jobs (recorded in _rlkv_cleared_jobs) and
    re-invoke the original so the request proceeds -- semantically "the store
    is declined", same family as guard #1.

    COMPLETION-SIDE TOLERANCE. If a cleared job later completes,
    update_connector_output would KeyError (transfer_jobs.remove) or hit a
    deleted req_status. The wrapper pre-handles cleared jobs: bookkeeping-only
    removal (_remove_pending_job + del _jobs + drop from meta.completed_jobs),
    never manager.complete_store -- a store stuck >60s is treated as lost.
    """
    try:
        from vllm.distributed.kv_transfer.kv_connector.v1.offloading.scheduler \
            import OffloadingConnectorScheduler as Sched
    except Exception:  # noqa: BLE001
        logger.warning("RLKV: transfer-stuck guard NOT installed")
        return
    if getattr(Sched, "_rlkv_transfer_guarded", False):
        return
    import time as _t
    T = stuck_s if stuck_s is not None else float(
        os.environ.get("RLKV_TRANSFER_STUCK_S", "60"))
    orig_get = Sched.get_num_new_matched_tokens
    orig_upd = Sched.update_connector_output
    state: dict = {"first": {}, "n": 0}

    def get_guarded(self, request, num_computed_tokens):
        res = orig_get(self, request, num_computed_tokens)
        rid = request.request_id
        rs = self._req_status.get(rid)
        # GUARD #4b: the second deferral branch (scheduler.py:690) -- requests
        # whose hit chunks sit in _chunks_being_loaded. A stuck LOAD job never
        # removes its keys, so VICTIM requests (not the job's owner) defer to
        # the 600s client timeout; belady_live showed 3x601s stalls with
        # guard#4 active. Age the chunk set: any key continuously in-flight
        # for >T is purged (difference_update tolerates late completions).
        if res[0] is None:
            cbl = getattr(self, "_chunks_being_loaded", None)
            if cbl:
                import time as _tt
                now2 = _tt.monotonic()
                snap = state.get("chunks_snap")
                if snap is None:
                    state["chunks_snap"] = (now2, frozenset(cbl))
                elif now2 - snap[0] > T:
                    stale = snap[1] & set(cbl)
                    if stale:
                        cbl.difference_update(stale)
                        state["n4b"] = state.get("n4b", 0) + 1
                        logger.warning(
                            "RLKV: chunk-load-stuck guard #%d purged %d key(s) "
                            "in-flight >%.0fs from _chunks_being_loaded",
                            state["n4b"], len(stale), now2 - snap[0])
                    state["chunks_snap"] = (now2, frozenset(cbl))
            else:
                state["chunks_snap"] = None
        deferring = (res[0] is None and rs is not None and rs.transfer_jobs)
        if not deferring:
            state["first"].pop(rid, None)
            return res
        now = _t.monotonic()
        t0 = state["first"].setdefault(rid, now)
        if now - t0 < T:
            return res
        # stuck: force-release and retry once
        jobs = set(rs.transfer_jobs)
        cleared = getattr(self, "_rlkv_cleared_jobs", None)
        if cleared is None:
            cleared = self._rlkv_cleared_jobs = set()
        cleared.update(jobs)
        rs.transfer_jobs.clear()
        state["first"].pop(rid, None)
        state["n"] += 1
        if state["n"] == 1 or state["n"] % 10 == 0:
            logger.warning(
                "RLKV: transfer-stuck guard #%d released req %s from %d job(s) "
                "stuck %.0fs -- store treated as lost, request proceeds",
                state["n"], rid, len(jobs), now - t0)
        return orig_get(self, request, num_computed_tokens)

    def upd_guarded(self, connector_output):
        cleared = getattr(self, "_rlkv_cleared_jobs", None)
        if cleared:
            meta = getattr(connector_output, "kv_connector_worker_meta", None)
            cj = getattr(meta, "completed_jobs", None)
            if isinstance(cj, dict):
                for jid in [j for j in list(cj) if j in cleared]:
                    js = self._jobs.get(jid)
                    if js is not None:
                        js.pending_count -= cj[jid]
                        if js.pending_count <= 0:
                            if self._block_id_to_pending_jobs:
                                self._remove_pending_job(
                                    jid, js.sliding_window_block_ids)
                                self._remove_pending_job(
                                    jid, js.non_sliding_window_block_ids)
                            del self._jobs[jid]
                            cleared.discard(jid)
                    # consumed by the guard either way: the original must not
                    # see a completion for a job its req no longer tracks.
                    del cj[jid]
        return orig_upd(self, connector_output)

    Sched.get_num_new_matched_tokens = get_guarded
    Sched.update_connector_output = upd_guarded
    Sched._rlkv_transfer_guarded = True
    logger.warning("RLKV: transfer-stuck guard ACTIVE (threshold %.0fs)", T)


def _install_storable_chunks_clamp() -> None:
    """ROOT-CAUSE FIX for the vLLM 0.26 _build_store_jobs assertion.

    MECHANISM (traced 2026-08-19). `_build_store_jobs` asserts

        len(offload_keys) == len(offload_block_ids)

    where offload_keys has (num_chunks - start) entries and offload_block_ids
    slices block_ids every blocks_per_chunk. The assert therefore requires
    block_ids to hold at least num_chunks * blocks_per_chunk entries.

    But `storable_chunks()` derives num_chunks from the TOKEN COUNT alone --
    `num_offloadable_tokens // tokens_per_chunk` -- and never consults
    block_ids. Meanwhile `get_num_new_matched_tokens()` CLEARS block_ids on
    every scheduler evaluation of the request (scheduler.py:744), including
    the repeated re-queries that happen whenever a lookup returns "needs more
    time". Token count and next_stored_chunk_idx are not reset. So after a
    clear, num_chunks still implies N chunks while block_ids is empty or only
    partially refilled -> the slice is short -> assert.

    That also explains the policy correlation we measured: arms that warm into
    a busy engine create more concurrent requests, hence more deferred
    lookups, hence more re-queries and more clears. Assertions per run:
    4a_none 90, trough 117, clairv2 196 -- i.e. the defect fires DIFFERENTIALLY
    by policy, which biases the very comparisons the project rests on.

    THE FIX. Clamp num_chunks to the chunks whose blocks are actually present:
    storing must wait for block_ids to catch up. This is correct, not merely
    defensive -- a chunk whose blocks are absent has nothing to store, and
    because next_stored_chunk_idx does not advance past it, it is reconsidered
    on a later step once block_ids is repopulated. Alignment is preserved for
    the same reason: we only ever read indices that exist.

    Non-destructive, unlike the quarantine guard below (which deletes request
    state or zeroes max_offload_tokens, and whose repeated firings degrade the
    connector's bookkeeping until the engine stops scheduling -- the wedge that
    killed s2_none on 2026-08-17 and clairv2 on 2026-08-19).
    """
    try:
        from vllm.distributed.kv_transfer.kv_connector.v1.offloading.scheduler \
            import RequestOffloadState
    except Exception:  # noqa: BLE001
        logger.warning("RLKV: storable_chunks clamp not installed (import failed)")
        return
    if getattr(RequestOffloadState, "_rlkv_chunks_clamped", False):
        return
    original = RequestOffloadState.storable_chunks
    counter = {"n": 0}

    def storable_chunks_clamped(self, group_config, num_offloadable_tokens):
        n = original(self, group_config, num_offloadable_tokens)
        try:
            bpc = self.config.blocks_per_chunk
            if not bpc:
                return n
            # Conservative across groups: a chunk is storable only if EVERY
            # group has its blocks. Exact for single-group configs.
            avail = min(len(gs.block_ids) // bpc for gs in self.group_states)
        except Exception:  # noqa: BLE001 -- never break the hot path
            return n
        if avail < n:
            counter["n"] += 1
            if counter["n"] == 1 or counter["n"] % 500 == 0:
                logger.warning(
                    "RLKV: storable_chunks clamped %d -> %d (block_ids lag; "
                    "firing #%d) -- chunk deferred, not dropped",
                    n, avail, counter["n"])
            return avail
        return n

    RequestOffloadState.storable_chunks = storable_chunks_clamped
    RequestOffloadState._rlkv_chunks_clamped = True
    logger.warning("RLKV: storable_chunks clamp ACTIVE (root-cause fix for the "
                   "_build_store_jobs assertion)")


def _install_prefill_cost_hooks() -> None:
    """T26 (08-30): feed the tier the two quantities the cost-reward learner needs, from the scheduler side
    of the connector (same process): each request's prompt length at its first lookup
    (bounded_fs_tier.record_request) and its prefill wall time once the prompt is fully computed
    (bounded_fs_tier.record_prefill). Installed for RLKV_FETCH_GATE_MODE=cost, =wait (T30) and =mtds (T41); inert otherwise."""
    # T55 (09-10): the PRICED admitter needs the same prefill measurement, and it deliberately carries NO gate
    # mode -- its whole point is to price the store decision with the fetch rule absent. Without this clause the
    # recorder stayed inert, `_wait_prefill_s_per_token` stayed None, and 3,726 of 3,726 decisions took the
    # cold-start branch: the arm admitted everything by default and called it a price. That is the SAME shape as
    # T62 on 09-09, where removing the wait rule removed the LMCache hook that implements admission, and it is
    # the second time a treatment has been silently disarmed by depending on another treatment's switch.
    # RLKV_MEASURE_PREFILL=1 installs the recorder WITHOUT any rule using it, so a pair can carry the identical
    # hook on both arms and differ only in whether the measurement is CONSULTED. Installing it on the treatment
    # alone would wrap two scheduler-side calls on one arm and not the other -- a code-path difference between two
    # arms whose TTFT is about to be compared, which is the confound T62's inert 1 TB cap exists to avoid.
    _priced = str(os.environ.get("RLKV_STORE_ADMIT_PRICE", "")).strip() in ("1", "true", "True")
    _measure = str(os.environ.get("RLKV_MEASURE_PREFILL", "")).strip() in ("1", "true", "True")
    if (os.environ.get("RLKV_FETCH_GATE_MODE") not in ("cost", "wait", "mtds", "ttft")
            and not _priced and not _measure):   # T30/T41 (09-04): the zero-constant rule and the MTDS comparison arm need the same two quantities
        return
    from vllm.distributed.kv_transfer.kv_connector.v1.offloading.scheduler \
        import OffloadingConnectorScheduler as Sched
    if getattr(Sched, "_rlkv_prefill_cost_hooked", False):
        return
    import bounded_fs_tier as _bft
    import time as _t
    orig_get = Sched.get_num_new_matched_tokens
    orig_meta = Sched.build_connector_meta
    st: dict = {"t0": {}, "done": set(), "last_t": None, "last_prefill_tokens": 0}
    # T30/T41 STEP-LEVEL ESTIMATE (09-04 19:50). The per-request wall-time estimate below (first scheduling -> prompt
    # complete, divided by the tokens it computed) is inflated by batch sharing and by tier hits: on T30's Qwen arm it
    # drifted from 208 to 3,065 us/token as the tier warmed, which biases the wait rule toward fetching. For the wait and
    # mtds modes the recompute cost is measured per scheduler STEP instead: the interval between consecutive steps divided
    # by the prefill tokens the previous step scheduled -- the GPU's prefill throughput, free of queueing and hits.
    # Samples reach the tier through the same PREFILL_DONE deque as (rid="step", step_s, prefill_tokens).
    step_mode = os.environ.get("RLKV_FETCH_GATE_MODE") in ("wait", "mtds") or (
        os.environ.get("RLKV_FETCH_GATE_MODE") == "ttft" and os.environ.get("RLKV_TTFT_FLOOR", "") == "wait")   # T24: the hybrid's floor
    STEP_MIN_TOKENS, STEP_MAX_S = 64, 5.0
    TOKENS_PER_BLOCK = int(os.environ.get("RLKV_TOKENS_PER_BLOCK", "16"))

    def get_hooked(self, request, num_computed_tokens):
        try:
            _bft.record_request(request.request_id, getattr(request, "num_prompt_tokens", 0))
        except Exception:  # noqa: BLE001
            pass
        return orig_get(self, request, num_computed_tokens)

    def meta_hooked(self, scheduler_output):
        if step_mode:
            try:
                now = _t.monotonic()
                last_t, last_tok = st["last_t"], st["last_prefill_tokens"]
                if last_t is not None and last_tok >= STEP_MIN_TOKENS and 0.0 < now - last_t <= STEP_MAX_S:
                    _bft.record_prefill("step", now - last_t, last_tok)
                pre = 0; remaining = 0
                for rid, n in scheduler_output.num_scheduled_tokens.items():
                    rs = self._req_status.get(rid); req = getattr(rs, "req", None)
                    if req is None:
                        continue
                    npt = int(getattr(req, "num_prompt_tokens", 0) or 0)
                    comp = int(req.num_computed_tokens)
                    if npt and comp < npt:
                        pre += int(n); remaining += max(0, npt - comp - int(n))
                st["last_t"], st["last_prefill_tokens"] = now, pre
                # GPU BACKLOG (09-04 23:10): prompt tokens still to be prefilled = running requests' remaining prefill + the
                # waiting queue's prompts (queue_inspector's per-step snapshot: block hashes x tokens per block, scaled up
                # when the snapshot is truncated to its look-ahead). Feeds the wait rule's GPU-queue term.
                try:
                    snap = queue_inspector.INSPECTOR.snapshot
                    reqs = getattr(snap, "requests", ()) or ()
                    waiting_tokens = sum(len(getattr(q, "block_hashes", ())) for q in reqs) * TOKENS_PER_BLOCK
                    n_wait = int(getattr(snap, "n_waiting", 0) or 0)
                    if n_wait > len(reqs) > 0:
                        waiting_tokens = int(waiting_tokens * n_wait / len(reqs))
                except Exception:  # noqa: BLE001
                    waiting_tokens = 0
                _bft.record_backlog(remaining + waiting_tokens)
            except Exception:  # noqa: BLE001
                pass
            return orig_meta(self, scheduler_output)
        try:
            now = _t.monotonic()
            for rid in list(scheduler_output.num_scheduled_tokens):
                rs = self._req_status.get(rid)
                req = getattr(rs, "req", None)
                if req is None or rid in st["done"]:
                    continue
                if rid not in st["t0"]:
                    # 09-02 (T38): a request whose prompt is ALREADY fully computed the first time
                    # we see it never prefilled anything here -- with prefix caching on and a
                    # high-locality workload that is common. The old code still stamped t0 and then,
                    # one scheduler step later, recorded `now - t0` (ONE step, 3-5 ms) as the prefill
                    # wall time with computed clamped to max(1, 0) = 1 token. share then evaluates to
                    # min(1.0, keys*tpb/1) = 1.0, so the recompute reward became a flat ~3 ms
                    # regardless of request size -- which is exactly what T26 banked
                    # (cost_last_recompute_ms 3..5 against fetches of 1097..6684). The learner
                    # concluded deferring was free, deferred 1528 vs 1137, and lost 208 ms.
                    # There is no prefill to measure here: record nothing.
                    npt0 = int(getattr(req, "num_prompt_tokens", 0) or 0)
                    c_now = int(req.num_computed_tokens)
                    if npt0 and c_now >= npt0:
                        st["done"].add(rid)
                        continue
                    st["t0"][rid] = (now, c_now)
                    continue
                npt = int(getattr(req, "num_prompt_tokens", 0) or 0)
                if npt and int(req.num_computed_tokens) >= npt:
                    t0, c0 = st["t0"].pop(rid)
                    st["done"].add(rid)
                    _bft.record_prefill(rid, now - t0, max(1, npt - c0))
            for rid in (scheduler_output.finished_req_ids or ()):
                st["t0"].pop(rid, None); st["done"].discard(rid)
            if len(st["done"]) > 8192:
                st["done"] = set(list(st["done"])[-2048:])
        except Exception:  # noqa: BLE001
            pass
        return orig_meta(self, scheduler_output)

    Sched.get_num_new_matched_tokens = get_hooked
    Sched.build_connector_meta = meta_hooked
    Sched._rlkv_prefill_cost_hooked = True
    logger.warning("%s: prefill-cost hooks installed (T26 cost-reward learner)", MARKER)


def _install_store_jobs_guard() -> None:
    """Quarantine per-request store-state corruption instead of dying.

    Second head of the same vLLM 0.26 bug family as the prepare_store
    KeyError: under store backpressure, a FINISHED request's connector-side
    accounting can desync -- _build_store_jobs computes chunk count from the
    request's final num_tokens while group_state.block_ids lags a step, and
    the bare `assert len(offload_keys) == len(offload_block_ids)`
    (offloading/scheduler.py:975) kills the engine (observed: bbL_nowarm
    leg 0, AssertionError at 11:02:30 after 12 min of survived exhaustion).

    Recovery: re-run the exact length computation per request without side
    effects, then for each corrupt request either delete its state (finished,
    no in-flight jobs -- the normal cleanup outcome) or set
    max_offload_tokens=0 (still active: _calc_num_offloadable_tokens then
    yields 0 and every store pass skips it; the request keeps decoding and
    is cleaned by the usual finished path). Retry once; if the culprit can't
    be identified, drop only this step's stores. A lost store is a future
    cache miss, never corruption.
    """
    from vllm.distributed.kv_transfer.kv_connector.v1.offloading.scheduler \
        import OffloadingConnectorScheduler

    if getattr(OffloadingConnectorScheduler, "_rlkv_store_jobs_guarded", False):
        return
    original = OffloadingConnectorScheduler._build_store_jobs

    def _store_state_consistent(sched, scheduler_output, req_id) -> bool:
        req_status = sched._req_status.get(req_id)
        if req_status is None:
            return True
        req = req_status.req
        if req.is_finished():
            num_tokens = req.num_tokens
        else:
            scheduled = scheduler_output.num_scheduled_tokens.get(req_id)
            if scheduled is None:
                return True
            num_tokens = req.num_computed_tokens + scheduled
        num_offloadable = sched._calc_num_offloadable_tokens(
            req_status, num_tokens)
        bpc = sched.config.blocks_per_chunk
        for group_config, group_state in zip(
                sched.config.kv_group_configs, req_status.group_states):
            num_chunks = req_status.storable_chunks(
                group_config, num_offloadable)
            start = group_state.next_stored_chunk_idx
            if num_chunks <= start:
                continue
            n_keys = len(group_state.offload_keys[start:num_chunks])
            n_bids = len(group_state.block_ids[
                start * bpc + bpc - 1:num_chunks * bpc:bpc])
            if n_keys != n_bids:
                return False
        return True

    def build_store_jobs_guarded(sched, scheduler_output):
        try:
            return original(sched, scheduler_output)
        except (AssertionError, KeyError, IndexError):
            from itertools import chain
            candidates = set(chain(
                scheduler_output.num_scheduled_tokens,
                scheduler_output.finished_req_ids or ()))
            bad = [r for r in candidates
                   if not _store_state_consistent(sched, scheduler_output, r)]
            for rid in bad:
                rs = sched._req_status.get(rid)
                if rs is None:
                    continue
                if rs.req.is_finished() and not rs.transfer_jobs:
                    del sched._req_status[rid]
                    action = "deleted finished req state"
                else:
                    rs.max_offload_tokens = 0
                    action = "disabled further offload"
                logger.exception(
                    "%s: store-state corruption for req %r; %s and retrying",
                    MARKER, rid, action)
            if not bad:
                logger.exception(
                    "%s: store-jobs failure with no identifiable culprit; "
                    "dropping this step's stores", MARKER)
                return {}
            try:
                return original(sched, scheduler_output)
            except Exception:  # noqa: BLE001
                logger.exception(
                    "%s: store-jobs retry failed after quarantine; dropping "
                    "this step's stores", MARKER)
                return {}

    OffloadingConnectorScheduler._build_store_jobs = build_store_jobs_guarded
    OffloadingConnectorScheduler._rlkv_store_jobs_guarded = True
    logger.warning("%s: store-jobs guard installed on "
                   "OffloadingConnectorScheduler", MARKER)


def _install_thread_dump_handler() -> None:
    """Root-cause instrument: `kill -USR1 <pid>` dumps ALL thread stacks.

    The deferral wedge of 2026-08-16 could not be attributed to its final
    micro-cause (dead lookup thread vs dropped result batch) because
    inspecting a live engine's threads needed sudo py-spy at 1 AM. stdlib
    faulthandler removes that dependency: registered here in every engine
    process (EngineCore + workers construct the spec independently), a
    plain same-user SIGUSR1 writes every thread's stack to stderr -- i.e.
    into the serve log -- without disturbing the process. Observational
    only; no behavior change.
    """
    try:
        import faulthandler
        import signal
        faulthandler.register(signal.SIGUSR1, all_threads=True)
        logger.warning("%s: SIGUSR1 thread-dump handler installed "
                       "(kill -USR1 %d dumps all stacks to the serve log)",
                       MARKER, os.getpid())
    except Exception:  # noqa: BLE001 -- diagnostics must never block startup
        logger.exception("%s: thread-dump handler install failed; continuing",
                         MARKER)


def _install_lookup_timeout_guard(timeout_s: float = 180.0) -> None:
    # 180s, not 60: with in-memory lookups the only >60s pends are batches
    # spanning the schedule's idle gaps (flush/drain cadence follows engine
    # steps; pauses stall it) -- the memfix smoke showed 11.7k false-MISS
    # firings at 60s with the tier fully healthy. 180s clears every idle
    # stretch while still catching a real wedge in minutes.
    """Guard #3: resolve wedged async tier-lookups as MISS after a timeout.

    Observed 2026-08-16 ~00:15 (4A arm 1, 82%): six requests parked in
    vllm's 'deferred' admission state forever -- their AsyncLookupManager
    LookupState.result stayed None, so the scheduler re-deferred them every
    step while the engine sat idle (Running: 0, Waiting: 6, GPU KV 0.0%).
    The lookup worker thread runs batch_lookup() with no exception fence in
    sight and no log on death; after ~160 store-corruption quarantines and
    ~700k tier evictions, results stopped arriving. Whatever the micro-cause
    (dead worker thread or dropped result batch), the failure is 'pending
    forever', and the safe resolution is the same: after timeout_s, treat
    the block as a MISS. Cost is a recompute -- lossless, like guards 1-2.

    The timeout counter separates the two worlds after the fact: a handful
    of firings = rescued stragglers; an avalanche = the lookup thread died
    and that arm's tier-hit behavior is degraded (flag for review).
    """
    from vllm.v1.kv_offload.tiering.async_lookup import AsyncLookupManager

    if getattr(AsyncLookupManager, "_rlkv_lookup_guarded", False):
        return
    original = AsyncLookupManager.lookup

    def lookup_guarded(mgr, key, req_context):
        res = original(mgr, key, req_context)
        pend = getattr(mgr, "_rlkv_pending_since", None)
        if res is not None:
            if pend:
                pend.pop(key, None)
            return res
        if pend is None:
            pend = {}
            mgr._rlkv_pending_since = pend
        now = time.monotonic()
        first = pend.setdefault(key, now)
        if now - first <= timeout_s:
            return None
        # Timed out: force-resolve the shared state so every requester of
        # this key sees a consistent MISS from here on.
        state = mgr._lookup_state.get(key)
        if state is not None:
            state.result = False
        pend.pop(key, None)
        n = getattr(mgr, "_rlkv_lookup_timeouts", 0) + 1
        mgr._rlkv_lookup_timeouts = n
        if n == 1 or n % 50 == 0:
            logger.warning(
                "%s: async-lookup timeout #%d (pending >%.0fs) resolved as "
                "MISS; recompute, not a wedge", MARKER, n, timeout_s)
        return False

    AsyncLookupManager.lookup = lookup_guarded
    AsyncLookupManager._rlkv_lookup_guarded = True
    logger.warning("%s: async-lookup timeout guard installed (%.0fs)",
                   MARKER, timeout_s)


class RLKVTieringSpec(TieringOffloadingSpec):
    """TieringOffloadingSpec that installs our hooks on construction."""

    def __init__(self, *args, **kwargs):
        logger.warning("%s: spec constructed in engine process (pid=%d), "
                       "policy=%r", MARKER, os.getpid(), DEFAULT_POLICY)
        _register_cache_policy()
        _register_bounded_tier()
        queue_inspector.INSPECTOR.install()
        # Must precede the policy's construction: install() is what loads
        # RLKV_TRACE_IN into belady_oracle.TRACE, and BeladyOracle.__init__
        # checks for it to tell an oracle run from an accidental LRU run.
        belady_oracle.ARRIVALS.install()
        PREFETCHER.install()
        _install_prepare_store_guard()
        _install_storable_chunks_clamp()
        _install_transfer_stuck_guard()
        _install_store_jobs_guard()
        _install_prefill_cost_hooks()
        _install_lookup_timeout_guard()
        _install_thread_dump_handler()
        super().__init__(*args, **kwargs)


# Registered at IMPORT time, not just in RLKVTieringSpec.__init__.
# `TieringOffloadingSpec.build_metric_definitions` is a CLASSMETHOD that calls
# SecondaryTierFactory.get_tier_class() on every configured tier
# (vllm/v1/kv_offload/tiering/spec.py:131), and it can run before any spec
# instance exists -- registering only in __init__ would lose that race and fail
# with "Unknown secondary tier type: 'rlkv_fs'". This module is imported via
# spec_module_path before either path runs, so import time is strictly safe.
_register_bounded_tier()
