"""T156 (10-12): the decision line carries the request's wait in line up to the admitting decision (admit_ms, LAST on the line),
so the CPU-load term under load is read on the time AFTER the wait -- T149's interval was +/- 500-800 us per token because a
~50 s wait dominated every overloaded TTFT. These tests pin the writer (the real hook on the real adapter) and the value."""
import json
import os
import re
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
sys.path.append(os.path.join(REPO, "outdated_code", "tools"))   # 12-03: retired tools the tests still import
import test_sched_rule as TS  # noqa: E402  (the harness: HOOK, HAVE_LM, _run_lm, the real adapter)
S = TS.S


class TheValue(unittest.TestCase):
    def test_ms_since_arrival(self):
        self.assertEqual(S.admit_ms(1000.0, now=1002.5), 2500)

    def test_unknown_or_impossible_is_minus_one(self):
        for bad in (None, True, "x", 2000.0):          # no arrival, a bool, garbage, an arrival in the future
            self.assertEqual(S.admit_ms(bad, now=1000.0), -1, bad)
        self.assertEqual(S.admit_ms(0.0, now=1e9), -1, "an epoch-zero arrival is not a wait of 31 years")


ADMIT_CODE = """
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

def request(rid, n, arrival=None):
    r = types.SimpleNamespace(request_id=rid, prompt_token_ids=list(range(n)), all_token_ids=list(range(n)),
                              num_tokens=n, sampling_params=None, priority=0)
    if arrival is not None:
        r.arrival_time = arrival
    return r

def publish(rid, hits, hc, hs, wait_s):
    S._rates.update({"C": 20e9, "S": 1.2e9, "bytes_per_chunk": 2.5e6})
    S._lookups[rid] = [hits, hc, hs, time.time()]
    S._gate_wait_s = lambda: wait_s
    S.publish("0")

a = adapter(3328); publish("w1", 3328, 0, 13, 5.0)
I.get_num_new_matched_tokens(a, request("w1", 4800, arrival=time.time() - 2.5), 0)
a = adapter(3328); publish("w2", 3328, 0, 13, 5.0)
I.get_num_new_matched_tokens(a, request("w2", 4800), 0)
print(json.dumps({"stash_cleared": S._stash.get("arrival") is None}))
""" % TS.HOOK


@unittest.skipUnless(TS.HAVE_LM, "no lmcache venv")
class TheLineOnTheRealAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = TS._run_lm(ADMIT_CODE, {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_DIR": tempfile.mkdtemp(), "RLKV_SCHED_KEY": "t156"})
        assert cls.r.returncode == 0, cls.r.stderr[-2500:]
        cls.lines = {re.search(r"req=(\S+)", l).group(1): l for l in cls.r.stdout.splitlines() if l.startswith("RLKV-DEC ")}

    def test_the_wait_is_the_last_field_and_measures_the_arrival(self):
        m = re.search(r" admit_ms=(-?\d+)$", self.lines["w1"])
        self.assertIsNotNone(m, self.lines["w1"])
        self.assertTrue(2400 <= int(m.group(1)) <= 4000, m.group(1))

    def test_a_request_without_an_arrival_reads_minus_one(self):
        self.assertTrue(self.lines["w2"].endswith(" admit_ms=-1"), self.lines["w2"])

    def test_the_arrival_does_not_leak_into_the_next_request(self):
        d = json.loads([l for l in self.r.stdout.splitlines() if l.startswith("{")][-1])
        self.assertTrue(d["stash_cleared"])

    def test_every_reader_of_the_line_still_parses_it(self):
        """rtt_us/rule_us stay adjacent (t118_analysis, search_time_reading) and T154's pf note still matches."""
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
        import t118_analysis as T118
        line = self.lines["w1"]
        self.assertRegex(line, r"rtt_us=\d+ rule_us=\d+")
        self.assertRegex(line + "\n", T118.DEC_RE if hasattr(T118, "DEC_RE") else r"rule_us=\d+")
        self.assertIsNotNone(re.search(r"RLKV-DEC req=(\S+) .*?class=(\w+) .*? pf=1 wait_ms=(\d+)",
                                       line.replace(" admit_ms", " pf=1 wait_ms=7 admit_ms")))


if __name__ == "__main__":
    unittest.main()
