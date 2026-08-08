"""
Unit tests for tier_tracker.py against mocked tier-transition events.

Per spec Phase 1: this part needs no GPU, so it's the fast-iteration surface
where interface bugs get caught before burning engine startup time.
"""
import unittest

from tier_tracker import BlockInfo, Tier, TierError, TierTracker

MB = 1024 * 1024


def tracker(gpu=10 * MB, dram=100 * MB, ssd=1000 * MB) -> TierTracker:
    return TierTracker({Tier.GPU: gpu, Tier.DRAM: dram, Tier.SSD: ssd})


class TestStoreEvict(unittest.TestCase):
    def test_store_makes_block_resident(self):
        t = tracker()
        t.on_store("a", Tier.GPU, MB)
        self.assertEqual(t.lookup("a"), Tier.GPU)
        self.assertEqual(t.occupancy(Tier.GPU).n_blocks, 1)
        self.assertEqual(t.occupancy(Tier.GPU).used_bytes, MB)

    def test_store_is_idempotent_per_tier(self):
        t = tracker()
        t.on_store("a", Tier.GPU, MB)
        t.on_store("a", Tier.GPU, MB)
        self.assertEqual(t.occupancy(Tier.GPU).n_blocks, 1)
        self.assertEqual(t.occupancy(Tier.GPU).used_bytes, MB)

    def test_size_mismatch_raises(self):
        t = tracker()
        t.on_store("a", Tier.GPU, MB)
        with self.assertRaises(TierError):
            t.on_store("a", Tier.DRAM, 2 * MB)

    def test_evict_unknown_block_is_ignored(self):
        t = tracker()
        t.on_evict("ghost", Tier.GPU)  # must not raise
        self.assertEqual(len(t), 0)

    def test_evict_last_tier_removes_block(self):
        t = tracker()
        t.on_store("a", Tier.GPU, MB)
        t.on_evict("a", Tier.GPU)
        self.assertIsNone(t.lookup("a"))
        self.assertNotIn("a", t)
        self.assertEqual(t.occupancy(Tier.GPU).used_bytes, 0)


class TestMultiTierResidency(unittest.TestCase):
    """vLLM copies rather than moves, so a block can be in several tiers."""

    def test_block_can_live_in_two_tiers(self):
        t = tracker()
        t.on_store("a", Tier.SSD, MB)
        t.on_promote("a", Tier.SSD, Tier.DRAM)
        info = t.get("a")
        self.assertEqual(info.tiers, {Tier.SSD, Tier.DRAM})
        # lookup returns the FASTEST tier holding it
        self.assertEqual(t.lookup("a"), Tier.DRAM)

    def test_evicting_one_tier_keeps_other(self):
        t = tracker()
        t.on_store("a", Tier.SSD, MB)
        t.on_promote("a", Tier.SSD, Tier.DRAM)
        t.on_evict("a", Tier.DRAM)
        self.assertEqual(t.lookup("a"), Tier.SSD)
        self.assertEqual(t.occupancy(Tier.DRAM).n_blocks, 0)
        self.assertEqual(t.occupancy(Tier.SSD).n_blocks, 1)

    def test_bytes_accounted_per_tier_not_globally(self):
        t = tracker()
        t.on_store("a", Tier.SSD, MB)
        t.on_promote("a", Tier.SSD, Tier.DRAM)
        self.assertEqual(t.occupancy(Tier.SSD).used_bytes, MB)
        self.assertEqual(t.occupancy(Tier.DRAM).used_bytes, MB)


class TestDirectionValidation(unittest.TestCase):
    def test_promote_from_tier_not_holding_block_raises(self):
        t = tracker()
        t.on_store("a", Tier.DRAM, MB)
        with self.assertRaises(TierError):
            t.on_promote("a", Tier.SSD, Tier.GPU)

    def test_promote_wrong_direction_raises(self):
        t = tracker()
        t.on_store("a", Tier.GPU, MB)
        with self.assertRaises(TierError):
            t.on_promote("a", Tier.GPU, Tier.SSD)  # that's a demote

    def test_demote_wrong_direction_raises(self):
        t = tracker()
        t.on_store("a", Tier.SSD, MB)
        with self.assertRaises(TierError):
            t.on_demote("a", Tier.SSD, Tier.GPU)  # that's a promote

    def test_unknown_block_promote_raises(self):
        t = tracker()
        with self.assertRaises(TierError):
            t.on_promote("ghost", Tier.SSD, Tier.DRAM)

    def test_demote_gpu_to_dram_ok(self):
        t = tracker()
        t.on_store("a", Tier.GPU, MB)
        t.on_demote("a", Tier.GPU, Tier.DRAM)
        self.assertEqual(t.get("a").tiers, {Tier.GPU, Tier.DRAM})


class TestOccupancyAndHitRate(unittest.TestCase):
    def test_occupancy_ratio(self):
        t = tracker(gpu=10 * MB)
        for i in range(5):
            t.on_store(f"b{i}", Tier.GPU, MB)
        self.assertAlmostEqual(t.occupancy(Tier.GPU).occupancy_ratio, 0.5)

    def test_occupancy_ratio_zero_capacity_is_zero_not_div0(self):
        t = TierTracker({})
        t.on_store("a", Tier.GPU, MB)
        self.assertEqual(t.occupancy(Tier.GPU).occupancy_ratio, 0.0)

    def test_hit_rate_tracks_lookups(self):
        t = tracker()
        t.on_store("a", Tier.GPU, MB)
        t.lookup("a")       # hit
        t.lookup("miss1")   # miss
        t.lookup("miss2")   # miss
        self.assertAlmostEqual(t.hit_rate(), 1 / 3)

    def test_hit_rate_window(self):
        t = tracker()
        t.on_store("a", Tier.GPU, MB)
        t.lookup("nope")
        t.lookup("a")
        t.lookup("a")
        self.assertAlmostEqual(t.hit_rate(window=2), 1.0)

    def test_lookup_without_record_does_not_pollute_hit_rate(self):
        t = tracker()
        t.on_store("a", Tier.GPU, MB)
        t.lookup("ghost", record=False)
        self.assertEqual(list(t.hit_history), [])

    def test_occupancy_ratios_covers_all_tiers(self):
        t = tracker()
        ratios = t.occupancy_ratios()
        self.assertEqual(set(ratios), set(Tier))


class TestLruOrdering(unittest.TestCase):
    def test_lru_candidates_coldest_first(self):
        t = tracker()
        for name in ("a", "b", "c"):
            t.on_store(name, Tier.DRAM, MB)
        self.assertEqual(list(t.lru_candidates(Tier.DRAM)), ["a", "b", "c"])

    def test_lookup_refreshes_recency(self):
        t = tracker()
        for name in ("a", "b", "c"):
            t.on_store(name, Tier.DRAM, MB)
        t.lookup("a")  # 'a' becomes hottest
        self.assertEqual(list(t.lru_candidates(Tier.DRAM)), ["b", "c", "a"])

    def test_restore_refreshes_recency(self):
        t = tracker()
        for name in ("a", "b"):
            t.on_store(name, Tier.DRAM, MB)
        t.on_store("a", Tier.DRAM, MB)  # touch existing
        self.assertEqual(list(t.lru_candidates(Tier.DRAM)), ["b", "a"])

    def test_evicted_block_leaves_recency(self):
        t = tracker()
        for name in ("a", "b"):
            t.on_store(name, Tier.DRAM, MB)
        t.on_evict("a", Tier.DRAM)
        self.assertEqual(list(t.lru_candidates(Tier.DRAM)), ["b"])


class TestCascadeScenario(unittest.TestCase):
    """End-to-end shape of the real GPU->DRAM->SSD cascade seen in Phase 0."""

    def test_full_cascade_then_promote_back(self):
        t = tracker()
        t.on_store("blk", Tier.GPU, 2 * MB)
        # demote GPU->DRAM, then free GPU copy
        t.on_demote("blk", Tier.GPU, Tier.DRAM)
        t.on_evict("blk", Tier.GPU)
        self.assertEqual(t.lookup("blk"), Tier.DRAM)
        # cascade DRAM->SSD, then free DRAM copy
        t.on_demote("blk", Tier.DRAM, Tier.SSD)
        t.on_evict("blk", Tier.DRAM)
        self.assertEqual(t.lookup("blk"), Tier.SSD)
        # promotion path back up
        t.on_promote("blk", Tier.SSD, Tier.DRAM)
        t.on_promote("blk", Tier.DRAM, Tier.GPU)
        self.assertEqual(t.lookup("blk"), Tier.GPU)
        self.assertEqual(t.get("blk").tiers, {Tier.GPU, Tier.DRAM, Tier.SSD})

    def test_blocks_in_tier(self):
        t = tracker()
        t.on_store("a", Tier.GPU, MB)
        t.on_store("b", Tier.DRAM, MB)
        t.on_store("c", Tier.GPU, MB)
        self.assertEqual(t.blocks_in(Tier.GPU), {"a", "c"})
        self.assertEqual(t.blocks_in(Tier.DRAM), {"b"})


if __name__ == "__main__":
    unittest.main()
