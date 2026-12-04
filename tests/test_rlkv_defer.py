"""T170 (2026-10-17): the measured defer -- lmcache_hook/rlkv_defer.py, and T150's preload read in batches with a stop at admission.

Pinned here, and why:
  * the WORKER's estimate: unfinished preloads in the single promote thread's FIFO order, each one's eta the bytes left of it and of
    every preload ahead over the realized rate (a loading one has read its read_bytes, or elapsed x rate); none without a rate;
  * the SCHEDULER's view: the slowest rank, its record's age subtracted; an unfinished rank with no estimate means no estimate;
  * the decision: measured -- defer while eta + the CPU hop < min(recompute, load the rest), capped at that at the first deferral;
    timeout -- SGLang's min(30, 2.0 + 0.1 x tokens / 1024) s since arrival; every way out is named, and leaving is final (once the
    real lookup has run, LMCache holds state for the request); a request with no preload is never consulted;
  * the read batches: a preload read k chunks at a time; with the stop, an admitted request's preload stops before the next batch,
    releases the buffers it never read and leaves nothing pinned; without the stop every chunk is read;
  * the decision line ends in the defer's suffix and THEN admit_ms (the gate reads admit_ms last on the line);
  * CONTRACTS on vLLM 0.27.1 / LMCache 0.5.4: None from the connector skips the request this step and tries the next; vLLM's LMCache
    connector passes the adapter's None on; the module patches what rlkv_prefetch calls by bare name; the install on the real
    classes is the outermost admission wrap, says so once, and refuses (INERT) without the preload;
  * the effect gate and the arm verdict key on the banners: present but not deferring (or not stopping) fails.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
sys.path.insert(0, os.path.join(REPO, "tests"))
LM = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
HAVE_LM = os.path.exists(LM)

os.environ.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
os.environ.setdefault("RLKV_SCHED_KEY", "pf-test")
import rlkv_defer as D  # noqa: E402
import rlkv_prefetch as P  # noqa: E402
import rlkv_sched_rule as S  # noqa: E402
import test_rlkv_prefetch as TP  # noqa: E402  (the fakes)

GB = 1e9


def reset():
    TP.reset()
    with D._lock:
        D._arr.clear(); D._bytes.clear()
        for k in D.stats:
            if k != "df_on":
                D.stats[k] = 0
    D._cache["t"] = -1.0


def rec(eta, left=1 * GB, total=3 * GB, rid="r1", age=0.0, r_s=0.6e9, w_s=0.5):
    return {"ts": time.time() - age, "r_s_bps": r_s, "wait_s_s": w_s, "pf_eta": ({rid: [eta, left, total]} if eta != "gone" else {})}


class TheWorkersEstimate(unittest.TestCase):
    def test_fifo_order_loading_progress_and_done_entries(self):
        now = 100.0
        pending = {"r1": {"state": "loading", "t_load": now - 1.0}, "r2": {"state": "queued"}, "r3": {"state": "done"},
                   "r4": {"state": "loading", "t_load": now - 9.0, "read_bytes": 0.5 * GB}, "r5": {"state": "admitted"}}
        nb = {"r1": 2 * GB, "r2": 1 * GB, "r3": 1 * GB, "r4": 1 * GB}
        out = D.pf_eta(pending, 1 * GB, nb, now=now)
        self.assertEqual(sorted(out), ["r1", "r2", "r4"])
        self.assertAlmostEqual(out["r1"][0], 1.0); self.assertEqual(out["r1"][1:], [int(1 * GB), int(2 * GB)])   # 1 s of 2 GB read
        self.assertAlmostEqual(out["r2"][0], 2.0)                                                                 # behind r1's 1 GB
        self.assertAlmostEqual(out["r4"][0], 2.5); self.assertEqual(out["r4"][1], int(0.5 * GB))                 # read_bytes wins
        none = D.pf_eta(pending, None, nb, now=now)
        self.assertIsNone(none["r2"][0]); self.assertEqual(none["r2"][1], int(1 * GB))                          # no rate, no eta

    def test_the_record_carries_the_unfinished_preloads_beside_the_rates(self):
        reset()
        P._pending.update({"r1": {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}, "gone": {"state": "done"}})
        D._bytes.update({"r1": 2 * GB, "stale": 5})
        P.stats["pf_real_samples"] = P.REAL_MIN; P._real["bps"] = 1 * GB
        S._publish_extra = D._worker_extra
        try:
            S._rates.update({"C": None, "S": 0.6e9, "bytes_per_chunk": 64e6})
            S.publish("t170")
            with open(S._path("t170")) as fh:
                r = json.load(fh)
        finally:
            S._publish_extra = None; P._real["bps"] = None
        self.assertEqual(r["pf_eta"], {"r1": [2.0, int(2 * GB), int(2 * GB)]}); self.assertEqual(r["pf_rate_bps"], 1 * GB)
        self.assertNotIn("stale", D._bytes, "a preload nobody holds any more is forgotten")


class TheSchedulersView(unittest.TestCase):
    def test_the_slowest_rank_its_age_subtracted_and_no_estimate_anywhere_means_none(self):
        u, eta, left, total, r_s, w_s = D.pending_view("r1", [rec(1.0, age=0.4), rec(2.0, left=2 * GB, age=0.5, r_s=0.5e9, w_s=0.7)])
        self.assertTrue(u); self.assertAlmostEqual(eta, 1.5, places=2); self.assertEqual((left, total), (int(2 * GB), int(3 * GB)))
        self.assertEqual((r_s, w_s), (0.5e9, 0.7))
        self.assertIsNone(D.pending_view("r1", [rec(1.0), rec(None)])[1])
        self.assertFalse(D.pending_view("r1", [rec("gone"), rec("gone")])[0])

    def test_sglangs_timeout_is_linear_in_tokens_and_capped(self):
        self.assertAlmostEqual(D.timeout_budget_s(4096, 2.0, 0.1, 30.0), 2.4)
        self.assertAlmostEqual(D.timeout_budget_s(10 ** 6, 2.0, 0.1, 30.0), 30.0)

    def test_measured_defers_only_when_the_preload_beats_what_the_rule_can_do_now(self):
        go, t_now = D.decide_measured(1.0, 1 * GB, 3 * GB, 6656, 300.0, 0.6e9, 0.5, 13.47e9)
        self.assertTrue(go); self.assertAlmostEqual(t_now, 300.0 * 6656 / 1e6)                     # recompute 2.0 s < load 2.17 s
        self.assertFalse(D.decide_measured(1.9, 1 * GB, 3 * GB, 6656, 300.0, 0.6e9, 0.5, 13.47e9)[0])   # 1.9 + 0.22 > 2.0
        go, t_now = D.decide_measured(1.0, 0.1 * GB, 3 * GB, 6656, 300.0, 0.6e9, 0.1, 13.47e9)
        self.assertFalse(go); self.assertAlmostEqual(t_now, 0.1 + 0.1 * GB / 0.6e9)                 # the rest loads faster: no defer
        self.assertFalse(D.decide_measured(None, 1 * GB, 3 * GB, 6656, 300.0, 0.6e9, 0.5, 13.47e9)[0])


class TheDecision(unittest.TestCase):
    def setUp(self):
        reset()
        self.saved = S._p["ema_us"]; S._p["ema_us"] = 300.0

    def tearDown(self):
        S._p["ema_us"] = self.saved

    def test_deferred_until_ready_then_final_with_the_suffix(self):
        D.note_arrival("r1", 6656, now=0.0)
        self.assertTrue(D.should_defer("r1", now=10.0, recs=[rec(1.0)], mode="measured"))
        self.assertTrue(D.should_defer("r1", now=10.5, recs=[rec(0.5)], mode="measured"))
        self.assertFalse(D.should_defer("r1", now=11.0, recs=[rec("gone")], mode="measured"))
        self.assertFalse(D.should_defer("r1", now=11.1, recs=[rec(0.5)], mode="measured"), "leaving is final")
        self.assertEqual((D.stats["df_deferred_reqs"], D.stats["df_defer_steps"], D.stats["df_end_ready"], D.stats["df_checked"]), (1, 2, 1, 3))
        self.assertRegex(D.note_suffix("r1"), r"^ defer_ms=\d+ defers=2 defer_end=ready$")
        self.assertEqual(D.note_suffix("r1"), "")

    def test_the_bar_the_cap_no_estimate_and_no_record_end_it(self):
        for rid, recs, why in (("a", [rec(3.0, rid="a")], "bar"), ("b", [rec(None, rid="b")], "no_estimate"), ("c", [], "no_record")):
            D.note_arrival(rid, 6656, now=0.0)
            self.assertFalse(D.should_defer(rid, now=1.0, recs=recs, mode="measured"))
            self.assertEqual(D.stats["df_end_" + why], 1, why)
        D.note_arrival("d", 6656, now=0.0)
        self.assertTrue(D.should_defer("d", now=1.0, recs=[rec(1.0, rid="d")], mode="measured"))     # cap = t_now = 2.0 s
        self.assertTrue(D.should_defer("d", now=1.8, recs=[rec(0.2, rid="d")], mode="measured"))     # 0.8 + 0.2 <= 2.0
        self.assertFalse(D.should_defer("d", now=2.6, recs=[rec(0.5, rid="d")], mode="measured"))    # 1.6 + 0.5 > 2.0
        self.assertEqual(D.stats["df_end_cap"], 1)

    def test_timeout_mode_defers_from_arrival_until_sglangs_budget(self):
        D.note_arrival("r1", 6656, now=0.0)                                                          # budget 2.65 s
        self.assertTrue(D.should_defer("r1", now=1.0, recs=[rec(None)], mode="timeout"), "the timeout needs no estimate")
        self.assertTrue(D.should_defer("r1", now=2.6, recs=[rec(9.0)], mode="timeout"))
        self.assertFalse(D.should_defer("r1", now=2.7, recs=[rec(9.0)], mode="timeout"))
        self.assertEqual(D.stats["df_end_timeout"], 1)

    def test_a_request_with_no_preload_or_a_finished_one_is_not_deferred(self):
        self.assertFalse(D.should_defer("never", now=1.0, recs=[rec(1.0, rid="never")], mode="measured"))
        self.assertEqual(D.stats["df_checked"], 0)
        D.note_arrival("nohit", 0, now=0.0)
        self.assertNotIn("nohit", D._arr)
        D.note_arrival("r1", 6656, now=0.0)
        self.assertFalse(D.should_defer("r1", now=1.0, recs=[rec("gone")], mode="measured"))
        self.assertEqual(D.stats["df_end_none"], 1); self.assertEqual(D.note_suffix("r1"), " defer_ms=0 defers=0 defer_end=none")

    def test_the_decision_line_ends_in_the_suffix_then_admit_ms(self):
        S._pf_note = lambda lid, hc, hs: P.pf_note(lid, hc, hs) + D.note_suffix(lid)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                P.at_arrival(TP.sched(4, 4, 1, TP.FakeClient()), TP.req("rlkv000009"))
            D.note_arrival("rlkv000009", 6656, now=time.monotonic() - 1.0)
            D._arr["rlkv000009"].update(first=time.monotonic() - 0.5, n=3, end="ready")
            S._rates.update({"C": 20e9, "S": 1.2e9, "bytes_per_chunk": 2.5e6})
            S._lookups["rlkv000009"] = [6656, 26, 0, time.time()]
            S._gate_wait_s = lambda: 0.0
            S.publish("0")
            S._stash["adapter"] = types.SimpleNamespace(config=types.SimpleNamespace(min_retrieve_tokens=0)); S._stash["num_computed"] = 0
            client = TP.FakeClient(6656)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                S._decide_at_lookup(client, client.lookup, list(range(8000)), "rlkv000009")
            line = [l for l in out.getvalue().splitlines() if l.startswith("RLKV-DEC ")][0]
            self.assertRegex(line, r" pf=1 defer_ms=\d+ defers=3 defer_end=ready admit_ms=-?\d+$")
        finally:
            S._pf_note = None; S._stash["adapter"] = None


class SlowDisk(TP.FakeDisk):
    """Admits the request while its preload reads `trigger` (the admission lookup lands mid-preload)."""
    def __init__(self, metas, rid, trigger):
        super().__init__(metas); self.rid, self.trigger = rid, trigger

    def _load_chunk_into_memory(self, key, path, memory_obj):
        if key == self.trigger:
            with P._lock:
                P._pending[self.rid]["state"] = "admitted"
        return super()._load_chunk_into_memory(key, path, memory_obj)


class TheReadBatches(unittest.TestCase):
    def setUp(self):
        reset()
        self.saved = (P.READ_BATCH, P.STOP_AT_ADMISSION)

    def tearDown(self):
        P.READ_BATCH, P.STOP_AT_ADMISSION = self.saved

    def _world(self, n=6):
        keys = [f"k{i}" for i in range(n)]
        disk = SlowDisk({k: TP.Meta(TP.MB, f"/tier/{k}") for k in keys}, "r1", "k1"); cpu = TP.FakeCPU()
        eng = TP.FakeEngine(cpu, disk, {"rlkvpf:r1": {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}})
        P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        return eng, cpu, disk, keys

    def test_an_admitted_preload_stops_before_the_next_batch_and_keeps_nothing_pinned(self):
        P.READ_BATCH, P.STOP_AT_ADMISSION = 2, True
        eng, cpu, disk, keys = self._world()
        with contextlib.redirect_stdout(io.StringIO()):
            stored = P.promote(eng, "rlkvpf:r1", "r1", keys, budget=10 ** 12)
        self.assertEqual(stored, []); self.assertEqual(sorted(k for k, _ in disk.reads), ["k0", "k1"])
        self.assertEqual((P.stats["pf_stopped"], P.stats["pf_stopped_keys"], P.stats["pf_promoted_keys"]), (1, 4, 2))
        self.assertEqual(cpu.pins, []); self.assertNotIn("r1", P._pending); self.assertEqual(eng.unpinned, ["rlkvpf:r1"])
        self.assertEqual([o.ref for o in cpu.allocs[2:]], [0, 0, 0, 0], "the buffers never read go back to the tier")

    def test_without_the_stop_every_batch_is_read_and_progress_is_recorded(self):
        P.READ_BATCH, P.STOP_AT_ADMISSION = 2, False
        eng, cpu, disk, keys = self._world()
        with contextlib.redirect_stdout(io.StringIO()):
            P.promote(eng, "rlkvpf:r1", "r1", keys, budget=10 ** 12)
        self.assertEqual(len(disk.reads), 6); self.assertEqual(P.stats["pf_stopped"], 0); self.assertEqual(P.stats["pf_promoted_keys"], 6)

    def test_read_batches_counts_the_bytes_read_as_it_goes(self):
        disk = TP.FakeDisk({f"k{i}": TP.Meta(TP.MB, f"/tier/k{i}") for i in range(5)})
        P._pending["r9"] = {"state": "loading"}
        objs = [TP.Obj(TP.MB) for _ in range(5)]
        out = P.read_batches(disk, "r9", [f"k{i}" for i in range(5)], [f"/tier/k{i}" for i in range(5)], objs, [TP.MB] * 5, batch=2, stop=True)
        self.assertEqual(len(out), 5); self.assertEqual(P._pending["r9"]["read_bytes"], 5 * TP.MB)

    def test_unset_is_t150s_single_batch(self):
        self.assertEqual(P.READ_BATCH if "RLKV_PREFETCH_READ_BATCH" not in os.environ else 0, 0)
        src = open(os.path.join(HOOK, "rlkv_prefetch.py")).read()
        self.assertIn("if READ_BATCH > 0 and ok_keys:", src)
        self.assertIn("results = list(disk._read_thread_pool.map(disk._load_chunk_into_memory, ok_keys, paths, objs)) if ok_keys else []", src)


class ThePatchesTakeEffect(unittest.TestCase):
    def test_rlkv_prefetch_calls_what_the_defer_patches_by_bare_name(self):
        src = open(os.path.join(HOOK, "rlkv_prefetch.py")).read()
        loop = src[src.index("def _promote_loop"):src.index("def serve_one")]
        self.assertIn("promote(engine, lid, rid, keys)", loop)
        inst = src[src.index("def install_prefetch"):]
        self.assertIn("at_arrival(self, request)", inst); self.assertIn("after_prefetch_lookup(self, lid, hits)", inst)
        self.assertNotIn("P.promote", src)

    def test_every_variable_it_reads_is_stamped_and_sitecustomize_installs_it_after_the_preload(self):
        src = open(os.path.join(HOOK, "rlkv_defer.py")).read()
        for v in ("RLKV_PREFETCH_DEFER", "RLKV_DEFER_TIMEOUT_BASE_S", "RLKV_DEFER_TIMEOUT_PER_KI_S", "RLKV_DEFER_TIMEOUT_MAX_S"):
            self.assertIn(v, src)
        sc = open(os.path.join(HOOK, "sitecustomize.py")).read()
        self.assertLess(sc.index("rlkv_prefetch.install_prefetch()"), sc.index("rlkv_defer.install_defer()"))


def _run_lm(code, env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("RLKV_")}
    e.update(env); e["PYTHONPATH"] = HOOK; e["PYTHONHASHSEED"] = "0"
    return subprocess.run([LM, "-c", code], capture_output=True, text=True, timeout=300, cwd=REPO, env=e)


INSTALL_CODE = """
import json, sys, types
sys.path.insert(0, %r)
import rlkv_defer as D, rlkv_prefetch as P, rlkv_sched_rule as S
second = D.install_defer()
from lmcache.integration.vllm.vllm_v1_adapter import LMCacheConnectorV1Impl as I
f = I.get_num_new_matched_tokens
inner = [c.cell_contents for c in (f.__closure__ or ()) if callable(c.cell_contents)]
D.should_defer = lambda rid: True
deferred = f(types.SimpleNamespace(), types.SimpleNamespace(request_id="rlkv000001"), 0)
print(json.dumps({"installed": D._installed, "second": second, "outer": f.__module__,
                  "inner": sorted(set(getattr(x, "__module__", "") for x in inner)), "promote": P.promote.__module__,
                  "after": P.after_prefetch_lookup.__module__, "arrival": P.at_arrival.__module__,
                  "extra": S._publish_extra is not None, "deferred": deferred}))
""" % HOOK
FULL = {"RLKV_SCHED_RULE": "1", "RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_READ_BATCH": "2", "RLKV_PREFETCH_STOP_AT_ADMISSION": "1",
        "RLKV_PREFETCH_DEFER": "measured", "LMCACHE_MAX_LOCAL_CPU_SIZE": "24"}


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class ContractsOnTheRealClasses(unittest.TestCase):
    @classmethod
    def src(cls, mod, attr=None):
        code = "import inspect, importlib; m = importlib.import_module(%r); print(inspect.getsource(%s))" % (mod, "m" if attr is None else "m." + attr)
        r = subprocess.run([LM, "-c", code], capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stderr[-1500:]
        return r.stdout

    def test_none_from_the_connector_skips_the_request_this_step_and_tries_the_next(self):
        s = self.src("vllm.v1.core.sched.scheduler")
        i = s.index("self.connector.get_num_new_matched_tokens(")
        j = s.index("if ext_tokens is None:", i)
        block = s[j:j + 600]
        self.assertIn("step_skipped_waiting.prepend_request(request)", block); self.assertIn("continue", block)
        self.assertLess(j - i, 400, "the None check follows the connector's answer")

    def test_vllms_lmcache_connector_passes_the_adapters_none_on(self):
        s = self.src("vllm.distributed.kv_transfer.kv_connector.v1.lmcache_connector", "LMCacheConnectorV1.get_num_new_matched_tokens")
        self.assertIn("return self._lmcache_engine.get_num_new_matched_tokens(", s); self.assertIn("), False", s)
        a = self.src("lmcache.integration.vllm.vllm_v1_adapter", "LMCacheConnectorV1Impl.get_num_new_matched_tokens")
        self.assertIn("-> Optional[int]:", a); self.assertIn("return None", a)

    def test_it_is_the_outermost_admission_wrap_on_the_real_classes_and_says_so_once(self):
        r = _run_lm(INSTALL_CODE, dict(FULL, RLKV_SCHED_DIR=tempfile.mkdtemp()))
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        d = json.loads([l for l in r.stdout.splitlines() if l.startswith("{")][-1])
        self.assertTrue(d["installed"] and d["second"] and d["extra"], d)
        self.assertEqual(d["outer"], "rlkv_defer"); self.assertIn("rlkv_sched_rule", d["inner"], "the rule's wrap is inside it")
        self.assertEqual((d["promote"], d["after"], d["arrival"]), ("rlkv_defer",) * 3)
        self.assertIsNone(d["deferred"], "a deferred attempt returns None before the rule's lookup")
        self.assertEqual(r.stdout.count("PREFETCH DEFER ACTIVE mode=measured"), 1)
        self.assertEqual(r.stdout.count("PREFETCH READ BATCHES ACTIVE k=2 stop_at_admission=1"), 1)

    def test_without_the_preload_it_refuses_and_without_the_variable_it_is_silent(self):
        env = dict(FULL, RLKV_SCHED_DIR=tempfile.mkdtemp()); env.pop("RLKV_PREFETCH_AT_ARRIVAL")
        r = _run_lm("pass", env)
        self.assertIn("PREFETCH DEFER INERT", r.stdout); self.assertNotIn("PREFETCH DEFER ACTIVE", r.stdout)
        env = dict(FULL, RLKV_SCHED_DIR=tempfile.mkdtemp()); env.pop("RLKV_PREFETCH_DEFER")
        r = _run_lm("pass", env)
        self.assertNotIn("DEFER", r.stdout); self.assertIn("PREFETCH AT ARRIVAL ACTIVE", r.stdout)


class ThePrintersSurviveAClosedStdout(unittest.TestCase):
    """10-18 (the user: "yes, fix the log noise and re-run the smoke"): T170's smoke log carried 6 tracebacks from our stats printers --
    the rule's, the preload's and the defer's reporter threads and atexit callbacks printing into an already-closed stdout (a helper
    process at start-up, the interpreter at exit). Each printer now drops the line instead."""

    def test_each_printer_drops_a_line_into_a_closed_stdout(self):
        import rlkv_lmcache_gate as G
        closed = io.StringIO(); closed.close()
        saved = G._log; G._log = None
        try:
            with contextlib.redirect_stdout(closed):
                for m in (D, P, S, G):
                    m._emit("RLKV-TEST a line nobody reads")              # must not raise
        finally:
            G._log = saved

    @unittest.skipUnless(HAVE_LM, "no lmcache venv")
    def test_no_traceback_from_our_hooks_when_stdout_closes_before_exit(self):
        code = ("import sys, threading, time\n"
                "import rlkv_defer as D, rlkv_prefetch as P, rlkv_sched_rule as S\n"
                "sys.stdout.close()\n"
                "time.sleep(0.3)\n")                                  # the reporters tick (period 0.1 s), then atexit runs
        env = dict(FULL, RLKV_SCHED_DIR=tempfile.mkdtemp(), RLKV_SCHED_STATS_PERIOD_S="0.1")
        r = _run_lm(code, env)
        self.assertNotIn("lmcache_hook", r.stderr, r.stderr[-2000:])
        self.assertNotIn("I/O operation on closed file", r.stderr, r.stderr[-2000:])


class TheEffectGateAndTheVerdict(unittest.TestCase):
    HEAD = TP.TheEffectGate.HEAD + "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\n"
    BATCH = "RLKV: PREFETCH READ BATCHES ACTIVE k=2 stop_at_admission=1 -- x\n"
    DEF = "RLKV: PREFETCH DEFER ACTIVE mode=measured -- x\n"

    def setUp(self):
        import effect_gate
        self.eg = effect_gate
        self.pf = TP.TheEffectGate.pf

    def df(self, **kw):
        base = dict(df_checked=80, df_deferred_reqs=12, df_defer_steps=300, df_end_ready=7, df_end_bar=40, df_end_cap=5,
                    df_defer_ms_max=1800, df_defer_ms_sum=9000)
        base.update(kw)
        return "RLKV-DEFER-STATS " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"

    def judge(self, text, n=300):
        return self.eg.judge("arm", text, n, lmcache=True)

    def test_a_defer_arm_that_defers_and_stops_passes(self):
        v, lines = self.judge(self.HEAD + self.BATCH + self.DEF + TP.TheEffectGate.SCHED + self.pf(self, pf_stopped=9) + self.df())
        self.assertFalse(any("FAIL" in x for x in lines if "defer" in x.lower() or "stop" in x.lower()), lines)
        self.assertTrue(any("PASS  the defer deferred: df_deferred_reqs=12" in x for x in lines), lines)
        self.assertTrue(any("PASS  preloads stopped at admission: pf_stopped=9" in x for x in lines), lines)

    def test_present_but_not_acting_fails_at_300_and_not_before(self):
        for text, needle in ((self.df(df_deferred_reqs=0), "df_deferred_reqs=0"), (self.df(df_checked=0), "df_checked=0")):
            v, lines = self.judge(self.HEAD + self.BATCH + self.DEF + TP.TheEffectGate.SCHED + self.pf(self, pf_stopped=9) + text)
            self.assertEqual(v, "FAIL", lines); self.assertTrue(any("FAIL" in x and needle in x for x in lines), lines)
        v, lines = self.judge(self.HEAD + self.BATCH + self.DEF + TP.TheEffectGate.SCHED + self.pf(self, pf_stopped=0) + self.df())
        self.assertEqual(v, "FAIL"); self.assertTrue(any("FAIL" in x and "pf_stopped=0" in x for x in lines), lines)
        v, lines = self.judge(self.HEAD + self.BATCH + self.DEF + TP.TheEffectGate.SCHED + self.pf(self) + self.df(df_deferred_reqs=0), n=100)
        self.assertFalse(any("FAIL" in x and "df_" in x for x in lines), lines)

    def test_inert_or_counters_without_the_banner_fail(self):
        v, lines = self.judge(self.HEAD + "RLKV: PREFETCH DEFER INERT -- x\n" + TP.TheEffectGate.SCHED + self.pf(self))
        self.assertEqual(v, "FAIL"); self.assertTrue(any("defer is INERT" in x for x in lines), lines)
        v, lines = self.judge(self.HEAD + TP.TheEffectGate.SCHED + self.pf(self) + self.df())
        self.assertEqual(v, "FAIL"); self.assertTrue(any("without the defer's banner" in x for x in lines), lines)

    def test_the_arm_verdict_keys_on_the_banner(self):
        import arm_verdict, test_arm_verdict as V
        base = V.HITLINES + "RLKV: SCHED RULE ACTIVE -- x\n" + V.MeasureModeArms.MEASURE + V.MeasureModeArms.sched(V.MeasureModeArms())
        pf = "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\n(EngineCore pid=1) RLKV-PF-STATS pf_sent=120 pf_promoted_keys=300 pf_admit_cpu_only=40\n"
        v, lines = arm_verdict.judge("lm_s0ld_s8b4", base + pf + self.DEF + self.df(), None, None, lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertTrue(any("the defer: consulted 80 times, deferred 12" in l for l in lines), lines)
        v, lines = arm_verdict.judge("x", base + pf + self.DEF + self.df(df_deferred_reqs=0), None, None, lmcache=True)
        self.assertEqual(v, "VOID")
        v, lines = arm_verdict.judge("x", base + pf + self.df(), None, None, lmcache=True)
        self.assertEqual(v, "VOID"); self.assertTrue(any("without the ACTIVE banner" in l and "df_deferred_reqs=12" in l for l in lines), lines)


if __name__ == "__main__":
    unittest.main()
