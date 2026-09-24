"""SMOKE TEST AGAINST THE REAL LMCACHE PACKAGE (2026-09-06). Twice this week the hook sat on a code path LMCache never
called (l5: assumed async; w8: the wait rule only on the async wrappers while 0.5.4's lookup uses the sync
batched_contains). The stub tests could not see that. This test installs the hook on the REAL LocalDiskBackend class
in .venv_lmcache and drives the real entry points on a minimal instance: the sync batched_contains (the abstract default
that loops over contains), the async batched_async_contains, and the metadata used for sizing. Skipped when the venv is
absent (CI without LMCache); it runs in the pre-commit suite on the lab machine."""
import json
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
HOOK = os.path.join(REPO, "lmcache_hook", "rlkv_lmcache_gate.py")

PROBE = r'''
import asyncio, json, os, sys, threading
sys.path.insert(0, os.path.join(os.getcwd(), "lmcache_hook"))
os.environ["RLKV_LMCACHE_GATE_BYTES"] = str(256 * 1024 ** 2); os.environ["RLKV_LMCACHE_GATE_MODE"] = "wait"
os.environ["RLKV_LMCACHE_PREFILL_US_PER_TOKEN"] = "300"; os.environ["RLKV_LMCACHE_GATE_STATS_PERIOD_S"] = "0"
import logging; logging.disable(logging.CRITICAL)
import rlkv_lmcache_gate as g
from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend
from lmcache.v1.storage_backend.abstract_backend import StorageBackendInterface as ABI
assert g.install(), "install() returned False"
out = {"wrapped_batched_contains": LocalDiskBackend.__dict__.get("batched_contains") is not None,
       "wrapped_async_contains": LocalDiskBackend.__dict__.get("batched_async_contains") is not None,
       "default_batched_contains_is_abstract": "batched_contains" in ABI.__dict__}
class Meta:  # the real DiskCacheMetadata has .size and pin(); the sizing helper reads .size
    def __init__(self, size): self.size = size; self.pinned = 0
    def pin(self): self.pinned += 1
    def unpin(self): self.pinned -= 1
b = object.__new__(LocalDiskBackend)
b.dict = {}; b.disk_lock = threading.Lock(); b.keys_in_request = []
keys = [f"k{i}" for i in range(24)]
for k in keys: b.dict[k] = Meta(64 * 1024 ** 2)
out["sync_cold"] = b.batched_contains(keys, pin=True)          # real default loop -> our contains wrapper -> real contains
out["decisions_after_cold"] = g.stats["wait_decisions"]
with g._lock: g._svc_bps = 400e6                                 # 400 MB/s per read: 1.5 GB > 1.84 s recompute -> decline
out["sync_declined"] = b.batched_contains(keys, pin=True)
out["defer_count"] = g.stats["wait_defer"]; out["gate_deferred"] = g.stats["gate_deferred"]
out["async_declined"] = asyncio.run(b.batched_async_contains("L", keys, pin=True))
out["decisions_total"] = g.stats["wait_decisions"]
# 09-07 06:39 (T49 c9): eviction of a chunk whose file is already gone must not raise -- the real remove() pops the key,
# updates usage, then os.remove(path); the hook's wrapper turns FileNotFoundError into a counted no-op.
class MetaP(Meta):
    def __init__(self, size, path): super().__init__(size); self.path = path
b.usage = 64 * 1024 ** 2; b.stats_monitor = type("M", (), {"update_local_storage_usage": lambda self, u: None})(); b.batched_msg_sender = None
b.dict["gone"] = MetaP(64 * 1024 ** 2, "/nonexistent/rlkv-evicted-already.pt")
try:
    out["remove_missing_returns"] = b.remove("gone", force=False); out["remove_missing_raised"] = False
except FileNotFoundError:
    out["remove_missing_raised"] = True
out["evict_missing_file"] = g.stats.get("evict_missing_file", 0); out["usage_after"] = b.usage; out["key_gone"] = "gone" not in b.dict
out["remove_wrapped"] = LocalDiskBackend.__dict__.get("remove") is not None and LocalDiskBackend.remove.__module__ == g.__name__
print(json.dumps(out))
'''


# 09-07: the CONTRACT for every path the hook wraps, driven on the real class with the LIBRARY's methods replaced by
# raising stubs BEFORE install(), so each wrapper closes over a failing implementation.
#   cleanup path (remove): a missing file is a finished eviction -> swallowed and counted (T49 c9's crash);
#   any OTHER exception on that path still propagates -- a guard, not a mask;
#   read paths (get_blocking, batched_get_blocking): NEVER swallowed. A silently swallowed read error would turn a
#   broken tier into a silent miss and change the number we report.
CONTRACT = r'''
import json, os, sys, threading
sys.path.insert(0, os.path.join(os.getcwd(), "lmcache_hook"))
os.environ["RLKV_LMCACHE_GATE_BYTES"] = str(256 * 1024 ** 2); os.environ["RLKV_LMCACHE_GATE_MODE"] = "fixed"
os.environ["RLKV_LMCACHE_GATE_STATS_PERIOD_S"] = "0"
import logging; logging.disable(logging.CRITICAL)
import rlkv_lmcache_gate as g
from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend

class Boom(RuntimeError):
    pass

def boom(*a, **k):
    raise Boom("library failure")

_calls = {"remove": 0}
def remove_stub(self, key, force=True):
    _calls["remove"] += 1
    if _calls["remove"] == 1:
        raise FileNotFoundError(2, "No such file or directory", "/mnt/tier/lmcache_disk/gone.pt")
    raise Boom("a real disk failure, not a finished eviction")

LocalDiskBackend.get_blocking = boom
LocalDiskBackend.batched_get_blocking = boom
LocalDiskBackend.remove = remove_stub
assert g.install(), "install() returned False"

class Meta:
    def __init__(self, size): self.size = size; self.pinned = 0
    def pin(self): self.pinned += 1
    def unpin(self): self.pinned -= 1

b = object.__new__(LocalDiskBackend)
b.dict = {"k0": Meta(64 * 1024 ** 2)}; b.disk_lock = threading.Lock(); b.keys_in_request = []
out = {}
for name, arg in (("get_blocking", "k0"), ("batched_get_blocking", ["k0"])):
    try:
        getattr(b, name)(arg); out[name] = "swallowed"
    except Boom:
        out[name] = "propagated"
    except Exception as e:
        out[name] = type(e).__name__
try:
    out["remove_missing"] = b.remove("k0", False); out["remove_missing_raised"] = False
except FileNotFoundError:
    out["remove_missing_raised"] = True
out["evict_missing_file"] = g.stats.get("evict_missing_file", 0)
try:
    b.remove("k0", False); out["remove_other_error"] = "swallowed"
except Boom:
    out["remove_other_error"] = "propagated"
except Exception as e:
    out["remove_other_error"] = type(e).__name__
out["inflight_after_failed_reads"] = g._inflight_bytes
print(json.dumps(out))
'''


# T54 (09-07): the STORE path on the real class. LMCache funnels every write through submit_put_task (the batched form
# loops over it), so one wrapper covers both. A decline must simply not call the real method -- the real one
# ref_count_up()s the memory object before handing it to the disk worker, so skipping it leaks nothing.
ADMIT = r'''
import json, os, sys
sys.path.insert(0, os.path.join(os.getcwd(), "lmcache_hook"))
os.environ["RLKV_LMCACHE_GATE_BYTES"] = str(256 * 1024 ** 2); os.environ["RLKV_LMCACHE_GATE_MODE"] = "wait"
os.environ["RLKV_LMCACHE_ADMIT_MIN_TOUCH"] = "3"; os.environ["RLKV_LMCACHE_GATE_STATS_PERIOD_S"] = "0"
import logging; logging.disable(logging.CRITICAL)
from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend
stored, ups = [], []
class MO:
    tensor = 1
    def get_physical_size(self): return 64 * 1024 ** 2
    def ref_count_up(self): ups.append(1)
LocalDiskBackend.submit_put_task = lambda self, key, mo, on_complete_callback=None: (stored.append(key), mo.ref_count_up())
import rlkv_lmcache_gate as g
assert g.install(), "install() returned False"
b = object.__new__(LocalDiskBackend)
out = {"wrapped": LocalDiskBackend.submit_put_task.__module__ == g.__name__}
for _ in range(4):
    LocalDiskBackend.submit_put_task(b, "k1", MO())
for _ in range(2):
    LocalDiskBackend.submit_put_task(b, "k2", MO())
out["stored"] = list(stored)
out["ref_count_ups"] = len(ups)
out.update({k: g.stats[k] for k in ("admit_offers", "admit_declined", "admit_stored", "admit_tracked", "admit_min_touch")})
# the batched form must go through the same wrapper (it loops over submit_put_task)
LocalDiskBackend.batched_submit_put_task(b, ["k3", "k3", "k3"], [MO(), MO(), MO()])
out["stored_after_batched"] = list(stored)
out["banner"] = "STORE ADMISSION ACTIVE"
print(json.dumps(out))
'''


@unittest.skipUnless(os.path.exists(PY), "LMCache venv not present")
class RealLMCacheHook(unittest.TestCase):
    def test_wait_rule_acts_on_the_real_sync_and_async_lookup_paths(self):
        r = subprocess.run([PY, "-c", PROBE], cwd=REPO, capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        out = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertTrue(out["wrapped_batched_contains"], "the SYNC lookup path is not wrapped")
        self.assertTrue(out["wrapped_async_contains"])
        self.assertTrue(out["default_batched_contains_is_abstract"], "LMCache changed where batched_contains lives -- re-check the hook's entry points")
        self.assertEqual(out["sync_cold"], 24); self.assertEqual(out["decisions_after_cold"], 1)
        self.assertEqual(out["sync_declined"], 0); self.assertGreaterEqual(out["defer_count"], 1); self.assertGreaterEqual(out["gate_deferred"], 1)
        self.assertEqual(out["async_declined"], 0); self.assertEqual(out["decisions_total"], 3)

    def test_eviction_of_a_missing_file_does_not_kill_the_engine(self):
        # T49 c9, 09-07 06:39: LMCache's remove() raised FileNotFoundError inside submit_put_task's eviction and the worker died
        r = subprocess.run([PY, "-c", PROBE], cwd=REPO, capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        out = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertTrue(out["remove_wrapped"], "LocalDiskBackend.remove is not the hook's wrapper")
        self.assertFalse(out["remove_missing_raised"]); self.assertFalse(out["remove_missing_returns"])
        self.assertEqual(out["evict_missing_file"], 1); self.assertTrue(out["key_gone"]); self.assertEqual(out["usage_after"], 0, "usage was decremented before the failed unlink")

    def test_cleanup_paths_swallow_and_read_paths_do_not(self):
        """T49 c9 (09-07): the guard must bound the blast radius without masking a read failure."""
        r = subprocess.run([PY, "-c", CONTRACT], cwd=REPO, capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        out = json.loads(r.stdout.strip().splitlines()[-1])
        # cleanup: the finished eviction is absorbed and counted
        self.assertFalse(out["remove_missing_raised"]); self.assertFalse(out["remove_missing"]); self.assertEqual(out["evict_missing_file"], 1)
        # cleanup: anything else on the same path still propagates -- a guard, not a mask
        self.assertEqual(out["remove_other_error"], "propagated")
        # reads: never swallowed, and the in-flight accounting is unwound by the finally
        self.assertEqual(out["get_blocking"], "propagated"); self.assertEqual(out["batched_get_blocking"], "propagated")
        self.assertEqual(out["inflight_after_failed_reads"], 0, "a failed read must not leak in-flight bytes into the rule's wait estimate")

    def test_store_admission_admits_on_the_third_offer_and_never_touches_a_declined_object(self):
        """T54: C11's criterion on LMCache's write path -- admit a chunk on its Nth offer, recompute it before that."""
        r = subprocess.run([PY, "-c", ADMIT], cwd=REPO, capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        out = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertTrue(out["wrapped"], "LocalDiskBackend.submit_put_task is not the hook's wrapper")
        self.assertEqual(out["admit_min_touch"], 3)
        # k1 offered 4x -> stored on offers 3 and 4; k2 offered 2x -> never stored
        self.assertEqual(out["stored"], ["k1", "k1"]); self.assertEqual(out["ref_count_ups"], 2)
        self.assertEqual((out["admit_offers"], out["admit_declined"], out["admit_stored"]), (6, 4, 2))
        self.assertEqual(out["admit_tracked"], 2)
        # the batched entry point funnels through the same wrapper: k3's third offer is its first store
        self.assertEqual(out["stored_after_batched"], ["k1", "k1", "k3"])

    def test_store_admission_is_off_by_default(self):
        self.assertIn('ADMIT_MIN_TOUCH = int(os.environ.get("RLKV_LMCACHE_ADMIT_MIN_TOUCH", "0"))', open(HOOK).read())
        # T109 (09-20): the wrapper is also installed for the skip-existing put -- which is itself off by default, so with no env
        # of ours LMCache's store path is still untouched, which is the property this test exists for.
        self.assertIn("if real_submit is not None and (ADMIT_MIN_TOUCH > 0 or SKIP_EXISTING_PUT):", open(HOOK).read())
        self.assertIn('SKIP_EXISTING_PUT = os.environ.get("RLKV_LMCACHE_SKIP_EXISTING_PUT", "0") == "1"', open(HOOK).read())
        self.assertIn('WAIT_PROBE_S = max(0.0, float(os.environ.get("RLKV_LMCACHE_WAIT_PROBE_STALE_S", "0") or 0))', open(HOOK).read())


if __name__ == "__main__":
    unittest.main()


# T117 (09-24): the MEASURE banner. Found by the live smoke's effect gate: the banner sat inside `if MODE == "wait"` and was
# never printed, so a measure arm read as "priced as bytes/rate only" while its sampler was installed. Driven on the real
# classes with _emit captured, in both modes.
BANNERS = r'''
import json, os, sys
sys.path.insert(0, os.path.join(os.getcwd(), "lmcache_hook"))
os.environ["RLKV_LMCACHE_GATE_BYTES"] = str(256 * 1024 ** 2); os.environ["RLKV_LMCACHE_GATE_MODE"] = sys.argv[1]
os.environ["RLKV_LMCACHE_PREFILL_US_PER_TOKEN"] = "300"; os.environ["RLKV_LMCACHE_WAIT_FINISHED"] = "1"
os.environ["RLKV_LMCACHE_GATE_STATS_PERIOD_S"] = "0"
import logging; logging.disable(logging.CRITICAL)
import rlkv_lmcache_gate as g
seen = []
g._emit = lambda m: seen.append(m)
assert g.install(), "install() returned False"
print(json.dumps({"measure": any("LMCACHE MEASURE MODE ACTIVE" in m for m in seen),
                  "wait": any("LMCACHE WAIT RULE ACTIVE" in m for m in seen),
                  "fin": g._fin_installed}))
'''


class TheModeBanners(unittest.TestCase):
    def _run(self, mode):
        r = subprocess.run([PY, "-c", BANNERS, mode], cwd=REPO, capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout.strip().split("\n")[-1])

    def test_measure_mode_says_so_and_never_claims_the_wait_rule(self):
        d = self._run("measure")
        self.assertTrue(d["measure"], "the MEASURE banner must print (09-24: it never did)")
        self.assertFalse(d["wait"], "measure mode declines nothing and must not wear the wait rule's banner")
        self.assertTrue(d["fin"], "the finished-load sampler is installed in measure mode")

    def test_wait_mode_says_wait_and_not_measure(self):
        d = self._run("wait")
        self.assertTrue(d["wait"]); self.assertFalse(d["measure"])

