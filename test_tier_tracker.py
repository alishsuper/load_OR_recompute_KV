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


class TestRawMirror(unittest.TestCase):
    """The mirror in `raw_rows` is a SECOND representation of four fields whose
    source of truth is BlockInfo. Two sources of truth is how `in_dram` and the
    DAgger row-ordering bug happened, so the invariant is asserted directly
    rather than trusted."""

    def test_raw_mirror_matches_blockinfo(self):
        import random
        rng = random.Random(0)
        tr = TierTracker({Tier.DRAM: 200, Tier.SSD: 400})
        keys = [f"b{i:04d}" for i in range(300)]
        for step in range(4000):
            k = rng.choice(keys)
            op = rng.random()
            if op < 0.45:
                tr.on_store(k, Tier.SSD, 1, block_idx=rng.randrange(8),
                            req_blocks=rng.randrange(1, 9),
                            req_id=f"r{rng.randrange(20)}")
            elif op < 0.8:
                tr.lookup(k, record=False, req_id=f"r{rng.randrange(20)}")
            else:
                tr.on_evict(k, Tier.SSD)
            if step % 250:
                continue
            live = list(tr._blocks)
            if not live:
                continue
            rows, known = tr.raw_rows(live)
            self.assertTrue(known.all(), "a live block read as unknown")
            for row, key in zip(rows, live):
                i = tr.get(key)
                self.assertEqual(
                    [float(x) for x in row],
                    [float(i.n_requests), float(i.prev_interval),
                     float(i.block_idx), float(i.req_blocks)],
                    f"mirror diverged from BlockInfo for {key}")

    def test_recycled_slot_does_not_leak_features(self):
        """A slot freed by eviction and handed to a new block must not carry
        the dead block's hits."""
        tr = TierTracker({Tier.SSD: 10})
        tr.on_store("hot", Tier.SSD, 1, block_idx=3, req_blocks=9)
        for _ in range(7):
            tr.lookup("hot", record=False, req_id=object())
        tr.on_evict("hot", Tier.SSD)
        tr.on_store("fresh", Tier.SSD, 1)
        rows, known = tr.raw_rows(["fresh"])
        self.assertTrue(known[0])
        self.assertEqual(float(rows[0][0]), 0.0, "inherited a dead block's hits")

    def test_unknown_block_reads_as_unknown(self):
        tr = TierTracker({Tier.SSD: 10})
        tr.on_store("a", Tier.SSD, 1)
        rows, known = tr.raw_rows(["a", "never-seen"])
        self.assertEqual(list(known), [True, False])
        self.assertEqual([float(x) for x in rows[1]], [0.0, 0.0, 0.0, 0.0])


if __name__ == "__main__":
    unittest.main()
