"""T117 (2026-09-23): the scheduler-side fetch-or-recompute decision -- lmcache_hook/rlkv_sched_rule.py.

Pinned here, and why:
  * the arithmetic is PURE and tested on the cases that matter: an all-CPU hit loads, a slow disk recomputes, a busier GPU
    (higher p) loads MORE not less, a tie goes to the cut that loads fewer tokens (user, 09-23), tokens beyond the hit cancel;
  * the side channel: publish / read round trip, staleness by mtime, the minimum over ranks as LMCache takes it;
  * CONTRACTS on the real 0.5.4 classes, because every wrap here is a monkeypatch: the adapter's method and the LoadSpec fields
    it sets; the lookup client's signature and reqs_status; and the ORDER the trick depends on -- inside
    get_num_new_matched_tokens the lookup is called BEFORE config.min_retrieve_tokens is read, so a decline made inside the
    lookup can raise the threshold for the rest of that one call; LMCacheEngine.lookup pins lookup_pins[lookup_id]; both
    backends expose batched_get_non_blocking (the read path T113 missed);
  * the install on the real classes wraps every target and says so, a second install is a no-op, and WITHOUT the variable
    nothing is wrapped and no banner is printed (a control must not receive it);
  * end to end on the REAL adapter method with fakes only at its edges: a slow-disk record makes it return 0 with the full hit
    recorded in LoadSpec (LMCache's own save-skip branch) and the threshold restored; a fast record returns the hit; a
    CPU-prefix record returns the aligned prefix; and reqs_status agrees with what was returned.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
LM = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
HAVE_LM = os.path.exists(LM)

os.environ.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
import rlkv_sched_rule as S  # noqa: E402

MB = 1e6


class TheArithmetic(unittest.TestCase):
    """decide(hits_beyond, h_c, h_s, chunk, bytes_per_chunk, p_us, r_c_bps, r_s_bps, wait_s_s)"""

    def test_an_all_cpu_hit_is_loaded(self):
        cut, cls, tie, tl, tr = S.decide(3328, 13, 0, 256, 2.5e6, 341, 20e9, 1.2e9, 0.0)
        self.assertEqual(cls, "cpu"); self.assertEqual(cut, 3328); self.assertFalse(tie)
        self.assertLess(tl, 0.01)                                   # ~8 ms, the pilot's CPU term

    def test_a_slow_disk_hit_is_recomputed(self):
        """3,328 tokens at 341 us = 1.13 s to recompute; the disk load would be 5 s of wait plus the bytes."""
        cut, cls, tie, tl, tr = S.decide(3328, 0, 13, 256, 2.5e6, 341, 20e9, 1.2e9, 5.0)
        self.assertEqual(cls, "recompute"); self.assertEqual(cut, 0)

    def test_a_fast_disk_hit_is_loaded(self):
        cut, cls, tie, tl, tr = S.decide(3328, 0, 13, 256, 2.5e6, 341, 20e9, 1.2e9, 0.05)
        self.assertEqual(cls, "all"); self.assertEqual(cut, 3328)

    def test_a_busier_gpu_loads_more_not_less(self):
        """The user's question of 09-23: with p higher, the same disk hit flips from recompute to load."""
        lo = S.decide(3328, 0, 13, 256, 2.5e6, 300, 20e9, 1.2e9, 0.9)
        hi = S.decide(3328, 0, 13, 256, 2.5e6, 427, 20e9, 1.2e9, 0.9)
        self.assertEqual(lo[1], "recompute"); self.assertEqual(hi[1], "all")

    def test_a_mixed_hit_can_take_the_cpu_prefix_only(self):
        cut, cls, tie, tl, tr = S.decide(6656, 13, 13, 256, 2.5e6, 341, 20e9, 1.2e9, 5.0)
        self.assertEqual(cls, "cpu"); self.assertEqual(cut, 3328)

    def test_a_tie_goes_to_the_cut_that_loads_less(self):
        """Loading and recomputing priced within 10 % of each other: the user's call is load less."""
        # 1,000 tokens at 300 us = 0.300 s recompute; disk: 4 chunks x 2.5 MB / 1.2 GB/s + 0.29 s wait = 0.298 s
        cut, cls, tie, tl, tr = S.decide(1000, 0, 4, 256, 2.5e6, 300, 20e9, 1.2e9, 0.29)
        self.assertTrue(tie, (tl, tr))
        self.assertEqual(cls, "recompute")

    def test_nothing_beyond_the_gpu_decides_nothing(self):
        self.assertEqual(S.decide(0, 5, 5, 256, 2.5e6, 341, 20e9, 1.2e9, 0.0)[1], "none")

    def test_missing_rates_never_divide_by_zero(self):
        cut, cls, *_ = S.decide(3328, 0, 13, 256, 0, 341, 0, 0, 0.0)
        self.assertIn(cls, ("recompute", "all", "cpu"))


class TheSideChannel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.saved = (S.DIR, S.KEY, S.STALE_S, dict(S._rates), dict(S._lookups))
        S.DIR, S.KEY, S.STALE_S = self.tmp.name, "testarm", 60.0
        S._lookups.clear(); S._rates.update({"C": 20e9, "S": 1.2e9, "bytes_per_chunk": 2.5e6})

    def tearDown(self):
        S.DIR, S.KEY, S.STALE_S, rates, look = self.saved
        S._rates.update(rates); S._lookups.clear(); S._lookups.update(look)

    def test_round_trip(self):
        S._lookups["req-1"] = [3328, 13, 0, time.time()]
        S.publish("0")
        got = S.read_split("req-1")
        self.assertIsNotNone(got)
        hits, hc, hs, rates = got
        self.assertEqual((hits, hc, hs), (3328, 13, 0))
        self.assertAlmostEqual(rates["r_s_bps"], 1.2e9)

    def test_the_minimum_over_ranks_as_lmcache_takes_it(self):
        S._lookups["req-2"] = [6656, 26, 0, time.time()]; S.publish("0")
        S._lookups["req-2"] = [3328, 13, 0, time.time()]; S.publish("1")
        self.assertEqual(S.read_split("req-2")[0], 3328)

    def test_a_stale_record_is_not_read(self):
        S._lookups["req-3"] = [3328, 13, 0, time.time()]; S.publish("0")
        old = time.time() - 600
        os.utime(S._path("0"), (old, old))
        self.assertIsNone(S.read_split("req-3"))

    def test_an_unknown_lookup_is_none_not_a_guess(self):
        S._lookups["req-4"] = [3328, 13, 0, time.time()]; S.publish("0")
        self.assertIsNone(S.read_split("req-9"))


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheContracts(unittest.TestCase):
    """Every wrap is a monkeypatch on 0.5.4; these fail the moment the target moves."""

    def src(self, mod):
        r = subprocess.run([LM, "-c", "import inspect, importlib; m = importlib.import_module(%r); print(inspect.getsource(m))" % mod],
                           capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return r.stdout

    def test_the_adapter_calls_the_lookup_before_it_reads_min_retrieve_tokens(self):
        """The precondition of the decline trick: raise the threshold INSIDE the lookup, have it read AFTER."""
        src = self.src("lmcache.integration.vllm.vllm_v1_adapter")
        m = src[src.index("def get_num_new_matched_tokens("):src.index("def update_state_after_alloc(")]
        self.assertLess(m.index("self.lookup_client.lookup("), m.index("self.config.min_retrieve_tokens"))
        self.assertIn("below_min_retrieve", m)
        self.assertIn("LoadSpec(", m)
        for field in ("vllm_cached_tokens", "lmcache_cached_tokens", "can_load"):
            self.assertIn(field, src[src.index("class LoadSpec"):src.index("class SaveSpec")])

    def test_the_lookup_client_signature_and_status_the_wrap_relies_on(self):
        src = self.src("lmcache.v1.lookup_client.lmcache_lookup_client")
        self.assertRegex(src, r"def lookup\(\s*self,\s*token_ids[^)]*lookup_id: str,\s*request_configs")
        self.assertIn("self.reqs_status[lookup_id] = num_hit_toks", src)
        self.assertIn("num_hit_toks = min(results)", src)
        self.assertIn('lookup_result.to_bytes(4, "big")', src)           # a bare int: the split cannot ride the reply

    def test_the_worker_pins_the_split_the_wrap_reads(self):
        src = self.src("lmcache.v1.cache_engine")
        self.assertIn("self.lookup_pins[lookup_id] = block_mapping", src)
        self.assertRegex(src, r"def lookup\(\s*self,\s*tokens")

    def test_both_backends_read_through_batched_get_non_blocking(self):
        code = ("from lmcache.v1.storage_backend.local_cpu_backend import LocalCPUBackend as C\n"
                "from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend as D\n"
                "print(hasattr(C, 'batched_get_non_blocking'), hasattr(D, 'batched_get_non_blocking'))\n")
        r = subprocess.run([LM, "-c", code], capture_output=True, text=True, timeout=180)
        self.assertIn("True True", r.stdout, r.stderr[-500:])
        src = self.src("lmcache.v1.storage_backend.storage_manager")
        self.assertIn("backend.batched_get_non_blocking(", src)


def _run_lm(code, env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("RLKV_")}
    e.update(env)
    e["PYTHONPATH"] = HOOK
    r = subprocess.run([LM, "-c", code], capture_output=True, text=True, timeout=240, cwd=REPO, env=e)
    return r


INSTALL_CODE = """
import json, os, sys
sys.path.insert(0, %r)
import rlkv_sched_rule as S
first = S.install_sched_rule(); second = S.install_sched_rule()
from lmcache.integration.vllm.vllm_v1_adapter import LMCacheConnectorV1Impl as I
from lmcache.v1.lookup_client.lmcache_lookup_client import LMCacheLookupClient as C
from lmcache.v1.cache_engine import LMCacheEngine as E
from lmcache.v1.storage_backend.local_cpu_backend import LocalCPUBackend as CB
print(json.dumps({"first": first, "second": second, "impl": bool(I.__dict__.get("_rlkv_sched")),
                  "client": not hasattr(C, "_rlkv_sched"), "engine": bool(E.__dict__.get("_rlkv_sched")),
                  "cpu": bool(CB.__dict__.get("_rlkv_sched_rate"))}))
""" % HOOK


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheInstall(unittest.TestCase):
    def test_it_wraps_every_target_on_the_real_classes_and_says_so_once(self):
        r = _run_lm(INSTALL_CODE, {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_DIR": tempfile.mkdtemp()})
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        d = json.loads([l for l in r.stdout.splitlines() if l.startswith("{")][-1])
        # PYTHONPATH carries lmcache_hook, so sitecustomize installed the rule at interpreter start -- exactly as in the
        # engine -- and the script's own calls are both no-ops. The targets are wrapped and the banner printed ONCE.
        self.assertTrue(d["impl"] and d["client"] and d["engine"] and d["cpu"], d)
        self.assertFalse(d["first"] or d["second"], "an install after sitecustomize's must be a no-op, not a double wrap")
        self.assertEqual(r.stdout.count("SCHED RULE ACTIVE"), 1)

    def test_without_the_variable_nothing_is_wrapped_and_nothing_is_printed(self):
        r = _run_lm(INSTALL_CODE, {})
        d = json.loads([l for l in r.stdout.splitlines() if l.startswith("{")][-1])
        self.assertFalse(d["first"] or d["impl"] or d["engine"] or d["cpu"], d)
        self.assertTrue(d["client"], "the client class is never touched (the deciding lookup lives on the instance, per call)")
        self.assertNotIn("SCHED RULE", r.stdout)


E2E_CODE = """
import json, os, sys, time, types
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

def publish(rid, hits, hc, hs, wait_s):
    S._rates.update({"C": 20e9, "S": 1.2e9, "bytes_per_chunk": 2.5e6})
    S._lookups[rid] = [hits, hc, hs, time.time()]
    S._gate_wait_s = lambda: wait_s
    S.publish("0")

out = {}
# 1. slow disk: decline through the below-min branch
a = adapter(3328); publish("r1", 3328, 0, 13, 5.0)
ret = I.get_num_new_matched_tokens(a, request("r1", 4800), 0)
out["decline_ret"] = ret; out["decline_loadspec"] = a.load_specs["r1"].lmcache_cached_tokens
out["decline_min_restored"] = a.config.min_retrieve_tokens; out["decline_status"] = a.lookup_client.reqs_status["r1"]
# 2. fast disk: load it all
a = adapter(3328); publish("r2", 3328, 0, 13, 0.05)
out["all_ret"] = I.get_num_new_matched_tokens(a, request("r2", 4800), 0)
# 3. mixed, slow disk: the CPU prefix only
a = adapter(6656); publish("r3", 6656, 13, 13, 5.0)
out["cpu_ret"] = I.get_num_new_matched_tokens(a, request("r3", 8000), 0)
out["cpu_status"] = a.lookup_client.reqs_status["r3"]
# 4. no record: LMCache's own behaviour, counted
a = adapter(3328)
out["missing_ret"] = I.get_num_new_matched_tokens(a, request("r4", 4800), 0)
out["stats"] = {k: S.stats[k] for k in ("sched_decisions", "sched_recompute", "sched_cut_cpu", "sched_load_all", "sched_split_missing")}
print(json.dumps(out))
""" % HOOK


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class EndToEndOnTheRealAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = _run_lm(E2E_CODE, {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_DIR": tempfile.mkdtemp(), "RLKV_SCHED_KEY": "e2e"})
        assert cls.r.returncode == 0, cls.r.stderr[-2500:]
        cls.d = json.loads([l for l in cls.r.stdout.splitlines() if l.startswith("{")][-1])

    def test_a_slow_disk_hit_is_declined_through_lmcaches_own_branch(self):
        d = self.d
        self.assertEqual(d["decline_ret"], 0, "a decline must return 0 (nothing to load)")
        self.assertEqual(d["decline_loadspec"], 3328, "the FULL hit must be recorded in LoadSpec for save-skip (no re-store)")
        self.assertEqual(d["decline_min_restored"], 0, "config.min_retrieve_tokens must be restored after the call")
        self.assertEqual(d["decline_status"], 3328, "reqs_status carries the returned value")
        self.assertIn("class=recompute", self.r.stdout)

    def test_a_fast_disk_hit_is_loaded_in_full(self):
        self.assertEqual(self.d["all_ret"], 3328)

    def test_a_mixed_hit_over_a_slow_disk_takes_the_cpu_prefix(self):
        self.assertEqual(self.d["cpu_ret"], 3328)
        self.assertEqual(self.d["cpu_status"], 3328, "reqs_status must agree with the cut, or lookup_cache disagrees on preemption")

    def test_a_missing_record_falls_back_to_lmcache_and_is_counted(self):
        self.assertEqual(self.d["missing_ret"], 3328)
        self.assertEqual(self.d["stats"]["sched_split_missing"], 1)
        self.assertEqual(self.d["stats"]["sched_decisions"], 3)
        self.assertEqual((self.d["stats"]["sched_recompute"], self.d["stats"]["sched_cut_cpu"], self.d["stats"]["sched_load_all"]), (1, 1, 1))

    def test_every_decision_is_logged_per_lookup_with_its_length(self):
        lines = [l for l in self.r.stdout.splitlines() if l.startswith("RLKV-DEC ")]
        self.assertEqual(len(lines), 3, self.r.stdout[-1500:])
        for l in lines:
            self.assertRegex(l, r"req=\S+ L=\d+ gpu=\d+ hits=\d+ hC=\d+ hS=\d+ p_us=\d+ .* rtt_us=\d+ rule_us=\d+")


class TheSafetyProperty(unittest.TestCase):
    def test_the_module_never_reorders_delays_or_drops(self):
        with open(os.path.join(HOOK, "rlkv_sched_rule.py")) as fh:
            src = fh.read()
        body = src.split('"""', 2)[2]
        # the stats reporter sleeps between its lines on its own daemon thread; nothing on a request path may
        body = body[:body.index("def _start_reporter")] + body[body.index("def install_sched_rule"):]
        code = "\\n".join(l for l in body.splitlines() if not l.lstrip().startswith("#"))
        for word in ("time.sleep(", "asyncio.sleep(", "priority", ".pop(0)", ".sort(", "schedul" + "ing"):
            self.assertNotIn(word, code, word)

    def test_every_variable_it_reads_is_stamped(self):
        with open(os.path.join(HOOK, "rlkv_sched_rule.py")) as fh:
            src = fh.read()
        with open(os.path.join(REPO, "tools", "provenance.py")) as fh:
            prov = fh.read()
        for var in sorted(set(re.findall(r'os\.environ\.get\("(RLKV_[A-Z_]+)"', src))):
            self.assertIn(var, prov, f"{var} is read by the hook and not stamped (T59)")


if __name__ == "__main__":
    unittest.main()


class TheEffectGate(unittest.TestCase):
    """tools/effect_gate.py judges a rule arm at 300 requests on its own counters, exactly as it judges the timers: present
    but not acting fails; a control that acts fails; the worker's measure mode must be there or the load is priced as bytes/rate
    only (T108's form)."""

    def setUp(self):
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import effect_gate
        self.eg = effect_gate

    def line(self, **kw):
        base = dict(sched_decisions=280, sched_recompute=90, sched_cut_cpu=20, sched_load_all=170, sched_tie=5,
                    sched_split_missing=3, sched_p_us=380, sched_rule_us_max=900, sched_rtt_us_max=3000)
        base.update(kw)
        return "RLKV-SCHED " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"

    def judge(self, text, n=300, active=True, measure=True):
        head = ("RLKV: SCHED RULE ACTIVE -- x\n" if active else "") + ("RLKV: LMCACHE MEASURE MODE ACTIVE (x)\n" if measure else "")
        return self.eg.judge("arm", "RLKV: TERM TIMERS ACTIVE\n" + head + text, n, lmcache=True)

    def _has(self, lines, needle):
        return any(needle in x for x in lines)

    def test_a_rule_arm_that_decides_passes(self):
        v, lines = self.judge(self.line())
        self.assertFalse(self._has(lines, "FAIL  the scheduler-side rule") or self._has(lines, "FAIL  the tier split")
                         or self._has(lines, "FAIL  the engine's prefill") or self._has(lines, "FAIL  the worker measures"), lines)

    def test_an_inert_banner_fails(self):
        v, lines = self.eg.judge("arm", "RLKV: SCHED RULE INERT -- x\n" + self.line(sched_decisions=0), 300, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "INERT"), lines)

    def test_a_rule_arm_that_never_decides_fails_at_300(self):
        v, lines = self.judge(self.line(sched_decisions=0))
        self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "sched_decisions=0"), lines)

    def test_a_stale_side_channel_fails(self):
        v, lines = self.judge(self.line(sched_split_missing=100))
        self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "side channel is stale"), lines)

    def test_a_prefill_estimate_outside_the_band_fails(self):
        for p in (40, 2000):
            v, lines = self.judge(self.line(sched_p_us=p))
            self.assertEqual(v, "FAIL", p); self.assertTrue(self._has(lines, "step-loop estimate"), lines)

    def test_the_rule_without_the_workers_measure_mode_fails(self):
        v, lines = self.judge(self.line(), measure=False)
        self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "T108's form"), lines)

    def test_a_control_that_decides_fails(self):
        v, lines = self.judge(self.line(sched_decisions=12), active=False, measure=False)
        self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "CONTROL arm shows sched_decisions"), lines)

    def test_a_control_that_does_not_decide_is_untouched_by_this_block(self):
        v, lines = self.judge(self.line(sched_decisions=0), active=False, measure=False)
        self.assertFalse(self._has(lines, "CONTROL arm shows") or self._has(lines, "scheduler-side rule"), lines)
