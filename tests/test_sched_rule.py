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
sys.path.append(os.path.join(REPO, "outdated_code", "tools"))   # 12-03: retired tools the tests still import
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

    def test_a_cpu_load_is_never_free(self):
        """T132 (09-30): r_c was never measured in any rule session (sched_r_c_mbps=0), and the CPU cut was priced at zero.
        Without a measured rate the CPU part moves at the host-to-GPU link; with one, never faster than the link."""
        tok, bpt = 3328, 2.5e6 / 256
        _, _, _, tl, _ = S.decide(tok, 13, 0, 256, 2.5e6, 341, 0, 1.2e9, 0.0)
        self.assertAlmostEqual(tl, tok * bpt / S.H2D_BPS)
        self.assertGreater(tl, 0.0)
        _, _, _, tl_fast, _ = S.decide(tok, 13, 0, 256, 2.5e6, 341, 100e9, 1.2e9, 0.0)
        self.assertAlmostEqual(tl_fast, tok * bpt / S.H2D_BPS, msg="a measured rate above the link is capped at the link")
        _, _, _, tl_slow, _ = S.decide(tok, 13, 0, 256, 2.5e6, 341, 5e9, 1.2e9, 0.0)
        self.assertAlmostEqual(tl_slow, tok * bpt / 5e9, msg="a measured rate below the link is used as measured")

    def test_the_link_default_is_this_boxs_measured_ceiling(self):
        self.assertEqual(S.cpu_rate(0, None), S.H2D_BPS)
        self.assertEqual(float(os.environ.get("RLKV_SCHED_H2D_BPS", "13.47e9")), 13.47e9)
        self.assertIn("sched_r_c_fallback", S.stats)

    def test_missing_rates_never_divide_by_zero(self):
        cut, cls, *_ = S.decide(3328, 0, 13, 256, 0, 341, 0, 0, 0.0)
        self.assertIn(cls, ("recompute", "all", "cpu"))


class ThePrefillEstimator(unittest.TestCase):
    """09-24, the live smoke: the step-loop ratio read 8,642 us/token (decode steps mixed in) and every decision was "load
    all". p(g) is now per request, T114's definition: wall from the first chunk's step to the step after the last chunk,
    over the tokens the GPU prefills. Decode steps are not a request's prefill and cannot move it."""

    def setUp(self):
        S._p.update({"last_t": None, "ema_us": None, "ema_step_us": None, "reqs": {}, "n": 0, "step_wall_ema": None, "loaded": {}, "skipped": 0,
                     "small": 0, "sample_last_us": None, "sample_max_us": None})

    @staticmethod
    def step(now, new=(), sched=None, finished=(), preempted=()):
        from types import SimpleNamespace as NS
        out = NS(scheduled_new_reqs=[NS(req_id=r, prompt_token_ids=[0] * n, num_computed_tokens=c) for r, n, c in new],
                 num_scheduled_tokens=dict(sched or {}), finished_req_ids=set(finished), preempted_req_ids=set(preempted),
                 total_num_scheduled_tokens=sum((sched or {}).values()), scheduled_cached_reqs=NS(req_ids=[]))
        S._p_observe(out, now)

    def test_one_request_in_two_chunks_is_priced_from_first_chunk_to_the_step_after_the_last(self):
        self.step(0.0, new=[("A", 1200, 200)], sched={"A": 500})          # 1,000 to prefill: 200 were computed at admission
        self.step(0.1, sched={"A": 500})                                   # last chunk
        self.assertIsNone(S._p["ema_us"], "not priced until the step after its last chunk")
        self.step(0.2, sched={"A": 1})                                     # its first decode step: the prefill is done
        self.assertAlmostEqual(S._p["ema_us"], 200.0, places=6)            # 0.2 s / 1,000 tokens
        self.assertEqual(S._p["n"], 1); self.assertEqual(S._p["reqs"], {})

    def test_decode_steps_never_move_it(self):
        self.step(0.0, new=[("A", 1000, 0)], sched={"A": 1000}); self.step(0.1, sched={"A": 1})
        p0 = S._p["ema_us"]
        for i in range(2, 50):
            self.step(0.1 * i, sched={"A": 1})                             # 25 ms-class decode steps for one token each
        self.assertEqual(S._p["ema_us"], p0)

    def test_sharing_shows_as_a_longer_wall_per_token(self):
        # two requests interleaved: each gets 500 of its 1,000 per step, so each spans two steps of 0.15 s
        self.step(0.0, new=[("A", 1000, 0), ("B", 1000, 0)], sched={"A": 500, "B": 500})
        self.step(0.15, sched={"A": 500, "B": 500})
        self.step(0.30, sched={"A": 1, "B": 1})
        self.assertAlmostEqual(S._p["ema_us"], 300.0, places=6)           # 0.30 s / 1,000 for each, the EMA of two equals

    def test_a_preempted_or_finished_request_is_dropped_not_measured(self):
        self.step(0.0, new=[("A", 1000, 0)], sched={"A": 500})
        self.step(0.1, sched={}, preempted=["A"])
        self.assertEqual(S._p["reqs"], {}); self.assertIsNone(S._p["ema_us"])
        self.step(0.2, new=[("B", 1000, 0)], sched={"B": 500})
        self.step(0.3, sched={}, finished=["B"])
        self.assertEqual(S._p["reqs"], {}); self.assertIsNone(S._p["ema_us"])

    def test_an_idle_gap_after_the_last_chunk_is_priced_at_the_step_wall_not_the_idle_time(self):
        self.step(0.0, new=[("W", 1000, 0)], sched={"W": 500}); self.step(0.1, sched={"W": 500}); self.step(0.2, sched={"W": 1})
        self.step(0.3, new=[("A", 1000, 0)], sched={"A": 1000})           # one chunk, then the engine idles 10 s
        self.step(10.3, sched={})
        self.assertLess(S._p["ema_us"], 400.0, "10 s of idle must not become the request's prefill")

    def test_a_request_the_rule_chose_to_load_is_not_a_p_sample(self):
        """Its prefill step carries the load; pricing that as compute read 624-761 us/token on the smoke (histogram: 358-379)."""
        S._p["loaded"]["L"] = True
        self.step(0.0, new=[("L", 1000, 0), ("R", 1000, 0)], sched={"L": 1000, "R": 1000})
        self.step(0.5, sched={"L": 1, "R": 1})
        self.assertAlmostEqual(S._p["ema_us"], 500.0, places=6, msg="only R priced")
        self.assertEqual(S._p["n"], 1); self.assertEqual(S._p["skipped"], 1); self.assertEqual(S._p["loaded"], {})

    def test_the_stats_line_carries_p_and_the_request_count(self):
        for k in ("sched_p_us", "sched_p_step_us", "sched_p_reqs", "sched_p_skipped_loads",
                  "sched_p_small_skipped", "sched_p_sample_last_us", "sched_p_sample_max_us"):   # T132
            self.assertIn(k, S.stats)

    def test_a_request_too_small_to_price_is_not_a_p_sample(self):
        """T132, from T131's Qwen arms: a request with 40 tokens to prefill whose wall spanned a 0.85 s stall read ~21,000 us per
        token and moved the EMA 270 -> 2,346 in one step. Below one chunk (P_MIN_TOKENS) a request is skipped and counted."""
        self.step(0.0, new=[("A", 1000, 0)], sched={"A": 1000}); self.step(0.3, sched={"A": 1})
        self.assertAlmostEqual(S._p["ema_us"], 300.0, places=6)
        self.step(0.4, new=[("tiny", 1040, 1000)], sched={"tiny": 40})     # 40 tokens to prefill, then a stall
        self.step(1.25, sched={"tiny": 1})
        self.assertAlmostEqual(S._p["ema_us"], 300.0, places=6, msg="the tiny request must not move p")
        self.assertEqual(S._p["small"], 1); self.assertEqual(S._p["n"], 1)
        self.assertGreaterEqual(S.P_MIN_TOKENS, 256)

    def test_each_priced_request_leaves_its_sample(self):
        """T132: the per-request sample is kept so a jump is attributable to the request that caused it."""
        self.step(0.0, new=[("A", 1000, 0)], sched={"A": 1000}); self.step(0.3, sched={"A": 1})
        self.step(0.4, new=[("B", 1000, 0)], sched={"B": 1000}); self.step(0.9, sched={"B": 1})
        self.assertAlmostEqual(S._p["sample_last_us"], 500.0, places=6)
        self.assertAlmostEqual(S._p["sample_max_us"], 500.0, places=6)


class TheReadPathTheRuleMeasures(unittest.TestCase):
    """09-24, the live smoke: the rule wrapped only batched_get_non_blocking, which LMCacheEngine.retrieve never takes
    (storage_manager.batched_get calls batched_get_blocking), so no rate was ever measured and every decision took the
    cold-fetch escape. Pinned: the method batched_get calls in the INSTALLED LMCache is one the rule wraps, and driving
    the sync path on the real classes records a rate for each tier."""

    @unittest.skipUnless(HAVE_LM, "needs .venv_lmcache")
    def test_the_installed_lmcache_read_path_is_wrapped(self):
        r = subprocess.run([LM, "-c", "import inspect, lmcache.v1.storage_backend.storage_manager as m; print(inspect.getsource(m.StorageManager.batched_get))"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-300:])
        called = set(re.findall(r"storage_backend\.(batched_get_\w+)\(", r.stdout))
        self.assertTrue(called, "batched_get calls no backend read?")
        src = open(os.path.join(REPO, "lmcache_hook", "rlkv_sched_rule.py")).read()
        for m in called:
            self.assertIn(f'wrapped.append("%s.{m}" % name)', src, f"retrieve reads through {m}, which the rule does not wrap")

    @unittest.skipUnless(HAVE_LM, "needs .venv_lmcache")
    def test_the_sync_batched_read_records_a_rate_for_both_tiers(self):
        script = r'''
import os, sys, json, threading, logging, asyncio
sys.path.insert(0, os.path.join(os.getcwd(), "lmcache_hook")); logging.disable(logging.CRITICAL)
import rlkv_sched_rule as S
from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend
from lmcache.v1.storage_backend.local_cpu_backend import LocalCPUBackend
from lmcache.utils import DiskCacheMetadata
import torch, time
def fake_sync(self, keys, *a, **k):
    time.sleep(0.005); return [None] * len(keys)
LocalDiskBackend.batched_get_blocking = fake_sync; LocalCPUBackend.batched_get_blocking = fake_sync
assert S.install_sched_rule()
b = object.__new__(LocalDiskBackend); b.dict = {"k": DiskCacheMetadata(path="/x", size=64 << 20, shape=torch.Size([1]), dtype=torch.float16)}
b.batched_get_blocking(["k"])
class Obj:
    def get_size(self): return 32 << 20
c = object.__new__(LocalCPUBackend); c.dict = {"c": Obj()}
c.batched_get_blocking(["c"])
print(json.dumps({"S": S._rates["S"] or 0, "C": S._rates["C"] or 0, "bpc": S._rates["bytes_per_chunk"] or 0, "cpu_reads": S.stats["term_cpu_reads"]}))
'''
        env = dict(os.environ, RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t", RLKV_SCHED_DIR=tempfile.mkdtemp(), RLKV_SCHED_STATS_PERIOD_S="0")
        r = subprocess.run([LM, "-c", script], cwd=REPO, capture_output=True, text=True, timeout=180, env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        d = json.loads(r.stdout.strip().split("\n")[-1])
        self.assertGreater(d["S"], 0); self.assertGreater(d["C"], 0); self.assertGreater(d["bpc"], 0); self.assertEqual(d["cpu_reads"], 1)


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
        # the stats reporter (and, since T206, the device sampler) sleeps between its lines on its own daemon thread; nothing on a request path may
        body = body[:body.index("def _start_reporter")] + body[body.index("def install_sched_rule"):]
        code = "\\n".join(l for l in body.splitlines() if not l.lstrip().startswith("#"))
        for word in ("time.sleep(", "asyncio.sleep(", "priority", ".pop(0)", ".sort(", "schedul" + "ing"):
            self.assertNotIn(word, code, word)

    def test_every_variable_it_reads_is_stamped(self):
        with open(os.path.join(HOOK, "rlkv_sched_rule.py")) as fh:
            src = fh.read()
        with open(os.path.join(REPO, "tools", "run", "provenance.py")) as fh:
            prov = fh.read()
        for var in sorted(set(re.findall(r'os\.environ\.get\("(RLKV_[A-Z_]+)"', src))):
            self.assertIn(var, prov, f"{var} is read by the hook and not stamped (T59)")


if __name__ == "__main__":
    unittest.main()


class TheEffectGate(unittest.TestCase):
    """tools/guards/effect_gate.py judges a rule arm at 300 requests on its own counters, exactly as it judges the timers: present
    but not acting fails; a control that acts fails; the worker's measure mode must be there or the load is priced as bytes/rate
    only (T108's form)."""

    def setUp(self):
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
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

    def test_the_band_admits_an_idle_engines_true_price_and_nothing_below_the_roofline(self):
        """10-01 (user's go): floor 150 -> 100. T136's short-prompt arm read 148 at 300 requests; the roofline's idle floor is 105.
        10-04 (user's go): ceiling 700 -> 1,000. T97's production-shaped trace reads 620-760 (637 and 659 in the rule arms that
        banked, 745 and 759 in the two the gate ended); every broken estimate seen (0, 40, 2,346, 8,642) is still outside."""
        for p, want_fail in ((148, False), (100, False), (99, True), (700, False), (745, False), (759, False), (1000, False),
                             (1001, True), (2346, True), (8642, True), (40, True), (0, True)):
            v, lines = self.judge(self.line(sched_p_us=p))
            self.assertEqual(self._has(lines, "FAIL  the engine's prefill cost"), want_fail, (p, lines))
        self.assertEqual(self.eg.P_BAND, (100, 1000))
        v, lines = self.judge(self.line(sched_p_us=1500))
        self.assertTrue(self._has(lines, "outside 100-1,000 us/token"), lines)

    def test_a_shared_host_arm_gets_the_shared_ceiling_and_nothing_else_does(self):
        """11-05 (the user's go): with another job writing beside the arm (logs/cotenant_<arm>.log) the ceiling is 2,000 -- T221's gated
        arm read 1,047 in the writer's phase; every broken estimate seen (2,346, 8,642) stays outside; the lab band is unchanged."""
        import tempfile
        self.assertEqual((self.eg.P_BAND, self.eg.P_BAND_SHARED), ((100, 1000), (100, 2000)))
        here = os.getcwd(); tmp = tempfile.mkdtemp()
        try:
            os.chdir(tmp)
            self.assertFalse(self.eg.shared_host("arm"))
            v, lines = self.judge(self.line(sched_p_us=1047))
            self.assertTrue(self._has(lines, "outside 100-1,000 us/token"), lines)          # no co-tenant: the lab band
            os.makedirs("logs"); open(os.path.join("logs", "cotenant_arm.log"), "w").write("DONE 1 x\n")
            self.assertTrue(self.eg.shared_host("arm"))
            for p, want_fail in ((1047, False), (2000, False), (2001, True), (2346, True), (8642, True), (99, True)):
                v, lines = self.judge(self.line(sched_p_us=p))
                self.assertEqual(self._has(lines, "FAIL  the engine's prefill cost"), want_fail, (p, lines))
            self.assertTrue(self._has(lines, "(shared host)"), lines)
        finally:
            os.chdir(here)

    def test_the_rule_without_the_workers_measure_mode_fails(self):
        v, lines = self.judge(self.line(), measure=False)
        self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "T108's form"), lines)

    def test_a_control_that_decides_fails(self):
        v, lines = self.judge(self.line(sched_decisions=12), active=False, measure=False)
        self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "CONTROL arm shows sched_decisions"), lines)

    def test_a_control_that_does_not_decide_is_untouched_by_this_block(self):
        v, lines = self.judge(self.line(sched_decisions=0), active=False, measure=False)
        self.assertFalse(self._has(lines, "CONTROL arm shows") or self._has(lines, "scheduler-side rule"), lines)


class TheCoin(unittest.TestCase):
    """T136 (09-30): coin mode is a MEASUREMENT of both paths under one state. What must hold: the side is fixed per request (a
    request re-examined while it waits for blocks never changes side), the load share is the set probability, a new seed
    re-randomises, the rule's own prices are what gets logged, and without the variable nothing changes."""

    def test_a_request_keeps_its_side_across_retries_and_across_the_id_forms_it_arrives_in(self):
        for i in range(200):
            rid = "rlkv%06d" % i
            first = S.coin_loads(rid, 0.5, "136")
            self.assertEqual(first, S.coin_loads(rid, 0.5, "136"))
            self.assertEqual(first, S.coin_loads("cmpl-%s-0" % rid, 0.5, "136"), "the lookup id carries a prefix/suffix")
        self.assertEqual(S.coin_loads("no-client-id", 0.5, "136"), S.coin_loads("no-client-id", 0.5, "136"))

    def test_the_load_share_is_the_set_probability(self):
        for p in (0.5, 0.2):
            share = sum(S.coin_loads("rlkv%06d" % i, p, "136") for i in range(20000)) / 20000.0
            self.assertAlmostEqual(share, p, delta=0.015)
        self.assertFalse(any(S.coin_loads("rlkv%06d" % i, 0.0, "136") for i in range(500)))

    def test_a_new_seed_re_randomises(self):
        agree = sum(S.coin_loads("rlkv%06d" % i, 0.5, "136") == S.coin_loads("rlkv%06d" % i, 0.5, "137") for i in range(20000))
        self.assertAlmostEqual(agree / 20000.0, 0.5, delta=0.02)

    def test_the_logged_side_prices_are_the_rules_own(self):
        args = (3328, 0, 13, 256, 2.5 * MB, 340, 0, 1.2e9, 0.2)
        pr_all, pr_none = S.side_totals(*args)
        cands = S._cands(*args)
        self.assertAlmostEqual(pr_all, cands[2][2] + cands[2][3]); self.assertAlmostEqual(pr_none, cands[0][2] + cands[0][3])
        cut, cls, tie, t_load, t_rec = S.decide(*args)
        self.assertAlmostEqual(t_load + t_rec, pr_all if cls == "all" else pr_none)
        self.assertEqual(S.side_totals(0, 0, 13, 256, 2.5 * MB, 340, 0, 1.2e9, 0.2), (0.0, 0.0))

    def test_off_unless_set(self):
        code = "import sys; sys.path.insert(0, %r); import rlkv_sched_rule as S; print(S.COIN, S.stats['sched_coin_on'])" % HOOK
        e = {k: v for k, v in os.environ.items() if not k.startswith("RLKV_")}
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, env=e)
        self.assertEqual(r.stdout.split(), ["0.0", "0"], r.stderr[-500:])


COIN_E2E_CODE = E2E_CODE.split("out = {}")[0] + """
out = {}
ids = ["cmpl-rlkv%06d-0" % i for i in range(64)]
tails = [i for i in ids if not S.coin_loads(i)][0]; heads = [i for i in ids if S.coin_loads(i)][0]
# tails on a FAST disk (the rule would load): declined through LMCache's own below-min branch, the full hit recorded for save-skip
a = adapter(3328); publish(tails, 3328, 0, 13, 0.05)
out["tails_ret"] = I.get_num_new_matched_tokens(a, request(tails, 4800), 0)
out["tails_loadspec"] = a.load_specs[tails].lmcache_cached_tokens; out["tails_min_restored"] = a.config.min_retrieve_tokens
# the same request re-examined (it waited for blocks): the same side
a = adapter(3328); publish(tails, 3328, 0, 13, 0.05)
out["tails_again"] = I.get_num_new_matched_tokens(a, request(tails, 4800), 0)
# heads on a SLOW disk (the rule would recompute): loaded in full
a = adapter(3328); publish(heads, 3328, 0, 13, 5.0)
out["heads_ret"] = I.get_num_new_matched_tokens(a, request(heads, 4800), 0)
out["stats"] = {k: S.stats[k] for k in ("sched_decisions", "sched_coin_on", "sched_coin_load", "sched_coin_rec")}
print(json.dumps(out))
"""


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheCoinOnTheRealAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = _run_lm(COIN_E2E_CODE, {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_COIN": "0.5", "RLKV_SCHED_COIN_SEED": "136",
                                        "RLKV_SCHED_DIR": tempfile.mkdtemp(), "RLKV_SCHED_KEY": "coin"})
        assert cls.r.returncode == 0, cls.r.stderr[-2500:]
        cls.d = json.loads([l for l in cls.r.stdout.splitlines() if l.startswith("{")][-1])

    def test_tails_recomputes_even_where_the_rule_would_load_and_nothing_is_re_stored(self):
        self.assertEqual(self.d["tails_ret"], 0)
        self.assertEqual(self.d["tails_loadspec"], 3328, "the full hit must be recorded for save-skip (no re-store)")
        self.assertEqual(self.d["tails_min_restored"], 0)
        self.assertEqual(self.d["tails_again"], 0, "a retry must keep the request's side")

    def test_heads_loads_even_where_the_rule_would_recompute(self):
        self.assertEqual(self.d["heads_ret"], 3328)

    def test_counted_and_logged_with_the_rules_would_choice_and_both_prices(self):
        self.assertEqual(self.d["stats"], {"sched_decisions": 3, "sched_coin_on": 1, "sched_coin_load": 1, "sched_coin_rec": 2})
        lines = [l for l in self.r.stdout.splitlines() if l.startswith("RLKV-DEC ")]
        self.assertEqual(len(lines), 3)
        # T156 (10-12): admit_ms is the line's LAST field, after the coin's suffix
        self.assertRegex(lines[0], r"class=coin_rec tie=[01] .* rule_us=\d+ would=all pr_load_ms=\d+ pr_rec_ms=\d+ admit_ms=-?\d+$")
        self.assertRegex(lines[2], r"class=coin_load tie=[01] .* would=recompute pr_load_ms=\d+ pr_rec_ms=\d+ admit_ms=-?\d+$")

    def test_the_sweeps_reader_parses_every_line_the_rule_writes(self):
        """The contract between the writer and tools/t136_analysis.py: a format drift here would silently empty the join."""
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
        import t136_analysis as A
        lines = [l for l in self.r.stdout.splitlines() if "RLKV-DEC " in l]
        dec = A.decisions("\n".join("(EngineCore pid=7) " + l for l in lines))
        self.assertEqual(len(dec), 2, "two requests (one asked twice): the reader keeps the last line per request")
        self.assertEqual(sorted(d["heads"] for d in dec.values()), [False, True])
        self.assertTrue(all(d["beyond"] == 3328 for d in dec.values()), dec)

    def test_the_banner_names_the_coin_once_and_the_rule_banner_is_unchanged(self):
        self.assertEqual(self.r.stdout.count("SCHED COIN MODE ACTIVE p_load=0.50 seed=136"), 1)
        self.assertEqual(self.r.stdout.count("SCHED RULE ACTIVE"), 1)


class TheCoinGate(unittest.TestCase):
    """The effect gate judges a coin arm on BOTH sides flipping at the set share, on top of every rule check (the rule-gate
    helpers are borrowed, not inherited, so the rule gate's own tests run once)."""
    setUp = TheEffectGate.setUp; line = TheEffectGate.line; judge = TheEffectGate.judge; _has = TheEffectGate._has

    def coin(self, load, rec, p="0.50"):
        return (f"RLKV: SCHED COIN MODE ACTIVE p_load={p} seed=136 -- x\n"
                + self.line(sched_coin_load=load, sched_coin_rec=rec, sched_load_all=load, sched_recompute=rec, sched_cut_cpu=0))

    def test_a_flipping_coin_passes(self):
        v, lines = self.judge(self.coin(140, 136))
        self.assertTrue(self._has(lines, "PASS  the coin is flipping"), lines)

    def test_a_coin_with_one_side_missing_fails(self):
        for load, rec in ((276, 0), (0, 276)):
            v, lines = self.judge(self.coin(load, rec))
            self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "FAIL  the coin is flipping"), lines)

    def test_a_share_off_the_set_probability_fails(self):
        v, lines = self.judge(self.coin(220, 56))
        self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "share is off"), lines)

    def test_a_rule_arm_without_the_coin_is_not_judged_on_it(self):
        v, lines = self.judge(self.line())
        self.assertFalse(self._has(lines, "coin"), lines)

    def test_a_coin_pinned_to_one_side_passes_on_that_side_only(self):
        """T165 (10-16): p_load=1.00 loads every hit by design; lm_a5la_s8b4 ended at 300 requests on '185 loaded / 0 recomputed'."""
        v, lines = self.judge(self.coin(185, 0, p="1.00"))
        self.assertTrue(self._has(lines, "PASS  the coin is pinned (set 1.00): 185 loaded / 0 recomputed"), lines)
        v, lines = self.judge(self.coin(0, 185, p="0.00"))
        self.assertTrue(self._has(lines, "PASS  the coin is pinned (set 0.00)"), lines)
        for load, rec, p in ((180, 5, "1.00"), (0, 0, "1.00"), (5, 180, "0.00"), (185, 0, "0.00")):
            v, lines = self.judge(self.coin(load, rec, p=p))
            self.assertEqual(v, "FAIL", (load, rec, p)); self.assertTrue(self._has(lines, "FAIL  the coin is pinned"), lines)

    def test_a_coin_near_but_not_at_one_still_needs_both_sides(self):
        v, lines = self.judge(self.coin(276, 0, p="0.99"))
        self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "FAIL  the coin is flipping"), lines)


class TheCoinBlocks(unittest.TestCase):
    """T92 (10-08): RLKV_SCHED_COIN_BLOCKS="<block>:<p_high>:<p_low>" makes the coin's share of loads alternate by request index.
    Pinned: the block is read from the client's request index, so a request keeps its block (and its side) however often the
    scheduler re-examines it and in every arm of a session; the shares land near p_high / p_low inside each block; without the
    spec the coin is T136's; an id without an index falls back to the set share."""

    def setUp(self):
        import rlkv_sched_rule as R
        self.R = R; self.saved = R.COIN_BLOCKS

    def tearDown(self):
        self.R.COIN_BLOCKS = self.saved

    def test_blocks_are_read_off_the_request_index(self):
        R = self.R
        self.assertEqual(R.coin_blocks("50:0.9:0.1"), (50, 0.9, 0.1)); self.assertIsNone(R.coin_blocks(""))
        self.assertEqual(R.block_of("cmpl-rlkv000049-0-ab", 50), "H"); self.assertEqual(R.block_of("cmpl-rlkv000050-0-ab", 50), "L")
        self.assertEqual(R.block_of("rlkv000100", 50), "H"); self.assertIsNone(R.block_of("no-index-here", 50))

    def test_the_share_alternates_by_block_and_is_stable_per_request(self):
        R = self.R; R.COIN_BLOCKS = "50:0.9:0.1"
        high = [R.coin_loads(f"cmpl-rlkv{i:06d}-0-x", seed="171") for i in range(0, 50)] + [R.coin_loads(f"cmpl-rlkv{i:06d}-0-x", seed="171") for i in range(100, 150)]
        low = [R.coin_loads(f"cmpl-rlkv{i:06d}-0-x", seed="171") for i in range(50, 100)] + [R.coin_loads(f"cmpl-rlkv{i:06d}-0-x", seed="171") for i in range(150, 200)]
        self.assertGreater(sum(high) / len(high), 0.75); self.assertLess(sum(low) / len(low), 0.25)
        self.assertEqual(R.coin_loads("cmpl-rlkv000007-0-x", seed="171"), R.coin_loads("cmpl-rlkv000007-1-y", seed="171"), "a re-examined request keeps its side")
        self.assertEqual(R.coin_loads("no-index", seed="171"), R.coin_loads("no-index", p_load=R.COIN, seed="171"), "an id without an index gets the set share")

    def test_without_the_spec_the_coin_is_t136s(self):
        R = self.R; R.COIN_BLOCKS = ""
        draws = [R.coin_loads(f"cmpl-rlkv{i:06d}-0-x", p_load=0.5, seed="136") for i in range(400)]
        self.assertTrue(0.4 < sum(draws) / 400 < 0.6)
        self.assertIsNone(R.coin_blocks())


class TheCoinBlocksGate(unittest.TestCase):
    """T92 (10-08): a blocks arm is judged per block -- both sides present in the high-share and the low-share blocks and the
    high share above the low one -- and not on the arm-wide share, which alternates by design."""
    setUp = TheEffectGate.setUp; line = TheEffectGate.line; judge = TheEffectGate.judge; _has = TheEffectGate._has

    def blocks(self, hl, hr, ll, lr):
        return ("RLKV: SCHED COIN MODE ACTIVE p_load=0.50 seed=171 -- x\nRLKV: SCHED COIN BLOCKS ACTIVE block=50 p_high=0.90 p_low=0.10 -- y\n"
                + self.line(sched_coin_load=hl + ll, sched_coin_rec=hr + lr, sched_load_all=hl + ll, sched_recompute=hr + lr, sched_cut_cpu=0,
                            sched_coin_h_load=hl, sched_coin_h_rec=hr, sched_coin_l_load=ll, sched_coin_l_rec=lr))

    def test_alternating_blocks_pass_although_the_arm_wide_share_is_not_the_set_one(self):
        v, lines = self.judge(self.blocks(120, 14, 13, 125))
        self.assertTrue(self._has(lines, "PASS  the coin's share alternates by block"), lines)
        self.assertTrue(self._has(lines, "PASS  the coin is flipping"), lines)
        v, lines = self.judge(self.blocks(200, 20, 10, 40))       # arm-wide share 0.78, far from 0.50: fine under blocks
        self.assertTrue(self._has(lines, "PASS  the coin is flipping"), lines)

    def test_a_block_with_a_side_missing_or_shares_that_do_not_alternate_fails(self):
        for hl, hr, ll, lr in ((120, 0, 13, 125), (120, 14, 0, 125), (60, 60, 60, 60), (20, 100, 100, 20)):
            v, lines = self.judge(self.blocks(hl, hr, ll, lr))
            self.assertEqual(v, "FAIL", (hl, hr, ll, lr)); self.assertTrue(self._has(lines, "FAIL  the coin's share alternates by block"), lines)

    def test_not_judged_per_block_before_300_and_a_plain_coin_arm_is_untouched(self):
        v, lines = self.judge(self.blocks(10, 1, 0, 0), n=200)
        self.assertFalse(self._has(lines, "FAIL  the coin's share alternates"), lines)
        v, lines = self.judge("RLKV: SCHED COIN MODE ACTIVE p_load=0.50 seed=136 -- x\n" + self.line(sched_coin_load=140, sched_coin_rec=136, sched_load_all=140, sched_recompute=136, sched_cut_cpu=0))
        self.assertFalse(self._has(lines, "alternates by block"), lines); self.assertTrue(self._has(lines, "PASS  the coin is flipping"), lines)
