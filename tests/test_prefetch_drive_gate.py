"""T224 (11-04) -- E, the drive gate in lmcache_hook/rlkv_prefetch.py.

Pinned here, and why:
  * off by default: RLKV_PREFETCH_DRIVE_MS unset leaves every arm before T224 unchanged (nothing looked at, nothing refused);
  * a preload is refused BEFORE the fit while decision 1's measured drive wait W_S exceeds the limit (pf_skip_drive), and starts again
    once W_S is back under it -- the state is read at each lookup, nothing is held;
  * a preload queued before the drive got busy and not started yet is dropped at dequeue (pf_drop_drive), unpinned, its pending
    entry removed -- the outcome gate cannot recall preloads it already let through;
  * the banner appears only under its variable, on the real classes.
Why (T220, P, Llama-3 on a shared host at up to 16): the outcome gate kept letting preloads through at the start of each writer phase
(+1.52 s a request against decision 1 while the job wrote); decision 1's W_S rose from 20-200 ms to over 1,000 ms within 3-5 requests
of the writer starting, in both rule arms.
"""
import os
import sys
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
        for k in ("pf_drive_checks", "pf_skip_drive", "pf_drop_drive"):
            P.stats[k] = 0
        P.stats["pf_drive_ws_ms"] = -1


class Defaults(unittest.TestCase):
    def test_off_by_default_and_the_counters_exist(self):
        self.assertEqual(P.DRIVE_MS, 0.0)
        for k in ("pf_drive_on", "pf_drive_checks", "pf_skip_drive", "pf_drop_drive", "pf_drive_ws_ms"):
            self.assertIn(k, P.stats)
        self.assertEqual(P.stats["pf_drive_on"], 0)


class ThePurePart(unittest.TestCase):
    def test_closed_only_above_the_limit(self):
        self.assertFalse(P.drive_closed(0.2, 500)); self.assertFalse(P.drive_closed(0.5, 500))
        self.assertTrue(P.drive_closed(0.501, 500)); self.assertTrue(P.drive_closed(1.8, 500))
        self.assertFalse(P.drive_closed(1.8, 0)); self.assertFalse(P.drive_closed(None, 500))   # off, or no measurement yet


class TheCheckBeforeTheFit(unittest.TestCase):
    def setUp(self):
        T.reset(); F._clear_rates(); _clear()
        self.saved = (P.LEVERS, P.RATE_MODE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS)
        P.LEVERS, P.RATE_MODE, P.WHOLE, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS = True, "full", True, 0.0, False, 500.0
        for _ in range(P.REAL_MIN):
            P.note_full(100 * MB, 1.0)
        self.ws = [0.05]
        P._drive_state = lambda: (2000 * MB, self.ws[0])

    def tearDown(self):
        P.LEVERS, P.RATE_MODE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS = self.saved

    def _offer(self, rid):
        eng, cpu, disk, keys = T.world(n=4, size=100 * MB)
        lid = P.make_lid(rid, 10.0)                                              # the whole hit fits: the fit alone would start it
        eng.lookup_pins[lid] = {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}
        return P.after_prefetch_lookup(eng, lid, None), eng, lid

    def test_open_while_the_drive_is_quiet(self):
        n, eng, lid = self._offer("cmpl-1")
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_skip_drive"], 0); self.assertEqual(P.stats["pf_drive_checks"], 1)
        self.assertEqual(P.stats["pf_drive_ws_ms"], 50); self.assertEqual(P.stats["pf_fit_checked"], 1)

    def test_closed_while_the_drive_waits_refuses_before_the_fit(self):
        self.ws[0] = 1.8
        n, eng, lid = self._offer("cmpl-2")
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_skip_drive"], 1); self.assertIn(lid, eng.unpinned)
        self.assertNotIn("cmpl-2", P._pending); self.assertEqual(P.stats["pf_drive_ws_ms"], 1800)
        self.assertEqual(P.stats["pf_fit_checked"], 0, "refused before the fit: not weighed")

    def test_open_again_once_the_wait_falls(self):
        self.ws[0] = 1.8; self._offer("cmpl-3")
        self.ws[0] = 0.15
        n, eng, lid = self._offer("cmpl-4")
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_skip_drive"], 1)

    def test_off_ignores_the_drive(self):
        self.ws[0] = 0.6                                                         # above the limit, inside the fit (8 s budget, 4 s of reads)
        n, eng, lid = self._offer("cmpl-5")
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_skip_drive"], 1)    # on: the gate refuses it
        P.DRIVE_MS = 0.0
        n, eng, lid = self._offer("cmpl-5b")
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_skip_drive"], 1); self.assertEqual(P.stats["pf_drive_checks"], 1)   # off: the fit starts it

    def test_a_queued_preload_is_dropped_at_dequeue_once_the_drive_waits(self):
        n, eng, lid = self._offer("cmpl-6")
        self.assertEqual(n, 4)
        item = P._pq.get_nowait()
        self.ws[0] = 1.8                                                         # the writer starts before the promoter dequeues it
        got = P.serve_one(item)
        self.assertEqual(got, []); self.assertEqual(P.stats["pf_drop_drive"], 1); self.assertIn(lid, eng.unpinned)
        self.assertNotIn("cmpl-6", P._pending); self.assertEqual(P.stats["pf_backlog_bytes"], 0)

    def test_the_check_comes_before_the_fit_and_before_the_plain_path(self):
        src = open(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py")).read()
        body = src.split("def after_prefetch_lookup", 1)[1]
        self.assertLess(body.index('stats["pf_skip_drive"] += 1'), body.index("if not LEVERS:"))
        self.assertLess(body.index('stats["pf_skip_drive"] += 1'), body.index("r_s, w_s = _drive_state()"))
        one = src.split("def serve_one", 1)[1]
        self.assertLess(one.index('stats["pf_drop_drive"] += 1'), one.index("r_s, w_s = _drive_state()"))


BANNER_CODE = """
import sys
sys.path.insert(0, %r)
import rlkv_prefetch as P
P.install_prefetch()
print("on", P.stats["pf_drive_on"], "limit", P.DRIVE_MS)
""" % os.path.join(REPO, "lmcache_hook")


@unittest.skipUnless(T.HAVE_LM, "no lmcache venv")
class TheBannerOnTheRealClasses(unittest.TestCase):
    BASE = {"RLKV_SCHED_RULE": "1", "RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_LEVERS": "1", "RLKV_PREFETCH_RATE": "full",
            "RLKV_PREFETCH_WHOLE": "1", "RLKV_PREFETCH_OUTCOME": "0.8"}

    def test_the_banner_under_its_variable(self):
        r = T._run_lm(BANNER_CODE, dict(self.BASE, RLKV_PREFETCH_DRIVE_MS="500"))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("RLKV: PREFETCH DRIVE GATE ACTIVE limit_ms=500", r.stdout); self.assertIn("on 1 limit 500.0", r.stdout)

    def test_without_the_variable_no_banner(self):
        r = T._run_lm(BANNER_CODE, dict(self.BASE))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertNotIn("DRIVE GATE", r.stdout); self.assertIn("on 0 limit 0.0", r.stdout)
        self.assertIn("RLKV: PREFETCH OUTCOME GATE ACTIVE", r.stdout)


if __name__ == "__main__":
    unittest.main()
