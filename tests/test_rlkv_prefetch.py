"""T150 (2026-10-09): prefetch during the wait -- lmcache_hook/rlkv_prefetch.py.

Pinned here, and why:
  * the ARRIVAL predicate: a request is prefetched only when it will not be admitted at the next step (the running set is full, or
    others wait ahead of it); an idle engine prefetches nothing -- Prof. Du's caveat (light load has no wait) is the design, not a
    tuning;
  * the lookup at arrival rides a DIFFERENT id ("rlkvpf:<rid>") and its status is cleared: admission's own lookup must still run, or
    the rule would price the pre-promotion split from the client's cache;
  * the WORKER side: the hit's disk chunks are promoted into the CPU hot cache the way LMCache's own retrieve promotes them
    (allocate, read, submit_put_task, ref_count_down), PINNED until the request's admission and unpinned BEFORE LMCache's own
    lookup pins them again (a memory object's pin is a boolean); a budget stops the promotion; a request admitted before or during
    its promotion leaves nothing pinned; a promoted hit nobody admitted is released by the sweep;
  * the rule's decision line says pf=1 for a prefetched request, and the scheduler counts where the hit sat at admission;
  * CONTRACTS on the real 0.5.4 / 0.27.1 classes, because every wrap here is a monkeypatch: add_request enqueues BEFORE it calls the
    connector (so the queue length seen at arrival includes the request); the scheduler's running list and its cap; the adapter's
    lookup_client property and skip_last_n_tokens; the client's reqs_status and clear_lookup_status; the server's pin=True; the
    engine's lookup_pins and lookup_unpin; the CPU backend's allocate(eviction, busy_loop), submit_put_task (ref_count_up +
    hot_cache), pin/unpin; the disk backend's dict, disk_lock, read pool and _load_chunk_into_memory(key, path, memory_obj);
    the storage manager's own disk-to-CPU promotion; can_evict = not pinned and ref_count == 1;
  * the install on the real classes wraps every target and says so once; a second install is a no-op; WITHOUT the variable nothing
    is wrapped and nothing printed; WITH the variable but without the rule the install refuses (INERT) -- a prefetch nobody prices is
    LMCache's always-load under a treatment's name;
  * the effect gate and the arm verdict key on the banner: present but not acting fails; a control carrying prefetch counters fails.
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
from concurrent.futures import ThreadPoolExecutor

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
import rlkv_prefetch as P  # noqa: E402
import rlkv_sched_rule as S  # noqa: E402

MB = 1024 ** 2


def reset():
    with P._lock:
        P._sent.clear(); P._pending.clear()
        for k in P.stats:
            if k != "pf_on":
                P.stats[k] = 0
    while not P._q.empty():
        P._q.get_nowait()


# ------------------------------------------------------------------------------------------------- scheduler fakes
class FakeClient:
    def __init__(self, hits=3328):
        self.hits = hits; self.calls = []; self.reqs_status = {}

    def lookup(self, token_ids, lookup_id, request_configs=None):
        self.calls.append((len(token_ids), lookup_id, request_configs)); self.reqs_status[lookup_id] = self.hits
        return self.hits

    def clear_lookup_status(self, lookup_id):
        self.reqs_status.pop(lookup_id, None)


def sched(n_running, max_running, n_waiting, client, skip=0):
    impl = types.SimpleNamespace(lookup_client=client, skip_last_n_tokens=skip)
    return types.SimpleNamespace(running=[0] * n_running, max_num_running_reqs=max_running, waiting=list(range(n_waiting)),
                                 skipped_waiting=[], connector=types.SimpleNamespace(_lmcache_engine=impl))


def req(rid, n=4800):
    return types.SimpleNamespace(request_id=rid, all_token_ids=list(range(n)), sampling_params=None)


class TheArrival(unittest.TestCase):
    def setUp(self):
        reset()

    def test_will_wait_is_a_full_running_set_or_others_ahead(self):
        self.assertFalse(P.will_wait(0, 4, 0, 1)); self.assertFalse(P.will_wait(3, 4, 0, 1))
        self.assertTrue(P.will_wait(4, 4, 0, 1)); self.assertTrue(P.will_wait(1, 4, 1, 1)); self.assertFalse(P.will_wait(1, 4, 1, 2))

    def test_an_idle_engine_prefetches_nothing(self):
        c = FakeClient()
        self.assertIsNone(P.at_arrival(sched(0, 4, 1, c), req("rlkv000001")))   # the queue holds only this request
        self.assertEqual(c.calls, []); self.assertEqual(P.stats["pf_skipped_idle"], 1); self.assertEqual(P.stats["pf_sent"], 0)
        self.assertNotIn("rlkv000001", P._sent)

    def test_a_full_running_set_sends_one_lookup_under_a_different_id_and_clears_it(self):
        c = FakeClient()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            hits = P.at_arrival(sched(4, 4, 1, c), req("rlkv000002"))
        self.assertEqual(hits, 3328)
        self.assertEqual(len(c.calls), 1); self.assertEqual(c.calls[0][1], "rlkvpf:rlkv000002"); self.assertEqual(c.calls[0][0], 4800)
        self.assertEqual(c.reqs_status, {}, "the prefetch id's status is cleared, admission looks up afresh")
        self.assertEqual(P.stats["pf_sent"], 1); self.assertEqual(P.stats["pf_hits"], 1); self.assertIn("rlkv000002", P._sent)
        self.assertRegex(out.getvalue(), r"RLKV-PF req=rlkv000002 L=4800 hits=3328 ahead=0 running=4/4 rtt_us=\d+")

    def test_others_ahead_in_line_send_too(self):
        c = FakeClient()
        with contextlib.redirect_stdout(io.StringIO()):
            P.at_arrival(sched(2, 4, 3, c), req("rlkv000003"))
        self.assertEqual(len(c.calls), 1); self.assertEqual(P.stats["pf_sent"], 1)

    def test_the_last_n_tokens_are_skipped_as_the_adapter_skips_them(self):
        c = FakeClient()
        with contextlib.redirect_stdout(io.StringIO()):
            P.at_arrival(sched(4, 4, 1, c, skip=3), req("rlkv000004", 100))
        self.assertEqual(c.calls[0][0], 97)

    def test_a_mock_request_or_a_missing_client_is_ignored(self):
        self.assertIsNone(P.at_arrival(sched(4, 4, 1, FakeClient()), req("mock_req_1")))
        s = sched(4, 4, 1, None)
        self.assertIsNone(P.at_arrival(s, req("rlkv000005")))
        self.assertEqual(P.stats["pf_sent"], 0)

    def test_the_note_marks_a_prefetched_decision_once_and_counts_where_the_hit_sat(self):
        c = FakeClient()
        with contextlib.redirect_stdout(io.StringIO()):
            P.at_arrival(sched(4, 4, 1, c), req("rlkv000006")); P.at_arrival(sched(4, 4, 1, c), req("rlkv000007"))
            P.at_arrival(sched(4, 4, 1, c), req("rlkv000008"))
        self.assertEqual(P.pf_note("rlkv000006", 26, 0), " pf=1"); self.assertEqual(P.pf_note("rlkv000006", 26, 0), "")
        self.assertEqual(P.pf_note("rlkv000007", 10, 16), " pf=1"); self.assertEqual(P.pf_note("rlkv000008", 0, 26), " pf=1")
        self.assertEqual(P.pf_note("rlkv999999", 26, 0), "")
        self.assertEqual((P.stats["pf_admit_cpu_only"], P.stats["pf_admit_mixed"], P.stats["pf_admit_disk_only"]), (1, 1, 1))

    def test_the_rules_decision_line_carries_the_note(self):
        """rlkv_sched_rule._decide_at_lookup appends _pf_note's suffix to the RLKV-DEC line of a prefetched request."""
        S._pf_note = P.pf_note
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                P.at_arrival(sched(4, 4, 1, FakeClient()), req("rlkv000009"))
            S._rates.update({"C": 20e9, "S": 1.2e9, "bytes_per_chunk": 2.5e6})
            S._lookups["rlkv000009"] = [6656, 26, 0, time.time()]
            S._gate_wait_s = lambda: 0.0
            S.publish("0")
            S._stash["adapter"] = types.SimpleNamespace(config=types.SimpleNamespace(min_retrieve_tokens=0)); S._stash["num_computed"] = 0
            client = FakeClient(6656)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                ret = S._decide_at_lookup(client, client.lookup, list(range(8000)), "rlkv000009")
            line = [l for l in out.getvalue().splitlines() if l.startswith("RLKV-DEC ")][0]
            self.assertIn(" pf=1", line); self.assertIn("class=cpu", line); self.assertEqual(ret, 6656)
            self.assertEqual(P.stats["pf_admit_cpu_only"], 1)
        finally:
            S._pf_note = None; S._stash["adapter"] = None


# ---------------------------------------------------------------------------------------------------- worker fakes
class Obj:
    def __init__(self, size):
        self.size = size; self.ref = 1; self.pinned = False

    def ref_count_up(self): self.ref += 1
    def ref_count_down(self): self.ref -= 1
    def pin(self): self.pinned = True; return True
    def unpin(self): self.pinned = False; return True


class FakeCPU:
    def __init__(self, room=10 ** 12):
        self.hot = {}; self.room = room; self.allocs = []; self.pins = []; self.unpins = []

    def allocate(self, shape, dtype, fmt, eviction=True, busy_loop=True):
        assert busy_loop is False, "the promotion thread must never spin"
        if shape > self.room:
            return None
        self.room -= shape; o = Obj(shape); self.allocs.append(o); return o

    def submit_put_task(self, key, memory_obj):
        if key in self.hot:
            return None
        memory_obj.ref_count_up(); self.hot[key] = memory_obj

    def pin(self, key):
        if key not in self.hot:
            return False
        self.hot[key].pin(); self.pins.append(key); return True

    def unpin(self, key):
        if key not in self.hot:
            return False
        self.hot[key].unpin(); self.unpins.append(key); return True


class Meta:
    def __init__(self, size, path):
        self.size = size; self.shape = size; self.dtype = "f16"; self.fmt = "KV"; self.path = path


class FakeDisk:
    def __init__(self, metas, bad=()):
        self.dict = metas; self.disk_lock = threading.Lock(); self._read_thread_pool = ThreadPoolExecutor(2); self.reads = []; self.bad = set(bad)

    def _load_chunk_into_memory(self, key, path, memory_obj):
        self.reads.append((key, path))
        if key in self.bad:
            memory_obj.ref_count_down(); return None
        return memory_obj


class FakeEngine:
    def __init__(self, cpu, disk, pins):
        self.storage_manager = types.SimpleNamespace(storage_backends={"LocalCPUBackend": cpu, "LocalDiskBackend": disk})
        self.lookup_pins = pins; self.unpinned = []

    def lookup_unpin(self, lid):
        self.unpinned.append(lid); self.lookup_pins.pop(lid, None)


def world(n=3, size=MB, bad=(), room=10 ** 12):
    keys = [f"k{i}" for i in range(n)]
    disk = FakeDisk({k: Meta(size, f"/tier/{k}") for k in keys}, bad); cpu = FakeCPU(room)
    eng = FakeEngine(cpu, disk, {"rlkvpf:r1": {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}})
    return eng, cpu, disk, keys


class ThePromotion(unittest.TestCase):
    def setUp(self):
        reset()

    def test_the_budget_is_a_fraction_of_the_tier(self):
        self.assertEqual(P.budget_bytes(24, 0.5), 12 * 1024 ** 3)

    def test_a_lookup_with_no_disk_keys_releases_its_pins_at_once(self):
        eng, cpu, disk, keys = world()
        eng.lookup_pins["rlkvpf:r1"] = {"LocalCPUBackend": keys}
        self.assertEqual(P.after_prefetch_lookup(eng, "rlkvpf:r1", 6656), 0)
        self.assertEqual(eng.unpinned, ["rlkvpf:r1"]); self.assertEqual(P._pending, {}); self.assertEqual(P.stats["pf_lookups"], 1)

    def test_disk_keys_are_queued_for_the_promotion_thread(self):
        eng, cpu, disk, keys = world()
        started = []
        real = P._start_promoter; P._start_promoter = lambda: started.append(1)
        try:
            self.assertEqual(P.after_prefetch_lookup(eng, "rlkvpf:r1", 6656), 3)
        finally:
            P._start_promoter = real
        self.assertEqual(started, [1]); self.assertEqual(P._pending["r1"]["state"], "queued"); self.assertEqual(P.stats["pf_disk_keys"], 3)
        self.assertEqual(P._q.get_nowait()[1:], ("rlkvpf:r1", "r1", keys))

    def test_promotion_reads_inserts_pins_and_drops_its_own_reference(self):
        eng, cpu, disk, keys = world()
        P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            stored = P.promote(eng, "rlkvpf:r1", "r1", keys, budget=10 ** 12)
        self.assertEqual(stored, keys)
        self.assertEqual(sorted(cpu.hot), keys); self.assertEqual([(k, f"/tier/{k}") for k in keys], sorted(disk.reads))
        for k in keys:
            self.assertTrue(cpu.hot[k].pinned); self.assertEqual(cpu.hot[k].ref, 1, "the hot cache holds the only reference")
        self.assertEqual(P._pending["r1"]["state"], "done"); self.assertEqual(P._pending["r1"]["bytes"], 3 * MB)
        self.assertEqual(P.stats["pf_pinned_bytes"], 3 * MB); self.assertEqual(P.stats["pf_promoted_keys"], 3); self.assertEqual(P.stats["pf_promote_bytes"], 3 * MB)
        self.assertEqual(eng.unpinned, ["rlkvpf:r1"], "the prefetch lookup's own pins are released after the promotion")
        self.assertRegex(out.getvalue(), r"RLKV-PF-W req=r1 disk_keys=3 promoted=3 pinned=3 bytes=\d+ ms=\d+")

    def test_the_budget_stops_the_promotion(self):
        eng, cpu, disk, keys = world()
        P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        with contextlib.redirect_stdout(io.StringIO()):
            stored = P.promote(eng, "rlkvpf:r1", "r1", keys, budget=int(1.5 * MB))
        self.assertEqual(stored, ["k0"]); self.assertEqual(P.stats["pf_no_room"], 1); self.assertEqual(len(disk.reads), 1)
        self.assertEqual(eng.unpinned, ["rlkvpf:r1"])

    def test_no_room_in_the_tier_stops_the_promotion(self):
        eng, cpu, disk, keys = world(room=MB)
        P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        with contextlib.redirect_stdout(io.StringIO()):
            stored = P.promote(eng, "rlkvpf:r1", "r1", keys, budget=10 ** 12)
        self.assertEqual(stored, ["k0"]); self.assertEqual(P.stats["pf_no_room"], 1)

    def test_a_failed_read_is_counted_and_not_pinned(self):
        eng, cpu, disk, keys = world(bad=("k1",))
        P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        with contextlib.redirect_stdout(io.StringIO()):
            stored = P.promote(eng, "rlkvpf:r1", "r1", keys, budget=10 ** 12)
        self.assertEqual(stored, ["k0", "k2"]); self.assertEqual(P.stats["pf_read_fail"], 1); self.assertNotIn("k1", cpu.hot)
        self.assertEqual(P.stats["pf_promoted_keys"], 2)

    def test_admission_before_the_promotion_leaves_nothing_pinned(self):
        eng, cpu, disk, keys = world()
        P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        self.assertEqual(P.before_admission(eng, "r1"), 0); self.assertEqual(P._pending["r1"]["state"], "admitted")
        with contextlib.redirect_stdout(io.StringIO()):
            stored = P.promote(eng, "rlkvpf:r1", "r1", keys, budget=10 ** 12)
        self.assertEqual(stored, []); self.assertEqual(P.stats["pf_stale"], 1); self.assertEqual(P._pending, {})
        self.assertEqual(cpu.pins, []); self.assertEqual(eng.unpinned, ["rlkvpf:r1"])

    def test_admission_after_the_promotion_unpins_before_lmcaches_own_lookup(self):
        eng, cpu, disk, keys = world()
        P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        with contextlib.redirect_stdout(io.StringIO()):
            P.promote(eng, "rlkvpf:r1", "r1", keys, budget=10 ** 12)
        self.assertEqual(P.before_admission(eng, "r1"), 3)
        self.assertEqual(sorted(cpu.unpins), keys); self.assertFalse(any(o.pinned for o in cpu.hot.values()))
        self.assertEqual(P._pending, {}); self.assertEqual(P.stats["pf_pinned_bytes"], 0); self.assertEqual(P.stats["pf_unpinned_at_admission"], 1)
        self.assertEqual(P.before_admission(eng, "r1"), 0, "a second admission lookup of the same id finds nothing to release")

    def test_the_wrap_order_in_the_worker_lookup_is_unpin_first_then_the_real_lookup(self):
        src = open(os.path.join(HOOK, "rlkv_prefetch.py")).read()
        body = src[src.index("def lookup(self, *a, **kw):"):src.index("LMCacheEngine.lookup = lookup")]
        self.assertLess(body.index("before_admission(self, lid)"), body.index("hits = inner(self, *a, **kw)"))
        self.assertGreater(body.index("after_prefetch_lookup(self, lid, hits)"), body.index("hits = inner(self, *a, **kw)"))

    def test_the_sweep_releases_a_promoted_hit_nobody_admitted(self):
        eng, cpu, disk, keys = world()
        P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        with contextlib.redirect_stdout(io.StringIO()):
            P.promote(eng, "rlkvpf:r1", "r1", keys, budget=10 ** 12)
        self.assertEqual(P.sweep(cpu, now=time.time() + 10, ttl=120), 0)
        self.assertEqual(P.sweep(cpu, now=time.time() + 200, ttl=120), 1)
        self.assertEqual(sorted(cpu.unpins), keys); self.assertEqual(P.stats["pf_expired"], 1); self.assertEqual(P.stats["pf_pinned_bytes"], 0)

    def test_the_stats_line_carries_every_counter(self):
        line = P.stats_line()
        for k in ("pf_sent", "pf_promoted_keys", "pf_admit_cpu_only", "pf_no_room", "pf_lookup_us_max", "pf_errors"):
            self.assertIn(f" {k}=", line)
        self.assertTrue(line.startswith("RLKV-PF-STATS "))


class TheSafetyProperty(unittest.TestCase):
    def test_the_module_never_reorders_delays_or_drops(self):
        with open(os.path.join(HOOK, "rlkv_prefetch.py")) as fh:
            src = fh.read()
        body = src.split('"""', 2)[2]
        body = body[:body.index("def _start_reporter")] + body[body.index("def install_prefetch"):]
        code = "\n".join(l for l in body.splitlines() if not l.lstrip().startswith("#"))
        for word in ("time.sleep(", "asyncio.sleep(", "priority", ".pop(0)", ".sort(", "schedul" + "ing", "busy_loop=True"):
            self.assertNotIn(word, code, word)
        self.assertIn("busy_loop=False", code)

    def test_every_variable_it_reads_is_stamped(self):
        src = open(os.path.join(HOOK, "rlkv_prefetch.py")).read()
        for v in ("RLKV_PREFETCH_AT_ARRIVAL", "RLKV_PREFETCH_PIN_FRAC", "RLKV_PREFETCH_TTL_S", "RLKV_PREFETCH_MIN_AHEAD", "LMCACHE_MAX_LOCAL_CPU_SIZE"):
            self.assertIn(v, src)
        self.assertIn('RLKV_PREFETCH_AT_ARRIVAL', open(os.path.join(HOOK, "sitecustomize.py")).read())


# ------------------------------------------------------------------------------------------- the real classes
def _run_lm(code, env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("RLKV_")}
    e.update(env); e["PYTHONPATH"] = HOOK; e["PYTHONHASHSEED"] = "0"
    return subprocess.run([LM, "-c", code], capture_output=True, text=True, timeout=300, cwd=REPO, env=e)


INSTALL_CODE = """
import json, sys
sys.path.insert(0, %r)
import rlkv_prefetch as P, rlkv_sched_rule as S
first = P.install_prefetch()
second = P.install_prefetch()
from vllm.v1.core.sched.scheduler import Scheduler
from lmcache.v1.cache_engine import LMCacheEngine
print(json.dumps({"first": first, "second": second, "sched": bool(Scheduler.__dict__.get("_rlkv_pf", False)),
                  "engine": bool(LMCacheEngine.__dict__.get("_rlkv_pf", False)), "note": S._pf_note is not None}))
""" % HOOK


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class ContractsOnTheRealClasses(unittest.TestCase):
    @classmethod
    def src(cls, mod, attr=None):
        code = "import inspect, importlib; m = importlib.import_module(%r); print(inspect.getsource(%s))" % (mod, "m" if attr is None else "m." + attr)
        r = subprocess.run([LM, "-c", code], capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stderr[-1500:]
        return r.stdout

    def test_add_request_enqueues_before_it_calls_the_connector_and_the_scheduler_exposes_what_the_hook_reads(self):
        src = self.src("vllm.v1.core.sched.scheduler", "Scheduler")
        m = src[src.index("def add_request("):src.index("def finish_requests(")]
        self.assertLess(m.index("self._enqueue_waiting_request(request)"), m.index("self.connector.on_new_request(request)"))
        self.assertIn("self.max_num_running_reqs = self.scheduler_config.max_num_seqs", src)
        self.assertIn("self.running: list[Request] = []", src)
        self.assertIn("self.waiting = create_request_queue(self.policy)", src); self.assertIn("self.skipped_waiting = create_request_queue", src)
        self.assertIn("return len(self.running), len(self.waiting) + len(self.skipped_waiting)", src)

    def test_the_connector_holds_the_adapter_and_the_adapter_its_client(self):
        c = self.src("vllm.distributed.kv_transfer.kv_connector.v1.lmcache_connector")
        self.assertIn("self._lmcache_engine = cls(vllm_config, role, self)", c)
        a = self.src("lmcache.integration.vllm.vllm_v1_adapter")
        self.assertRegex(a, r"@property\s+def lookup_client\(self\)")
        self.assertIn("self.skip_last_n_tokens = vllm_config.kv_transfer_config.get_from_extra_config(", a)
        self.assertIn("def extract_request_configs(sampling_params", a)
        m = a[a.index("def get_num_new_matched_tokens("):a.index("def update_state_after_alloc(")]
        self.assertIn("self.lookup_client.lookup_cache(lookup_id=req_id)", m, "admission is served from the client's cache when the id matches: the prefetch must use another id")
        self.assertIn("token_ids = token_ids[: -self.skip_last_n_tokens]", m)

    def test_the_client_caches_status_by_id_and_the_server_pins(self):
        src = self.src("lmcache.v1.lookup_client.lmcache_lookup_client")
        self.assertIn("self.reqs_status[lookup_id] = num_hit_toks", src)
        self.assertIn("def clear_lookup_status(self, lookup_id: str) -> None:", src)
        self.assertIn("pin=True,", src)

    def test_the_engine_pins_per_lookup_id_and_unpins_by_it(self):
        src = self.src("lmcache.v1.cache_engine")
        self.assertIn("self.lookup_pins[lookup_id] = block_mapping", src)
        self.assertIn("def lookup_unpin(self, lookup_id: str) -> None:", src)
        self.assertIn("self.storage_manager.batched_unpin(keys, [location])", src)

    def test_the_cpu_backend_allocates_without_spinning_puts_with_a_reference_and_pins_by_key(self):
        src = self.src("lmcache.v1.storage_backend.local_cpu_backend")
        self.assertRegex(src, r"def allocate\(\s*self,\s*shapes[^)]*eviction: bool = True,\s*busy_loop: bool = True,")
        self.assertIn("if not busy_loop:", src)
        put = src[src.index("def submit_put_task("):src.index("def batched_submit_put_task(")]
        self.assertLess(put.index("memory_obj.ref_count_up()"), put.index("self.hot_cache[key] = memory_obj"))
        self.assertIn("if key in self.hot_cache:\n                return None", put)
        self.assertRegex(src, r"def pin\(self, key: CacheEngineKey\) -> bool:"); self.assertRegex(src, r"def unpin\(self, key: CacheEngineKey\) -> bool:")
        self.assertIn("self.storage_backends.get(\"LocalCPUBackend\", None)", self.src("lmcache.v1.storage_backend.storage_manager"))

    def test_the_disk_backend_reads_a_chunk_into_a_given_buffer_from_its_metadata(self):
        src = self.src("lmcache.v1.storage_backend.local_disk_backend")
        self.assertRegex(src, r"def _load_chunk_into_memory\(\s*self,\s*key: CacheEngineKey,\s*path: Optional\[str\],\s*memory_obj: Optional\[MemoryObj\],")
        self.assertIn("self._read_thread_pool.map(\n                self._load_chunk_into_memory, keys, paths, memory_objs", src)
        self.assertIn("self.dict = self.cache_policy.init_mutable_mapping()", src); self.assertIn("self.disk_lock", src)
        m = src[src.index("def _load_chunk_into_memory("):src.index("async def batched_get_non_blocking(")]
        self.assertEqual(m.count("memory_obj.ref_count_down()"), 2, "on any failure the loader drops the buffer's reference itself")
        u = self.src("lmcache.utils", "DiskCacheMetadata")
        for f in ("path: str", "size: int", "shape: Optional[torch.Size]", "dtype: Optional[torch.dtype]", "fmt: Optional[MemoryFormat]", "pin_count: int = 0"):
            self.assertIn(f, u)

    def test_the_storage_manager_promotes_disk_reads_to_cpu_the_same_way(self):
        src = self.src("lmcache.v1.storage_backend.storage_manager", "StorageManager.batched_get")
        self.assertIn('local_cpu_backend.batched_submit_put_task(keys, memory_objs_no_none)', src)

    def test_a_pinned_memory_object_cannot_be_evicted_and_the_pin_is_a_flag(self):
        src = self.src("lmcache.v1.memory_management")
        self.assertIn("return not self.is_pinned and self.get_ref_count() == 1", src)
        self.assertIn("if not cache.can_evict:\n                continue", self.src("lmcache.v1.storage_backend.cache_policy.lru"))

    def test_it_wraps_every_target_on_the_real_classes_and_says_so_once(self):
        r = _run_lm(INSTALL_CODE, {"RLKV_SCHED_RULE": "1", "RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_DIR": tempfile.mkdtemp()})
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        d = json.loads([l for l in r.stdout.splitlines() if l.startswith("{")][-1])
        self.assertTrue(d["sched"] and d["engine"] and d["note"], d)
        self.assertTrue(d["first"] and d["second"], "sitecustomize installed it at interpreter start; later installs are quiet no-ops")
        self.assertEqual(r.stdout.count("PREFETCH AT ARRIVAL ACTIVE"), 1); self.assertEqual(r.stdout.count("SCHED RULE ACTIVE"), 1)

    def test_without_the_variable_nothing_is_wrapped_and_nothing_is_printed(self):
        r = _run_lm(INSTALL_CODE, {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_DIR": tempfile.mkdtemp()})
        d = json.loads([l for l in r.stdout.splitlines() if l.startswith("{")][-1])
        self.assertFalse(d["first"] or d["sched"] or d["engine"] or d["note"], d)
        self.assertNotIn("PREFETCH", r.stdout)

    def test_without_the_rule_the_install_refuses(self):
        r = _run_lm(INSTALL_CODE, {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_DIR": tempfile.mkdtemp()})
        d = json.loads([l for l in r.stdout.splitlines() if l.startswith("{")][-1])
        self.assertFalse(d["sched"] or d["engine"] or d["note"], d)
        self.assertIn("PREFETCH AT ARRIVAL INERT", r.stdout); self.assertNotIn("PREFETCH AT ARRIVAL ACTIVE", r.stdout)


# ------------------------------------------------------------------------------------------ the gate and the verdict
class TheEffectGate(unittest.TestCase):
    HEAD = ("RLKV: TERM TIMERS ACTIVE\nRLKV: SCHED RULE ACTIVE -- x\nRLKV: LMCACHE MEASURE MODE ACTIVE (x)\n")
    SCHED = ("RLKV-SCHED sched_decisions=280 sched_recompute=90 sched_cut_cpu=20 sched_load_all=170 sched_tie=5 sched_split_missing=3 "
             "sched_p_us=380 sched_rule_us_max=900 sched_rtt_us_max=3000 sched_r_s_mbps=900 sched_r_c_mbps=0\n")

    def setUp(self):
        import effect_gate
        self.eg = effect_gate

    def pf(self, **kw):
        base = dict(pf_sent=120, pf_skipped_idle=30, pf_promoted_keys=300, pf_promote_bytes=1500000000, pf_no_room=2, pf_stale=1,
                    pf_admit_cpu_only=40, pf_admit_mixed=3, pf_admit_disk_only=1, pf_lookup_us_max=4200, pf_errors=0)
        base.update(kw)
        return "RLKV-PF-STATS " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"

    def judge(self, text, n=300):
        return self.eg.judge("arm", text, n, lmcache=True)

    def _has(self, lines, needle):
        return any(needle in x for x in lines)

    def test_a_prefetch_arm_that_moves_bytes_and_reaches_an_admission_passes(self):
        v, lines = self.judge(self.HEAD + "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\n" + self.SCHED + self.pf())
        self.assertFalse(any("FAIL" in x and "prefetch" in x.lower() for x in lines), lines)
        self.assertTrue(self._has(lines, "PASS  the scheduler looked up at arrival: pf_sent=120"), lines)
        self.assertTrue(self._has(lines, "PASS  the workers promoted disk chunks into the CPU tier: pf_promoted_keys=300"), lines)
        self.assertTrue(self._has(lines, "PASS  prefetched requests admitted with a CPU-resident hit: pf_admit_cpu_only=40"), lines)

    def test_a_prefetch_arm_that_never_looked_up_or_never_promoted_fails_at_300(self):
        for kw, needle in ((dict(pf_sent=0), "pf_sent=0"), (dict(pf_promoted_keys=0), "pf_promoted_keys=0"), (dict(pf_admit_cpu_only=0), "pf_admit_cpu_only=0")):
            v, lines = self.judge(self.HEAD + "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\n" + self.SCHED + self.pf(**kw))
            self.assertEqual(v, "FAIL", lines); self.assertTrue(self._has(lines, "FAIL") and self._has(lines, needle), lines)

    def test_not_judged_before_300(self):
        v, lines = self.judge(self.HEAD + "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\n" + self.SCHED + self.pf(pf_sent=0, pf_promoted_keys=0), n=100)
        self.assertFalse(any("FAIL" in x and "pf_" in x for x in lines), lines)

    def test_a_control_with_prefetch_counters_fails_and_an_inert_banner_fails(self):
        v, lines = self.judge(self.HEAD + self.SCHED + self.pf(pf_sent=5))
        self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "CONTROL arm shows prefetch counters"), lines)
        v, lines = self.judge(self.HEAD + "RLKV: PREFETCH AT ARRIVAL INERT -- x\n" + self.SCHED)
        self.assertEqual(v, "FAIL"); self.assertTrue(self._has(lines, "prefetch is INERT"), lines)

    def test_a_rule_arm_without_the_prefetch_is_not_asked_for_it(self):
        v, lines = self.judge(self.HEAD + self.SCHED)
        self.assertFalse(any("pf_" in x or "prefetch" in x for x in lines), lines)


class TheArmVerdict(unittest.TestCase):
    def setUp(self):
        import arm_verdict, test_arm_verdict as V
        self.av = arm_verdict; self.V = V
        self.base = V.HITLINES + "RLKV: SCHED RULE ACTIVE -- x\n" + V.MeasureModeArms.MEASURE + V.MeasureModeArms.sched(V.MeasureModeArms())

    def test_a_prefetch_arm_passes_with_its_three_counters_and_voids_without(self):
        pf = "(EngineCore pid=1) RLKV-PF-STATS pf_sent=120 pf_promoted_keys=300 pf_admit_cpu_only=40\n"
        v, lines = self.av.judge("lm_p1lp_s8b4", self.base + "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\n" + pf, None, None, lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertTrue(any("prefetch during the wait: lookups at arrival 120" in l for l in lines), lines)
        v, lines = self.av.judge("x", self.base + "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\n" + pf.replace("pf_promoted_keys=300", "pf_promoted_keys=0"), None, None, lmcache=True)
        self.assertEqual(v, "VOID"); self.assertTrue(any("VOID  prefetch during the wait" in l for l in lines), lines)

    def test_a_control_with_prefetch_lines_is_void_and_a_plain_rule_arm_is_not_asked(self):
        v, lines = self.av.judge("x", self.base + "(EngineCore pid=1) RLKV-PF-STATS pf_sent=3 pf_promoted_keys=0\n", None, None, lmcache=True)
        self.assertEqual(v, "VOID"); self.assertTrue(any("in an arm without the ACTIVE banner" in l for l in lines), lines)
        v, lines = self.av.judge("lm_p1lz_s8b4", self.base, None, None, lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertFalse(any("prefetch" in l for l in lines), lines)


if __name__ == "__main__":
    unittest.main()
