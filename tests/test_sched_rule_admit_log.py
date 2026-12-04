"""T158 (10-13): the accounting-only admit log. Each admission attempt prints the request's wait in line (RLKV-ADMIT ... admit_ms);
LMCache's answer is returned unchanged; where the rule is installed it does not install (its decision line already carries
admit_ms); the effect gate judges the lines at minute five. For the GPU-hit cells, which do not run the rule."""
import json
import os
import re
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
import test_sched_rule as TS  # noqa: E402  (HOOK, HAVE_LM, _run_lm)

CODE = """
import json, sys, time, types
sys.path.insert(0, %r)
from lmcache.integration.vllm import vllm_v1_adapter as A
from lmcache.integration.vllm.vllm_v1_adapter import LMCacheConnectorV1Impl as I
A.extract_request_configs = lambda sp: None
A.extract_mm_features = lambda req, modify=False: ([], [])
import rlkv_sched_rule as S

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
    a.skip_last_n_tokens = 0; a.config = types.SimpleNamespace(min_retrieve_tokens=8192)
    a._max_tokens_per_load = 0; a._lmcache_chunk_size = 256; a.load_specs = {}
    return a

def request(rid, n, arrival=None):
    r = types.SimpleNamespace(request_id=rid, prompt_token_ids=list(range(n)), all_token_ids=list(range(n)),
                              num_tokens=n, sampling_params=None, priority=0)
    if arrival is not None:
        r.arrival_time = arrival
    return r

out = {}
real = I.get_num_new_matched_tokens
out["plain"] = real(adapter(3328), request("cmpl-rlkv000001-0-a", 4800), 0)
out["installed"] = S.install_admit_log()
out["wrapped"] = I.get_num_new_matched_tokens(adapter(3328), request("cmpl-rlkv000002-0-b", 4800, time.time() - 2.5), 0)
out["no_arrival"] = I.get_num_new_matched_tokens(adapter(3328), request("cmpl-rlkv000003-0-c", 4800), 0)
out["again"] = S.install_admit_log()
print(json.dumps(out))
""" % TS.HOOK

RULE_FIRST = """
import json, sys
sys.path.insert(0, %r)
import rlkv_sched_rule as S
S.install_sched_rule()
print(json.dumps({"installed": S.install_admit_log()}))
""" % TS.HOOK


@unittest.skipUnless(TS.HAVE_LM, "no lmcache venv")
class OnTheRealAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = TS._run_lm(CODE, {})
        assert cls.r.returncode == 0, cls.r.stderr[-2500:]
        cls.d = json.loads([l for l in cls.r.stdout.splitlines() if l.startswith("{")][-1])
        cls.lines = re.findall(r"RLKV-ADMIT req=(\S+) admit_ms=(-?\d+)", cls.r.stdout)

    def test_the_answer_is_lmcaches_own(self):
        self.assertTrue(self.d["installed"])
        self.assertEqual(self.d["wrapped"], self.d["plain"])
        self.assertEqual(self.d["no_arrival"], self.d["plain"])

    def test_the_line_carries_the_wait(self):
        got = dict(self.lines)
        self.assertTrue(2400 <= int(got["cmpl-rlkv000002-0-b"]) <= 4000, got)
        self.assertEqual(got["cmpl-rlkv000003-0-c"], "-1")
        self.assertNotIn("cmpl-rlkv000001-0-a", got, "nothing printed before the install")

    def test_the_banner_and_a_second_install_is_a_no_op(self):
        self.assertEqual(self.r.stdout.count("ADMIT LOG ACTIVE"), 1)
        self.assertTrue(self.d["again"])

    def test_not_over_the_rule(self):
        r = TS._run_lm(RULE_FIRST, {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_DIR": tempfile.mkdtemp(), "RLKV_SCHED_KEY": "t158"})
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertFalse(json.loads([l for l in r.stdout.splitlines() if l.startswith("{")][-1])["installed"])
        self.assertIn("ADMIT LOG not installed", r.stdout)


class TheGate(unittest.TestCase):
    def _lines(self, waits, banner=True):
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
        import effect_gate as G
        text = ("RLKV: ADMIT LOG ACTIVE -- accounting only\n" if banner else "") + "".join(
            f"(EngineCore pid=1) RLKV-ADMIT req=cmpl-rlkv{i:06d}-0-x admit_ms={w}\n" for i, w in enumerate(waits))
        _, lines = G._judge("lm_t158test_s32b4", text, 400, lmcache=True)
        return [l for l in lines if "admit log carries" in l]

    def test_waits_pass(self):
        got = self._lines([30000 + i for i in range(400)]); self.assertEqual(len(got), 1); self.assertIn("PASS", got[0])

    def test_missing_waits_fail(self):
        got = self._lines([-1] * 400); self.assertEqual(len(got), 1); self.assertIn("FAIL", got[0])

    def test_no_banner_no_check(self):
        self.assertEqual(self._lines([-1] * 10, banner=False), [])


if __name__ == "__main__":
    unittest.main()
