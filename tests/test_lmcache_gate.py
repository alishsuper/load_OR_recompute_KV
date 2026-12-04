"""Contract tests for the LMCache congestion gate (lmcache_hook/rlkv_lmcache_gate.py).

This patches a THIRD-PARTY class (LMCache's LocalDiskBackend), so per the project rule
every monkeypatch ships with tests that pin the contract:
  * over the cap, a resident key reports MISS (so the engine recomputes) and is NOT pinned;
  * under the cap, behaviour is exactly LMCache's own;
  * reads account their bytes and release them even when the read raises;
  * with the cap unset the class is untouched (arm is a true A/A').
Run against a stub backend rather than a real disk tier: the contract is about the gate,
and a stub makes the congestion state directly controllable.
"""
import importlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lmcache_hook"))


class _Meta:
    def __init__(self, size):
        self.size = size


class _StubBackend:
    """Mimics the parts of LocalDiskBackend the gate touches."""
    def __init__(self):
        self.dict = {}
        self.pinned = []
        self.reads = []
        self.raise_on_read = False

    def contains(self, key, pin=False):
        if key not in self.dict:
            return False
        if pin:
            self.pinned.append(key)
        return True

    def get_blocking(self, key):
        if self.raise_on_read:
            raise OSError("disk went away")
        self.reads.append(key)
        return f"obj:{key}"

    def batched_get_blocking(self, keys):
        self.reads.extend(keys)
        return [f"obj:{k}" for k in keys]


def _load(cap):
    if cap:
        os.environ["RLKV_LMCACHE_GATE_BYTES"] = str(cap)
    else:
        os.environ.pop("RLKV_LMCACHE_GATE_BYTES", None)
    import rlkv_lmcache_gate
    importlib.reload(rlkv_lmcache_gate)
    return rlkv_lmcache_gate


class LMCacheGateTest(unittest.TestCase):
    CAP = 100

    def tearDown(self):
        os.environ.pop("RLKV_LMCACHE_GATE_BYTES", None)

    def _gated_backend(self, cap=CAP):
        """Apply the gate's wrappers to a stub, exactly as install() does to the real class."""
        g = _load(cap)
        b = _StubBackend()
        cls = type(b)
        # Reproduce install()'s binding against the stub class.
        real_contains, real_get, real_batched = cls.contains, cls.get_blocking, cls.batched_get_blocking

        def contains(self, key, pin=False):
            if g.inflight_bytes() > g.CAP_BYTES:
                g.stats["gate_deferred"] += 1
                return False
            return real_contains(self, key, pin)

        def get_blocking(self, key):
            n = g._meta_size(self, key)
            g._account = getattr(g, "_account", None)
            with g._lock:
                g._inflight_bytes += n
            try:
                return real_get(self, key)
            finally:
                with g._lock:
                    g._inflight_bytes = max(0, g._inflight_bytes - n)

        cls_patched = type("Gated", (cls,), {"contains": contains, "get_blocking": get_blocking})
        b.__class__ = cls_patched
        return g, b

    def test_over_cap_reports_miss_and_does_not_pin(self):
        g, b = self._gated_backend()
        b.dict["k"] = _Meta(10)
        with g._lock:
            g._inflight_bytes = self.CAP + 1
        self.assertFalse(b.contains("k", pin=True), "congested tier must report MISS")
        self.assertEqual(b.pinned, [], "a deferred hit must not be pinned")
        self.assertEqual(g.stats["gate_deferred"], 1)

    def test_under_cap_behaves_exactly_like_lmcache(self):
        g, b = self._gated_backend()
        b.dict["k"] = _Meta(10)
        with g._lock:
            g._inflight_bytes = 0
        self.assertTrue(b.contains("k", pin=True))
        self.assertEqual(b.pinned, ["k"])
        self.assertFalse(b.contains("absent"), "absent key still misses")

    def test_read_bytes_are_released_even_when_the_read_raises(self):
        g, b = self._gated_backend()
        b.dict["k"] = _Meta(42)
        b.raise_on_read = True
        with self.assertRaises(OSError):
            b.get_blocking("k")
        self.assertEqual(g.inflight_bytes(), 0,
                         "a failed read must not leak in-flight bytes and wedge the gate")

    def test_unknown_size_never_blocks(self):
        """A key with no metadata contributes 0 bytes rather than an exception."""
        g, b = self._gated_backend()
        self.assertEqual(g._meta_size(b, "no-such-key"), 0)

    def test_cap_unset_leaves_lmcache_untouched(self):
        g = _load(0)
        self.assertEqual(g.CAP_BYTES, 0)
        self.assertFalse(g.install(), "install() must be a no-op with the cap unset")


if __name__ == "__main__":
    unittest.main()


class AdaptiveRuleOnLMCache(unittest.TestCase):
    """T44 (2026-09-03): RLKV_LMCACHE_GATE_MODE=adaptive runs our rule on LMCache's disk path -- cap from the measured
    read rate, fixed cap as the cold-start fallback, last rate held across empty windows, stats line for verify-by-effect."""

    def _load_adaptive(self, cap=256 * 1024 ** 2, **env):
        for k in ("RLKV_LMCACHE_GATE_MODE", "RLKV_LMCACHE_GATE_HOLD", "RLKV_LMCACHE_GATE_STATS_EVERY"):
            os.environ.pop(k, None)
        os.environ["RLKV_LMCACHE_GATE_MODE"] = "adaptive"
        for k, v in env.items():
            os.environ[k] = str(v)
        g = _load(cap)
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in ("RLKV_LMCACHE_GATE_MODE", "RLKV_LMCACHE_GATE_HOLD", "RLKV_LMCACHE_GATE_STATS_EVERY", *env)])
        return g

    def test_helpers_match_the_tier_module(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("bounded_fs_tier_src", os.path.join(os.path.dirname(__file__), "..", "outdated_code", "bounded_fs_tier.py"))   # 11-01: moved under outdated_code/
        src = open(spec.origin).read()
        hook = open(os.path.join(os.path.dirname(__file__), "..", "lmcache_hook", "rlkv_lmcache_gate.py")).read()
        # the rule's two decisions must be textually the ones the tier runs
        self.assertIn("return int(min(hi, max(lo, rate_bps * wait_budget_s)))", hook)
        self.assertIn("return int(min(hi, max(lo, rate_bps * wait_budget_s)))", src)
        self.assertIn("if self.hold and self._last_rate is not None:", hook)
        self.assertIn("if self.hold and self._last_rate is not None:", src)

    def test_cold_start_uses_the_fixed_cap_then_the_measured_rate(self):
        g = self._load_adaptive()
        g.install.__globals__["LocalDiskBackend"] = None  # not used: we exercise the pure parts
        MB = 1024 ** 2
        with g._lock:
            self.assertEqual(g._effective_cap(100.0), 256 * MB)        # nothing completed yet -> fallback
            self.assertEqual(g.stats["gate_fallbacks"], 1)
            g._rate.add(100.0, 800 * MB)                               # 400 MB/s over the 2 s window
            self.assertEqual(g._effective_cap(100.0), 200 * MB)        # x 0.5 s
            self.assertEqual(g.stats["gate_cap_updates"], 1)
            self.assertEqual(g._effective_cap(130.0), 200 * MB)        # empty window -> HELD, not the fallback
            self.assertEqual(g.stats["gate_rate_held"], 1)
            self.assertEqual(g.stats["gate_fallbacks"], 1)
            self.assertEqual((g.stats["gate_cap_min"], g.stats["gate_cap_max"]), (200 * MB, 256 * MB))

    def test_hold_off_falls_back_on_an_empty_window(self):
        g = self._load_adaptive(RLKV_LMCACHE_GATE_HOLD="0")
        MB = 1024 ** 2
        with g._lock:
            g._rate.add(100.0, 800 * MB)
            self.assertEqual(g._effective_cap(100.0), 200 * MB)
            self.assertEqual(g._effective_cap(130.0), 256 * MB)
            self.assertEqual(g.stats["gate_fallbacks"], 1)

    def test_contains_uses_the_rule_and_reads_feed_the_rate(self):
        g = self._load_adaptive(RLKV_LMCACHE_GATE_STATS_EVERY="3")
        MB = 1024 ** 2
        b = _StubBackend(); b.dict["k"] = _Meta(100 * MB); b.dict["j"] = _Meta(100 * MB)
        # patch the stub the way install() patches LocalDiskBackend
        import types
        fake = types.SimpleNamespace(contains=_StubBackend.contains, get_blocking=_StubBackend.get_blocking,
                                     batched_get_blocking=_StubBackend.batched_get_blocking)
        import sys as _sys
        mod = types.ModuleType("lmcache.v1.storage_backend.local_disk_backend"); mod.LocalDiskBackend = _StubBackend
        pkg = types.ModuleType("lmcache"); pkg.__path__ = []; v1 = types.ModuleType("lmcache.v1"); v1.__path__ = []
        sb = types.ModuleType("lmcache.v1.storage_backend"); sb.__path__ = []
        _sys.modules.update({"lmcache": pkg, "lmcache.v1": v1, "lmcache.v1.storage_backend": sb, "lmcache.v1.storage_backend.local_disk_backend": mod})
        try:
            self.assertTrue(g.install())
            self.assertTrue(b.contains("k"))                             # cold start: 0 in flight <= 256 MB fallback
            b.get_blocking("k")                                          # a completed read: 100 MB in the window -> 50 MB/s x 0.5 = 25 MB -> clipped to 64 MB floor
            g._inflight_bytes = 70 * MB                                  # simulate one read in flight
            self.assertFalse(b.contains("j"), "70 MB in flight > the measured 64 MB cap -> MISS")
            self.assertEqual(g.stats["gate_deferred"], 1)
            self.assertIn("RLKV-LMCACHE gate stats:", g.stats_line())
        finally:
            for k in list(_sys.modules):
                if k == "lmcache" or k.startswith("lmcache."):
                    del _sys.modules[k]
            g._inflight_bytes = 0

    def test_fixed_mode_is_untouched_by_the_new_knobs(self):
        os.environ.pop("RLKV_LMCACHE_GATE_MODE", None)
        g = _load(256 * 1024 ** 2)
        self.assertEqual(g.MODE, "fixed")
        with g._lock:
            self.assertEqual(g._effective_cap(1.0), 256 * 1024 ** 2)
            self.assertEqual(g.stats["gate_cap_updates"], 0)


class StatsReporting(unittest.TestCase):
    def test_default_cadence_is_200_calls_and_a_timer_plus_exit_line_exist(self):
        os.environ.pop("RLKV_LMCACHE_GATE_STATS_EVERY", None); os.environ.pop("RLKV_LMCACHE_GATE_STATS_PERIOD_S", None)
        g = _load(256 * 1024 ** 2)
        self.assertEqual(g.STATS_EVERY, 200); self.assertEqual(g.STATS_PERIOD_S, 30.0)
        src = open(os.path.join(os.path.dirname(__file__), "..", "lmcache_hook", "rlkv_lmcache_gate.py")).read()
        self.assertIn("atexit.register", src); self.assertIn('name="rlkv-lmcache-gate-stats", daemon=True', src)
        self.assertIn("_start_reporter()", src.split("LocalDiskBackend._rlkv_gated = True")[1])


class AsyncPathOn054(unittest.TestCase):
    """2026-09-03 23:20: LMCache 0.5.4 looks up through batched_async_contains and reads through batched_get_non_blocking
    (async); the sync wrappers alone saw 1,000 contains() calls and zero reads in T44. Both async entry points are gated/accounted."""

    class _AsyncStub(_StubBackend):
        async def batched_async_contains(self, lookup_id, keys, pin=False):
            n = 0
            for k in keys:
                if k not in self.dict:
                    return n
                if pin:
                    self.pinned.append(k)
                n += 1
            return n

        async def batched_get_non_blocking(self, lookup_id, keys, transfer_spec=None):
            self.reads.extend(keys)
            return [f"obj:{k}" for k in keys]

    def _install(self, g):
        import sys as _sys, types
        mod = types.ModuleType("lmcache.v1.storage_backend.local_disk_backend"); mod.LocalDiskBackend = self._AsyncStub
        pkg = types.ModuleType("lmcache"); pkg.__path__ = []; v1 = types.ModuleType("lmcache.v1"); v1.__path__ = []
        sb = types.ModuleType("lmcache.v1.storage_backend"); sb.__path__ = []
        _sys.modules.update({"lmcache": pkg, "lmcache.v1": v1, "lmcache.v1.storage_backend": sb, "lmcache.v1.storage_backend.local_disk_backend": mod})
        self.addCleanup(lambda: [_sys.modules.pop(k) for k in list(_sys.modules) if k == "lmcache" or k.startswith("lmcache.")])
        for cls in (_StubBackend, self._AsyncStub):
            cls.__dict__.get("_rlkv_gated") and delattr(cls, "_rlkv_gated")
        self.assertTrue(g.install())

    def test_async_lookup_is_gated_and_async_reads_are_accounted(self):
        import asyncio
        os.environ.pop("RLKV_LMCACHE_GATE_MODE", None)
        g = _load(256 * 1024 ** 2); self._install(g)
        MB = 1024 ** 2
        b = self._AsyncStub(); b.dict["k"] = _Meta(100 * MB); b.dict["j"] = _Meta(100 * MB)
        self.assertEqual(asyncio.run(b.batched_async_contains("id", ["k", "j"], pin=True)), 2)   # under the cap: LMCache's own answer, pins
        self.assertEqual(b.pinned, ["k", "j"])
        g._inflight_bytes = 300 * MB                                                             # queued retrieval bytes over the cap
        self.assertEqual(asyncio.run(b.batched_async_contains("id", ["k"], pin=True)), 0)       # -> miss, nothing pinned
        self.assertEqual(b.pinned, ["k", "j"]); self.assertEqual(g.stats["gate_deferred"], 1)
        g._inflight_bytes = 0
        out = asyncio.run(b.batched_get_non_blocking("id", ["k", "j"]))
        self.assertEqual(out, ["obj:k", "obj:j"])
        self.assertEqual(g.stats["reads"], 2); self.assertEqual(g.stats["read_bytes"], 200 * MB); self.assertEqual(g.stats["batches"], 1)
        self.assertEqual(g.stats["inflight_max"], 200 * MB); self.assertEqual(g._inflight_bytes, 0)

    def test_async_reads_feed_the_adaptive_rate(self):
        import asyncio
        os.environ["RLKV_LMCACHE_GATE_MODE"] = "adaptive"; self.addCleanup(lambda: os.environ.pop("RLKV_LMCACHE_GATE_MODE", None))
        g = _load(256 * 1024 ** 2); self._install(g)
        MB = 1024 ** 2
        b = self._AsyncStub(); b.dict["k"] = _Meta(400 * MB)
        asyncio.run(b.batched_get_non_blocking("id", ["k"]))                                     # 400 MB completed -> a measured rate
        with g._lock:
            self.assertIsNotNone(g._rate.rate_bps(__import__("time").monotonic()))
            self.assertNotEqual(g._effective_cap(__import__("time").monotonic()), 256 * MB)     # no longer the fallback


class WaitRuleOnLMCache(unittest.TestCase):
    """T46 (2026-09-05): RLKV_LMCACHE_GATE_MODE=wait -- decline a disk hit iff (queued + own bytes) / measured per-read
    service rate > hit tokens x prefill s/token. T44 l7: LMCache's disk tier cost +4,710 ms; the byte cap fired 16-20 times."""
    def _load_wait(self, **env):
        for k in ("RLKV_LMCACHE_GATE_MODE", "RLKV_LMCACHE_PREFILL_US_PER_TOKEN", "RLKV_LMCACHE_GATE_STATS_EVERY"):
            os.environ.pop(k, None)
        os.environ["RLKV_LMCACHE_GATE_MODE"] = "wait"
        for k, v in env.items():
            os.environ[k] = str(v)
        g = _load(256 * 1024 ** 2)
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in ("RLKV_LMCACHE_GATE_MODE", "RLKV_LMCACHE_PREFILL_US_PER_TOKEN", "RLKV_LMCACHE_GATE_STATS_EVERY")])
        return g

    def test_mode_and_measured_constant(self):
        g = self._load_wait(RLKV_LMCACHE_PREFILL_US_PER_TOKEN="300")
        self.assertEqual(g.MODE, "wait"); self.assertEqual(g.PREFILL_US_PER_TOKEN, 300.0); self.assertEqual(g.stats["wait_c_us"], 300)

    def test_cold_start_fetches_then_declines_slow_hits_and_takes_fast_ones(self):
        g = self._load_wait(RLKV_LMCACHE_PREFILL_US_PER_TOKEN="300")
        MB = 1024 ** 2
        b = _StubBackend()
        for i in range(24):
            b.dict[f"k{i}"] = _Meta(64 * MB)                       # a 24-chunk hit: 1.5 GB per rank, 6,144 tokens
        keys = [f"k{i}" for i in range(24)]
        self.assertFalse(g._wait_declines(b, keys)); self.assertEqual(g.stats["wait_cold_fetch"], 1)
        with g._lock:
            g._note_service(64 * MB, 0.128)                         # 500 MB/s per read: 1.5 GB takes 3.0 s vs 6,144 x 0.3 ms = 1.84 s
        self.assertTrue(g._wait_declines(b, keys)); self.assertEqual(g.stats["wait_defer"], 1)
        self.assertGreater(g.stats["wait_last_wait_ms"], g.stats["wait_last_recompute_ms"])
        with g._lock:
            g._svc_bps = 2e9                                        # 2 GB/s (page cache): 0.75 s < 1.84 s -> fetch
            g._inflight_bytes = 0
        self.assertFalse(g._wait_declines(b, keys)); self.assertEqual(g.stats["wait_fetch"], 2)
        with g._lock:
            g._inflight_bytes = 3000 * MB                           # 3 GB queued ahead at 2 GB/s = 1.5 s + 0.75 -> decline
        self.assertTrue(g._wait_declines(b, keys))
        g._inflight_bytes = 0

    def test_async_contains_declines_and_unpins(self):
        import asyncio, types, sys as _sys
        g = self._load_wait(RLKV_LMCACHE_PREFILL_US_PER_TOKEN="300")
        MB = 1024 ** 2

        class AsyncStub(_StubBackend):
            def __init__(self):
                super().__init__(); self.unpinned = []
            async def batched_async_contains(self, lookup_id, keys, pin=False):
                n = 0
                for k in keys:
                    if k not in self.dict:
                        break
                    if pin:
                        self.pinned.append(k)
                    n += 1
                return n
            async def batched_get_non_blocking(self, lookup_id, keys, *a, **kw):
                return [self.dict[k] for k in keys]
            def unpin(self, k):
                self.unpinned.append(k)
        mod = types.ModuleType("lmcache.v1.storage_backend.local_disk_backend"); mod.LocalDiskBackend = AsyncStub
        pkg = types.ModuleType("lmcache"); pkg.__path__ = []; v1 = types.ModuleType("lmcache.v1"); v1.__path__ = []
        sb = types.ModuleType("lmcache.v1.storage_backend"); sb.__path__ = []
        _sys.modules.update({"lmcache": pkg, "lmcache.v1": v1, "lmcache.v1.storage_backend": sb, "lmcache.v1.storage_backend.local_disk_backend": mod})
        try:
            self.assertTrue(g.install())
            b = AsyncStub()
            for i in range(24):
                b.dict[f"k{i}"] = _Meta(64 * MB)
            keys = [f"k{i}" for i in range(24)]
            self.assertEqual(asyncio.run(b.batched_async_contains("L1", keys, pin=True)), 24)   # cold start: fetch, pinned
            with g._lock:
                g._note_service(64 * MB, 0.128)                     # 500 MB/s -> the same hit now costs 3.0 s > 1.84 s
            b.pinned.clear()
            self.assertEqual(asyncio.run(b.batched_async_contains("L2", keys, pin=True)), 0)    # declined -> MISS, and unpinned
            self.assertEqual(len(b.unpinned), 24); self.assertEqual(g.stats["gate_deferred"], 1)
            self.assertIn("wait_decisions=2", g.stats_line())
        finally:
            for k in list(_sys.modules):
                if k == "lmcache" or k.startswith("lmcache."):
                    del _sys.modules[k]
            g._inflight_bytes = 0

    def test_sync_lookup_path_declines_per_hit_and_reads_feed_the_service_rate(self):
        """09-06: LMCache 0.5.4's lookup server uses the SYNC path (cache_engine.lookup -> storage_manager.batched_contains ->
        backend.batched_contains, whose default loops over contains); T46 w8 ran with wait_decisions=0 because only the async
        wrapper carried the rule. The rule now decides in batched_contains; sync reads measure the service rate."""
        import types, sys as _sys
        g = self._load_wait(RLKV_LMCACHE_PREFILL_US_PER_TOKEN="300")
        MB = 1024 ** 2

        class SyncStub(_StubBackend):
            def __init__(self):
                super().__init__(); self.unpinned = []
            def batched_contains(self, keys, pin=False):
                n = 0
                for k in keys:
                    if not self.contains(k, pin):
                        break
                    n += 1
                return n
            def unpin(self, k):
                self.unpinned.append(k)
        mod = types.ModuleType("lmcache.v1.storage_backend.local_disk_backend"); mod.LocalDiskBackend = SyncStub
        pkg = types.ModuleType("lmcache"); pkg.__path__ = []; v1 = types.ModuleType("lmcache.v1"); v1.__path__ = []
        sb = types.ModuleType("lmcache.v1.storage_backend"); sb.__path__ = []
        _sys.modules.update({"lmcache": pkg, "lmcache.v1": v1, "lmcache.v1.storage_backend": sb, "lmcache.v1.storage_backend.local_disk_backend": mod})
        try:
            self.assertTrue(g.install())
            b = SyncStub()
            for i in range(24):
                b.dict[f"k{i}"] = _Meta(64 * MB)
            keys = [f"k{i}" for i in range(24)]
            self.assertEqual(b.batched_contains(keys, pin=True), 24)          # cold start: fetch
            self.assertEqual(g.stats["wait_cold_fetch"], 1)
            g._inflight_bytes = 300 * MB                                      # over the 256 MB cap: the per-key cap must NOT decline in wait mode
            b.batched_get_blocking(keys[:2])                                  # a sync read: 128 MB in ~0 s -> a huge service rate -> fetch
            self.assertGreater(g.stats["wait_svc_mbps"], 0)
            g._inflight_bytes = 0
            with g._lock:
                g._svc_bps = 400e6                                            # 400 MB/s: 1.5 GB takes 3.75 s > 1.84 s recompute -> decline
            b.pinned.clear()
            self.assertEqual(b.batched_contains(keys, pin=True), 0)
            self.assertEqual(len(b.unpinned), 24); self.assertEqual(g.stats["wait_defer"], 1); self.assertEqual(g.stats["gate_deferred"], 1)
        finally:
            for k in list(_sys.modules):
                if k == "lmcache" or k.startswith("lmcache."):
                    del _sys.modules[k]
            g._inflight_bytes = 0

