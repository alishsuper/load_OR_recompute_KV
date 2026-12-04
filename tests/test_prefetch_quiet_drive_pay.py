"""T261 (2026-11-16): decision 2's "it pays" with a quiet drive priced as a quiet drive -- lmcache_hook/rlkv_prefetch.py, RLKV_PREFETCH_RR_DEVQ.

Why (T260, the busy CPU with the CPU fix): the rate rule refused 190 preloads as not paying -- D, a preload's end-to-end rate, fell to
~390 MB/s with the CPU busy while the drive itself was quiet -- although all 454 candidates would have finished inside their predicted
wait. On the busy SSD the same pay test made every refusal (336-356 an arm, T240-T242), so it must stay as it is there.
Pinned here:
  * off by default, and with no flag in the id: nothing changes;
  * the id carries the scheduler's drive flag after the prefill cost ("|q=1" quiet, "|q=0" busy); every older id still parses;
  * the pay test's rate: D, or max(D, the quiet drive's rate) only with the switch on AND q = 1; the fit and headroom tests keep D;
  * end to end on the fakes: a hit refused at a CPU-slowed D is started when the drive is quiet, still refused when it is busy, and a
    hit that does not fit the wait is refused either way;
  * the switch is stamped, its banner appears only under it, and the engine core sends the flag only with the scheduler's DEVQ on.
"""
import os
import sys
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "lmcache_hook")); sys.path.insert(0, os.path.join(REPO, "tests"))
import test_rlkv_prefetch as T  # noqa: E402
import test_prefetch_full_rate as F  # noqa: E402
import test_prefetch_rate_rule as RR  # noqa: E402

P = T.P
MB = T.MB


class Defaults(unittest.TestCase):
    def test_off_by_default_and_the_counters_exist(self):
        self.assertFalse(P.RR_DEVQ)
        for k in ("pf_rr_q_quiet", "pf_rr_q_busy", "pf_rr_pay_repriced"):
            self.assertIn(k, P.stats)

    def test_the_switch_is_stamped(self):
        self.assertIn("RLKV_PREFETCH_RR_DEVQ", open(os.path.join(REPO, "tools", "run", "provenance.py")).read())

    def test_the_banner_is_written_only_under_the_switch(self):
        src = open(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py")).read()
        i = src.index("PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE")
        self.assertIn("if RR_DEVQ:", src[i - 200:i])

    def test_the_engine_core_sends_the_flag_only_with_the_schedulers_devq(self):
        src = open(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py")).read()
        i = src.index("q = None\n    if RATE_RULE and RR_DEVQ:")
        block = src[i:i + 500]
        self.assertIn("if S.DEVQ and S.DEVQ_DEV:", block); self.assertIn('q = 1 if S._devq["quiet"] else 0', block)


class TheLookupId(unittest.TestCase):
    def test_the_flag_rides_after_the_cost_and_every_old_id_parses(self):
        lid = P.make_lid("cmpl-9", 4.2, 311, 1)
        self.assertEqual(lid, "rlkvpf:cmpl-9|w=4200|p=311|q=1")
        self.assertEqual(P.parse_lid(lid), ("cmpl-9", 4.2)); self.assertEqual(P.parse_lid_p(lid), 311.0); self.assertEqual(P.parse_lid_q(lid), 1)
        self.assertEqual(P.parse_lid_q(P.make_lid("cmpl-9", 4.2, 311, 0)), 0)
        old = P.make_lid("cmpl-9", 4.2, 252)
        self.assertEqual(old, "rlkvpf:cmpl-9|w=4200|p=252"); self.assertIsNone(P.parse_lid_q(old)); self.assertEqual(P.parse_lid_p(old), 252.0)
        self.assertEqual(P.make_lid("cmpl-9", 4.2, None, 1), "rlkvpf:cmpl-9|w=4200", "no flag without a cost before it")
        self.assertEqual(P.parse_lid(P.make_lid("cmpl-9")), ("cmpl-9", None))


class ThePayRate(unittest.TestCase):
    def setUp(self):
        self.saved = P.RR_DEVQ

    def tearDown(self):
        P.RR_DEVQ = self.saved

    def test_d_unless_the_switch_is_on_and_the_drive_is_quiet(self):
        P.RR_DEVQ = False
        self.assertEqual(P.rr_pay_rate(390 * MB, 1, 2198e6), (390 * MB, False))
        P.RR_DEVQ = True
        self.assertEqual(P.rr_pay_rate(390 * MB, 1, 2198e6), (2198e6, True))
        self.assertEqual(P.rr_pay_rate(390 * MB, 0, 2198e6), (390 * MB, False))
        self.assertEqual(P.rr_pay_rate(390 * MB, None, 2198e6), (390 * MB, False))
        self.assertEqual(P.rr_pay_rate(3000e6, 1, 2198e6), (3000e6, False), "never slower than D")
        self.assertEqual(P.rr_pay_rate(None, 1, 2198e6), (None, False), "no rate: unknown stays unknown")


class TheDecisionAtArrival(unittest.TestCase):
    """RR's fakes: 4 chunks of 150 MB (600 MB, 1,024 tokens; p = 1,172 us: recompute 1.2 s). The drive read at 390 MB/s with the CPU busy
    (k boots at 0.5: 195 MB/s, a 3.1 s read) -- refused as not paying -- but it fits a 10 s wait."""
    P_US = RR.TheDecisionAtArrival.P_US

    def setUp(self):
        T.reset(); F._clear_rates(); RR._clear()
        self.saved = (P.LEVERS, P.RATE_RULE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.READ_BATCH, P.RR_DEVQ)
        P.LEVERS, P.RATE_RULE, P.WHOLE, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.READ_BATCH = True, True, True, 0.0, False, 0.0, 2
        P._drive_state = lambda: (2000 * MB, 0.05)

    def tearDown(self):
        P.LEVERS, P.RATE_RULE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.READ_BATCH, P.RR_DEVQ = self.saved
        RR._clear()

    def _drive(self, mbps, n=3):
        now = time.time()
        with P._lock:
            P._rr_reads.clear()
        for i in range(n):
            P.rr_note_read(int(mbps * MB), 1.0, now=now - i)

    def _offer(self, rid, q, wait_s=10.0):
        eng, cpu, disk, keys = T.world(n=4, size=150 * MB)
        lid = P.make_lid(rid, wait_s, self.P_US, q)
        eng.lookup_pins[lid] = {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}
        return P.after_prefetch_lookup(eng, lid, None), eng, lid

    def test_off_a_cpu_slowed_rate_refuses_as_before(self):
        P.RR_DEVQ = False
        self._drive(390)
        n, eng, lid = self._offer("cmpl-a", 1)
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_rr_skip_pay"], 1); self.assertEqual(P.stats["pf_rr_pay_repriced"], 0)

    def test_on_and_the_drive_quiet_it_starts(self):
        P.RR_DEVQ = True
        self._drive(390)
        n, eng, lid = self._offer("cmpl-b", 1)
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_rr_started"], 1); self.assertEqual(P.stats["pf_rr_pay_repriced"], 1)
        self.assertEqual(P.stats["pf_rr_q_quiet"], 1)

    def test_on_and_the_drive_busy_it_refuses_as_before(self):
        P.RR_DEVQ = True
        self._drive(390)
        n, eng, lid = self._offer("cmpl-c", 0)
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_rr_skip_pay"], 1); self.assertEqual(P.stats["pf_rr_q_busy"], 1)

    def test_the_busy_ssd_unchanged_with_no_flag(self):
        P.RR_DEVQ = True
        self._drive(50)                                                           # the other job writing: 50 MB/s
        n, eng, lid = self._offer("cmpl-d", None)
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_rr_skip_pay"], 1)

    def test_quiet_but_too_long_for_the_wait_is_still_refused_by_the_fit(self):
        P.RR_DEVQ = True
        self._drive(390)
        n, eng, lid = self._offer("cmpl-e", 1, wait_s=2.0)                         # 0.8 x 2 s = 1.6 s of budget; the read at D needs 3.1 s
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_rr_skip_fit"], 1)


if __name__ == "__main__":
    unittest.main()
