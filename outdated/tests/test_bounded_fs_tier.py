"""Tests for the capacity-bounded filesystem tier.

The safety property under test is narrow but critical: a file may never be
unlinked while any live request could still act on it, because vLLM asserts on
transfer failure (`offloading/worker.py:341`) and would take down EngineCore.
"""
import os
import tempfile
import unittest
from collections import OrderedDict
from unittest import mock

import bounded_fs_tier
from bounded_fs_tier import BoundedFileSystemTierManager


class FakeJob:
    def __init__(self, job_id, keys):
        self.job_id = job_id
        self.keys = keys
        self.block_ids = list(range(len(keys)))


class FakeResult:
    def __init__(self, job_id, success=True):
        self.job_id = job_id
        self.success = success


class FakeMapper:
    def __init__(self, root):
        self.root = root

    def get_file_name(self, key):
        return os.path.join(self.root, key.hex())


def make_tier(capacity_blocks, block_size=1024):
    """Build the manager without running vLLM's __init__ (needs a real mmap)."""
    tier = BoundedFileSystemTierManager.__new__(BoundedFileSystemTierManager)
    tmp = tempfile.mkdtemp()
    tier.file_mapper = FakeMapper(tmp)
    tier.tier_type = "rlkv_fs"
    tier._block_size = block_size
    tier._lookup_manager = mock.Mock(_lookup_state={})
    import threading
    tier._lock = threading.Lock()
    tier._capacity_blocks = capacity_blocks
    tier._resident = OrderedDict()
    tier._jobs = {}
    from collections import Counter
    tier._job_pins = Counter()
    # substrate v4 attributes (always set by the real __init__)
    tier._sync_lookup = True
    tier._read_bypass = False
    tier._fetch_gate_bytes = 0
    tier._inflight_load_bytes = 0
    tier._recent_hits = OrderedDict()
    tier._recent_hits_ttl = 60.0
    tier._store_backlog_cap = 4 * 1024**3
    tier._fetch_gate_adaptive = False
    tier._fetch_gate_wait_s = 0.5
    tier._fetch_gate_cap_lo = 64 * 1024**2
    tier._fetch_gate_cap_hi = 2 * 1024**3
    tier._load_rate = bounded_fs_tier.LoadRateWindow(2.0)
    tier._bandit = None
    tier._bandit_ctx = {}
    tier._bandit_job = {}
    tier._inflight_store_bytes = 0
    tier._synthetic_finished = []
    # store-admission attributes (T21, always set by the real __init__; the fixture lagged behind and every
    # lookup() in these suites errored on _note_seen -- found 2026-09-03 while adding the hold-last-rate tests)
    tier._admit_min_seen = 0
    tier._admit_track = 0
    tier._seen = OrderedDict()
    # T66 stage B (09-09). The manager self-initialises these, but setting them here keeps the fixture honest about
    # what a real object carries -- this file's own history is a fixture drifting behind __init__ until every
    # lookup() in three suites errored.
    tier._admit_refs = 0
    tier._admit_seen_at = OrderedDict()
    tier._admit_flip_frac = 0.0
    tier._admit_flip_rng = __import__("random").Random(66)
    tier._admit_log_path = ""
    tier._admit_log_buf = []
    tier.stats = {k: 0 for k in (
        "stores", "store_failed", "loads", "evicted", "evict_bytes",
        "evict_short", "unlink_failed", "resident_peak")}
    return tier, tmp


def key(i):
    return bytes([i]) + b"\x00\x00\x00\x00"


def store(tier, keys, job_id=1, success=True, make_files=True):
    if make_files:
        for k in keys:
            with open(tier.file_mapper.get_file_name(k), "wb") as f:
                f.write(b"x")
    with mock.patch.object(BoundedFileSystemTierManager.__bases__[0],
                           "submit_store", lambda self, jm: None):
        tier.submit_store(FakeJob(job_id, keys))
    with mock.patch.object(BoundedFileSystemTierManager.__bases__[0],
                           "get_finished_jobs",
                           lambda self: [FakeResult(job_id, success)]):
        tier.get_finished_jobs()


class TestCapacity(unittest.TestCase):
    def test_evicts_down_to_capacity(self):
        tier, _ = make_tier(2)
        store(tier, [key(1), key(2), key(3), key(4)])
        self.assertEqual(len(tier._resident), 2)
        self.assertEqual(tier.stats["evicted"], 2)

    def test_evicts_in_lru_order(self):
        tier, _ = make_tier(2)
        store(tier, [key(1), key(2), key(3)], job_id=1)
        # key(1) is coldest and should be the one to go.
        self.assertNotIn(key(1), tier._resident)
        self.assertIn(key(3), tier._resident)

    def test_touch_protects_from_eviction(self):
        tier, _ = make_tier(2)
        store(tier, [key(1), key(2)], job_id=1)
        with mock.patch.object(BoundedFileSystemTierManager.__bases__[0],
                               "touch", lambda self, k, r: None):
            tier.touch([key(1)], mock.Mock())      # key(1) now MRU
        store(tier, [key(3)], job_id=2)
        self.assertIn(key(1), tier._resident)
        self.assertNotIn(key(2), tier._resident)

    def test_unbounded_capacity_never_evicts(self):
        tier, _ = make_tier(0)   # 0 == stock unbounded behaviour
        store(tier, [key(i) for i in range(1, 20)])
        self.assertEqual(len(tier._resident), 19)
        self.assertEqual(tier.stats["evicted"], 0)

    def test_deletes_the_actual_file(self):
        tier, root = make_tier(1)
        store(tier, [key(1), key(2)])
        self.assertFalse(os.path.exists(tier.file_mapper.get_file_name(key(1))))
        self.assertTrue(os.path.exists(tier.file_mapper.get_file_name(key(2))))

    def test_failed_store_is_not_tracked_as_resident(self):
        tier, _ = make_tier(10)
        store(tier, [key(1)], success=False, make_files=False)
        self.assertEqual(len(tier._resident), 0)
        self.assertEqual(tier.stats["store_failed"], 1)


class TestPinning(unittest.TestCase):
    """The safety contract: never unlink something a live request may use."""

    def test_inflight_load_is_never_evicted(self):
        tier, _ = make_tier(1)
        store(tier, [key(1), key(2)], job_id=1)
        # key(2) survived and is now the coldest resident block, so LRU would
        # pick it next. Start loading it: the tier must skip it and take the
        # newer block instead, staying at capacity WITHOUT breaking the pin.
        with mock.patch.object(BoundedFileSystemTierManager.__bases__[0],
                               "submit_load", lambda self, jm: None):
            tier.submit_load(FakeJob(9, [key(2)]))
        store(tier, [key(3)], job_id=2)
        self.assertTrue(os.path.exists(tier.file_mapper.get_file_name(key(2))),
                        "evicted a block with a load in flight")
        self.assertNotIn(key(3), tier._resident)
        self.assertEqual(tier.stats["evict_short"], 0,
                         "an unpinned victim was available; no shortfall")

    def test_cached_lookup_hit_is_never_evicted(self):
        tier, _ = make_tier(1)
        store(tier, [key(1), key(2)], job_id=1)
        # vLLM has told a live request that key(2) is present.
        tier._lookup_manager._lookup_state = {key(2): object()}
        store(tier, [key(3)], job_id=2)
        self.assertTrue(os.path.exists(tier.file_mapper.get_file_name(key(2))),
                        "evicted a block behind a cached positive lookup")

    def test_over_capacity_rather_than_unsafe_eviction(self):
        tier, _ = make_tier(1)
        store(tier, [key(1), key(2)], job_id=1)
        # Pin EVERY resident block, including the one about to arrive, so no
        # safe victim exists at all. Capacity must yield, not the contract.
        tier._lookup_manager._lookup_state = {key(2): 1, key(3): 1}
        store(tier, [key(3)], job_id=2)
        self.assertGreater(len(tier._resident), tier._capacity_blocks)
        self.assertGreater(tier.stats["evict_short"], 0)
        self.assertEqual(tier.stats["evicted"], 1,  # only the original key(1)
                         "unlinked a pinned block")

    def test_pin_released_after_load_completes(self):
        tier, _ = make_tier(1)
        store(tier, [key(1), key(2)], job_id=1)
        with mock.patch.object(BoundedFileSystemTierManager.__bases__[0],
                               "submit_load", lambda self, jm: None):
            tier.submit_load(FakeJob(9, [key(2)]))
        with mock.patch.object(BoundedFileSystemTierManager.__bases__[0],
                               "get_finished_jobs",
                               lambda self: [FakeResult(9, True)]):
            tier.get_finished_jobs()
        self.assertEqual(len(tier._job_pins), 0)
        store(tier, [key(3)], job_id=2)
        self.assertLessEqual(len(tier._resident), 1)


class TestVllmInternals(unittest.TestCase):
    """Fail loudly if the vLLM internals this depends on move.

    Every one of these is load-bearing for the safety contract, and each was
    verified against vllm 0.26.0 by reading the source.
    """

    def test_lookup_state_attribute_exists(self):
        from vllm.v1.kv_offload.tiering.async_lookup import AsyncLookupManager
        self.assertIn("_lookup_state", AsyncLookupManager.__init__.__code__.co_names,
                      "AsyncLookupManager._lookup_state renamed -- SSD eviction "
                      "can now race a cached lookup")

    def test_transfer_failure_still_unsupported(self):
        """If vLLM ever tolerates failed loads, the pinning could relax."""
        import inspect
        from vllm.distributed.kv_transfer.kv_connector.v1.offloading import worker
        src = inspect.getsource(worker)
        self.assertIn("assert transfer_result.success", src,
                      "vLLM may now support job failures -- revisit whether "
                      "eviction still needs to be strictly race-free")

    def test_fs_tier_still_unbounded(self):
        """The premise of this whole module."""
        import inspect
        from vllm.v1.kv_offload.tiering.fs import manager
        src = inspect.getsource(manager.FileSystemTierManager)
        for token in ("capacity", "max_bytes", "evict"):
            self.assertNotIn(token, src.lower(),
                             f"upstream fs tier now mentions {token!r} -- it may "
                             "have gained eviction; re-check this subclass")

    def test_touch_hook_exists(self):
        from vllm.v1.kv_offload.tiering.base import SecondaryTierManager
        self.assertTrue(hasattr(SecondaryTierManager, "touch"))

    def test_registered_under_rlkv_fs(self):
        import rlkv_engine_ext
        from vllm.v1.kv_offload.tiering.factory import SecondaryTierFactory
        rlkv_engine_ext._register_bounded_tier()
        rlkv_engine_ext._register_bounded_tier()   # idempotent
        cls = SecondaryTierFactory.get_tier_class({"type": "rlkv_fs"})
        self.assertIs(cls, BoundedFileSystemTierManager)


class TestRanker(unittest.TestCase):
    def tearDown(self):
        bounded_fs_tier.set_victim_ranker(None)

    def test_policy_ranker_chooses_victims(self):
        tier, _ = make_tier(2)
        # Reverse the coldest-first window: evict the HOTTEST instead.
        bounded_fs_tier.set_victim_ranker(lambda cands, n: list(reversed(cands)))
        store(tier, [key(1), key(2), key(3)], job_id=1)
        self.assertNotIn(key(3), tier._resident)
        self.assertIn(key(1), tier._resident)


if __name__ == "__main__":
    unittest.main()


class TestPolicyIntegration(unittest.TestCase):
    """The adapter must aim policies at SSD eviction, and keep the tracker
    sighted so score-based policies do not degenerate to LRU."""

    def setUp(self):
        import rlkv_engine_ext
        self.ext = rlkv_engine_ext

    def tearDown(self):
        bounded_fs_tier.set_victim_ranker(None)
        bounded_fs_tier.set_tier_observer(None, None)

    def _adapter(self, policy_name):
        with mock.patch.object(self.ext, "DEFAULT_POLICY", policy_name):
            return self.ext.PolicyBackedCachePolicy(64)

    def test_ranker_installed_for_real_policy(self):
        self._adapter("pcr_lookahead_lru")
        self.assertIsNotNone(bounded_fs_tier._rank_victims)
        self.assertIsNotNone(bounded_fs_tier._on_store)

    def test_policy_none_leaves_tier_lru(self):
        self._adapter("none")
        self.assertIsNone(bounded_fs_tier._rank_victims)

    def test_ranker_never_shrinks_the_victim_pool(self):
        """A policy that drops candidates must not make an overshoot
        unfixable -- unranked keys follow in coldest-first order."""
        adapter = self._adapter("standard_lru")
        adapter.policy.rank_eviction = lambda tier, candidates=None: list(candidates)[:1]
        cands = [key(1), key(2), key(3)]
        out = bounded_fs_tier._rank_victims(cands, 3)
        self.assertCountEqual(out, cands)

    def test_ssd_residency_preserves_block_history(self):
        """The regression this guards: DRAM eviction used to delete a block's
        hit counts even though the block still lived on SSD."""
        adapter = self._adapter("bayesian_reuse")
        k = key(7)
        sk = adapter._k(k)
        adapter.insert(k, mock.Mock(ref_cnt=0))
        adapter.touch([k], None)
        bounded_fs_tier._on_store([k])          # cascaded to SSD
        adapter.remove(k)                        # evicted from DRAM
        info = adapter.tracker.get(sk)
        self.assertIsNotNone(info, "block history lost while still on SSD")
        self.assertGreater(info.hits, 0)

    def test_ssd_evict_drops_history(self):
        adapter = self._adapter("bayesian_reuse")
        k = key(8)
        sk = adapter._k(k)
        adapter.insert(k, mock.Mock(ref_cnt=0))
        bounded_fs_tier._on_store([k])
        adapter.remove(k)
        bounded_fs_tier._on_evict(k)
        self.assertIsNone(adapter.tracker.get(sk))
