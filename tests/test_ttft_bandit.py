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
