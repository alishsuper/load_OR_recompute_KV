"""T193 (10-24) -- the outcome gate in lmcache_hook/rlkv_prefetch.py.

Pinned here, and why:
  * off by default: RLKV_PREFETCH_OUTCOME unset leaves every arm before T193 unchanged (nothing recorded, nothing refused);
  * at each admission the worker records whether the request's STARTED preload was done ("done") or not ("queued" / "loading");
    a preload that was never started (refused by the fit, or never sent) records nothing -- T187's resident share counted those, and
    hits already in the CPU tier, which is why it could not say whether started preloads finish;
  * while at least window / 2 outcomes are recorded and fewer than the target were done, a preload the fit would start is refused
    (pf_skip_outcome), unless the request id is an exploration slot (one in OUTCOME_EXPLORE by a stable hash: every rank agrees,
    whatever PYTHONHASHSEED), which is started and keeps the measurement alive (pf_outcome_explore);
  * the banner appears only under its variable, on the real classes.
"""
import os
import subprocess
import sys
import time
import unittest
from collections import deque

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "lmcache_hook")); sys.path.insert(0, os.path.join(REPO, "tests"))
import test_rlkv_prefetch as T  # noqa: E402
import test_prefetch_full_rate as F  # noqa: E402

P = T.P
MB = T.MB


def _clear_outcomes():
    with P._lock:
        P._outcomes.clear()
        for k in ("pf_outcome_done", "pf_outcome_late", "pf_skip_outcome", "pf_outcome_explore"):
            P.stats[k] = 0
        P.stats["pf_outcome_pct"] = -1


class Defaults(unittest.TestCase):
    def test_off_by_default_and_the_counters_exist(self):
        self.assertEqual((P.OUTCOME, P.OUTCOME_N, P.OUTCOME_EXPLORE), (0.0, 20, 8))
        for k in ("pf_outcome_on", "pf_outcome_done", "pf_outcome_late", "pf_outcome_pct", "pf_skip_outcome", "pf_outcome_explore"):
            self.assertIn(k, P.stats)
        self.assertEqual(P.stats["pf_outcome_on"], 0)


class ThePureParts(unittest.TestCase):
    def test_the_share_and_when_the_gate_closes(self):
        self.assertIsNone(P.outcome_share(deque()))
        self.assertAlmostEqual(P.outcome_share(deque([1, 0, 0, 1])), 0.5)
        d = deque([1, 0, 0, 1, 0, 0, 0, 1, 0, 0], maxlen=20)                     # ten recorded, three done: T187's Llama-2 kind
        self.assertTrue(P.outcome_closed(d, 0.8, 20)); self.assertFalse(P.outcome_closed(d, 0.2, 20))
        self.assertFalse(P.outcome_closed(deque([0, 0, 0]), 0.8, 20))            # fewer than window / 2: not judged yet
        self.assertFalse(P.outcome_closed(d, 0.0, 20))                           # off
        self.assertFalse(P.outcome_closed(deque([1] * 19 + [0]), 0.8, 20))       # Llama-3's kind: 0.95 done, open

    def test_the_exploration_slot_is_stable_and_about_one_in_eight(self):
        ids = ["cmpl-%d" % i for i in range(4000)]
        share = sum(P.explore_slot(i, 8) for i in ids) / len(ids)
        self.assertGreater(share, 0.09); self.assertLess(share, 0.16)
        self.assertTrue(all(P.explore_slot(i, 1) for i in ids[:10]))
        code = ("import sys; sys.path.insert(0, %r); import rlkv_prefetch as P; "
                "print(''.join('1' if P.explore_slot('cmpl-%%d' %% i, 8) else '0' for i in range(64)))") % os.path.join(REPO, "lmcache_hook")
        outs = {subprocess.run([sys.executable, "-c", code], env=dict(os.environ, PYTHONHASHSEED=s), capture_output=True, text=True,
                               timeout=60).stdout.strip() for s in ("0", "1", "12345")}
        self.assertEqual(len(outs), 1, "the slot must not depend on Python's salted hash: ranks would disagree")


class TheAdmissionRecordsStartedPreloadsOnly(unittest.TestCase):
    def setUp(self):
        T.reset(); _clear_outcomes()
        self.saved = P.OUTCOME
        P.OUTCOME = 0.8

    def tearDown(self):
        P.OUTCOME = self.saved

    def test_queued_or_loading_is_late_done_is_done_absent_is_nothing(self):
        eng, cpu, disk, keys = T.world()
        with P._lock:
            P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
            P._pending["r2"] = {"state": "loading", "keys": [], "bytes": 0, "t": time.time()}
            P._pending["r3"] = {"state": "done", "keys": [], "bytes": 0, "t": time.time()}
        self.assertEqual(P.before_admission(eng, "r1"), 0); self.assertEqual(P._pending["r1"]["state"], "admitted")
        self.assertEqual(P.before_admission(eng, "r2"), 0)
        self.assertEqual(P.before_admission(eng, "r3"), 0); self.assertNotIn("r3", P._pending)
        self.assertEqual(P.before_admission(eng, "r9"), 0)                       # never started: records nothing
        self.assertEqual((P.stats["pf_outcome_done"], P.stats["pf_outcome_late"]), (1, 2))
        self.assertEqual(list(P._outcomes), [0, 0, 1]); self.assertEqual(P.stats["pf_outcome_pct"], 33)

    def test_off_records_nothing(self):
        P.OUTCOME = 0.0
        eng, cpu, disk, keys = T.world()
        with P._lock:
            P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        P.before_admission(eng, "r1")
        self.assertEqual(len(P._outcomes), 0); self.assertEqual(P.stats["pf_outcome_late"], 0)


class TheGateAtTheFit(unittest.TestCase):
    def setUp(self):
        T.reset(); F._clear_rates(); _clear_outcomes()
        self.saved = (P.LEVERS, P.RATE_MODE, P.WHOLE, P._drive_state, P.OUTCOME)
        P.LEVERS, P.RATE_MODE, P.WHOLE, P.OUTCOME = True, "full", True, 0.8
        for _ in range(P.REAL_MIN):
            P.note_full(100 * MB, 1.0)
        P._drive_state = lambda: (2000 * MB, 0.0)

    def tearDown(self):
        P.LEVERS, P.RATE_MODE, P.WHOLE, P._drive_state, P.OUTCOME = self.saved

    def _offer(self, rid):
        eng, cpu, disk, keys = T.world(n=4, size=100 * MB)
        lid = P.make_lid(rid, 10.0)                                              # the whole hit fits: the fit alone would start it
        eng.lookup_pins[lid] = {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}
        return P.after_prefetch_lookup(eng, lid, None), eng, lid

    def test_open_while_preloads_finish(self):
        for _ in range(12):
            P.note_outcome(True)
        n, eng, lid = self._offer("cmpl-1")
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_skip_outcome"], 0)

    def test_closed_after_late_preloads_refuses_but_explores(self):
        for _ in range(12):
            P.note_outcome(False)
        slot = next(r for r in ("cmpl-%d" % i for i in range(200)) if P.explore_slot(r, P.OUTCOME_EXPLORE))
        other = next(r for r in ("cmpl-%d" % i for i in range(200)) if not P.explore_slot(r, P.OUTCOME_EXPLORE))
        n, eng, lid = self._offer(other)
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_skip_outcome"], 1); self.assertIn(lid, eng.unpinned)
        self.assertNotIn(other, P._pending)
        n, eng, lid = self._offer(slot)
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_outcome_explore"], 1); self.assertIn(slot, P._pending)

    def test_not_judged_before_half_a_window(self):
        for _ in range(P.OUTCOME_N // 2 - 1):
            P.note_outcome(False)
        n, eng, lid = self._offer("cmpl-3")
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_skip_outcome"], 0)

    def test_the_gate_comes_after_the_fit_and_the_whole_hit(self):
        src = open(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py")).read()
        body = src.split("def after_prefetch_lookup", 1)[1]
        self.assertLess(body.index('stats["pf_skip_partial"] += 1'), body.index('stats["pf_skip_outcome"] += 1'))


@unittest.skipUnless(T.HAVE_LM, "no lmcache venv")
class TheBannerOnTheRealClasses(unittest.TestCase):
    BASE = {"RLKV_SCHED_RULE": "1", "RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_LEVERS": "1", "RLKV_PREFETCH_RATE": "full",
            "RLKV_PREFETCH_WHOLE": "1"}

    def test_the_banner_only_under_its_variable(self):
        r = T._run_lm(F.BANNER_CODE, dict(self.BASE, RLKV_PREFETCH_OUTCOME="0.8"))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("RLKV: PREFETCH OUTCOME GATE ACTIVE target=0.80 window=20 explore=1/8", r.stdout)
        r = T._run_lm(F.BANNER_CODE, dict(self.BASE))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertNotIn("OUTCOME GATE", r.stdout); self.assertIn("RLKV: PREFETCH WHOLE HIT ACTIVE", r.stdout)


if __name__ == "__main__":
    unittest.main()
