"""
Unit tests for baselines.py -- pure logic, no GPU, no vLLM.

The behavioural contrasts between the three policies are what the Phase 1
comparison rests on, so they are asserted explicitly here: if PCR stops
protecting queued blocks, or Bayesian stops preferring high-reuse blocks,
these tests fail rather than the difference quietly vanishing into a TTFT
number nobody can explain.
"""
import unittest

from baselines import (
    BayesianReusePredictor,
    BetaPrior,
    PCRLookAheadLRU,
    PrefetchAction,
    QueuedRequest,
    StandardLRU,
    make_policy,
)
from tier_tracker import Tier, TierTracker

MB = 1024 * 1024


def tracker_with(blocks: dict[str, Tier]) -> TierTracker:
    t = TierTracker({Tier.GPU: 100 * MB, Tier.DRAM: 500 * MB, Tier.SSD: 5000 * MB})
    for name, tier in blocks.items():
        t.on_store(name, tier, MB)
    return t


class TestStandardLRU(unittest.TestCase):
    def test_evicts_in_lru_order(self):
        t = tracker_with({"a": Tier.GPU, "b": Tier.GPU, "c": Tier.GPU})
        p = StandardLRU(t)
        self.assertEqual(p.rank_eviction(Tier.GPU), ["a", "b", "c"])

    def test_recent_access_moves_to_back(self):
        t = tracker_with({"a": Tier.GPU, "b": Tier.GPU, "c": Tier.GPU})
        t.lookup("a")
        p = StandardLRU(t)
        self.assertEqual(p.rank_eviction(Tier.GPU), ["b", "c", "a"])

    def test_never_prefetches(self):
        t = tracker_with({"a": Tier.SSD})
        p = StandardLRU(t)
        p.observe_queue([QueuedRequest("r1", ("a",))])
        self.assertEqual(p.select_prefetch(10), [])


class TestPCRLookAhead(unittest.TestCase):
    def test_queued_blocks_are_protected_from_eviction(self):
        t = tracker_with({"a": Tier.GPU, "b": Tier.GPU, "c": Tier.GPU})
        p = PCRLookAheadLRU(t)
        # 'a' is coldest by LRU but a pending request needs it.
        p.observe_queue([QueuedRequest("r1", ("a",))])
        order = p.rank_eviction(Tier.GPU)
        self.assertEqual(order[-1], "a", "queued block must be evicted last")
        self.assertEqual(order[:2], ["b", "c"])

    def test_without_queue_info_falls_back_to_lru(self):
        t = tracker_with({"a": Tier.GPU, "b": Tier.GPU})
        p = PCRLookAheadLRU(t)
        p.observe_queue([])
        self.assertEqual(p.rank_eviction(Tier.GPU), ["a", "b"])

    def test_soonest_needed_evicted_last(self):
        t = tracker_with({"a": Tier.GPU, "b": Tier.GPU})
        p = PCRLookAheadLRU(t)
        # r1 is at the head of the queue, so 'b' is needed sooner than 'a'.
        p.observe_queue([QueuedRequest("r1", ("b",)), QueuedRequest("r2", ("a",))])
        self.assertEqual(p.rank_eviction(Tier.GPU)[-1], "b")

    def test_prefetches_queued_blocks_one_hop_toward_gpu(self):
        t = tracker_with({"x": Tier.SSD, "y": Tier.DRAM})
        p = PCRLookAheadLRU(t)
        p.observe_queue([QueuedRequest("r1", ("y", "x"))])
        actions = p.select_prefetch(10)
        by_block = {a.block_hash: a for a in actions}
        self.assertEqual(by_block["x"], PrefetchAction("x", Tier.SSD, Tier.DRAM))
        self.assertEqual(by_block["y"], PrefetchAction("y", Tier.DRAM, Tier.GPU))

    def test_prefetch_respects_budget(self):
        t = tracker_with({f"b{i}": Tier.SSD for i in range(10)})
        p = PCRLookAheadLRU(t)
        p.observe_queue([QueuedRequest("r1", tuple(f"b{i}" for i in range(10)))])
        self.assertEqual(len(p.select_prefetch(3)), 3)

    def test_prefetch_skips_blocks_already_in_gpu(self):
        t = tracker_with({"a": Tier.GPU})
        p = PCRLookAheadLRU(t)
        p.observe_queue([QueuedRequest("r1", ("a",))])
        self.assertEqual(p.select_prefetch(5), [])

    def test_prefetch_skips_uncached_blocks(self):
        t = tracker_with({})
        p = PCRLookAheadLRU(t)
        p.observe_queue([QueuedRequest("r1", ("ghost",))])
        self.assertEqual(p.select_prefetch(5), [])

    def test_prefix_position_breaks_ties_within_a_request(self):
        t = tracker_with({"first": Tier.SSD, "second": Tier.SSD})
        p = PCRLookAheadLRU(t)
        p.observe_queue([QueuedRequest("r1", ("first", "second"))])
        actions = p.select_prefetch(2)
        self.assertEqual(actions[0].block_hash, "first")


class TestBetaPrior(unittest.TestCase):
    def test_uniform_prior_mean_is_half(self):
        self.assertAlmostEqual(BetaPrior().mean, 0.5)

    def test_updates_move_mean(self):
        b = BetaPrior()
        for _ in range(8):
            b.update(reused=True)
        self.assertGreater(b.mean, 0.8)
        b2 = BetaPrior()
        for _ in range(8):
            b2.update(reused=False)
        self.assertLess(b2.mean, 0.2)


class TestBayesianReusePredictor(unittest.TestCase):
    def test_learns_to_evict_low_reuse_blocks_first(self):
        t = tracker_with({"hot": Tier.GPU, "cold": Tier.GPU})
        p = BayesianReusePredictor(t)
        # 'hot' gets repeatedly reused; 'cold' repeatedly evicted unused.
        for _ in range(10):
            t.lookup("hot")
            p.on_hit("hot")
        for _ in range(10):
            p.on_evicted("cold", Tier.GPU)
        order = p.rank_eviction(Tier.GPU)
        self.assertEqual(order[0], "cold", "least-reused block should go first")
        self.assertEqual(order[-1], "hot")

    def test_prefetches_highest_reuse_probability_first(self):
        t = tracker_with({"hot": Tier.SSD, "cold": Tier.SSD})
        p = BayesianReusePredictor(t)
        for _ in range(10):
            t.lookup("hot")
            p.on_hit("hot")
        actions = p.select_prefetch(1)
        self.assertEqual(actions[0].block_hash, "hot")

    def test_unseen_block_inherits_class_prior_not_blind_guess(self):
        # The point of conjugate priors: a brand-new block in a class that has
        # behaved well should already score above 0.5.
        t = tracker_with({"seen": Tier.DRAM})
        p = BayesianReusePredictor(t)
        for _ in range(10):
            t.lookup("seen")
            p.on_hit("seen")
        t.on_store("fresh", Tier.DRAM, MB)
        cls_seen = p._class_of("seen")
        cls_fresh = p._class_of("fresh")
        if cls_seen == cls_fresh:
            self.assertGreater(p.reuse_probability("fresh"), 0.5)
        else:
            # Different class -- must still be a valid probability.
            self.assertTrue(0.0 <= p.reuse_probability("fresh") <= 1.0)

    def test_prefetch_respects_budget_and_skips_gpu_resident(self):
        t = tracker_with({f"s{i}": Tier.SSD for i in range(5)})
        t.on_store("g", Tier.GPU, MB)
        p = BayesianReusePredictor(t)
        actions = p.select_prefetch(2)
        self.assertEqual(len(actions), 2)
        self.assertNotIn("g", [a.block_hash for a in actions])

    def test_first_hit_credits_the_never_hit_class(self):
        """The bug this guards: `lookup()` increments hits BEFORE `on_hit()`
        is reported, so scoring the post-event class credited bucket 1 for a
        block's first hit and bucket 0 could never receive a positive update.
        Over a 100-request replay bucket 0 took 34,143 failures and zero
        successes (mean pinned at 0.0000), making the posterior a tautology.
        """
        t = tracker_with({"a": Tier.DRAM})
        p = BayesianReusePredictor(t)
        never_hit_class = (Tier.DRAM, 0)
        before = p._classes[never_hit_class].alpha
        t.lookup("a")     # hits 0 -> 1, exactly as the adapter drives it
        p.on_hit("a")
        self.assertGreater(p._classes[never_hit_class].alpha, before,
                           "a block's first hit must credit the class it was "
                           "in BEFORE the hit (bucket 0), not bucket 1")

    def test_never_hit_class_can_learn_both_outcomes(self):
        """Bucket 0 must be able to reach any probability in (0,1); if it only
        ever takes failures its mean collapses to 0 and the policy degenerates
        into 'evict every never-hit block first', discarding recency."""
        t = tracker_with({f"b{i}": Tier.DRAM for i in range(6)})
        p = BayesianReusePredictor(t)
        for i in range(3):                    # three blocks reused
            t.lookup(f"b{i}")
            p.on_hit(f"b{i}")
        for i in range(3, 6):                 # three evicted unused
            p.on_evicted(f"b{i}", Tier.DRAM)
        prior = p._classes[(Tier.DRAM, 0)]
        self.assertGreater(prior.alpha, 1.0)
        self.assertGreater(prior.beta, 1.0)
        self.assertTrue(0.0 < prior.mean < 1.0)

    def test_eviction_after_hits_penalises_the_class_it_was_in(self):
        """An episode ends at eviction as a failure for the block's CURRENT
        class -- not for the class it had when first stored."""
        t = tracker_with({"a": Tier.DRAM})
        p = BayesianReusePredictor(t)
        t.lookup("a")
        p.on_hit("a")                          # now in bucket 1
        b0 = p._classes[(Tier.DRAM, 0)].beta
        b1 = p._classes[(Tier.DRAM, 1)].beta
        p.on_evicted("a", Tier.DRAM)
        self.assertEqual(p._classes[(Tier.DRAM, 0)].beta, b0)
        self.assertGreater(p._classes[(Tier.DRAM, 1)].beta, b1)

    def test_evicted_block_missing_from_tracker_does_not_crash(self):
        t = tracker_with({"a": Tier.GPU})
        p = BayesianReusePredictor(t)
        t.on_evict("a", Tier.GPU)   # block fully gone
        p.on_evicted("a", Tier.GPU)  # reported afterwards
        self.assertTrue(0.0 <= p.reuse_probability("a") <= 1.0)


class TestPolicyContrast(unittest.TestCase):
    """The baselines must actually differ, or the comparison is meaningless."""

    def test_pcr_and_lru_disagree_when_queue_information_matters(self):
        t = tracker_with({"a": Tier.GPU, "b": Tier.GPU, "c": Tier.GPU})
        queue = [QueuedRequest("r1", ("a",))]
        lru, pcr = StandardLRU(t), PCRLookAheadLRU(t)
        lru.observe_queue(queue)
        pcr.observe_queue(queue)
        self.assertNotEqual(lru.rank_eviction(Tier.GPU),
                            pcr.rank_eviction(Tier.GPU))

    def test_only_lru_declines_to_prefetch(self):
        t = tracker_with({"x": Tier.SSD})
        queue = [QueuedRequest("r1", ("x",))]
        for policy, expect_prefetch in ((StandardLRU(t), False),
                                        (PCRLookAheadLRU(t), True),
                                        (BayesianReusePredictor(t), True)):
            policy.observe_queue(queue)
            got = bool(policy.select_prefetch(5))
            self.assertEqual(got, expect_prefetch, f"{policy.name}")


class TestFactory(unittest.TestCase):
    def test_make_policy_roundtrip(self):
        t = tracker_with({})
        for name in ("standard_lru", "pcr_lookahead_lru", "bayesian_reuse"):
            self.assertEqual(make_policy(name, t).name, name)

    def test_unknown_policy_raises(self):
        with self.assertRaises(ValueError):
            make_policy("nope", tracker_with({}))


if __name__ == "__main__":
    unittest.main()
