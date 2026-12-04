"""T277 (12-04) -- a decline is kept when vLLM asks again. The rule declines a hit for ONE get_num_new_matched_tokens call (the full
hit returned, min_retrieve_tokens raised above it). On a repeat call for the same request LMCache 0.5.4 answers from
lookup_client.lookup_cache(req_id) and never calls lookup, so the deciding wrap does not run and the hit is loaded in full -- step 23,
lm_tc1vs request 318: one "skip retrieve" line, then "Retrieved 20480" in 39.9 s with the SSD busy. With RLKV_SCHED_KEEP_DECLINE=1 the
outer wrap raises min_retrieve_tokens for a request the rule declined, and puts the original back after the call; a fresh lookup in
that call decides on the original. Off by default: the defect is reproduced unchanged without the variable."""
import json
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
import test_sched_rule as TS  # noqa: E402  (HOOK, HAVE_LM, _run_lm)

CODE = """
import json, os, sys, time, types
sys.path.insert(0, %r)
import rlkv_sched_rule as S
S.install_sched_rule()
from lmcache.integration.vllm import vllm_v1_adapter as A
from lmcache.integration.vllm.vllm_v1_adapter import LMCacheConnectorV1Impl as I
A.extract_request_configs = lambda sp: None
A.extract_mm_features = lambda req, modify=False: ([], [])
ORIG = 7                                      # a non-zero minimum, so "restored" is visible

class FakeClient:
    def __init__(self, hits): self.hits = hits; self.reqs_status = {}; self.lookups = 0
    def lookup_cache(self, lookup_id): return self.reqs_status.get(lookup_id, -1)
    def lookup(self, token_ids, lookup_id, request_configs=None):
        self.lookups += 1; self.reqs_status[lookup_id] = self.hits; return self.hits
    supports_producer_reuse = True

def adapter(hits):
    a = object.__new__(I)
    a.kv_role = "kv_both"; a._manager = types.SimpleNamespace(lookup_client=FakeClient(hits), lookup_server=None)
    a._requests_priority = {}
    a.skip_last_n_tokens = 0; a.config = types.SimpleNamespace(min_retrieve_tokens=ORIG)
    a._max_tokens_per_load = 0; a._lmcache_chunk_size = 256; a.load_specs = {}
    return a

def request(rid, n):
    return types.SimpleNamespace(request_id=rid, prompt_token_ids=list(range(n)), all_token_ids=list(range(n)),
                                 num_tokens=n, sampling_params=None, priority=0)

def publish(rid, hits, hc, hs, wait_s):
    S._rates.update({"C": 20e9, "S": 1.2e9, "bytes_per_chunk": 2.5e6})
    S._lookups[rid] = [hits, hc, hs, time.time()]
    S._gate_wait_s = lambda: wait_s
    S.publish("0")

out = {}
# 1. a slow-disk hit declined, then asked again (LMCache's lookup cache answers the repeat)
a = adapter(3328); publish("r1", 3328, 0, 13, 5.0)
out["d_first"] = I.get_num_new_matched_tokens(a, request("r1", 4800), 0)
out["d_min_after_first"] = a.config.min_retrieve_tokens
out["d_repeat"] = I.get_num_new_matched_tokens(a, request("r1", 4800), 0)
out["d_min_after_repeat"] = a.config.min_retrieve_tokens
out["d_lookups"] = a.lookup_client.lookups
out["d_loadspec"] = getattr(a.load_specs.get("r1"), "lmcache_cached_tokens", None)
# 2. a fast-disk hit loaded, then asked again: untouched
a = adapter(3328); publish("r2", 3328, 0, 13, 0.05)
out["l_first"] = I.get_num_new_matched_tokens(a, request("r2", 4800), 0)
out["l_repeat"] = I.get_num_new_matched_tokens(a, request("r2", 4800), 0)
out["l_min"] = a.config.min_retrieve_tokens
# 3. declined, then a FRESH lookup in the repeat call (the cache dropped) that now loads: the original minimum decides
a = adapter(3328); publish("r3", 3328, 0, 13, 5.0)
out["f_first"] = I.get_num_new_matched_tokens(a, request("r3", 4800), 0)
a.lookup_client.reqs_status.clear(); publish("r3", 3328, 0, 13, 0.05)
out["f_fresh"] = I.get_num_new_matched_tokens(a, request("r3", 4800), 0)
out["f_min"] = a.config.min_retrieve_tokens
out["f_forgotten"] = "r3" not in S._declined
# 4. declined, a fresh lookup that declines again: the original is restored, not the raised value
a = adapter(3328); publish("r4", 3328, 0, 13, 5.0)
I.get_num_new_matched_tokens(a, request("r4", 4800), 0)
a.lookup_client.reqs_status.clear(); publish("r4", 3328, 0, 13, 5.0)
out["g_again"] = I.get_num_new_matched_tokens(a, request("r4", 4800), 0)
out["g_min"] = a.config.min_retrieve_tokens
# 5. the record is bounded
S.P_LOADED_KEEP = 2
for rid in ("b1", "b2", "b3"):
    a = adapter(3328); publish(rid, 3328, 0, 13, 5.0); I.get_num_new_matched_tokens(a, request(rid, 4800), 0)
out["bounded"] = sorted(k for k in S._declined if k.startswith("b"))
out["stats"] = {k: S.stats[k] for k in ("sched_decline_kept", "sched_decline_relooked", "sched_recompute")}
print(json.dumps(out))
""" % TS.HOOK


def run(flag):
    env = {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_DIR": tempfile.mkdtemp(), "RLKV_SCHED_KEY": "t277"}
    if flag:
        env["RLKV_SCHED_KEEP_DECLINE"] = "1"
    r = TS._run_lm(CODE, env)
    assert r.returncode == 0, r.stderr[-2500:]
    return r, json.loads([l for l in r.stdout.splitlines() if l.startswith("{")][-1])


@unittest.skipUnless(TS.HAVE_LM, "no lmcache venv")
class WithoutTheVariableTheDefectIsUnchanged(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.d = run(False)

    def test_the_repeat_ask_loads_the_declined_hit(self):
        self.assertEqual(self.d["d_first"], 0)
        self.assertEqual(self.d["d_repeat"], 3328, "step 23's defect: the repeat is answered from the lookup cache and loads")
        self.assertEqual(self.d["d_lookups"], 1, "the repeat never calls lookup")

    def test_nothing_new_is_counted_or_printed(self):
        self.assertEqual(self.d["stats"]["sched_decline_kept"], 0)
        self.assertEqual(self.d["stats"]["sched_decline_relooked"], 0)
        self.assertNotIn("KEEP DECLINE ACTIVE", self.r.stdout)
        self.assertNotIn("RLKV-KEEP", self.r.stdout)


@unittest.skipUnless(TS.HAVE_LM, "no lmcache venv")
class WithTheVariableADeclineIsKept(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.d = run(True)

    def test_the_banner_once(self):
        self.assertEqual(self.r.stdout.count("RLKV: SCHED KEEP DECLINE ACTIVE"), 1)

    def test_the_repeat_ask_stays_declined_and_keeps_the_save_skip(self):
        self.assertEqual(self.d["d_first"], 0)
        self.assertEqual(self.d["d_repeat"], 0, "the repeat takes LMCache's below-min branch")
        self.assertEqual(self.d["d_lookups"], 1)
        self.assertEqual(self.d["d_loadspec"], 3328, "the full hit still recorded for save-skip (no re-store)")
        self.assertIn("RLKV-KEEP req=r1", self.r.stdout)

    def test_the_minimum_is_restored_after_every_call(self):
        for k in ("d_min_after_first", "d_min_after_repeat", "l_min", "f_min", "g_min"):
            self.assertEqual(self.d[k], 7, k)

    def test_a_loaded_request_is_not_affected(self):
        self.assertEqual(self.d["l_first"], 3328)
        self.assertEqual(self.d["l_repeat"], 3328)

    def test_a_fresh_lookup_decides_on_the_original_minimum(self):
        self.assertEqual(self.d["f_first"], 0)
        self.assertEqual(self.d["f_fresh"], 3328, "a fresh decision to load is not blocked by the raised minimum")
        self.assertTrue(self.d["f_forgotten"], "a later load decision forgets the decline")
        self.assertEqual(self.d["g_again"], 0)

    def test_the_counters(self):
        st = self.d["stats"]
        self.assertEqual(st["sched_decline_kept"], 1)          # r1's repeat, answered from the cache
        self.assertEqual(st["sched_decline_relooked"], 2)      # r3's and r4's fresh lookups

    def test_the_record_is_bounded(self):
        self.assertEqual(self.d["bounded"], ["b2", "b3"])


class TheWiring(unittest.TestCase):
    def test_off_by_default_and_named(self):
        src = open(os.path.join(TS.HOOK, "rlkv_sched_rule.py")).read()
        self.assertIn('KEEP_DECLINE = os.environ.get("RLKV_SCHED_KEEP_DECLINE", "0") == "1"', src)
        self.assertIn("if wrapped and KEEP_DECLINE:", src)
        self.assertIn('stats["sched_decline_kept" if served else "sched_decline_relooked"] += 1', src)


if __name__ == "__main__":
    unittest.main()
