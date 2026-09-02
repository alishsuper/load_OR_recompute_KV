"""T26: the cost-reward learner -- the decision's OWN measured cost on both arms (fetch = load delay,
recompute = prefill time x declined share), fed from the scheduler side of the connector."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

import bounded_fs_tier
from bandit_gate import D_COST, TTFTBandit, context_cost
from bounded_fs_tier import gate_config_from_env

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_adaptive_gate import adaptive_tier  # noqa: E402
from test_bounded_fs_tier import FakeJob, FakeResult  # noqa: E402
from vllm.v1.kv_offload.tiering.base import LookupResult  # noqa: E402

MB = 1024 ** 2


class Ctx:
    def __init__(self, req_id):
        self.req_id = req_id


class JobWithReq(FakeJob):
    def __init__(self, job_id, keys, req_id):
        super().__init__(job_id, keys)
        self.req_context = Ctx(req_id)


def cost_tier(min_updates=1, margin_s=0.0, **kw):
    tier, key = adaptive_tier(**kw)
    tier._cost = TTFTBandit(dim=D_COST, prefix="cost", sigma=0.01, epsilon=0.0, min_updates=min_updates, margin_s=margin_s, seed=0)
    tier._cost_tokens_per_block = 16
    tier._cost_req_keys = {}; tier._cost_job_req = {}
    tier._req_decision = {}; tier._ttft_ema = None; tier._ttft_sticky_s = 120.0
    tier.submit_load = bounded_fs_tier.BoundedFileSystemTierManager.submit_load.__get__(tier)
    bounded_fs_tier.REQ_INFO.clear(); bounded_fs_tier.PREFILL_DONE.clear()
    return tier, key


class ContextAndConfigTest(unittest.TestCase):
    def test_cost_context_and_mode_and_prefix(self):
        x = context_cost(256 * MB, 2, 1e9, 0, 1.0, 4096)
        self.assertEqual(len(x), D_COST); self.assertAlmostEqual(x[7], 0.5); self.assertAlmostEqual(x[1], 1.0)
        self.assertEqual(context_cost(0, 0, None, 0, None, None)[7], 0.0)
        g = gate_config_from_env({"RLKV_FETCH_GATE_MODE": "cost", "RLKV_TOKENS_PER_BLOCK": "32"})
        self.assertEqual(g["mode"], "cost"); self.assertTrue(g["adaptive"]); self.assertEqual(g["tokens_per_block"], 32)
        b = TTFTBandit(dim=D_COST, prefix="cost", min_updates=1); b.update("fetch", x, 1.0); b.update("defer", x, 1.0)
        self.assertIn("cost_updates", b.stats()); self.assertNotIn("ttft_updates", b.stats())


class CostTierTest(unittest.TestCase):
    def test_fetch_decision_is_rewarded_with_the_requests_load_delay(self):
        tier, key = cost_tier(min_updates=5)
        bounded_fs_tier.record_request("r1", 4096)
        tier._inflight_load_bytes = 0
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
            self.assertEqual(tier.lookup(key, Ctx("r1")), LookupResult.HIT)       # cold: the rule fetches
            key2 = b"\x02" * 16; tier._resident[key2] = True
            self.assertEqual(tier.lookup(key2, Ctx("r1")), LookupResult.HIT)      # sticky, counted
            with mock.patch.object(bounded_fs_tier.FileSystemTierManager, "submit_load", return_value=None):
                tier.submit_load(JobWithReq("j1", [key, key2], "r1"))
        self.assertEqual(tier._cost_req_keys["r1"], 2); self.assertEqual(tier._req_decision["r1"][0], "fetch")
        self.assertAlmostEqual(tier._req_decision["r1"][1][7], 0.5, msg="prompt length reached the context")
        with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.9):
            with mock.patch.object(bounded_fs_tier.FileSystemTierManager, "get_finished_jobs", return_value=[FakeResult("j1")]):
                list(tier.get_finished_jobs())
        self.assertEqual(tier._cost.n["fetch"], 1); self.assertAlmostEqual(tier._cost.last_ttft, 0.9, places=6)
        self.assertEqual(tier.stats["cost_last_fetch_ms"], 900); self.assertAlmostEqual(tier._ttft_ema, 0.9)

    def test_recompute_decision_is_rewarded_with_the_declined_share_of_prefill(self):
        tier, key = cost_tier(min_updates=5)
        bounded_fs_tier.record_request("r2", 2048)
        tier._inflight_load_bytes = 300 * MB                                       # cold: the rule defers
        self.assertEqual(tier.lookup(key, Ctx("r2")), LookupResult.MISS)
        for i in range(3):
            k = bytes([3 + i]) * 16; tier._resident[k] = True
            self.assertEqual(tier.lookup(k, Ctx("r2")), LookupResult.MISS)
        self.assertEqual(tier._cost_req_keys["r2"], 4)                             # 4 declined keys = 64 tokens
        bounded_fs_tier.record_prefill("r2", prefill_s=2.0, computed_tokens=256)   # scheduler side reports the prefill
        with mock.patch.object(bounded_fs_tier.FileSystemTierManager, "get_finished_jobs", return_value=[]):
            list(tier.get_finished_jobs())
        self.assertEqual(tier._cost.n["defer"], 1)
        self.assertAlmostEqual(tier._cost.last_ttft, 2.0 * 64 / 256, places=6, msg="prefill x declined share")
        self.assertEqual(tier.stats["cost_last_recompute_ms"], 500)
        self.assertNotIn("r2", tier._req_decision); self.assertNotIn("r2", bounded_fs_tier.REQ_INFO)

    def test_prefill_record_for_a_fetched_request_is_ignored(self):
        tier, key = cost_tier(min_updates=5)
        tier._inflight_load_bytes = 0
        self.assertEqual(tier.lookup(key, Ctx("r3")), LookupResult.HIT)
        bounded_fs_tier.record_prefill("r3", 1.0, 100)
        self.assertEqual(tier._poll_prefill_done(), 0); self.assertEqual(tier._cost.n["defer"], 0)

    def test_warm_learner_picks_the_cheaper_measured_arm(self):
        tier, key = cost_tier(min_updates=1)
        rng = np.random.default_rng(0)
        for _ in range(40):                       # fetch cost grows with the wait; recompute cost grows with the prompt
            x = context_cost(int(rng.integers(0, 600) * MB), 2, 1e9, 0, 1.0, int(rng.integers(512, 8192)))
            tier._cost.update("fetch", x, 0.2 + 3.0 * x[6]); tier._cost.update("defer", x, 0.1 + 2.0 * x[7])
        tier._load_rate.rate_bps = lambda now: 1e9; tier._ttft_ema = 1.0
        bounded_fs_tier.record_request("big", 8192); bounded_fs_tier.record_request("small", 256)
        tier._inflight_load_bytes = 0                                              # fetch is nearly free
        self.assertEqual(tier.lookup(key, Ctx("big")), LookupResult.HIT, "long prompt, idle drive: fetch")
        tier._inflight_load_bytes = 2000 * MB                                      # wait ~2 s -> fetch ~6 s; recompute of a small prompt ~0.16 s
        self.assertEqual(tier.lookup(key, Ctx("small")), LookupResult.MISS, "deep queue, short prompt: recompute")


class SchedulerHookTest(unittest.TestCase):
    """The scheduler-side hooks, driven with fake scheduler objects (no vLLM engine)."""

    def _install(self):
        import rlkv_engine_ext as ext
        class Sched:
            _rlkv_prefill_cost_hooked = False
            def __init__(self): self._req_status = {}
            def get_num_new_matched_tokens(self, request, n): return (None, False)
            def build_connector_meta(self, so): return "meta"
        with mock.patch.dict(os.environ, {"RLKV_FETCH_GATE_MODE": "cost"}), \
             mock.patch.dict(sys.modules, {"vllm.distributed.kv_transfer.kv_connector.v1.offloading.scheduler": mock.Mock(OffloadingConnectorScheduler=Sched)}):
            ext._install_prefill_cost_hooks()
        bounded_fs_tier.REQ_INFO.clear(); bounded_fs_tier.PREFILL_DONE.clear()
        return Sched

    def test_records_prompt_length_and_prefill_time_per_request(self):
        Sched = self._install()
        s = Sched()
        req = mock.Mock(request_id="cmpl-1", num_prompt_tokens=1000, num_computed_tokens=200)
        s._req_status["cmpl-1"] = mock.Mock(req=req)
        s.get_num_new_matched_tokens(req, 200)
        self.assertEqual(bounded_fs_tier.REQ_INFO["cmpl-1"]["prompt_tokens"], 1000)
        so = mock.Mock(num_scheduled_tokens={"cmpl-1": 400}, finished_req_ids=set())
        with mock.patch("time.monotonic", return_value=10.0):
            self.assertEqual(s.build_connector_meta(so), "meta")          # first step: t0 recorded, 200 already computed
        req.num_computed_tokens = 600
        with mock.patch("time.monotonic", return_value=11.0):
            s.build_connector_meta(so)                                      # still in prefill
        req.num_computed_tokens = 1000
        with mock.patch("time.monotonic", return_value=12.5):
            s.build_connector_meta(so)                                      # prompt fully computed -> one record
            s.build_connector_meta(so)                                      # idempotent
        self.assertEqual(list(bounded_fs_tier.PREFILL_DONE), [("cmpl-1", 2.5, 800)], "prefill 2.5 s over the 800 tokens actually computed")

    def test_a_request_with_nothing_to_prefill_records_no_reward(self):
        """T38 (09-02): the defect behind T26's -208 ms.

        With prefix caching on and a high-locality workload, a request can arrive with its
        prompt ALREADY fully computed. The old hook stamped t0 anyway and, one scheduler step
        later, recorded that single step (3-5 ms) as the prefill wall time with computed
        clamped to max(1, 0) = 1 token. `share` then evaluated to min(1.0, keys*tpb/1) = 1.0,
        so the recompute reward became a flat ~3 ms regardless of request size -- exactly what
        T26 banked (cost_last_recompute_ms 3..5 against fetches of 1097..6684). The learner
        concluded deferring was free, deferred 1528 vs 1137, and lost 208 ms to the rule.
        """
        Sched = self._install()
        s = Sched()
        req = mock.Mock(request_id="cmpl-9", num_prompt_tokens=1000, num_computed_tokens=1000)
        s._req_status["cmpl-9"] = mock.Mock(req=req)
        so = mock.Mock(num_scheduled_tokens={"cmpl-9": 1}, finished_req_ids=set())
        with mock.patch("time.monotonic", return_value=10.0):
            s.build_connector_meta(so)
        with mock.patch("time.monotonic", return_value=10.003):     # one scheduler step later
            s.build_connector_meta(so)
        self.assertEqual(list(bounded_fs_tier.PREFILL_DONE), [],
                         "a request with nothing to prefill must not fabricate a ~0 ms reward")

    def test_a_partially_cached_request_is_still_measured(self):
        """Guard against over-fixing: a genuine prefill after a PARTIAL prefix hit must still
        be rewarded, and with the tokens actually computed -- not the whole prompt."""
        Sched = self._install()
        s = Sched()
        req = mock.Mock(request_id="cmpl-8", num_prompt_tokens=1000, num_computed_tokens=900)
        s._req_status["cmpl-8"] = mock.Mock(req=req)
        so = mock.Mock(num_scheduled_tokens={"cmpl-8": 100}, finished_req_ids=set())
        with mock.patch("time.monotonic", return_value=20.0):
            s.build_connector_meta(so)
        req.num_computed_tokens = 1000
        with mock.patch("time.monotonic", return_value=20.4):
            s.build_connector_meta(so)
        rec = list(bounded_fs_tier.PREFILL_DONE)
        self.assertEqual(len(rec), 1, "a genuine prefill must still be rewarded")
        rid, secs, computed = rec[0]
        self.assertEqual(rid, "cmpl-8")
        self.assertAlmostEqual(secs, 0.4, places=6)
        self.assertEqual(computed, 100, "must be the tokens actually computed, not the whole prompt")


    def test_not_installed_outside_cost_mode(self):
        import rlkv_engine_ext as ext
        with mock.patch.dict(os.environ, {"RLKV_FETCH_GATE_MODE": "adaptive"}):
            self.assertIsNone(ext._install_prefill_cost_hooks())


if __name__ == "__main__":
    unittest.main()
