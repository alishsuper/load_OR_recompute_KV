"""T20: the TTFT-reward bandit -- two arms rewarded by the request's own TTFT, one sticky decision per
request, TTFT fed back from the bench client through RLKV_TTFT_FEED."""
import json
import os
import sys
import tempfile
import unittest

import numpy as np

import bench_client
from bandit_gate import ARMS, TTFTBandit, context_ttft, ttft_config_from_env
from bounded_fs_tier import gate_config_from_env

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_adaptive_gate import adaptive_tier  # noqa: E402
from vllm.v1.kv_offload.tiering.base import LookupResult  # noqa: E402

MB = 1024 ** 2


class Ctx:
    def __init__(self, req_id):
        self.req_id = req_id


def ttft_tier(min_updates=1, feed=None, **kw):
    tier, key = adaptive_tier(**kw)
    tier._ttft = TTFTBandit(sigma=0.01, epsilon=0.0, min_updates=min_updates, seed=0)
    tier._req_decision = {}
    tier._ttft_feed = feed
    tier._ttft_feed_pos = 0
    tier._ttft_ema = None
    tier._ttft_sticky_s = 120.0
    tier._ttft_feed_err = 0
    return tier, key


class LearnerTest(unittest.TestCase):
    def test_learns_to_take_the_arm_with_the_lower_ttft(self):
        b = TTFTBandit(sigma=0.01, epsilon=0.0, min_updates=3, seed=1)
        rng = np.random.default_rng(0)
        for _ in range(30):
            x = context_ttft(int(rng.integers(0, 600) * MB), int(rng.integers(0, 12)), 1e9, 0, 4.0)
            b.update("fetch", x, 4.0 + 2.0 * x[1])     # fetching: cheap when idle, costly as bytes in flight grow
            b.update("defer", x, 5.0)                  # recompute is flat
        self.assertTrue(b.warm)
        heavy = context_ttft(500 * MB, 10, 1e9, 0, 4.0); light = context_ttft(0, 0, 1e9, 0, 4.0)
        self.assertTrue(b.decide(heavy, fallback_defer=False), "under load the sampled fetch TTFT is higher -> defer")
        self.assertFalse(b.decide(light, fallback_defer=True), "idle: fetch predicted cheaper -> fetch, overriding the fallback")
        st = b.stats()
        self.assertEqual(st["ttft_updates"], 60); self.assertGreater(st["ttft_wf_bytes"], st["ttft_wd_bytes"])

    def test_cold_start_follows_the_fallback_until_both_arms_are_warm(self):
        b = TTFTBandit(min_updates=2)
        x = context_ttft(0, 0, None, 0, None)
        self.assertTrue(b.decide(x, fallback_defer=True)); self.assertFalse(b.decide(x, fallback_defer=False))
        for _ in range(2):
            b.update("fetch", x, 1.0)
        self.assertFalse(b.warm, "the defer arm has no observations yet")
        for _ in range(2):
            b.update("defer", x, 1.0)
        self.assertTrue(b.warm); self.assertEqual(b.stats()["ttft_fallback"], 2)

    def test_context_carries_the_rules_own_quantity(self):
        x = context_ttft(500 * MB, 3, 1e9, 0, 2.0)
        self.assertEqual(len(x), 7); self.assertAlmostEqual(x[6], (500 * MB / 1e9) / 5.0)
        self.assertEqual(context_ttft(500 * MB, 3, None, 0, None)[6], 0.0, "no rate yet -> no wait estimate")
        self.assertAlmostEqual(context_ttft(10 ** 12, 3, 1.0, 0, None)[6], 2.0, "clipped at 10 s")
        b = TTFTBandit(min_updates=1); b.update("fetch", x, 1.0); b.update("defer", x, 1.0)
        self.assertIn("ttft_wf_wait", b.stats())

    def test_config_and_mode(self):
        c = ttft_config_from_env({"RLKV_TTFT_BANDIT_EPSILON": "0.1"}); self.assertEqual(c["epsilon"], 0.1)
        g = gate_config_from_env({"RLKV_FETCH_GATE_MODE": "ttft", "RLKV_TTFT_FEED": "/x/feed.jsonl"})
        self.assertEqual(g["mode"], "ttft"); self.assertTrue(g["adaptive"]); self.assertEqual(g["ttft_feed"], "/x/feed.jsonl")
        self.assertEqual(tuple(ARMS), ("fetch", "defer"))


class TierTest(unittest.TestCase):
    def test_one_sticky_decision_per_request_then_rewarded_from_the_feed(self):
        d = tempfile.mkdtemp(); feed = os.path.join(d, "feed.jsonl")
        tier, key = ttft_tier(min_updates=0, feed=feed)
        # warm both arms so the learner (not the fallback) decides: defer is cheaper under load
        for _ in range(5):
            x = context_ttft(300 * MB, 4, 1e9, 0, 3.0); tier._ttft.update("fetch", x, 9.0); tier._ttft.update("defer", x, 3.0)
        tier._inflight_load_bytes = 300 * MB
        ctx = Ctx("cmpl-rlkv000007-0")
        self.assertEqual(tier.lookup(key, ctx), LookupResult.MISS)
        key2 = b"\x02" * 16; tier._resident[key2] = True
        self.assertEqual(tier.lookup(key2, ctx), LookupResult.MISS, "the same request keeps its decision")
        self.assertEqual(tier._ttft.n_defer, 1, "one decision for the request, not one per key")
        self.assertEqual(tier.stats["ttft_defer"], 1)
        # the client reports the request's TTFT under its own rid; the tier matches it by substring
        bench_client._ttft_feed_append(feed, bench_client._ttft_rid(7), 2.5)
        bench_client._ttft_feed_append(feed, "rlkv000099", 8.0)     # unknown request: only the EMA moves
        self.assertEqual(tier._poll_ttft_feed(), 1)
        self.assertEqual(tier._ttft.n["defer"], 6); self.assertEqual(tier._req_decision, {})
        self.assertAlmostEqual(tier._ttft_ema, 0.9 * 2.5 + 0.1 * 8.0)
        self.assertEqual(tier.stats["ttft_obs_defer"], 6)
        self.assertEqual(tier._poll_ttft_feed(), 0, "nothing new: the offset advanced")

    def test_no_feed_means_a_cold_learner_that_follows_the_adaptive_rule(self):
        tier, key = ttft_tier(min_updates=5, feed=None)
        tier._inflight_load_bytes = 300 * MB
        self.assertEqual(tier.lookup(key, Ctx("r1")), LookupResult.MISS)
        tier._inflight_load_bytes = 0
        self.assertEqual(tier.lookup(key, Ctx("r2")), LookupResult.HIT)
        self.assertEqual(tier._poll_ttft_feed(), 0)

    def test_client_rid_is_fixed_width_and_the_header_is_only_set_with_a_feed(self):
        self.assertEqual(bench_client._ttft_rid(12), "rlkv000012")
        self.assertNotIn(bench_client._ttft_rid(12), "cmpl-" + bench_client._ttft_rid(123) + "-0")
        src = open(bench_client.__file__).read()
        self.assertIn('headers = {"X-Request-Id": _ttft_rid(index)} if feed else None', src)
        self.assertIn("_ttft_feed_append(feed, _ttft_rid(index), ttft)", src)


if __name__ == "__main__":
    unittest.main()


class ConservativeTest(unittest.TestCase):
    """T24: the rule is the floor; the learner overrides only when confident, and reverts when overrides realise
    worse TTFT than its own estimate of the rule."""

    def _warm(self, b, fetch_slope=6.0, fetch_base=4.0, defer_ttft=5.0):
        rng = np.random.default_rng(0)
        for _ in range(40):
            x = context_ttft(int(rng.integers(0, 600) * MB), int(rng.integers(0, 12)), 1e9, 0, 4.0)
            b.update("fetch", x, fetch_base + fetch_slope * x[1]); b.update("defer", x, defer_ttft)

    def test_margin_zero_is_the_unconstrained_learner(self):
        b = TTFTBandit(sigma=0.01, epsilon=0.0, min_updates=1)
        self.assertFalse(b.conservative); self.assertNotIn("ttft_override", b.stats())

    def test_follows_the_rule_unless_confident_by_the_margin(self):
        b = TTFTBandit(sigma=0.01, epsilon=0.0, min_updates=1, margin_s=0.5); self._warm(b)
        light = context_ttft(0, 0, 1e9, 0, 4.0)           # fetch ~4.0 vs recompute 5.0: gap 1.0 >= margin -> override a deferring rule
        self.assertFalse(b.decide(light, fallback_defer=True)); self.assertEqual(b.n_override, 1)
        mid = context_ttft(int(0.15 * 256 * MB), 0, 1e9, 0, 4.0)   # fetch ~4.9 vs 5.0: gap 0.1 < margin -> follow the rule
        self.assertTrue(b.decide(mid, fallback_defer=True)); self.assertEqual(b.n_follow, 1)
        self.assertFalse(b.decide(mid, fallback_defer=False), "agreeing with the rule is not an override")
        self.assertEqual(b.stats()["ttft_override"], 1); self.assertEqual(b.stats()["ttft_follow"], 2)

    def test_override_cap_and_self_check_revert(self):
        b = TTFTBandit(sigma=0.01, epsilon=0.0, min_updates=1, margin_s=0.5, override_cap=0.6, revert_window=10, revert_hold=50)
        self._warm(b, defer_ttft=8.0)                            # fetch ~4.0 vs recompute 8.0 at light load: a confident override
        light = context_ttft(0, 0, 1e9, 0, 4.0)
        # overrides that turn out worse than the model's estimate of the rule -> revert after window/2 of them
        for _ in range(5):
            self.assertFalse(b.decide(light, fallback_defer=True))
            b.update("fetch", light, 9.0, b.last_decision)      # realised 9.0 > predicted rule 8.0: regret +1
            b.decide(light, fallback_defer=False)                # a follow, to stay under the 60% cap
        self.assertEqual(b.n_reverts, 1)
        self.assertTrue(b.decide(light, fallback_defer=True), "while reverted the rule decides")
        self.assertGreater(b.stats()["ttft_reverts"], 0)

    def test_tier_passes_the_decision_meta_to_the_update(self):
        d = tempfile.mkdtemp(); feed = os.path.join(d, "feed.jsonl")
        tier, key = ttft_tier(min_updates=1, feed=feed)
        tier._ttft = TTFTBandit(sigma=0.01, epsilon=0.0, min_updates=1, margin_s=0.5)
        self._warm(tier._ttft, fetch_base=7.0)     # fetch costs 7 s even idle, recompute 5: the learner prefers recompute
        tier._load_rate.rate_bps = lambda now: 1e9; tier._ttft_ema = 4.0   # the context the learner was warmed on
        tier._inflight_load_bytes = 600 * MB       # the rule defers (over the 500 MB adaptive cap = 1 GB/s x 0.5 s); the learner agrees -> follow
        self.assertEqual(tier.lookup(key, Ctx("cmpl-rlkv000021-0")), LookupResult.MISS)
        self.assertIsNone(tier._req_decision["cmpl-rlkv000021-0"][3])
        tier._inflight_load_bytes = 0              # the rule would fetch; the learner is confident recompute is cheaper -> override
        self.assertEqual(tier.lookup(key, Ctx("cmpl-rlkv000022-0")), LookupResult.MISS)
        self.assertEqual(tier._req_decision["cmpl-rlkv000022-0"][3]["override"], True)
        bench_client._ttft_feed_append(feed, "rlkv000022", 9.0)
        self.assertEqual(tier._poll_ttft_feed(), 1)
        self.assertEqual(len(tier._ttft._override_hist), 1)


class CapTest(unittest.TestCase):
    def test_override_share_is_capped(self):
        b = TTFTBandit(sigma=0.01, epsilon=0.0, min_updates=1, margin_s=0.5, override_cap=0.5)
        ConservativeTest()._warm(b)
        light = context_ttft(0, 0, 1e9, 0, 4.0)
        self.assertFalse(b.decide(light, fallback_defer=True))          # override 1 of 1
        self.assertTrue(b.decide(light, fallback_defer=True), "1/1 = 100% >= 50% cap: the rule decides")
        self.assertTrue(b.decide(light, fallback_defer=True), "1/2 = 50% is still at the cap: the rule decides")
        self.assertFalse(b.decide(light, fallback_defer=True), "1/3 = 33% < 50%: the learner may override again")
        self.assertEqual((b.n_override, b.n_follow), (2, 2))
