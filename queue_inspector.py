"""
queue_inspector.py -- read vLLM's pending request queue for look-ahead.

Runs INSIDE the EngineCore process (see the Phase 1 architecture decision:
EngineCore is always a subprocess, so this cannot work from the driving
process). It monkeypatches `Scheduler.schedule`, which has `self.waiting` in
scope, and converts pending requests into the `QueuedRequest` records that
`TieringPolicy.observe_queue()` consumes.

Why block hashes and not embeddings (for now): vLLM already computes
`Request.block_hashes` for prefix caching, and those are exactly the keys the
offloading layer stores under -- so a policy can match queue contents against
cached blocks with zero extra compute and zero risk of a different notion of
identity. The spec's semantic-embedding state for the RL agent is an
*additional* signal layered on top; it is deliberately not required for the
baselines, which operate on block identity alone.
"""
from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from baselines import QueuedRequest

logger = logging.getLogger("rlkv.queue")


def _key_to_str(block_hash) -> str:
    """Normalize a vLLM BlockHash / bytes into the tracker's str key space."""
    if isinstance(block_hash, bytes):
        return block_hash.hex()
    raw = getattr(block_hash, "hash_value", None)
    if isinstance(raw, bytes):
        return raw.hex()
    if raw is not None:
        return str(raw)
    return str(block_hash)


class BlockProvenance:
    """block_hash -> (position in its request's prompt, that request's length).

    WHY THIS EXISTS -- read before "simplifying" it to enumerate(store_keys).
    `rl_env` derives `block_pos` (the strongest feature we have, |rho|
    0.544-0.806, beating lru_rank in all eight cells) from a block's index
    within the request that first stored it. The obvious live source is the
    store batch: `enumerate(job_metadata.keys)` and `len(keys)`. That is
    WRONG, and silently so.

    vLLM's default is `OffloadPolicy.BLOCK_LEVEL` -- "offload only
    newly-computed blocks as they arrive; prefix-hit blocks are skipped"
    (vllm/v1/kv_offload/base.py), and `TieringOffloadingManager.prepare_store`
    returns `primary_result.keys_to_store`, a SUBSET of the keys passed in. So
    on a cache-warm request the store batch is the prompt's tail suffix: a
    request whose first 400 of 420 blocks were prefix hits stores 20 keys.
    Normalising those with enumerate/len rescales a tail suffix onto [0,1] and
    reports blocks that are 95-100% of the way through a prompt as spanning
    the whole of it -- inverting the feature exactly where it matters most,
    and only on warm requests, so it would look fine in a cold smoke test.

    The truth is `Request.block_hashes`, the request's FULL ordered block
    list, which the scheduler hook already has in scope. This class captures
    it there.

    First-writer-wins, matching `TierTracker.on_store`, which records
    provenance on first store only: a block's provenance is the request that
    put it there, and a later re-store by a different request must not rewrite
    it.
    """

    # ~307k unique blocks in loaded1200, so this holds a full run. Bounded
    # anyway: the map outlives every request, and an unbounded dict on the
    # scheduler thread is how the SSD tier became unbounded in Phase 1.
    MAX_BLOCKS = 600_000
    MAX_REQUESTS = 20_000

    def __init__(self) -> None:
        self._pos: OrderedDict[str, tuple[int, str]] = OrderedDict()
        self._len: OrderedDict[str, int] = OrderedDict()
        # req_id -> how many of its hashes we have already ingested, so a
        # 420-block request is walked once and not once per scheduler step.
        # `block_hashes` only ever grows, so a length comparison is sufficient.
        self._ingested: dict[str, int] = {}
        self.stats = {"blocks": 0, "hits": 0, "misses": 0, "no_len": 0}

    def ingest(self, req_id: str, hashes) -> None:
        """Record any block hashes of `req_id` not seen yet. Cheap on repeat
        calls: the common case is one length comparison and return."""
        n = len(hashes)
        seen = self._ingested.get(req_id, 0)
        if n > seen:
            for idx in range(seen, n):
                key = _key_to_str(hashes[idx])
                if key not in self._pos:
                    self._pos[key] = (idx, req_id)
                    self.stats["blocks"] += 1
            self._ingested[req_id] = n
            while len(self._pos) > self.MAX_BLOCKS:
                self._pos.popitem(last=False)
        # Always refresh: block_hashes grows during decode, and req_blocks
        # must be the request's current length, not its length when its first
        # block was seen.
        if self._len.get(req_id) != n:
            self._len[req_id] = n
            self._len.move_to_end(req_id)
            while len(self._len) > self.MAX_REQUESTS:
                dead, _ = self._len.popitem(last=False)
                self._ingested.pop(dead, None)

    def get(self, block_hash: str) -> tuple[int, int | None, str] | None:
        """(block_idx, req_blocks, req_id) or None if the block was never seen
        in a scheduled request."""
        entry = self._pos.get(block_hash)
        if entry is None:
            self.stats["misses"] += 1
            return None
        idx, req_id = entry
        self.stats["hits"] += 1
        n = self._len.get(req_id)
        if n is None:
            # Request aged out of the bounded map. Position is still right;
            # only the normaliser is missing, and TierTracker keeps its
            # default rather than inventing one.
            self.stats["no_len"] += 1
        return idx, n, req_id

    def stats_line(self) -> str:
        s = self.stats
        total = s["hits"] + s["misses"]
        cov = (s["hits"] / total) if total else 0.0
        return (f"prov_blocks={s['blocks']} prov_hits={s['hits']} "
                f"prov_misses={s['misses']} prov_cov={cov:.3f} "
                f"prov_nolen={s['no_len']}")


@dataclass
class QueueSnapshot:
    """Most recent view of the waiting queue, plus counters for diagnosis."""
    requests: tuple[QueuedRequest, ...] = ()
    # Bumped on every capture. Consumers use it to skip recomputing an
    # expensive per-queue view when nothing has changed -- see the note in
    # rlkv_engine_ext.evict() about this being on the scheduler hot path.
    version: int = 0
    schedule_calls: int = 0
    max_waiting_seen: int = 0
    # Queue OCCUPANCY, accumulated over every scheduler step. vLLM's own
    # "Waiting: N" appears only in its periodic stats line (~11 samples in a
    # 200s run), which is far too coarse to decide whether a queue-aware policy
    # had anything to read. These count every schedule() call instead.
    nonempty_calls: int = 0
    waiting_sum: int = 0
    # Set when we could not read block hashes off a request, so a silent
    # "queue looks empty" can be told apart from "hook never ran".
    extraction_failures: int = 0


class QueueInspector:
    """Installs the scheduler hook and holds the latest queue snapshot."""

    def __init__(self, max_lookahead: int = 32):
        self.max_lookahead = max_lookahead
        self.snapshot = QueueSnapshot()
        self.provenance = BlockProvenance()
        self._lock = threading.Lock()
        self._installed = False

    def install(self) -> bool:
        """Patch Scheduler.schedule. Idempotent; returns True if newly installed."""
        from vllm.v1.core.sched.scheduler import Scheduler

        if getattr(Scheduler, "_rlkv_queue_hooked", False):
            return False

        original = Scheduler.schedule
        inspector = self

        # MUST forward *args/**kwargs: vLLM 0.26.0 calls
        # schedule(self._should_throttle_prefills()). Pinning the signature
        # crashes the engine with a TypeError (learned the hard way in Phase 1).
        def schedule_with_inspection(sched_self, *args, **kwargs):
            try:
                inspector._capture(getattr(sched_self, "waiting", None))
            except Exception:  # noqa: BLE001
                # Never let instrumentation take down the engine.
                logger.exception("queue capture failed; continuing")
            try:
                # Provenance reads BOTH queues, unlike the look-ahead capture
                # above. A request that never waits -- every request at low
                # load, and some at high -- would otherwise have no recorded
                # block positions, so `block_pos` would be present or absent
                # as a function of QUEUE DEPTH. That is a feature that
                # silently changes meaning with load, which is worse than not
                # having it. Both lists together cover every scheduled
                # request, and stores happen after scheduling.
                inspector._capture_provenance(sched_self)
            except Exception:  # noqa: BLE001
                logger.exception("provenance capture failed; continuing")
            return original(sched_self, *args, **kwargs)

        Scheduler.schedule = schedule_with_inspection
        Scheduler._rlkv_queue_hooked = True
        self._installed = True
        logger.warning("rlkv: queue inspector installed on Scheduler.schedule")
        return True

    def _capture(self, waiting) -> None:
        if waiting is None:
            return
        pending: list[QueuedRequest] = []
        failures = 0
        for req in list(waiting)[: self.max_lookahead]:
            req_id = getattr(req, "request_id", None)
            hashes = getattr(req, "block_hashes", None)
            if req_id is None or not hashes:
                # A request can legitimately have no block hashes yet (they are
                # computed incrementally), so this is not an error -- but count
                # it, or an all-empty queue is indistinguishable from a broken
                # extraction.
                failures += 1
                continue
            pending.append(QueuedRequest(
                req_id=str(req_id),
                block_hashes=tuple(_key_to_str(h) for h in hashes),
            ))
        with self._lock:
            prev = self.snapshot
            try:
                n_waiting = len(waiting)
            except TypeError:
                n_waiting = len(pending)
            self.snapshot = QueueSnapshot(
                requests=tuple(pending),
                version=prev.version + 1,
                schedule_calls=prev.schedule_calls + 1,
                max_waiting_seen=max(prev.max_waiting_seen, n_waiting),
                nonempty_calls=prev.nonempty_calls + (1 if n_waiting else 0),
                waiting_sum=prev.waiting_sum + n_waiting,
                extraction_failures=prev.extraction_failures + failures,
            )

    def _capture_provenance(self, sched_self) -> None:
        """Ingest `Request.block_hashes` for every scheduled request.

        Hot path: this runs on every `schedule()` call, so it must stay O(#requests)
        with a length comparison in the common case -- see `BlockProvenance.ingest`,
        which walks hashes only when the list has grown.
        """
        prov = self.provenance
        for attr in ("waiting", "running"):
            reqs = getattr(sched_self, attr, None)
            if not reqs:
                continue
            for req in list(reqs):
                req_id = getattr(req, "request_id", None)
                hashes = getattr(req, "block_hashes", None)
                if req_id is None or not hashes:
                    continue
                prov.ingest(str(req_id), hashes)

    def current(self) -> tuple[QueuedRequest, ...]:
        with self._lock:
            return self.snapshot.requests

    def current_versioned(self) -> tuple[int, tuple[QueuedRequest, ...]]:
        """(version, requests) so callers can skip redundant recomputation."""
        with self._lock:
            return self.snapshot.version, self.snapshot.requests

    def stats(self) -> QueueSnapshot:
        with self._lock:
            return self.snapshot


# Process-wide singleton: the scheduler is a process-level object, and the
# CachePolicy adapter is constructed separately by vLLM, so both sides need to
# reach the same inspector without a constructor path between them.
INSPECTOR = QueueInspector()
