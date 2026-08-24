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

Byte accounting wraps the two read entry points (`get_blocking`,
`batched_get_blocking`), adding each read's bytes for its duration.

Enable with RLKV_LMCACHE_GATE_BYTES=<cap in bytes>; unset or 0 leaves LMCache untouched.
Loaded via `lmcache_hook/sitecustomize.py` by putting this directory on PYTHONPATH, so
nothing inside the LMCache package or its virtualenv is modified.
"""
from __future__ import annotations

import os
import threading

CAP_BYTES = int(os.environ.get("RLKV_LMCACHE_GATE_BYTES", "0"))

_lock = threading.Lock()
_inflight_bytes = 0
stats = {"gate_deferred": 0, "gate_served": 0, "reads": 0, "read_bytes": 0}


def _meta_size(backend, key) -> int:
    """Bytes this key would move, or 0 if we cannot tell (never blocks on unknown)."""
    try:
        meta = backend.dict.get(key)
        return int(getattr(meta, "size", 0) or 0)
    except Exception:  # noqa: BLE001 - accounting must never break serving
        return 0


def install() -> bool:
    """Patch LocalDiskBackend in place. Returns True if the gate is active."""
    if CAP_BYTES <= 0:
        return False
    from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend

    if getattr(LocalDiskBackend, "_rlkv_gated", False):
        return True

    real_contains = LocalDiskBackend.contains
    real_get = LocalDiskBackend.get_blocking
    real_batched = LocalDiskBackend.batched_get_blocking

    def contains(self, key, pin: bool = False) -> bool:
        global _inflight_bytes
        with _lock:
            congested = _inflight_bytes > CAP_BYTES
            if congested:
                stats["gate_deferred"] += 1
        if congested:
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
        try:
            return real_get(self, key)
        finally:
            _account(-n)
            with _lock:
                stats["reads"] += 1
                stats["read_bytes"] += n

    def batched_get_blocking(self, keys):
        n = sum(_meta_size(self, k) for k in keys)
        _account(n)
        try:
            return real_batched(self, keys)
        finally:
            _account(-n)
            with _lock:
                stats["reads"] += len(keys)
                stats["read_bytes"] += n

    LocalDiskBackend.contains = contains
    LocalDiskBackend.get_blocking = get_blocking
    LocalDiskBackend.batched_get_blocking = batched_get_blocking
    LocalDiskBackend._rlkv_gated = True

    try:
        from lmcache.logging import init_logger
        init_logger(__name__).warning(
            "RLKV: LMCACHE CONGESTION GATE ACTIVE (cap %.0f MB in-flight disk reads; "
            "over cap -> contains() reports MISS and the engine recomputes)",
            CAP_BYTES / 1e6)
    except Exception:  # noqa: BLE001
        print(f"RLKV: LMCACHE CONGESTION GATE ACTIVE (cap {CAP_BYTES/1e6:.0f} MB)",
              flush=True)
    return True


def inflight_bytes() -> int:
    with _lock:
        return _inflight_bytes
