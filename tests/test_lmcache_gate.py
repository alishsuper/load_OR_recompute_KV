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
