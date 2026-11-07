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


class E2(unittest.TestCase):
    """E2 (T233, 11-07): the recent-N wait, the in-flight cap, the abandon at a batch boundary; all off by default."""

    def test_off_by_default_and_the_counters_exist(self):
        self.assertEqual((P.DRIVE_RECENT_N, P.ABANDON, P.INFLIGHT_MB), (0, False, 0.0))
        for k in ("pf_drive_v2", "pf_drive_recent_n", "pf_abandon_drive", "pf_abandon_keys", "pf_skip_inflight"):
            self.assertIn(k, P.stats)
        self.assertEqual(P.stats["pf_drive_v2"], 0)

    def test_the_recent_wait_re_opens_while_the_ema_is_still_high(self):
        import rlkv_lmcache_gate as G
        saved = list(G._fin_wait_recent); G._fin_wait_recent.clear()
        try:
            for w in (2.0, 1.8, 1.9, 0.05, 0.03):
                G._fin_wait_recent.append(w)
            self.assertEqual(G.fin_wait_recent(2), 0.05); self.assertEqual(G.fin_wait_recent(5), 2.0); self.assertEqual(G.fin_wait_recent(1), 0.03)
            self.assertFalse(P.drive_closed(G.fin_wait_recent(2), 500)); self.assertTrue(P.drive_closed(G.fin_wait_recent(5), 500))
            G._fin_wait_recent.clear(); self.assertEqual(G.fin_wait_recent(3), 0.0)
        finally:
            G._fin_wait_recent.clear(); G._fin_wait_recent.extend(saved)

    def test_the_inflight_cap(self):
        self.assertFalse(P.inflight_closed(10 * MB, 0)); self.assertFalse(P.inflight_closed(512 * MB, 512)); self.assertTrue(P.inflight_closed(513 * MB, 512))

    def test_the_cap_refuses_before_the_fit(self):
        T.reset(); F._clear_rates(); _clear()
        saved = (P.LEVERS, P.RATE_MODE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.INFLIGHT_MB, P._inflight_alloc[0])
        try:
            P.LEVERS, P.RATE_MODE, P.WHOLE, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.INFLIGHT_MB = True, "full", True, 0.0, False, 500.0, 256.0
            for _ in range(P.REAL_MIN):
                P.note_full(100 * MB, 1.0)
            P._drive_state = lambda: (2000 * MB, 0.05)
            eng, cpu, disk, keys = T.world(n=4, size=100 * MB)
            with P._lock:
                P._inflight_alloc[0] = 300 * MB                                  # promoters already hold more than the cap
            lid = P.make_lid("cmpl-e2", 10.0); eng.lookup_pins[lid] = {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}
            self.assertEqual(P.after_prefetch_lookup(eng, lid, None), 0); self.assertEqual(P.stats["pf_skip_inflight"], 1)
            self.assertIn(lid, eng.unpinned); self.assertEqual(P.stats["pf_fit_checked"], 0)
            with P._lock:
                P._inflight_alloc[0] = 100 * MB                                  # under the cap: the fit decides as before
            lid = P.make_lid("cmpl-e2b", 10.0); eng.lookup_pins[lid] = {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}
            self.assertEqual(P.after_prefetch_lookup(eng, lid, None), 4); self.assertEqual(P.stats["pf_skip_inflight"], 1)
        finally:
            P.LEVERS, P.RATE_MODE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.INFLIGHT_MB, P._inflight_alloc[0] = saved

    def test_a_promotion_in_flight_stops_at_the_batch_once_the_gate_closes(self):
        T.reset(); _clear()
        saved = (P.ABANDON, P.DRIVE_MS, P._drive_wait_s, P.READ_BATCH)
        try:
            P.ABANDON, P.DRIVE_MS, P.READ_BATCH = True, 500.0, 2
            ws = [0.05]; P._drive_wait_s = lambda: ws[0]
            eng, cpu, disk, keys = T.world(n=6, size=10 * MB)
            with P._lock:
                P._pending["r-ab"] = {"state": "loading", "keys": [], "bytes": 0, "t": time.time()}
            objs = [cpu.allocate(10 * MB, None, None, busy_loop=False) for _ in keys]
            reads = []
            disk._load_chunk_into_memory = lambda k, p, o: reads.append(k) or o
            closed_after = [2]                                                    # the writer starts after the first batch

            def wait_s():
                return 1.8 if len(reads) >= closed_after[0] else 0.05
            P._drive_wait_s = wait_s
            out = P.read_batches(disk, "r-ab", list(keys), [f"/t/{k}" for k in keys], objs, [10 * MB] * 6, batch=2, stop=False)
            self.assertEqual(len(out), 2, "the first batch was read, the rest abandoned"); self.assertEqual(reads, list(keys)[:2])
            self.assertEqual(P.stats["pf_abandon_drive"], 1); self.assertEqual(P.stats["pf_abandon_keys"], 4)
            P.ABANDON = False; reads.clear(); P.stats["pf_abandon_drive"] = 0
            out = P.read_batches(disk, "r-ab", list(keys), [f"/t/{k}" for k in keys], objs, [10 * MB] * 6, batch=2, stop=False)
            self.assertEqual(len(out), 6, "off: every batch read whatever the drive does"); self.assertEqual(P.stats["pf_abandon_drive"], 0)
        finally:
            P.ABANDON, P.DRIVE_MS, P._drive_wait_s, P.READ_BATCH = saved
            with P._lock:
                P._pending.pop("r-ab", None)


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

    def test_the_v2_banner_under_its_variables(self):
        r = T._run_lm(BANNER_CODE, dict(self.BASE, RLKV_PREFETCH_DRIVE_MS="500", RLKV_PREFETCH_DRIVE_RECENT_N="3", RLKV_PREFETCH_ABANDON="1", RLKV_PREFETCH_INFLIGHT_MB="512"))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("RLKV: PREFETCH DRIVE GATE ACTIVE limit_ms=500", r.stdout); self.assertIn("RLKV: PREFETCH DRIVE GATE v2 ACTIVE recent_n=3 abandon=1 inflight_mb=512", r.stdout)

    def test_without_the_variable_no_banner(self):
        r = T._run_lm(BANNER_CODE, dict(self.BASE))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertNotIn("DRIVE GATE", r.stdout); self.assertIn("on 0 limit 0.0", r.stdout)   # neither E nor E2
        self.assertIn("RLKV: PREFETCH OUTCOME GATE ACTIVE", r.stdout)


if __name__ == "__main__":
    unittest.main()
