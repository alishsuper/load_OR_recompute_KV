"""
belady_oracle.py -- clairvoyant MIN eviction, running live inside vLLM.

WHY THIS EXISTS. sim_tier_bound.py says a perfect policy is worth 162ms/request
over LRU at a 4,681-block tier (46.9ms with the live 256-block ranking window).
The bounded-tier sweep measured LRU beating both PCR and Bayesian instead. Two
explanations fit that evidence and they demand opposite responses:

  (a) the headroom is real and our policies are simply not good enough
      -> build the RL agent, it has room to win;
  (b) the headroom is unreachable in the live system -- the simulation models a
      single flat cache, while the real thing is a two-tier inclusive hierarchy
      with pinning, batching and a bounded ranking window
      -> no policy can win, and the workload or the plumbing has to change.

A simulation cannot distinguish these; only a policy that plays perfectly
INSIDE the real engine can. If this arm beats LRU by roughly the simulated
margin, (a) holds and the RL target is validated with a measured ceiling. If it
does not, (b) holds and no amount of policy engineering pays.

So this is an INSTRUMENT, not a baseline. It cheats -- it reads the future off
a recorded trace of the same workload -- and it is never a shippable policy.

HOW THE FUTURE IS OBTAINED. Two passes over an identical workload:

  pass 1  RLKV_TRACE_OUT=trace.jsonl  RLKV_POLICY=standard_lru
          Hooks Scheduler.add_request and appends every request's prefix-ordered
          block hashes, in arrival order. Doubles as the LRU comparison arm, so
          the recording costs nothing extra.
  pass 2  RLKV_TRACE_IN=trace.jsonl   RLKV_POLICY=belady_oracle
          Loads the trace, and evicts the block whose next access is furthest
          away.

This requires block hashes to reproduce across processes. They do only because
serve_env.sh sets PYTHONHASHSEED -- without it vLLM seeds NONE_HASH from
os.urandom(32) (kv_cache_utils.py:112) and every run lands in a disjoint key
space. A mismatch would NOT raise; the oracle would just see unknown keys and
silently degenerate to LRU, which is exactly the kind of null result this
project has already produced three times. Hence `unknown` in the counters and
the hard coverage check in check_trace_alignment().

WHY PER-KEY DEQUES AND NOT A GLOBAL CURSOR. The obvious design tracks "how far
through the trace are we" and reads next-use off that. It breaks the moment
arrival order shifts between passes, which concurrency makes likely. Instead
each key owns a deque of its remaining future positions, and one entry per
block is popped when a request FINISHES. Order drift then costs accuracy on a
few blocks rather than desynchronising the whole trace.

WHEN THE FUTURE IS SPENT -- the subtlety that invalidated a whole sweep.
Positions are consumed on `Scheduler._free_request`, NOT on `add_request`.
Consuming at arrival looks natural and is badly wrong under concurrency: a
block's deque entry IS the "I am needed right now" signal, so popping it the
instant a request arrives makes that request's blocks read as "not needed until
much later" for the entire time it sits in the queue and prefills. At
concurrency 1 the window is negligible and the n=100 result was sound. At
concurrency 8 requests wait ~6s before prefilling, and the oracle spent that
window evicting blocks the in-flight requests were about to demand -- it came
out level with LRU (t=-0.20) and lost to PCR. Holding the position until the
request frees keeps in-flight blocks at distance ~0, i.e. maximally protected,
which is what a clairvoyant policy should do.

FIDELITY / LIMITS -- read before quoting this as "the optimum":
  * Belady is optimal for a single cache under demand paging. This is a
    two-tier INCLUSIVE hierarchy (a store to DRAM cascades to SSD), so no
    single-cache optimality proof carries over. Treat it as a strong policy
    with perfect information, not a proven ceiling.
  * Positions are consumed at request ARRIVAL, but blocks are actually touched
    during prefill, which under concurrency interleaves across requests. The
    oracle's clock is therefore coarse by up to the in-flight window.
  * It still only ranks the window the engine offers it (256 blocks on the SSD
    side), so it is bounded by the same window as every other policy -- which
    is the point: it isolates policy quality from plumbing.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from collections import OrderedDict, defaultdict, deque
from typing import Sequence

from baselines import TieringPolicy
from tier_tracker import Tier

logger = logging.getLogger("rlkv.belady")

INF = float("inf")

# Bound on the seen-request-id set. vLLM calls add_request again for streaming
# continuations of a live request (scheduler.py:2121), and re-observing one
# would consume its blocks from the future twice.
_SEEN_MAX = 100_000

# Cap on requests held as in-flight. Far above any real concurrency (the loaded
# sweep runs 8), so hitting it means a request never reached _free_request --
# in which case releasing the oldest is better than protecting its blocks
# forever. Counted as `dropped`.
_INFLIGHT_MAX = 4096


def _key_to_str(block_hash) -> str:
    """Normalize a vLLM BlockHash into the adapter's key space.

    Must agree with rlkv_engine_ext.PolicyBackedCachePolicy._k, which strips
    the 4-byte group suffix off an OffloadKey. Request.block_hashes carries no
    group suffix, so plain hex is the same space. Kept as its own function
    rather than imported from queue_inspector so the dependency is visible.
    """
    if isinstance(block_hash, bytes):
        return block_hash.hex()
    raw = getattr(block_hash, "hash_value", None)
    if isinstance(raw, bytes):
        return raw.hex()
    if raw is not None:
        return str(raw)
    return str(block_hash)


class FutureTrace:
    """Remaining future access positions, per block key.

    Built once from a recorded trace. `consume` advances a key's future as
    requests arrive; `next_use` answers the only question Belady asks.
    """

    def __init__(self, requests: Sequence[Sequence[str]]):
        self._future: dict[str, deque[int]] = defaultdict(deque)
        pos = 0
        for blocks in requests:
            for k in blocks:
                self._future[k].append(pos)
                pos += 1
        self.total_positions = pos
        self.total_requests = len(requests)
        self.unique_keys = len(self._future)
        # Hot-path counters as plain ints: next_use runs once per candidate per
        # eviction (~800k times in a 100-request run).
        #
        # `known` vs `exhausted` vs `unknown` is the distinction that matters,
        # and conflating the last two cost a false alarm on the first probe:
        #   known     -- in the trace, has a future access. Belady protects it.
        #   exhausted -- in the trace, no access left. Belady evicts it FIRST,
        #                and this is the majority case: at 15-38% reuse most
        #                blocks are touched exactly once, so a HEALTHY oracle
        #                reports mostly-exhausted lookups.
        #   unknown   -- not in the trace at all. THIS is the key-space
        #                mismatch signal, and only this.
        self.known = 0
        self.exhausted = 0
        self.unknown = 0
        self.consumed = 0
        self.underrun = 0
        self.consumes = 0

    def consume(self, blocks: Sequence[str]) -> None:
        for k in blocks:
            d = self._future.get(k)
            if d:
                d.popleft()
                self.consumed += 1
            else:
                # Either an unrecorded key, or this key was accessed more times
                # than the trace says. Both mean the passes have drifted.
                self.underrun += 1
        self.consumes += 1

    def next_use(self, key: str) -> float:
        # .get on the defaultdict, never [] -- a lookup must not create an
        # entry, or `unknown` would silently become unreachable.
        d = self._future.get(key)
        if d is None:
            self.unknown += 1
            return INF
        if not d:
            self.exhausted += 1
            return INF
        self.known += 1
        return d[0]

    def recognition(self) -> float:
        """Fraction of ranked keys the trace has ever heard of.

        THE alignment metric. Every resident block got there because some
        request needed it, and every arriving request's blocks come from the
        trace -- so if the two passes share a key space this is ~1.0
        regardless of how much reuse the workload has. Anything well below 1.0
        means the passes are in different key spaces and the oracle is blind.
        """
        total = self.known + self.exhausted + self.unknown
        return (self.known + self.exhausted) / total if total else 1.0

    def informed(self) -> float:
        """Fraction of ranked keys that have a future left.

        NOT an alignment metric -- it tracks the workload's reuse rate, not
        correctness. Reported because it says how much of the ranking is a real
        Belady decision versus a never-again sweep.
        """
        total = self.known + self.exhausted + self.unknown
        return self.known / total if total else 0.0

    def underrun_rate(self) -> float:
        """Fraction of arriving blocks the trace could not account for.

        The second alignment check, and the sharper one: it is measured on the
        consume path, where a correctly aligned pair must score exactly 0.
        """
        total = self.consumed + self.underrun
        return self.underrun / total if total else 0.0

    def stats_line(self) -> str:
        return (f"RLKV-ORACLE reqs={self.total_requests} "
                f"positions={self.total_positions} unique={self.unique_keys} "
                f"consumes={self.consumes} consumed={self.consumed} "
                f"underrun={self.underrun} known={self.known} "
                f"exhausted={self.exhausted} unknown={self.unknown} "
                f"recognition={self.recognition():.3f} "
                f"informed={self.informed():.3f} "
                f"underrun_rate={self.underrun_rate():.3f}")


def load_trace(path: str) -> FutureTrace:
    requests: list[list[str]] = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            requests.append(json.loads(line)["blocks"])
    return FutureTrace(requests)


# The live trace, or None when no future is available. Module-level for the
# same reason bounded_fs_tier._rank_victims is: the policy is constructed deep
# inside vLLM's manager and there is no argument to thread through.
TRACE: FutureTrace | None = None


class BeladyOracle(TieringPolicy):
    """Evict the block whose next access is furthest in the future.

    Falls back to the caller's LRU order when no trace is loaded, so a
    misconfigured run degrades to standard_lru instead of crashing -- but says
    so loudly, because a silent fallback here fakes a null result.
    """

    name = "belady_oracle"

    def __init__(self, tracker):
        super().__init__(tracker)
        if TRACE is None:
            logger.error("%s policy selected with NO trace loaded (set "
                         "RLKV_TRACE_IN); this run is plain LRU, not an oracle",
                         self.name)

    def rank_eviction(self, tier: Tier,
                      candidates: Sequence[str] | None = None) -> list[str]:
        if candidates is None:
            candidates = list(self.tracker.lru_candidates(tier))
        trace = TRACE
        if trace is None:
            return list(candidates)
        # Furthest next use first. Ties (notably every never-again block, which
        # scores -inf) keep the caller's coldest-first order because sort is
        # stable -- so the oracle degrades to LRU exactly where it has no
        # information, rather than to an arbitrary permutation.
        return sorted(candidates, key=lambda k: -trace.next_use(k))

    # ------------------------------------------------------------------
    def _runs(self, candidates: Sequence[str]) -> list[list[str]]:
        """Group candidates into maximal contiguous prefix RUNS.

        Two candidates share a run when they came from the same request and
        sit at adjacent positions in that request's prompt -- the provenance
        wired in #36, which is exactly what a transfer walks.

        A candidate whose provenance is unknown becomes its own run, so the
        grouping degrades to per-block behaviour rather than inventing
        adjacency it cannot support.
        """
        get = self.tracker.get
        keyed = []
        for k in candidates:
            info = get(k)
            keyed.append(((info.last_req, info.block_idx)
                          if info is not None else (None, None), k))
        runs: list[list[str]] = []
        prev_req, prev_idx = object(), None
        for (req, idx), k in keyed:
            if (req is not None and req == prev_req
                    and prev_idx is not None and idx == prev_idx + 1):
                runs[-1].append(k)
            else:
                runs.append([k])
            prev_req, prev_idx = req, idx
        return runs


    def rank_prefetch(self, candidates: Sequence[str],
                      max_blocks: int) -> list[str]:
        """Soonest-needed first: the mirror image of the eviction rule.

        Prefetching is a separate pipeline from eviction here, matching how the
        baselines are structured (see baselines.py's design note).
        """
        trace = TRACE
        if trace is None:
            return list(candidates)[:max_blocks]
        ordered = sorted(candidates, key=trace.next_use)
        # A block with no recorded future is never worth PCIe bandwidth.
        return [k for k in ordered if trace.next_use(k) != INF][:max_blocks]

class ChunkBeladyOracle(BeladyOracle):
    """Clairvoyant MIN that evicts RUNS rather than individual blocks.

    WHY. m_single beat LRU on hit rate (29.4% vs 28.8%) and lost 109ms of TTFT
    live, because per-block scoring SHATTERS prefixes: +23.7% load operations
    for +2.3% bytes. LRU avoids this by accident -- it evicts in age order, and
    blocks of one document share an age, so it removes whole prefixes and
    leaves survivors contiguous. That is an unearned structural virtue any
    per-block scorer destroys.

    This arm asks the decisive question: does a clairvoyant policy that ALSO
    preserves contiguity beat one that only minimises misses? Same oracle, same
    workload, same information -- only the action granularity differs. If it
    does not beat plain Belady's measured 268ms, contiguity is a small lever
    and the chunk action space is not worth building a learned policy on.

    SCORING. A run is evicted on its SOONEST-needed block, `min(next_use)`, and
    runs are ordered by that descending. Using the max instead would evict a
    run because one member is cold while another is needed imminently -- which
    is the fragmentation mistake in a different costume.
    """

    name = "chunk_belady_oracle"

    def rank_eviction(self, tier: Tier,
                      candidates: Sequence[str] | None = None) -> list[str]:
        if candidates is None:
            candidates = list(self.tracker.lru_candidates(tier))
        trace = TRACE
        if trace is None:
            return list(candidates)
        runs = self._runs(candidates)
        # Stable sort, so runs whose members are all never-again (-inf) keep
        # the caller's coldest-first order -- the oracle degrades to LRU where
        # it has no information rather than to an arbitrary permutation.
        runs.sort(key=lambda r: -min(trace.next_use(k) for k in r))
        return [k for run in runs for k in run]



class ArrivalObserver:
    """Hooks Scheduler.add_request to see every request's blocks, in order.

    add_request rather than schedule(): Request.__init__ calls
    update_block_hashes() (request.py:204), so the full prefix-ordered hash
    list exists by the time the scheduler is handed the request. The waiting
    queue is not a usable substitute -- at 0.10 req/s the queue is empty on
    95.9% of scheduler steps, so most requests would never be observed there.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seen: set[str] = set()
        self._out = None
        self._installed = False
        self.recorded = 0
        self.replayed = 0
        self.no_hashes = 0
        self.freed = 0
        self.dropped = 0
        # req_id -> its blocks, held from arrival until the request frees. An
        # entry here means "these blocks are needed RIGHT NOW", which is the
        # whole point of the corrected clock. Ordered so an overflow evicts the
        # oldest protection rather than an arbitrary one.
        self._inflight: "OrderedDict[str, list[str]]" = OrderedDict()

    def install(self) -> bool:
        from vllm.v1.core.sched.scheduler import Scheduler

        if getattr(Scheduler, "_rlkv_arrival_hooked", False):
            return False

        out_path = os.environ.get("RLKV_TRACE_OUT")
        in_path = os.environ.get("RLKV_TRACE_IN")
        if out_path and in_path:
            # Recording a trace while replaying another one would write a file
            # that describes neither run.
            raise ValueError("set RLKV_TRACE_OUT or RLKV_TRACE_IN, not both")

        if out_path:
            self._out = open(out_path, "w")
            logger.warning("RLKV: recording arrival trace -> %s", out_path)
        if in_path:
            global TRACE
            TRACE = load_trace(in_path)
            logger.warning("RLKV: loaded future trace from %s (%s)",
                           in_path, TRACE.stats_line())
        if not out_path and not in_path:
            # Nothing to do, and the hook is not free on the engine's hot path.
            return False

        original = Scheduler.add_request
        obs = self

        # *args/**kwargs, not a pinned signature: the same lesson as
        # queue_inspector's schedule() hook, where pinning it crashed the engine.
        def add_request_observed(sched_self, *args, **kwargs):
            try:
                if args:
                    obs._observe(args[0])
            except Exception:  # noqa: BLE001
                # Instrumentation must never take down EngineCore.
                logger.exception("arrival observation failed; continuing")
            return original(sched_self, *args, **kwargs)

        Scheduler.add_request = add_request_observed

        # Completion hook: this is what makes the clock correct under
        # concurrency. Only needed on the replay side -- a recording run never
        # consumes.
        if in_path:
            original_free = Scheduler._free_request

            def free_request_observed(sched_self, *args, **kwargs):
                try:
                    if args:
                        obs._on_free(args[0])
                except Exception:  # noqa: BLE001
                    logger.exception("free observation failed; continuing")
                return original_free(sched_self, *args, **kwargs)

            Scheduler._free_request = free_request_observed
            logger.warning("RLKV: completion observer installed on "
                           "Scheduler._free_request")

        Scheduler._rlkv_arrival_hooked = True
        self._installed = True
        logger.warning("RLKV: arrival observer installed on "
                       "Scheduler.add_request")
        return True

    def _observe(self, request) -> None:
        req_id = getattr(request, "request_id", None)
        hashes = getattr(request, "block_hashes", None)
        if req_id is None:
            return
        req_id = str(req_id)
        with self._lock:
            if req_id in self._seen:
                # Streaming continuation of a live request, not a new arrival.
                return
            if len(self._seen) < _SEEN_MAX:
                self._seen.add(req_id)
            if not hashes:
                self.no_hashes += 1
                return
            blocks = [_key_to_str(h) for h in hashes]
            if self._out is not None:
                self._out.write(json.dumps({"req": req_id,
                                            "blocks": blocks}) + "\n")
                # Flushed per request so an interrupted run still yields a
                # usable prefix of the trace. At 0.10 req/s this is free.
                self._out.flush()
                self.recorded += 1
            if TRACE is not None:
                # NOT consumed here -- see the module docstring. Holding the
                # position is what marks these blocks as needed right now.
                self._inflight[req_id] = blocks
                self.replayed += 1
                while len(self._inflight) > _INFLIGHT_MAX:
                    _, stale = self._inflight.popitem(last=False)
                    TRACE.consume(stale)
                    self.dropped += 1

    def _on_free(self, request) -> None:
        """The request is done; its blocks may now advance to their next use.

        Hooked on `Scheduler._free_request`, which fires exactly once per
        request on both the normal completion path (scheduler.py:1815) and the
        abort path, and asserts `request.is_finished()`.
        """
        req_id = getattr(request, "request_id", None)
        if req_id is None or TRACE is None:
            return
        with self._lock:
            blocks = self._inflight.pop(str(req_id), None)
            if blocks is None:
                return          # never observed, or already freed
            TRACE.consume(blocks)
            self.freed += 1

    def stats_line(self) -> str:
        return (f"RLKV-ARRIVALS installed={self._installed} "
                f"recorded={self.recorded} replayed={self.replayed} "
                f"freed={self.freed} inflight={len(self._inflight)} "
                f"dropped={self.dropped} no_hashes={self.no_hashes}")


ARRIVALS = ArrivalObserver()


def check_trace_alignment(min_recognition: float = 0.95,
                          max_underrun: float = 0.02) -> tuple[bool, str]:
    """Did the recorded trace actually land in this run's key space?

    Returns (ok, message). Called from the stats thread so a dead oracle is
    visible in the log within 30s rather than after an hour of wall clock.

    Checks RECOGNITION, not how many blocks have a future. The first version
    tested the latter and cried wolf on a perfectly healthy probe: at 15% reuse
    ~85% of ranked blocks legitimately have no next use, which is information
    the oracle wants, not information it lacks. Both thresholds here are near
    their ideal values because a correctly aligned pair has no reason to miss
    at all -- every resident block got there via a request whose blocks came
    from this very trace.
    """
    if TRACE is None:
        return True, "no trace loaded"
    if TRACE.known + TRACE.exhausted + TRACE.unknown == 0:
        return True, "no eviction ranking yet"

    rec, und = TRACE.recognition(), TRACE.underrun_rate()
    if rec < min_recognition or und > max_underrun:
        return False, (
            f"ORACLE BLIND: recognition={rec:.1%} (want >={min_recognition:.0%}), "
            f"underrun_rate={und:.1%} (want <={max_underrun:.0%}). The two "
            f"passes are in different key spaces -- check PYTHONHASHSEED is set "
            f"for BOTH, and that the workload and request order match. This run "
            f"is effectively LRU.")
    return True, (f"oracle aligned: recognition={rec:.1%}, "
                  f"informed={TRACE.informed():.1%} of ranked blocks have a "
                  f"future (tracks the workload's reuse rate, not correctness)")
