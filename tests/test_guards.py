"""Regression tests for the substrate guards (clamp, guard #4/#4b, read bypass).

Two classes of protection:
1. CONTRACT tests -- the guards install against the *currently installed* vLLM.
   The guards fail soft by design (a vLLM upgrade that renames internals logs
   one warning and runs UNGUARDED); these tests turn that silent degradation
   into a red suite.
2. BEHAVIOR tests -- the decision logic, on duck-typed instances, ported from
   the one-off verification scripts that originally validated each fix.
"""
import os
import sys
import unittest

sys.argv = [sys.argv[0]]
import rlkv_engine_ext as ext  # noqa: E402


class TestGuardContracts(unittest.TestCase):
    """A vLLM upgrade that breaks a monkeypatch target must fail HERE, loudly."""

    def test_clamp_installs(self):
        from vllm.distributed.kv_transfer.kv_connector.v1.offloading.scheduler \
            import RequestOffloadState as RS
        ext._install_storable_chunks_clamp()
        self.assertTrue(getattr(RS, "_rlkv_chunks_clamped", False),
                        "clamp did not install -- vLLM internals moved?")

    def test_transfer_guard_installs(self):
        from vllm.distributed.kv_transfer.kv_connector.v1.offloading.scheduler \
            import OffloadingConnectorScheduler as S
        ext._install_transfer_stuck_guard(stuck_s=60.0)
        self.assertTrue(getattr(S, "_rlkv_transfer_guarded", False),
                        "guard #4/#4b did not install -- vLLM internals moved?")

    def test_vllm_shapes_the_guards_depend_on(self):
        import inspect
        from vllm.distributed.kv_transfer.kv_connector.v1.offloading import scheduler as m
        S = m.OffloadingConnectorScheduler
        self.assertTrue(hasattr(S, "get_num_new_matched_tokens"))
        self.assertTrue(hasattr(S, "update_connector_output"))
        src = inspect.getsource(m)
        for needle in ("_chunks_being_loaded", "transfer_jobs",
                       "completed_jobs", "_remove_pending_job"):
            self.assertIn(needle, src,
                          f"'{needle}' gone from vLLM scheduler -- guards blind")

    def test_read_bypass_env_is_read_by_tier(self):
        import inspect, bounded_fs_tier
        self.assertIn("RLKV_TIER_READ_BYPASS",
                      inspect.getsource(bounded_fs_tier))


class TestClampBehavior(unittest.TestCase):
    """Ported from the 2026-08-19 verification: clamp = min(token-derived,
    blocks-available); the assertion fires exactly when unclamped > avail."""

    def _fake(self, nblocks):
        from vllm.distributed.kv_transfer.kv_connector.v1.offloading.scheduler \
            import RequestOffloadState as RS
        ext._install_storable_chunks_clamp()

        class GS:
            def __init__(s, n): s.block_ids = list(range(n))

        class Cfg:
            blocks_per_chunk = 4

        class Req:
            num_prompt_tokens = 10_000

        f = object.__new__(RS)
        f.config = Cfg(); f.req = Req(); f.group_states = (GS(nblocks),)
        return f, RS

    def test_clamp_math(self):
        class GC:
            tokens_per_chunk = 64
            is_eagle_group = False
        for nblocks, tokens, want in [(40, 640, 10), (40, 1280, 10),
                                      (0, 640, 0), (12, 640, 3),
                                      (400, 640, 10)]:
            f, RS = self._fake(nblocks)
            got = RS.storable_chunks(f, GC, tokens)
            self.assertEqual(got, want, (nblocks, tokens))
            self.assertLessEqual(got, nblocks // 4,
                                 "clamped count exceeds available blocks")


class TestChunkPurgeSemantics(unittest.TestCase):
    """Guard #4b's aging rule: keys persisting across a snapshot interval are
    purged; fresh keys survive one cycle; late load completion is a no-op."""

    def test_snapshot_purge(self):
        state = {"chunks_snap": None}
        T = 0.0  # everything is instantly stale for the test

        def tick(cbl, now):
            snap = state.get("chunks_snap")
            if snap is None:
                state["chunks_snap"] = (now, frozenset(cbl)); return set()
            if now - snap[0] > T:
                stale = snap[1] & set(cbl)
                cbl.difference_update(stale)
                state["chunks_snap"] = (now, frozenset(cbl))
                return stale
            return set()

        cbl = {"k1", "k2"}
        self.assertEqual(tick(cbl, 0.0), set())          # snapshot only
        cbl.add("k3")                                     # fresh key
        self.assertEqual(tick(cbl, 1.0), {"k1", "k2"})   # persistent purged
        self.assertEqual(cbl, {"k3"})
        self.assertEqual(tick(cbl, 2.0), {"k3"})
        cbl2 = set(); cbl2.difference_update({"gone"})     # late completion
        self.assertEqual(cbl2, set())


if __name__ == "__main__":
    unittest.main()
