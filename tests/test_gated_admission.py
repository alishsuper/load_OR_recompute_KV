"""T102 (2026-09-19): GATED ADMISSION -- one configuration for both models.

The counter reaches parity on Llama-2 and COSTS on Qwen (T53 +1,033 ms), because on Qwen every read already wins. The
gate stores everything until the wait rule's own priced hits say reads LOSE, then LATCHES the counter on for the rest of
the run. These tests pin what makes that a mechanism and not a sentence:
  * ungated arms are byte-for-byte what they were (T54/T76 must still replicate);
  * an open gate stores every offer AND counts it, so the counter is warm when the latch closes;
  * the latch needs MIN priced hits and a losing majority of the recent window -- cold decisions are not samples;
  * it is ONE-WAY: admission makes the reads win again (T76: 84% -> 1% declines), and a gate that followed the current
    sign would oscillate -- the policy footprint in miniature;
  * without the wait rule it is INERT and says so, and the effect gate fails that arm;
  * on the REAL LocalDiskBackend the store path is passed through while open and filtered after the latch.
"""
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import effect_gate  # noqa: E402
import treatment_preflight as tp  # noqa: E402

WAIT = {"RLKV_LMCACHE_GATE_BYTES": str(256 * 1024 ** 2), "RLKV_LMCACHE_GATE_MODE": "wait",
        "RLKV_LMCACHE_PREFILL_US_PER_TOKEN": "300", "RLKV_LMCACHE_GATE_STATS_PERIOD_S": "0"}
GATED = dict(WAIT, RLKV_LMCACHE_ADMIT_MIN_TOUCH="2", RLKV_LMCACHE_ADMIT_GATED="1")

PRE = r'''
import json, os, sys
sys.path.insert(0, os.path.join(os.getcwd(), "lmcache_hook"))
import rlkv_lmcache_gate as G
class M:
    def __init__(self, n): self.size = n
class B:
    def __init__(self): self.dict = {}
b = B(); b.dict["small"] = M(1024 * 1024)
big = ["k%d" % i for i in range(8)]
for k in big: b.dict[k] = M(64 * 1024 * 1024)
def rate(): G._note_service(64 * 1024 * 1024, 0.064)          # ~1 GB/s per read
def lose(n):
    G._inflight_bytes = 8 * 1024 ** 3
    for _ in range(n): G._wait_declines(b, big)
    G._inflight_bytes = 0
def win(n):
    G._inflight_bytes = 0
    for _ in range(n): G._wait_declines(b, ["small"])
out = {}
'''
POST = "\nout['stats'] = dict(G.stats); out['latched'] = G._gate_latched; print(json.dumps(out))\n"


def drive(env, body):
    """One child = one rank. T102b publishes a latch for PEER ranks under a marker named for the parent process, and every
    child here has this test process as its parent -- so each drive gets a private latch directory unless it brings one."""
    import shutil
    import tempfile
    child = {k: v for k, v in os.environ.items() if not k.startswith("RLKV_LMCACHE")}
    child.update(env)
    own = None
    if "RLKV_LMCACHE_ADMIT_GATE_LATCH_DIR" not in child and "RLKV_LMCACHE_ADMIT_GATE_LATCH_FILE" not in child:
        own = child["RLKV_LMCACHE_ADMIT_GATE_LATCH_DIR"] = tempfile.mkdtemp(prefix="rlkv_gate_test_")
    try:
        r = subprocess.run([sys.executable, "-c", PRE + body + POST], cwd=REPO, capture_output=True, text=True, timeout=120, env=child)
    finally:
        if own:
            shutil.rmtree(own, ignore_errors=True)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout.strip().splitlines()[-1])


class TheLatch(unittest.TestCase):
    def test_an_ungated_counter_is_what_it_always_was(self):
        o = drive(dict(WAIT, RLKV_LMCACHE_ADMIT_MIN_TOUCH="2"), "out['a'] = [G._admits('x'), G._admits('x'), G._admits('y')]")
        self.assertEqual(o["a"], [False, True, False])
        self.assertEqual(o["stats"]["admit_gated"], 0); self.assertEqual(o["stats"]["admit_gate_passthrough"], 0)
        o = drive(dict(WAIT, RLKV_LMCACHE_ADMIT_MIN_TOUCH="2"), "rate(); lose(100)")
        self.assertEqual(o["stats"]["admit_gate_shadow"], 0, "an ungated arm must not even sample the sign")

    def test_an_open_gate_stores_every_offer_and_still_counts_it(self):
        o = drive(GATED, "out['a'] = [G._admits('x'), G._admits('y'), G._admits('x')]")
        self.assertEqual(o["a"], [True, True, True])
        s = o["stats"]
        self.assertEqual((s["admit_offers"], s["admit_stored"], s["admit_declined"], s["admit_gate_passthrough"]), (3, 3, 0, 3))
        self.assertEqual(s["admit_tracked"], 2, "offers must be counted while the gate is open, or the counter starts cold at the latch")

    def test_qwens_world_never_latches(self):
        o = drive(GATED, "rate(); win(500); out['a'] = [G._admits('x'), G._admits('z')]")
        self.assertFalse(o["latched"]); self.assertEqual(o["a"], [True, True])
        self.assertEqual(o["stats"]["admit_gate_shadow"], 500); self.assertEqual(o["stats"]["admit_gate_lose"], 0)

    def test_llamas_world_latches_at_the_minimum_and_then_the_counter_decides(self):
        o = drive(GATED, "rate(); G._admits('seen'); G._admits('seen'); lose(29); out['before'] = G._gate_latched; lose(1); "
                         "out['a'] = [G._admits('new'), G._admits('new'), G._admits('seen')]")
        self.assertFalse(o["before"], "29 samples is under the minimum of 30")
        self.assertTrue(o["latched"])
        self.assertEqual(o["a"], [False, True, True], "a first offer is declined, the second admitted, and a chunk seen twice BEFORE the latch is admitted at once")
        self.assertEqual(o["stats"]["admit_gate_latched_at"], 30)

    def test_the_majority_is_over_the_recent_window_not_the_whole_run(self):
        # 200 early wins (a cold, quiet tier) must not outvote a saturated present: the window is the last 60
        o = drive(GATED, "rate(); win(200); lose(29); out['mid'] = G._gate_latched; lose(1)")
        self.assertFalse(o["mid"]); self.assertTrue(o["latched"], "30 of the last 60 lose -> latch, whatever happened before")

    def test_a_cold_decision_is_not_a_sample(self):
        o = drive(GATED, "lose(100)")                     # no service rate measured yet: every decision is a cold fetch
        self.assertEqual(o["stats"]["wait_cold_fetch"], 100); self.assertEqual(o["stats"]["admit_gate_shadow"], 0); self.assertFalse(o["latched"])

    def test_the_latch_is_one_way_and_the_footprint_is_recorded(self):
        o = drive(GATED, "rate(); lose(30); win(400); out['a'] = G._admits('q')")
        self.assertTrue(o["latched"], "reads winning AFTER the latch is admission's own doing; re-opening would oscillate")
        self.assertFalse(o["a"])
        self.assertEqual(o["stats"]["admit_gate_shadow_after"], 400); self.assertEqual(o["stats"]["admit_gate_lose_after"], 0)
        self.assertEqual(o["stats"]["admit_gate_shadow"], 30, "pre-latch samples stop at the latch")

    def test_without_the_wait_rule_the_gate_is_inert_and_never_latches(self):
        env = {"RLKV_LMCACHE_GATE_BYTES": "1000000000000", "RLKV_LMCACHE_ADMIT_MIN_TOUCH": "2", "RLKV_LMCACHE_ADMIT_GATED": "1",
               "RLKV_LMCACHE_GATE_STATS_PERIOD_S": "0"}
        o = drive(env, "out['mode'] = G.MODE; out['a'] = [G._admits('x'), G._admits('y')]")
        self.assertNotEqual(o["mode"], "wait"); self.assertEqual(o["a"], [True, True]); self.assertFalse(o["latched"])


class Preflight(unittest.TestCase):
    def test_a_gated_arm_proves_the_whole_sequence(self):
        hdr, st = tp.lmcache_probe(GATED)
        self.assertTrue(hdr.get("admit_gated"))
        for k in ("wait_decisions", "wait_defer", "wait_fetch", "admit_gate_shadow", "admit_gate_passthrough", "admit_declined", "admit_stored"):
            self.assertGreater(st.get(k, 0), 0, k)
        self.assertEqual(st.get("admit_gate_latched"), 1)

    def test_an_ungated_arm_carries_none_of_it(self):
        _, st = tp.lmcache_probe(dict(WAIT, RLKV_LMCACHE_ADMIT_MIN_TOUCH="2"))
        self.assertEqual(st.get("admit_gate_shadow", 0), 0); self.assertEqual(st.get("admit_gate_latched", 0), 0)
        self.assertGreater(st.get("admit_declined", 0), 0)


G_ = "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE (LocalDiskBackend.remove swallows a missing file)\n"
HIT = "".join("(EngineCore pid=1) LMCache INFO: Reqid: cmpl-%d, Total tokens 6770, Inference Engine computed tokens: 0, LMCache hit tokens: 6000, need to load: 6000\n" % i for i in range(300))
BAN = ("RLKV: LMCACHE CONGESTION GATE ACTIVE (cap 268 MB)\nRLKV: LMCACHE WAIT RULE ACTIVE (decline ...)\n"
       "RLKV: LMCACHE STORE ADMISSION ACTIVE (T54 ...)\nRLKV: LMCACHE GATED ADMISSION ACTIVE (T102 ...)\n")


def stats(**kv):
    base = dict(gate_calls=500, wait_decisions=400, wait_defer=0, wait_fetch=400, wait_svc_mbps=1400, admit_offers=900,
                admit_declined=0, admit_stored=900, admit_gate_shadow=380, admit_gate_lose=0, admit_gate_latched=0,
                admit_gate_latched_at=0, admit_gate_shadow_after=0, admit_gate_lose_after=0)
    base.update(kv)
    return "RLKV-LMCACHE gate stats: " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"


class EffectGate(unittest.TestCase):
    def test_an_open_gate_on_qwen_is_the_treatment_acting(self):
        v, lines = effect_gate.judge("lm_g1q_gated", G_ + BAN + HIT + stats(), 300, lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertIn("gate OPEN", "\n".join(lines))

    def test_a_gate_that_never_samples_is_plain_disk_under_a_treatments_name(self):
        v, lines = effect_gate.judge("lm_g1q_gated", G_ + BAN + HIT + stats(admit_gate_shadow=0), 300, lmcache=True)
        self.assertEqual(v, "FAIL"); self.assertIn("admit_gate_shadow=0", "\n".join(lines))

    def test_a_latch_with_no_declines_fails(self):
        latched = stats(admit_gate_latched=1, admit_gate_latched_at=41, admit_gate_lose=30, wait_defer=300, wait_fetch=100, admit_declined=0)
        self.assertEqual(effect_gate.judge("lm_g1l_gated", G_ + BAN + HIT + latched, 600, lmcache=True)[0], "FAIL")
        ok = stats(admit_gate_latched=1, admit_gate_latched_at=41, admit_gate_lose=30, wait_defer=300, wait_fetch=100, admit_declined=500,
                   admit_gate_shadow_after=200, admit_gate_lose_after=4)
        v, lines = effect_gate.judge("lm_g1l_gated", G_ + BAN + HIT + ok, 600, lmcache=True)
        self.assertEqual(v, "PASS", "\n".join(lines)); self.assertIn("LATCHED at priced hit 41", "\n".join(lines))

    def test_the_inert_banner_fails_the_arm(self):
        inert = G_ + "RLKV: LMCACHE CONGESTION GATE ACTIVE (cap 1e6 MB)\nRLKV: LMCACHE GATED ADMISSION INERT (needs ...)\n" + HIT + stats()
        self.assertEqual(effect_gate.judge("lm_x", inert, 300, lmcache=True)[0], "FAIL")

    def test_ungated_lmcache_arms_are_untouched(self):
        plain = G_ + "RLKV: LMCACHE CONGESTION GATE ACTIVE (cap 268 MB)\nRLKV: LMCACHE WAIT RULE ACTIVE (decline ...)\n" + HIT + stats()
        self.assertEqual(effect_gate.judge("lm_q1_disk_wait", plain, 300, lmcache=True)[0], "PASS")


PY = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
REAL = r'''
import json, os, sys, threading
sys.path.insert(0, os.path.join(os.getcwd(), "lmcache_hook"))
os.environ["RLKV_LMCACHE_GATE_BYTES"] = str(256 * 1024 ** 2); os.environ["RLKV_LMCACHE_GATE_MODE"] = "wait"
os.environ["RLKV_LMCACHE_PREFILL_US_PER_TOKEN"] = "300"; os.environ["RLKV_LMCACHE_GATE_STATS_PERIOD_S"] = "0"
os.environ["RLKV_LMCACHE_ADMIT_MIN_TOUCH"] = "2"; os.environ["RLKV_LMCACHE_ADMIT_GATED"] = "1"
import shutil, tempfile                                # T102b: the latch is published for peer ranks -- never into /dev/shm from a test
_latch_dir = os.environ["RLKV_LMCACHE_ADMIT_GATE_LATCH_DIR"] = tempfile.mkdtemp(prefix="rlkv_gate_smoke_")
import logging; logging.disable(logging.CRITICAL)
from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend
stored = []
class MO:
    tensor = 1
    def get_physical_size(self): return 64 * 1024 ** 2
    def ref_count_up(self): pass
LocalDiskBackend.submit_put_task = lambda self, key, mo, on_complete_callback=None: stored.append(key)
import rlkv_lmcache_gate as g
assert g.install(), "install() returned False"
class Meta:
    def __init__(self, size): self.size = size; self.pinned = 0
    def pin(self): self.pinned += 1
    def unpin(self): self.pinned -= 1
b = object.__new__(LocalDiskBackend); b.dict = {}; b.disk_lock = threading.Lock(); b.keys_in_request = []
keys = [f"k{i}" for i in range(24)]
for k in keys: b.dict[k] = Meta(64 * 1024 ** 2)
out = {}
LocalDiskBackend.submit_put_task(b, "a", MO()); LocalDiskBackend.submit_put_task(b, "b", MO())
out["open_stored"] = list(stored)
with g._lock: g._svc_bps = 400e6                     # 1.5 GB at 400 MB/s against a 1.84 s recompute: every priced hit loses
for _ in range(30):
    b.batched_contains(keys, pin=True)               # the REAL sync lookup path -> our wrapper -> the wait rule -> the gate
out["latched"] = g._gate_latched; out["latched_at"] = g.stats["admit_gate_latched_at"]
LocalDiskBackend.submit_put_task(b, "c", MO()); LocalDiskBackend.submit_put_task(b, "c", MO()); LocalDiskBackend.submit_put_task(b, "a", MO())
out["after_latch_stored"] = list(stored)[2:]
out["declined"] = g.stats["admit_declined"]; out["passthrough"] = g.stats["admit_gate_passthrough"]
out["published"] = os.listdir(_latch_dir); shutil.rmtree(_latch_dir, ignore_errors=True)
print(json.dumps(out))
'''


@unittest.skipUnless(os.path.exists(PY), "LMCache venv not present")
class OnTheRealClass(unittest.TestCase):
    def test_the_store_path_is_open_then_latched_by_the_real_lookup_path(self):
        r = subprocess.run([PY, "-c", REAL], cwd=REPO, capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        out = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(out["open_stored"], ["a", "b"], "while the gate is open every offer reaches LMCache's own submit")
        self.assertTrue(out["latched"]); self.assertEqual(out["latched_at"], 30)
        self.assertEqual(len(out["published"]), 1, "T102b: the latch reached on the real lookup path is published for peer ranks")
        self.assertTrue(out["published"][0].startswith("rlkv_admit_gate."))
        self.assertEqual(out["after_latch_stored"], ["c", "a"], "first offer of c declined, second stored; a (seen before the latch) stored at once")
        self.assertEqual(out["declined"], 1); self.assertEqual(out["passthrough"], 2)


if __name__ == "__main__":
    unittest.main()
