"""
Tests for the PolicyBackedCachePolicy adapter.

The atomicity contract on evict() is the dangerous part: vLLM's manager
assumes that if evict(n) cannot produce exactly n blocks it returns None
having changed NOTHING. A partial eviction would corrupt the offloading
manager's accounting inside a live engine, so it is asserted here rather
than discovered in a server log.
"""
import os
import unittest

os.environ.setdefault("RLKV_POLICY", "standard_lru")


class FakeBlock:
    """Stand-in for vLLM's BlockStatus (a ctypes.Structure)."""

    def __init__(self, block_id: int, ref_cnt: int = 0):
        self.block_id = block_id
        self.ref_cnt = ref_cnt


def make_policy(name: str, capacity: int = 100):
    import rlkv_engine_ext
    rlkv_engine_ext.DEFAULT_POLICY = name
    return rlkv_engine_ext.PolicyBackedCachePolicy(capacity)


class TestAdapterBasics(unittest.TestCase):
    def test_insert_get_remove(self):
        p = make_policy("standard_lru")
        b = FakeBlock(1)
        p.insert(b"\x01", b)
        self.assertIs(p.get(b"\x01"), b)
        p.remove(b"\x01")
        self.assertIsNone(p.get(b"\x01"))

    def test_insert_with_pending_refcnt_is_not_evictable(self):
        p = make_policy("standard_lru")
        p.insert(b"\x01", FakeBlock(1, ref_cnt=-1))  # store in flight
        self.assertNotIn(b"\x01", p.evictable_blocks)

    def test_mark_evictable_roundtrip(self):
        p = make_policy("standard_lru")
        p.insert(b"\x01", FakeBlock(1, ref_cnt=-1))
        p.mark_evictable(b"\x01")
        self.assertIn(b"\x01", p.evictable_blocks)
        p.mark_non_evictable(b"\x01")
        self.assertNotIn(b"\x01", p.evictable_blocks)


class TestEvictAtomicity(unittest.TestCase):
    def test_zero_eviction_returns_empty(self):
        p = make_policy("standard_lru")
        self.assertEqual(p.evict(0, set()), [])

    def test_insufficient_candidates_returns_none_and_changes_nothing(self):
        p = make_policy("standard_lru")
        for i in range(2):
            p.insert(bytes([i]), FakeBlock(i))
        before_evictable = list(p.evictable_blocks)
        before_blocks = dict(p.blocks)
        self.assertIsNone(p.evict(5, set()))
        self.assertEqual(list(p.evictable_blocks), before_evictable)
        self.assertEqual(p.blocks, before_blocks)

    def test_protected_blocks_are_never_evicted(self):
        p = make_policy("standard_lru")
        for i in range(3):
            p.insert(bytes([i]), FakeBlock(i))
        out = p.evict(2, protected={bytes([0])})
        self.assertIsNotNone(out)
        self.assertNotIn(bytes([0]), [k for k, _ in out])
        self.assertIn(bytes([0]), p.blocks)

    def test_protected_reduces_candidates_below_n_returns_none(self):
        p = make_policy("standard_lru")
        for i in range(3):
            p.insert(bytes([i]), FakeBlock(i))
        # 3 blocks, 2 protected -> only 1 candidate, asked for 2
        self.assertIsNone(p.evict(2, protected={bytes([0]), bytes([1])}))
        self.assertEqual(len(p.blocks), 3)

    def test_successful_eviction_removes_exactly_n(self):
        p = make_policy("standard_lru")
        for i in range(5):
            p.insert(bytes([i]), FakeBlock(i))
        out = p.evict(3, set())
        self.assertEqual(len(out), 3)
        self.assertEqual(len(p.blocks), 2)
        self.assertEqual(len(p.evictable_blocks), 2)

    def test_lru_order_respected_by_default(self):
        p = make_policy("standard_lru")
        for i in range(3):
            p.insert(bytes([i]), FakeBlock(i))
        out = p.evict(1, set())
        self.assertEqual(out[0][0], bytes([0]), "coldest should go first")


class TestPolicyInfluencesEviction(unittest.TestCase):
    def test_pcr_protects_blocks_needed_by_queued_requests(self):
        import queue_inspector
        from baselines import QueuedRequest

        p = make_policy("pcr_lookahead_lru")
        for i in range(3):
            p.insert(bytes([i]), FakeBlock(i))

        # Block 0 is coldest by LRU, but a queued request needs it.
        needed = bytes([0]).hex()
        queue_inspector.INSPECTOR.snapshot = queue_inspector.QueueSnapshot(
            requests=(QueuedRequest("r1", (needed,)),))
        try:
            out = p.evict(1, set())
            self.assertNotEqual(
                out[0][0], bytes([0]),
                "PCR must protect a queued block from being evicted first")
        finally:
            queue_inspector.INSPECTOR.snapshot = queue_inspector.QueueSnapshot()

    def test_ranking_bug_cannot_starve_eviction(self):
        """A policy returning a short/garbage ranking must still evict n."""
        p = make_policy("standard_lru")
        for i in range(4):
            p.insert(bytes([i]), FakeBlock(i))

        class BadPolicy:
            name = "bad"
            def observe_queue(self, q): ...
            def rank_eviction(self, tier, candidates=None): return []  # drops all
            def on_evicted(self, *a): ...
            def on_hit(self, *a): ...

        p.policy = BadPolicy()
        out = p.evict(2, set())
        self.assertIsNotNone(out, "fallback must cover a broken ranking")
        self.assertEqual(len(out), 2)



class TestKeySpaceAlignment(unittest.TestCase):
    """
    Regression test for a silent, result-destroying bug.

    OffloadKey = block_hash + group_idx.to_bytes(4). Request.block_hashes are
    raw BlockHash bytes with NO group suffix. Hashing the full OffloadKey made
    the adapter's key space disjoint from queue_inspector's, so PCR's
    look-ahead set never matched a cached block and PCR silently behaved
    exactly like LRU -- a null result with no error anywhere.
    """

    def test_adapter_key_matches_raw_block_hash(self):
        import rlkv_engine_ext
        from queue_inspector import _key_to_str

        block_hash = bytes.fromhex("deadbeefcafe")
        group_idx = 0
        offload_key = block_hash + group_idx.to_bytes(4, "big", signed=False)

        adapter_key = rlkv_engine_ext.PolicyBackedCachePolicy._k(offload_key)
        queue_key = _key_to_str(block_hash)
        self.assertEqual(adapter_key, queue_key,
                         "adapter and queue_inspector must share a key space")

    def test_group_suffix_does_not_change_key(self):
        import rlkv_engine_ext
        bh = bytes.fromhex("0011223344")
        k0 = rlkv_engine_ext.PolicyBackedCachePolicy._k(bh + (0).to_bytes(4, "big"))
        k1 = rlkv_engine_ext.PolicyBackedCachePolicy._k(bh + (7).to_bytes(4, "big"))
        self.assertEqual(k0, k1, "same block in different groups -> same key")


class TestEvictWindowing(unittest.TestCase):
    """Ranking is bounded to the coldest window; correctness must survive it."""

    def test_large_candidate_set_still_evicts_exactly_n(self):
        p = make_policy("standard_lru", capacity=20000)
        for i in range(3000):
            p.insert(i.to_bytes(8, "big"), FakeBlock(i))
        out = p.evict(5, set())
        self.assertIsNotNone(out)
        self.assertEqual(len(out), 5)
        self.assertEqual(len(p.blocks), 2995)

    def test_windowing_preserves_lru_victim_choice(self):
        p = make_policy("standard_lru", capacity=20000)
        for i in range(2000):
            p.insert(i.to_bytes(8, "big"), FakeBlock(i))
        out = p.evict(3, set())
        self.assertEqual([k for k, _ in out],
                         [i.to_bytes(8, "big") for i in range(3)],
                         "coldest three must still be the victims")

    def test_window_does_not_break_atomicity_when_short(self):
        p = make_policy("pcr_lookahead_lru", capacity=20000)
        for i in range(10):
            p.insert(i.to_bytes(8, "big"), FakeBlock(i))
        self.assertIsNone(p.evict(50, set()))
        self.assertEqual(len(p.blocks), 10)


class TestRegretAccounting(unittest.TestCase):
    """`regret` is the metric the DRAM sweep is gated on.

    vLLM's "External prefix cache hit rate" sums DRAM and SSD hits, so a block
    this policy evicted is still counted as a hit once it is reloaded from SSD
    -- which is why every policy reported 14.5% in the Phase 1 runs. Regret
    (evictions that had to be undone) is the only DRAM-vs-SSD signal available
    at the CachePolicy interface, so its accounting is asserted here.
    """

    def _fill(self, p, n, start=0):
        for i in range(start, start + n):
            p.insert(i.to_bytes(8, "big"), FakeBlock(i))

    def test_reinserting_an_evicted_block_counts_as_regret(self):
        p = make_policy("standard_lru")
        self._fill(p, 5)
        p.evict(2, set())          # evicts blocks 0 and 1
        self.assertEqual(p.stats["regret"], 0)
        p.insert((0).to_bytes(8, "big"), FakeBlock(0))
        self.assertEqual(p.stats["regret"], 1)

    def test_first_insert_is_never_regret(self):
        p = make_policy("standard_lru")
        self._fill(p, 5)
        self.assertEqual(p.stats["regret"], 0)

    def test_regret_is_counted_once_per_eviction(self):
        """Re-inserting twice without an intervening eviction is one mistake,
        not two -- otherwise a hot block inflates regret on every store."""
        p = make_policy("standard_lru")
        self._fill(p, 5)
        p.evict(1, set())
        key = (0).to_bytes(8, "big")
        p.insert(key, FakeBlock(0))
        p.remove(key)
        p.insert(key, FakeBlock(0))
        self.assertEqual(p.stats["regret"], 1)

    def test_evicted_set_is_bounded(self):
        import rlkv_engine_ext
        p = make_policy("standard_lru", capacity=50_000)
        bound = rlkv_engine_ext._EVICTED_SET_MAX
        self._fill(p, bound + 100)
        p.evict(bound + 100, set())
        self.assertLessEqual(len(p._evicted), bound)

    def test_stats_emission_does_not_raise(self):
        p = make_policy("standard_lru")
        self._fill(p, 10)
        p._emit_stats()   # must not divide by zero at 0 evicted / 0 sched calls

    def test_stats_cover_the_whole_run_not_just_evictions(self):
        """Emission must not be driven by eviction cadence. It once was, and a
        32-request probe emitted exactly once at scheduler step 135, reporting
        q_busy over the run's opening window instead of the run."""
        p = make_policy("standard_lru")
        names = [t.name for t in __import__("threading").enumerate()]
        self.assertIn("rlkv-stats", names)


class FakeMapper:
    """Stands in for vLLM's FileMapper: key -> path, existence by set."""

    def __init__(self, held: set[bytes], root: str = "/ssd"):
        self.held = held

    def get_file_name(self, key) -> str:
        return f"/ssd/{key.hex()}.bin"


class FakeTier:
    """Filesystem-style secondary tier.

    `lookup` deliberately RAISES. The prefetch pass must never call it: that
    path caches its answer in AsyncLookupManager._lookup_state forever and is
    shared with the engine, so a speculative call poisons the engine's own
    later lookups. Raising turns a regression into a test failure instead of a
    silent cache-hit loss in production.
    """

    def __init__(self, held: set[bytes]):
        self.held = held
        self.file_mapper = FakeMapper(held)

    def lookup(self, key, ctx):
        raise AssertionError(
            "prefetch must not call tier.lookup() -- it poisons the shared "
            "AsyncLookupManager cache")


class FakeAdapter:
    def __init__(self, in_dram: set[bytes]):
        self.blocks = {k: None for k in in_dram}


class FakeManager:
    """Enough of TieringOffloadingManager for the prefetch pass."""

    def __init__(self, on_ssd: set[bytes], in_dram: set[bytes] = frozenset(),
                 accept: bool = True):
        self.secondary_tiers = [FakeTier(on_ssd)]
        self.accept = accept
        self.promoted: list[bytes] = []
        self._in_dram = set(in_dram)

    def _initiate_promotion(self, tier, key, ctx):
        if not self.accept:
            return False
        self.promoted.append(key)
        return True


def _key(i: int) -> bytes:
    return i.to_bytes(8, "big") + (0).to_bytes(4, "big")


def _hex(i: int) -> str:
    return i.to_bytes(8, "big").hex()


class TestPrefetch(unittest.TestCase):
    """PCR technique 3. Bugs here corrupt the offloading manager's accounting
    inside a live engine, so the contract is asserted rather than discovered.
    """

    def setUp(self):
        import baselines
        import queue_inspector
        import rlkv_engine_ext
        from tier_tracker import Tier, TierTracker
        self.ext = rlkv_engine_ext
        self.pf = rlkv_engine_ext._Prefetcher()
        self.tracker = TierTracker({Tier.DRAM: 1000})
        self.baselines = baselines
        # A queue of one request needing blocks 0..4.
        queue_inspector.INSPECTOR.snapshot = queue_inspector.QueueSnapshot(
            requests=(baselines.QueuedRequest(
                req_id="r0", block_hashes=tuple(_hex(i) for i in range(5))),),
            version=1)

    def _policy(self, name, in_dram: set = frozenset()):
        p = self.baselines.make_policy(name, self.tracker)
        self.pf.policy = p
        self.pf.adapter = FakeAdapter(set(in_dram))
        p.observe_queue(
            __import__("queue_inspector").INSPECTOR.current())
        return p

    def _run(self, mgr):
        """Run one prefetch pass with SSD residency backed by the fake tiers.

        Residency is decided by os.path.exists over FileMapper paths -- the
        same predicate vLLM's own FileSystemTierManager.batch_lookup uses --
        so the fake intercepts exactly that.
        """
        from unittest import mock
        held = set()
        for t in mgr.secondary_tiers:
            held |= getattr(t, "held", set())
        paths = {f"/ssd/{k.hex()}.bin" for k in held}
        with mock.patch("rlkv_engine_ext.os.path.exists",
                        side_effect=lambda p: p in paths):
            self.pf._maybe_prefetch(mgr)

    def test_pcr_prefetches_queued_blocks_present_on_ssd(self):
        self._policy("pcr_lookahead_lru")
        mgr = FakeManager(on_ssd={_key(i) for i in range(5)})
        self._run(mgr)
        self.assertEqual(len(mgr.promoted), 5)
        # Soonest-needed first: block_idx order within the one queued request.
        self.assertEqual(mgr.promoted[0], _key(0))

    def test_prefetch_never_calls_tier_lookup(self):
        """The poisoning regression guard. tier.lookup() answers through
        AsyncLookupManager, which caches per key FOREVER and shares that cache
        with the engine -- a speculative call makes the engine's own later
        lookup return a stale miss and skip a real promotion. FakeTier.lookup
        raises, so any reintroduction fails here instead of silently costing
        cache hits in production."""
        self._policy("pcr_lookahead_lru")
        mgr = FakeManager(on_ssd={_key(i) for i in range(5)})
        self._run(mgr)                      # FakeTier.lookup would raise
        self.assertEqual(len(mgr.promoted), 5)

    def test_lru_declines_to_prefetch(self):
        """No prefetching is StandardLRU's defining contrast against PCR; if
        it silently started prefetching the comparison would be meaningless."""
        self._policy("standard_lru")
        mgr = FakeManager(on_ssd={_key(i) for i in range(5)})
        self._run(mgr)
        self.assertEqual(mgr.promoted, [])

    def test_blocks_already_in_dram_are_not_prefetched(self):
        self._policy("pcr_lookahead_lru", in_dram={_key(0), _key(1)})
        mgr = FakeManager(on_ssd={_key(i) for i in range(5)})
        self._run(mgr)
        self.assertNotIn(_key(0), mgr.promoted)
        self.assertNotIn(_key(1), mgr.promoted)
        self.assertEqual(self.pf.stats["in_dram"], 2)

    def test_blocks_on_no_tier_are_not_prefetched(self):
        """Promoting a block nothing holds would allocate a DRAM slot for data
        that never arrives."""
        self._policy("pcr_lookahead_lru")
        mgr = FakeManager(on_ssd={_key(2)})
        self._run(mgr)
        self.assertEqual(mgr.promoted, [_key(2)])

    def test_absent_blocks_are_not_marked_seen(self):
        """A block missing from SSD now may be written later in the run; if it
        were marked seen it could never be prefetched again."""
        self._policy("pcr_lookahead_lru")
        mgr = FakeManager(on_ssd=set())
        self._run(mgr)
        self.assertEqual(len(self.pf._seen), 0)
        # ... and it becomes prefetchable once the block lands on SSD.
        mgr.secondary_tiers[0].held.add(_key(3))
        self.pf._queue_version = -1
        self._run(mgr)
        self.assertEqual(mgr.promoted, [_key(3)])

    def test_full_primary_tier_stops_prefetching(self):
        self._policy("pcr_lookahead_lru")
        mgr = FakeManager(on_ssd={_key(i) for i in range(5)}, accept=False)
        self._run(mgr)
        self.assertEqual(mgr.promoted, [])
        self.assertEqual(self.pf.stats["full"], 1)

    def test_budget_is_respected(self):
        self._policy("pcr_lookahead_lru")
        saved = self.ext._PREFETCH_PER_STEP
        self.ext._PREFETCH_PER_STEP = 2
        try:
            mgr = FakeManager(on_ssd={_key(i) for i in range(5)})
            self._run(mgr)
            self.assertEqual(len(mgr.promoted), 2)
        finally:
            self.ext._PREFETCH_PER_STEP = saved

    def test_tier_without_file_mapper_is_skipped_safely(self):
        """A non-filesystem tier offers no side-effect-free residency check.
        Skipping it is correct; calling its lookup() is not."""
        class OpaqueTier:
            def lookup(self, key, ctx):
                raise AssertionError("must not be called")

        self._policy("pcr_lookahead_lru")
        mgr = FakeManager(on_ssd=set())
        mgr.secondary_tiers = [OpaqueTier()]
        self._run(mgr)
        self.assertEqual(mgr.promoted, [])
        self.assertEqual(self.pf.stats["unknown"], 5)

    def test_unchanged_queue_is_not_rescanned(self):
        """The pass runs every scheduler step; rescanning a static queue is
        the same hot-path mistake that stalled eviction."""
        self._policy("pcr_lookahead_lru")
        mgr = FakeManager(on_ssd={_key(i) for i in range(5)})
        self._run(mgr)
        n = len(mgr.promoted)
        self._run(mgr)                  # same queue version
        self.assertEqual(len(mgr.promoted), n)

    def test_already_promoted_keys_are_not_reissued(self):
        self._policy("pcr_lookahead_lru")
        mgr = FakeManager(on_ssd={_key(i) for i in range(5)})
        self._run(mgr)
        n = len(mgr.promoted)
        self.pf._queue_version = -1     # force a fresh scan
        self._run(mgr)
        self.assertEqual(len(mgr.promoted), n)

    def test_empty_queue_is_a_no_op(self):
        import queue_inspector
        self._policy("pcr_lookahead_lru")
        queue_inspector.INSPECTOR.snapshot = queue_inspector.QueueSnapshot(
            requests=(), version=99)
        mgr = FakeManager(on_ssd={_key(i) for i in range(5)})
        self._run(mgr)
        self.assertEqual(mgr.promoted, [])

    def test_no_policy_is_a_no_op(self):
        self.pf.policy = None
        mgr = FakeManager(on_ssd={_key(i) for i in range(5)})
        self._run(mgr)
        self.assertEqual(mgr.promoted, [])

    def test_prefetch_refreshes_the_policy_queue_view(self):
        """PCR ranks prefetch candidates against its needed-set, which is only
        populated by observe_queue. That used to be called ONLY from evict(),
        which fires when DRAM needs space -- uncorrelated with the queue being
        non-empty. A live probe caught the result: q_busy=0.054 meant nearly
        every evict() observed an empty queue, overwrote the needed-set with
        {}, and left prefetch ranking 0 of 5,064 candidates."""
        p = self.baselines.make_policy("pcr_lookahead_lru", self.tracker)
        self.pf.policy = p
        self.pf.adapter = FakeAdapter(set())
        # Simulate eviction having last observed an EMPTY queue.
        p.observe_queue([])
        self.ext._queue_sync_version = -1
        self.assertEqual(p._needed, {})

        mgr = FakeManager(on_ssd={_key(i) for i in range(5)})
        self._run(mgr)
        self.assertEqual(len(mgr.promoted), 5,
                         "prefetch must refresh the queue view itself")

    def test_queue_sync_is_once_per_step(self):
        """observe_queue is ~13k operations; calling it per eviction rather
        than per step is what starved the scheduler in Phase 1."""
        calls = []

        class CountingPolicy:
            def observe_queue(self, q):
                calls.append(tuple(q))

        pol = CountingPolicy()
        self.ext._queue_sync_version = -1
        self.ext._sync_policy_queue(pol, 7, ())
        self.ext._sync_policy_queue(pol, 7, ())   # same step, second caller
        self.assertEqual(len(calls), 1)
        self.ext._sync_policy_queue(pol, 8, ())   # next step
        self.assertEqual(len(calls), 2)

    def test_no_adapter_is_a_no_op(self):
        """Prefetch reads DRAM residency off the adapter; without one it must
        not fall back to a side-effecting lookup."""
        self._policy("pcr_lookahead_lru")
        self.pf.adapter = None
        mgr = FakeManager(on_ssd={_key(i) for i in range(5)})
        self._run(mgr)
        self.assertEqual(mgr.promoted, [])


if __name__ == "__main__":
    unittest.main()
