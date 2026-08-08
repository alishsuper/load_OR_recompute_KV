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
