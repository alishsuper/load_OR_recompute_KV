"""T187 (10-23) -- the full promotion rate and the whole-hit fit in lmcache_hook/rlkv_prefetch.py.

Pinned here, and why:
  * off by default: RLKV_PREFETCH_RATE unset or "read" or "realized" and RLKV_PREFETCH_WHOLE unset leave every arm before T187 unchanged;
  * with "full" the fit is priced at an EMA of a promotion's bytes over its FULL wall time (allocation, reads, insert, pin) once REAL_MIN
    promotions have completed, and at R_S x REAL_BOOT before -- on T186's Llama-2 arms the full rate was 165-180 MB/s against a reads'
    rate of 1.3-3.2 GB/s, which is why the fit started promotions that could not finish;
  * every completed promotion feeds the full rate as it feeds the realized one;
  * with WHOLE a hit of which only a prefix fits is refused (pf_skip_partial, nothing queued), a hit that fits whole is queued, and a
    queued hit that no longer fits whole by its deadline is skipped at dequeue;
  * the banners appear only under their variables, on the real classes.
"""
import json
import os
import sys
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "lmcache_hook")); sys.path.insert(0, os.path.join(REPO, "tests"))
import test_rlkv_prefetch as T  # noqa: E402

P = T.P
MB = T.MB
GB = 1024 ** 3


def _clear_rates():
    with P._lock:
        P._full["bps"] = None; P.stats["pf_full_samples"] = 0; P.stats["pf_full_mbps"] = 0
        P._real["bps"] = None; P.stats["pf_real_samples"] = 0; P.stats["pf_real_mbps"] = 0
        P.stats["pf_skip_partial"] = 0; P.stats["pf_skip_no_fit"] = 0; P.stats["pf_skip_late"] = 0; P.stats["pf_fit_checked"] = 0


class Defaults(unittest.TestCase):
    def test_off_by_default_every_arm_before_t187_unchanged(self):
        self.assertFalse(P.WHOLE); self.assertNotEqual(P.RATE_MODE, "full")
        self.assertEqual(P.stats["pf_rate_full"], 0); self.assertEqual(P.stats["pf_whole"], 0)
        for k in ("pf_full_samples", "pf_full_mbps", "pf_skip_partial"):
            self.assertIn(k, P.stats)


class TheFullRate(unittest.TestCase):
    def setUp(self):
        T.reset(); _clear_rates()

    def test_full_mode_boots_at_half_of_r_s_then_follows_the_promotions(self):
        self.assertEqual(P.fit_rate(2000 * MB, mode="full"), 2000 * MB * P.REAL_BOOT)
        self.assertIsNone(P.fit_rate(None, mode="full"))
        for _ in range(P.REAL_MIN):
            P.note_full(180 * MB, 1.0)
        self.assertAlmostEqual(P.fit_rate(2000 * MB, mode="full"), 180 * MB)
        P.note_full(680 * MB, 1.0)
        self.assertAlmostEqual(P.fit_rate(2000 * MB, mode="full"), 0.8 * 180 * MB + 0.2 * 680 * MB)
        self.assertEqual(P.stats["pf_full_samples"], P.REAL_MIN + 1); self.assertEqual(P.stats["pf_full_mbps"], int((0.8 * 180 * MB + 0.2 * 680 * MB) / 1e6))
        self.assertEqual(P.fit_rate(2000 * MB, mode="read"), 2000 * MB)                     # the other modes untouched
        self.assertEqual(P.fit_rate(2000 * MB, mode="realized"), 2000 * MB * P.REAL_BOOT)
        P.note_full(0, 1.0); P.note_full(5 * MB, 0.0)                                         # nothing read, or no time: no sample
        self.assertEqual(P.stats["pf_full_samples"], P.REAL_MIN + 1)

    def test_a_promotion_feeds_the_full_rate_beside_the_read_rate(self):
        eng, cpu, disk, keys = T.world(n=3, size=MB)
        with P._lock:
            P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        P.promote(eng, "rlkvpf:r1", "r1", keys)
        self.assertEqual(P.stats["pf_full_samples"], 1); self.assertEqual(P.stats["pf_real_samples"], 1)
        self.assertGreater(P._full["bps"], 0); self.assertLessEqual(P._full["bps"], P._real["bps"])   # the full wall time contains the reads'

    def test_t186s_numbers_a_llama2_hit_does_not_fit_whole_behind_a_backlog_a_llama3_hit_does(self):
        # Llama-2 (g0 timed arm): 13 chunks x 64 MB per rank = 0.81 GB, promotions completing at 180 MB/s, the predicted wait 7.35 s,
        # 0.8 of it the budget: whole with an empty backlog (4.6 s of 5.9), a prefix only behind the mean backlog of 0.74 GB (4.1 s)
        l2 = [64 * MB] * 13
        self.assertEqual(P.fit_prefix(l2, 7.35, 180 * MB, 0.0, 0, frac=0.8), 13)
        n = P.fit_prefix(l2, 7.35, 180 * MB, 0.0, int(0.74 * GB), frac=0.8)
        self.assertTrue(0 < n < 13, n)                                                          # the prefix WHOLE refuses
        # the same hit priced at the reads' rate T186 used (3,244 MB/s) fits whole even behind the backlog: that was the defect
        self.assertEqual(P.fit_prefix(l2, 7.35, 3244 * MB, 0.0, int(0.74 * GB), frac=0.8), 13)
        # Llama-3 (i0): 7 chunks x 32 MB = 0.22 GB at 668 MB/s, the predicted wait 3.63 s, the mean backlog 0.09 GB: whole
        l3 = [32 * MB] * 7
        self.assertEqual(P.fit_prefix(l3, 3.63, 668 * MB, 0.0, int(0.09 * GB), frac=0.8), 7)


class TheWholeHit(unittest.TestCase):
    def setUp(self):
        T.reset(); _clear_rates()
        self.saved = (P.LEVERS, P.RATE_MODE, P.WHOLE, P._drive_state)
        P.LEVERS, P.RATE_MODE, P.WHOLE = True, "full", True
        for _ in range(P.REAL_MIN):
            P.note_full(100 * MB, 1.0)                                                          # the full rate: 100 MB/s

    def tearDown(self):
        P.LEVERS, P.RATE_MODE, P.WHOLE, P._drive_state = self.saved

    def test_a_prefix_fit_is_refused_and_nothing_is_queued(self):
        P._drive_state = lambda: (2000 * MB, 0.0)
        eng, cpu, disk, keys = T.world(n=4, size=100 * MB)                                     # 400 MB: 4 s at the full rate
        lid = P.make_lid("r1", 2.0)                                                             # the budget 1.6 s: a prefix of one
        eng.lookup_pins[lid] = {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}
        self.assertEqual(P.after_prefetch_lookup(eng, lid, None), 0)
        self.assertEqual(P.stats["pf_skip_partial"], 1); self.assertEqual(P.stats["pf_skip_no_fit"], 0); self.assertEqual(P.stats["pf_fit_checked"], 1)
        self.assertIn(lid, eng.unpinned); self.assertNotIn("r1", P._pending)

    def test_a_whole_fit_is_queued(self):
        P._drive_state = lambda: (2000 * MB, 0.0)
        eng, cpu, disk, keys = T.world(n=4, size=100 * MB)
        lid = P.make_lid("r1", 10.0)                                                            # the budget 8 s: all four
        eng.lookup_pins[lid] = {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}
        self.assertEqual(P.after_prefetch_lookup(eng, lid, None), 4)
        self.assertEqual(P.stats["pf_skip_partial"], 0)

    def test_at_dequeue_a_hit_no_longer_fitting_whole_is_skipped_not_trimmed(self):
        P._drive_state = lambda: (2000 * MB, 0.0)
        eng, cpu, disk, keys = T.world(n=4, size=100 * MB)
        with P._lock:
            P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
        now = time.time()
        item = (now + 2.0, 1, eng, "rlkvpf:r1", "r1", list(keys), 400 * MB)                     # 2 s left: only two of four fit
        self.assertEqual(P.serve_one(item, now=now), [])
        self.assertEqual(P.stats["pf_skip_late"], 1); self.assertEqual(disk.reads, []); self.assertNotIn("r1", P._pending)


BANNER_CODE = """
import sys
sys.path.insert(0, %r)
import rlkv_prefetch as P
P.install_prefetch()
""" % os.path.join(REPO, "lmcache_hook")


@unittest.skipUnless(T.HAVE_LM, "no lmcache venv")
class TheBannersOnTheRealClasses(unittest.TestCase):
    BASE = {"RLKV_SCHED_RULE": "1", "RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_LEVERS": "1"}

    def test_the_banners_only_under_their_variables(self):
        r = T._run_lm(BANNER_CODE, dict(self.BASE, RLKV_PREFETCH_RATE="full", RLKV_PREFETCH_WHOLE="1"))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("RLKV: PREFETCH FULL RATE ACTIVE", r.stdout); self.assertIn("RLKV: PREFETCH WHOLE HIT ACTIVE", r.stdout)
        self.assertNotIn("PREFETCH REALIZED RATE ACTIVE", r.stdout)
        r = T._run_lm(BANNER_CODE, dict(self.BASE, RLKV_PREFETCH_RATE="realized"))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("RLKV: PREFETCH REALIZED RATE ACTIVE", r.stdout)
        self.assertNotIn("PREFETCH FULL RATE ACTIVE", r.stdout); self.assertNotIn("PREFETCH WHOLE HIT ACTIVE", r.stdout)


if __name__ == "__main__":
    unittest.main()
