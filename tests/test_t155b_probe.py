"""T155b (10-12): the rule's one-chunk probe. A rule that declines every disk hit stops measuring the drive (its rate and finished-load
wait are averages of COMPLETED loads), so after a co-tenant's writer stops it would stay a never-load arm -- T108's trap. With
RLKV_SCHED_PROBE_S > 0 a disk hit the rule would decline loads its CPU part and ONE disk chunk when the last disk sample is older
than that, at most once per window. Off by default: every earlier arm is unchanged."""
import json
import os
import re
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
import test_sched_rule as TS  # noqa: E402  (the harness: HOOK, HAVE_LM, _run_lm, the real adapter)
S = TS.S


class TheTrigger(unittest.TestCase):
    def test_due_only_when_the_sample_is_old_and_no_probe_went_out(self):
        self.assertTrue(S.probe_due(None, 100.0, 0.0, 15))          # never sampled
        self.assertFalse(S.probe_due(90.0, 100.0, 0.0, 15))         # a fresh sample
        self.assertFalse(S.probe_due(80.0, 100.0, 90.0, 15))        # stale, but a probe went out 10 s ago
        self.assertTrue(S.probe_due(80.0, 100.0, 80.0, 15))
        self.assertFalse(S.probe_due(None, 100.0, 0.0, 0))          # off

    def test_off_by_default(self):
        self.assertEqual(S.PROBE_S, 0.0)
        self.assertIn("sched_probe", S.stats)


PROBE_CODE = """
import json, sys, time, types
sys.path.insert(0, %r)
import rlkv_sched_rule as S
S.install_sched_rule()
from lmcache.integration.vllm import vllm_v1_adapter as A
from lmcache.integration.vllm.vllm_v1_adapter import LMCacheConnectorV1Impl as I
A.extract_request_configs = lambda sp: None
A.extract_mm_features = lambda req, modify=False: ([], [])

class FakeClient:
    def __init__(self, hits): self.hits = hits; self.reqs_status = {}
    def lookup_cache(self, lookup_id): return self.reqs_status.get(lookup_id, -1)
    def lookup(self, token_ids, lookup_id, request_configs=None):
        self.reqs_status[lookup_id] = self.hits; return self.hits
    supports_producer_reuse = True

def adapter(hits):
    a = object.__new__(I)
    a.kv_role = "kv_both"; a._manager = types.SimpleNamespace(lookup_client=FakeClient(hits), lookup_server=None)
    a._requests_priority = {}
    a.skip_last_n_tokens = 0; a.config = types.SimpleNamespace(min_retrieve_tokens=0)
    a._max_tokens_per_load = 0; a._lmcache_chunk_size = 256; a.load_specs = {}
    return a

def request(rid, n):
    return types.SimpleNamespace(request_id=rid, prompt_token_ids=list(range(n)), all_token_ids=list(range(n)),
                                 num_tokens=n, sampling_params=None, priority=0)

def publish(rid, hits, hc, hs, wait_s, s_age):
    S._rates.update({"C": 20e9, "S": 1.2e9, "bytes_per_chunk": 2.5e6})
    S._rates_ts["S"] = None if s_age is None else time.time() - s_age
    S._lookups[rid] = [hits, hc, hs, time.time()]
    S._gate_wait_s = lambda: wait_s
    S.publish("0")

out = {}
a = adapter(3328); publish("p1", 3328, 0, 13, 5.0, 100.0)      # slow disk, sample 100 s old: the rule declines -> probe
out["probe_ret"] = I.get_num_new_matched_tokens(a, request("p1", 4800), 0)
a = adapter(3328); publish("p2", 3328, 0, 13, 5.0, 100.0)      # the same, at once: a probe went out -> plain decline
out["again_ret"] = I.get_num_new_matched_tokens(a, request("p2", 4800), 0)
S._probe["last"] = 0.0
a = adapter(3328); publish("p3", 3328, 0, 13, 5.0, 1.0)        # a fresh sample: no probe
out["fresh_ret"] = I.get_num_new_matched_tokens(a, request("p3", 4800), 0)
S._probe["last"] = 0.0
a = adapter(6656); publish("p4", 6656, 13, 13, 5.0, 100.0)     # mixed hit, slow disk: CPU part + one disk chunk
out["mixed_ret"] = I.get_num_new_matched_tokens(a, request("p4", 8000), 0)
out["probes"] = S.stats["sched_probe"]
print(json.dumps(out))
""" % TS.HOOK


@unittest.skipUnless(TS.HAVE_LM, "no lmcache venv")
class TheProbeOnTheRealAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = TS._run_lm(PROBE_CODE, {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_DIR": tempfile.mkdtemp(), "RLKV_SCHED_KEY": "t155b",
                                       "RLKV_SCHED_PROBE_S": "15"})
        assert cls.r.returncode == 0, cls.r.stderr[-2500:]
        cls.d = json.loads([l for l in cls.r.stdout.splitlines() if l.startswith("{")][-1])
        cls.lines = {re.search(r"req=(\S+)", l).group(1): l for l in cls.r.stdout.splitlines() if l.startswith("RLKV-DEC ")}

    def test_the_banner(self):
        self.assertIn("SCHED PROBE ACTIVE probe_s=15", self.r.stdout)

    def test_a_declined_disk_hit_with_a_stale_sample_loads_one_chunk(self):
        self.assertEqual(self.d["probe_ret"], 256)
        self.assertIn("class=probe", self.lines["p1"])

    def test_one_probe_per_window(self):
        self.assertEqual(self.d["again_ret"], 0)
        self.assertIn("class=recompute", self.lines["p2"])

    def test_no_probe_on_a_fresh_sample(self):
        self.assertEqual(self.d["fresh_ret"], 0)

    def test_a_mixed_hit_probes_the_cpu_part_and_one_disk_chunk(self):
        self.assertEqual(self.d["mixed_ret"], 14 * 256)
        self.assertEqual(self.d["probes"], 2)


if __name__ == "__main__":
    unittest.main()
