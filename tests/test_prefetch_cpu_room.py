"""T212 (11-01) -- the CPU tier's room in lmcache_hook/rlkv_prefetch.py.

Pinned here, and why:
  * off by default: RLKV_PREFETCH_CPU_ROOM unset leaves every arm before T212 unchanged (nothing counted, nothing refused);
  * the worker counts the CPU tier's store path waiting for room where LMCache counts its failed evictions (the stats monitor's
    update_local_cpu_evict_failed_count, the call made exactly when its allocate finds nothing to evict); a count from one of OUR
    promoter threads is not a stall (their no-room is pf_no_room, by design: they never busy-loop);
  * a preload is refused BEFORE the fit while a wait happened within the last CPU_ROOM_HOLD_S seconds (pf_skip_cpu_room), and
    starts again once the hold has passed -- the pins released at admission are what gives the stores their room back;
  * the banner appears only under its variable, on the real classes, and the wrap counts a real stats-monitor call there.
Why (T211, Llama-2 at up to 16 offered): the gated arm's store path waited 500 times, every request waited 2-3 s longer in the queue
and the loaded hits' own service did not change; the rule-alone arm 0 waits; every Llama-3 gated arm 0 waits.
"""
import os
import sys
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "lmcache_hook")); sys.path.insert(0, os.path.join(REPO, "tests"))
import test_rlkv_prefetch as T  # noqa: E402
import test_prefetch_full_rate as F  # noqa: E402

P = T.P
MB = T.MB


def _clear():
    with P._lock:
        P._cpu_stall["last"] = None
        for k in ("pf_cpu_stalls", "pf_cpu_stall_ts", "pf_skip_cpu_room"):
            P.stats[k] = 0


class Defaults(unittest.TestCase):
    def test_off_by_default_and_the_counters_exist(self):
        self.assertFalse(P.CPU_ROOM); self.assertEqual(P.CPU_ROOM_HOLD_S, 30.0)
        for k in ("pf_cpu_room_on", "pf_cpu_stalls", "pf_cpu_stall_ts", "pf_skip_cpu_room"):
            self.assertIn(k, P.stats)
        self.assertEqual(P.stats["pf_cpu_room_on"], 0)
        self.assertIsNone(P._cpu_stall["last"])


class ThePureParts(unittest.TestCase):
    def setUp(self):
        _clear()

    def test_closed_only_within_the_hold(self):
        now = 1_000_000.0
        self.assertFalse(P.cpu_room_closed(None, now, 30))                     # never waited
        self.assertTrue(P.cpu_room_closed(now - 10, now, 30))
        self.assertTrue(P.cpu_room_closed(now - 29.9, now, 30))
        self.assertFalse(P.cpu_room_closed(now - 30, now, 30))
        self.assertFalse(P.cpu_room_closed(now - 10, now, 0))                  # a zero hold never closes

    def test_a_wait_is_recorded_with_its_time(self):
        P.note_cpu_stall(1_000_000.0); P.note_cpu_stall(1_000_007.0)
        self.assertEqual(P.stats["pf_cpu_stalls"], 2); self.assertEqual(P.stats["pf_cpu_stall_ts"], 1_000_007)
        self.assertEqual(P._cpu_stall["last"], 1_000_007.0)


class TheCheckBeforeTheFit(unittest.TestCase):
    def setUp(self):
        T.reset(); F._clear_rates(); _clear()
        self.saved = (P.LEVERS, P.RATE_MODE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM)
        P.LEVERS, P.RATE_MODE, P.WHOLE, P.OUTCOME, P.CPU_ROOM = True, "full", True, 0.0, True
        for _ in range(P.REAL_MIN):
            P.note_full(100 * MB, 1.0)
        P._drive_state = lambda: (2000 * MB, 0.0)

    def tearDown(self):
        P.LEVERS, P.RATE_MODE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM = self.saved

    def _offer(self, rid):
        eng, cpu, disk, keys = T.world(n=4, size=100 * MB)
        lid = P.make_lid(rid, 10.0)                                              # the whole hit fits: the fit alone would start it
        eng.lookup_pins[lid] = {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}
        return P.after_prefetch_lookup(eng, lid, None), eng, lid

    def test_open_while_the_store_path_has_not_waited(self):
        n, eng, lid = self._offer("cmpl-1")
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_skip_cpu_room"], 0); self.assertEqual(P.stats["pf_fit_checked"], 1)

    def test_closed_after_a_recent_wait_refuses_before_the_fit(self):
        P.note_cpu_stall()
        n, eng, lid = self._offer("cmpl-2")
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_skip_cpu_room"], 1); self.assertIn(lid, eng.unpinned)
        self.assertNotIn("cmpl-2", P._pending)
        self.assertEqual(P.stats["pf_fit_checked"], 0, "refused before the fit: not weighed")

    def test_open_again_once_the_hold_has_passed(self):
        P.note_cpu_stall(time.time() - P.CPU_ROOM_HOLD_S - 1)
        n, eng, lid = self._offer("cmpl-3")
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_skip_cpu_room"], 0)

    def test_off_ignores_waits(self):
        P.CPU_ROOM = False
        P.note_cpu_stall()
        n, eng, lid = self._offer("cmpl-4")
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_skip_cpu_room"], 0)

    def test_the_check_comes_before_the_fit_and_before_the_plain_path(self):
        src = open(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py")).read()
        body = src.split("def after_prefetch_lookup", 1)[1]
        self.assertLess(body.index('stats["pf_skip_cpu_room"] += 1'), body.index("if not LEVERS:"))
        self.assertLess(body.index('stats["pf_skip_cpu_room"] += 1'), body.index("r_s, w_s = _drive_state()"))


WRAP_CODE = """
import sys, threading
sys.path.insert(0, %r)
import rlkv_prefetch as P
P.install_prefetch()
from lmcache.observability import LMCStatsMonitor
m = LMCStatsMonitor.GetOrCreate()
print("wrapped", bool(LMCStatsMonitor.__dict__.get("_rlkv_cpu_room", False)))
m.update_local_cpu_evict_failed_count(1)                                   # LMCache's store path: nothing to evict, waiting
t = threading.Thread(target=lambda: m.update_local_cpu_evict_failed_count(1), name="rlkv-prefetch-promote-0"); t.start(); t.join()
print("stalls", P.stats["pf_cpu_stalls"], "skips", P.stats["pf_skip_cpu_room"], "last", P._cpu_stall["last"] is not None)
""" % os.path.join(REPO, "lmcache_hook")


@unittest.skipUnless(T.HAVE_LM, "no lmcache venv")
class TheWrapAndTheBannerOnTheRealClasses(unittest.TestCase):
    BASE = {"RLKV_SCHED_RULE": "1", "RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_LEVERS": "1", "RLKV_PREFETCH_RATE": "full",
            "RLKV_PREFETCH_WHOLE": "1", "RLKV_PREFETCH_OUTCOME": "0.8"}

    def test_the_wrap_counts_lmcaches_waits_and_not_our_promoters(self):
        r = T._run_lm(WRAP_CODE, dict(self.BASE, RLKV_PREFETCH_CPU_ROOM="1"))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("RLKV: PREFETCH CPU ROOM ACTIVE hold_s=30", r.stdout)
        self.assertIn("wrapped True", r.stdout); self.assertIn("stalls 1 skips 0 last True", r.stdout)

    def test_without_the_variable_nothing_is_wrapped_or_printed(self):
        r = T._run_lm(WRAP_CODE, dict(self.BASE))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertNotIn("CPU ROOM", r.stdout); self.assertIn("wrapped False", r.stdout); self.assertIn("stalls 0 skips 0 last False", r.stdout)
        self.assertIn("RLKV: PREFETCH OUTCOME GATE ACTIVE", r.stdout)


if __name__ == "__main__":
    unittest.main()
