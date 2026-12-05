"""The network tier in the hook (12-05, T279: step 29's next stage -- the KV cache on another machine behind a shared link, reached
through LMCache 0.5.4's lm:// RemoteBackend).

Pinned here:
  * the pure pieces: net_step (the link's busy flag with DEVQ's hysteresis: busy at once at or above the threshold, quiet after
    n windows below, None on the first sample or a counter that went backwards), net_bytes (sysfs counters), _objs_bytes;
  * the CONTRACTS the wraps rely on in the installed LMCache: RemoteBackend's two read methods, its name in the storage manager;
  * flag OFF: nothing changes -- RemoteBackend is not wrapped, DEVQ_DEV is untouched, no banner, the gate adds no counters;
  * flag ON, on the real classes with fakes only at the edges: RemoteBackend's reads are timed into the disk tier's rate with their
    bytes from the returned objects, its chunks land in the disk slot of the split, the busy-flag source is the link, the banner
    prints; the gate times the remote reads into the service rate and into the finished load's bytes;
  * the effect gate's checks under the banner.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401
os.environ.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
import rlkv_sched_rule as S  # noqa: E402
import effect_gate  # noqa: E402

LM = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
HAVE_LM = os.path.exists(LM)


def _run_lm(code, env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("RLKV_")}
    e.update(env); e.pop("PYTHONPATH", None); e["CUDA_VISIBLE_DEVICES"] = ""   # no sitecustomize: the script installs after its fakes
    e.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
    code = "import sys; sys.path.insert(0, %r)\n" % HOOK + code
    return subprocess.run([LM, "-c", code], capture_output=True, text=True, timeout=240, cwd=REPO, env=e)


class TheLinksBusyFlag(unittest.TestCase):
    def state(self):
        return {"prev": None, "quiet": False, "run": 0, "lat_ms": None, "util": None, "busy_since": None}

    def test_hysteresis(self):
        st = self.state(); cap = 10e9 / 8                              # 10 Gbit/s in bytes a second
        self.assertIsNone(S.net_step(st, (0, 0), 100.0, util_at=0.5, cap_gbit=10, n_quiet=3))
        for i in range(1, 4):                                          # three quiet windows (10 % of the link) -> quiet
            S.net_step(st, (int(0.1 * cap * i), 0), 100.0 + i, util_at=0.5, cap_gbit=10, n_quiet=3)
        self.assertTrue(st["quiet"])
        r = S.net_step(st, (int(0.1 * cap * 3 + 0.8 * cap), 0), 104.0, util_at=0.5, cap_gbit=10, n_quiet=3)
        self.assertIsNone(r[0]); self.assertAlmostEqual(r[1], 0.8, places=2)
        self.assertFalse(st["quiet"]); self.assertEqual(st["busy_since"], 104.0)   # busy at once
        S.net_step(st, (int(0.1 * cap * 3 + 0.8 * cap + 0.1 * cap), 0), 105.0, util_at=0.5, cap_gbit=10, n_quiet=3)
        self.assertFalse(st["quiet"], "one quiet window is not enough")
        self.assertIsNone(S.net_step(st, (0, 0), 106.0, util_at=0.5, cap_gbit=10, n_quiet=3), "a counter that went back")

    def test_the_larger_direction_counts(self):
        st = self.state(); cap = 10e9 / 8
        S.net_step(st, (0, 0), 1.0, util_at=0.5, cap_gbit=10, n_quiet=1)
        S.net_step(st, (int(0.05 * cap), int(0.9 * cap)), 2.0, util_at=0.5, cap_gbit=10, n_quiet=1)
        self.assertFalse(st["quiet"]); self.assertAlmostEqual(st["util"], 0.9, places=2)

    def test_net_bytes_reads_sysfs(self):
        root = tempfile.mkdtemp(); d = os.path.join(root, "kvnet0", "statistics"); os.makedirs(d)
        open(os.path.join(d, "rx_bytes"), "w").write("123\n"); open(os.path.join(d, "tx_bytes"), "w").write("45\n")
        self.assertEqual(S.net_bytes("kvnet0", root=root), (123, 45))
        self.assertIsNone(S.net_bytes("nope", root=root))

    def test_objs_bytes(self):
        class O:
            def __init__(self, n): self.n = n
            def get_size(self): return self.n
        self.assertEqual(S._objs_bytes([O(16), None, O(4)]), 20)
        self.assertEqual(S._objs_bytes(None), 0)
        self.assertEqual(S._objs_bytes(["no size"]), 0)


@unittest.skipUnless(HAVE_LM, "needs .venv_lmcache")
class TheContracts(unittest.TestCase):
    def test_the_remote_backend_reads_and_name(self):
        code = ("import inspect\nfrom lmcache.v1.storage_backend.remote_backend import RemoteBackend as R\n"
                "print(hasattr(R, 'batched_get_blocking'), hasattr(R, 'batched_get_non_blocking'))\n"
                "print('return self.__class__.__name__' in inspect.getsource(R.__str__))\n"
                "import lmcache.v1.storage_backend as B\nprint('storage_backends[backend_name] = remote_backend' in inspect.getsource(B))\n")
        r = _run_lm(code, {})
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertEqual(r.stdout.split(), ["True", "True", "True", "True"], r.stdout)


INSTALL = r'''
import json, os, sys, time, asyncio, logging
logging.disable(logging.CRITICAL)
import rlkv_sched_rule as S
from lmcache.v1.storage_backend.remote_backend import RemoteBackend as R
from lmcache.v1.cache_engine import LMCacheEngine as E
class O:
    def get_size(self): return 16 << 20
def fake_b(self, keys, *a, **k):
    time.sleep(0.01); return [O() for _ in keys]
async def fake_nb(self, lookup_id, keys, *a, **k):
    await asyncio.sleep(0.01); return [O() for _ in keys]
R.batched_get_blocking = fake_b; R.batched_get_non_blocking = fake_nb
def fake_lookup(self, *a, **k):
    return 1280
E.lookup = fake_lookup
ok = S.install_sched_rule()
out = {"installed": ok, "wrapped": bool(R.__dict__.get("_rlkv_sched_rate")), "devq_dev": S.DEVQ_DEV}
if out["wrapped"]:
    b = object.__new__(R)
    b.batched_get_blocking(["k1", "k2"])
    asyncio.run(b.batched_get_non_blocking("lid", ["k3"]))
    e = object.__new__(E); e.lookup_pins = {"L1": {"LocalCPUBackend": [1, 2], "RemoteBackend": [3, 4, 5]}}
    e.lookup([0] * 1280, lookup_id="L1")
    out.update({"r_s": S._rates["S"] or 0, "net_reads": S.stats["sched_net_reads"], "net_bytes": S.stats["sched_net_bytes"],
                "remote_chunks": S.stats["sched_net_remote_chunks"], "split": S._lookups.get("L1", [None])[:3]})
print(json.dumps(out))
'''


@unittest.skipUnless(HAVE_LM, "needs .venv_lmcache")
class TheInstall(unittest.TestCase):
    def last(self, r):
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout.strip().split("\n")[-1])

    def test_flag_off_wraps_nothing_remote(self):
        r = _run_lm(INSTALL, {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_KEY": "t", "RLKV_SCHED_STATS_PERIOD_S": "0"})
        d = self.last(r)
        self.assertTrue(d["installed"]); self.assertFalse(d["wrapped"]); self.assertEqual(d["devq_dev"], "")
        self.assertNotIn("SCHED NET TIER ACTIVE", r.stdout + r.stderr)

    def test_flag_on_prices_the_link_in_the_disk_slot(self):
        r = _run_lm(INSTALL, {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_KEY": "t", "RLKV_SCHED_STATS_PERIOD_S": "0", "RLKV_SCHED_NET_TIER": "1",
                              "RLKV_SCHED_NET_DEV": "kvnet0", "RLKV_SCHED_DEVQ": "1"})
        d = self.last(r)
        self.assertTrue(d["wrapped"]); self.assertEqual(d["devq_dev"], "net:kvnet0")
        self.assertGreater(d["r_s"], 0)
        self.assertEqual(d["net_reads"], 3); self.assertEqual(d["net_bytes"], 3 * (16 << 20))
        self.assertEqual(d["remote_chunks"], 3); self.assertEqual(d["split"], [1280, 2, 3])
        self.assertIn("SCHED NET TIER ACTIVE", r.stdout + r.stderr)
        self.assertIn("/sys/class/net/kvnet0", r.stdout + r.stderr)


GATE = r'''
import json, os, sys, time, logging
logging.disable(logging.CRITICAL)
import rlkv_lmcache_gate as G
from lmcache.v1.storage_backend.remote_backend import RemoteBackend as R
class O:
    def get_size(self): return 8 << 20
def fake_b(self, keys, *a, **k):
    time.sleep(0.01); return [O() for _ in keys]
R.batched_get_blocking = fake_b
G.install()
out = {"wrapped": bool(R.__dict__.get("_rlkv_gate_net")), "has_counter": "net_reads" in G.stats}
if out["wrapped"]:
    G._fin_begin()
    object.__new__(R).batched_get_blocking(["a", "b"])
    out.update({"net_reads": G.stats["net_reads"], "net_bytes": G.stats["net_read_bytes"], "svc": G._svc_bps or 0,
                "fin_bytes": G._fin["bytes"]})
print(json.dumps(out))
'''


@unittest.skipUnless(HAVE_LM, "needs .venv_lmcache")
class TheGate(unittest.TestCase):
    ENV = {"RLKV_LMCACHE_GATE_BYTES": "268435456", "RLKV_LMCACHE_GATE_MODE": "measure", "RLKV_LMCACHE_WAIT_FINISHED": "1",
           "RLKV_LMCACHE_STATS_PERIOD_S": "0"}

    def last(self, r):
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout.strip().split("\n")[-1])

    def test_flag_off_adds_nothing(self):
        d = self.last(_run_lm(GATE, dict(self.ENV)))
        self.assertFalse(d["wrapped"]); self.assertFalse(d["has_counter"])

    def test_flag_on_times_remote_reads_into_the_wait(self):
        r = _run_lm(GATE, dict(self.ENV, RLKV_SCHED_NET_TIER="1"))
        d = self.last(r)
        self.assertTrue(d["wrapped"]); self.assertEqual(d["net_reads"], 2); self.assertEqual(d["net_bytes"], 2 * (8 << 20))
        self.assertGreater(d["svc"], 0); self.assertEqual(d["fin_bytes"], 2 * (8 << 20))
        self.assertIn("LMCACHE GATE NET TIER ACTIVE", r.stdout + r.stderr)


class TheEffectGate(unittest.TestCase):
    BASE = ("RLKV: TERM TIMERS ACTIVE\nRLKV: SCHED RULE ACTIVE -- x\nRLKV: LMCACHE MEASURE MODE ACTIVE (x)\n"
            "{'local_disk': None, 'remote_url': 'lm://10.77.0.2:65432'}\n")
    NET = ("RLKV: SCHED NET TIER ACTIVE -- the remote backend (RemoteBackend) is priced in the disk slot ... busy flag "
           "/sys/class/net/kvnet0 (util >= 0.50 of 10 Gbit/s busy at once, 3 quiet windows to clear) (T279)\n")
    GATE = "RLKV: LMCACHE GATE NET TIER ACTIVE -- the remote backend's reads are timed (x) (T279)\n"
    SHUT = "(APIServer pid=1) INFO [launcher.py:112] [shutdown] API server: shutdown triggered\n"

    def lines(self, text, n=300):
        _, lines = effect_gate.judge("lm_nt1vs_s16b4", text, n, lmcache=True)
        return [l for l in lines if "remote" in l or "link's busy flag" in l]

    def stats(self, rc, nr):
        return (f"RLKV-SCHED sched_decisions=300 sched_net_remote_chunks={rc} sched_net_reads={nr} sched_net_bytes={nr * 16777216}\n"
                f"(Worker_TP0 pid=1) RLKV-LMCACHE gate stats: gate_calls=1 net_reads={nr}\n")

    def test_a_working_network_arm_passes(self):
        ls = self.lines(self.BASE + self.NET + self.GATE + self.stats(40, 40) + "RLKV-DEVQ dev=net:kvnet0 lat_ms=- util=0.10 quiet=1\n")
        self.assertTrue(ls); self.assertFalse(any(l.strip().startswith("FAIL") for l in ls), ls)

    def test_no_remote_backend_fails(self):
        ls = self.lines(self.BASE.replace("'remote_url': 'lm://10.77.0.2:65432'", "'remote_url': None") + self.NET + self.stats(40, 40))
        self.assertTrue(any(l.strip().startswith("FAIL") and "remote backend the arm is named for" in l for l in ls), ls)

    def test_zero_remote_reads_is_a_note_running_and_a_fail_at_the_end(self):
        running = self.lines(self.BASE + self.NET + self.GATE + self.stats(0, 0))
        self.assertTrue(any(l.strip().startswith("NOTE") and "reach the rule's split" in l for l in running), running)
        ended = self.lines(self.BASE + self.NET + self.GATE + self.stats(0, 0) + self.SHUT, n=2000)
        self.assertTrue(any(l.strip().startswith("FAIL") and "reach the rule's split" in l for l in ended), ended)

    def test_the_gate_without_remote_timing_fails(self):
        ls = self.lines(self.BASE + self.NET + self.stats(40, 40))
        self.assertTrue(any(l.strip().startswith("FAIL") and "finished-load wait" in l for l in ls), ls)

    def test_a_network_arm_is_not_a_no_disk_tier_arm(self):
        text = self.BASE + self.NET
        self.assertTrue("'local_disk': None" in text)
        src = open(os.path.join(REPO, "tools", "guards", "effect_gate.py")).read()
        self.assertIn('no_disk_tier = "\'local_disk\': None" in text and "SCHED NET TIER ACTIVE" not in text', src)


if __name__ == "__main__":
    unittest.main()
