"""T239 (11-10) -- R, decision 2's throughput rule in lmcache_hook/rlkv_prefetch.py.

Pinned here, and why (the session deep dive, 11-09, and the code read on 11-10):
  * off by default: RLKV_PREFETCH_RATE_RULE unset leaves every arm before T239 unchanged;
  * D follows the drive within a read or two: the bytes over the seconds of the reads in the last 20 s -- the old fit priced at an EMA of
    COMPLETED promotions, which stays at the quiet drive's value while a gate refuses (E2 on Qwen3-8B, j5: 0 refusals after the writer,
    39.5 GB pushed into a drive at x0.36);
  * a preload starts only if it pays, fits and leaves headroom, all at k x D; the wait-based gates are not consulted;
  * a preload in flight is re-priced before each batch and abandoned when the rest no longer fits (E2's abandon never ran: it was
    checked between batches, and no arm ran with batches);
  * the lookup id carries the scheduler's prefill cost, and the old two-part id still parses;
  * every variable is stamped, and the banner appears only under its variable, on the real classes.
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
GB = 1024 * MB


def _clear():
    with P._lock:
        P._rr_reads.clear(); P._rr_queue.clear(); P._rr_k["k"] = None
    while not P._pq.empty():
        P._pq.get_nowait()


class Defaults(unittest.TestCase):
    def test_off_by_default_and_the_counters_exist(self):
        self.assertFalse(P.RATE_RULE)
        for k in ("pf_rr_on", "pf_rr_reads", "pf_rr_checks", "pf_rr_no_rate", "pf_rr_skip_pay", "pf_rr_skip_fit", "pf_rr_skip_headroom",
                  "pf_rr_started", "pf_rr_abandon", "pf_rr_abandon_keys", "pf_rr_d_mbps", "pf_rr_k_pct", "pf_rr_k_samples"):
            self.assertIn(k, P.stats)

    def test_every_variable_is_stamped(self):
        prov = open(os.path.join(REPO, "tools", "run", "provenance.py")).read()
        for v in ("RLKV_PREFETCH_RATE_RULE", "RLKV_PREFETCH_RR_WINDOW_S", "RLKV_PREFETCH_RR_STALE_S", "RLKV_PREFETCH_RR_MIN", "RLKV_PREFETCH_READ_BATCH"):
            self.assertIn(v, prov, v)

    def test_off_the_gates_path_is_untouched(self):
        src = open(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py")).read()
        body = src.split("def after_prefetch_lookup", 1)[1]
        self.assertLess(body.index("if RATE_RULE and LEVERS:"), body.index("if CPU_ROOM:"), "the rule branches before the wait-based gates")


class TheCurrentRate(unittest.TestCase):
    def test_bytes_over_seconds_of_the_window_not_a_mean_of_rates(self):
        reads = [(100.0, 1000 * MB, 1.0), (101.0, 100 * MB, 1.0)]                 # one fast big read, one slow small one
        self.assertAlmostEqual(P.rr_rate(now=102.0, reads=reads, window=20, stale=60, min_reads=2), 550 * MB)

    def test_it_follows_the_drive_within_two_reads(self):
        quiet = [(t, 1500 * MB, 1.0) for t in range(0, 60, 5)]                    # 1.5 GB/s for a minute
        self.assertAlmostEqual(P.rr_rate(now=56.0, reads=quiet, window=20, stale=60, min_reads=2), 1500 * MB)
        writing = quiet + [(70.0, 33 * MB, 0.7), (85.0, 33 * MB, 0.7)]            # the writer starts: two probes at ~47 MB/s
        d = P.rr_rate(now=86.0, reads=writing, window=20, stale=60, min_reads=2)
        self.assertLess(d, 60 * MB, "two reads into the writer, the rate is the writer's -- the old EMAs still said ~1.2 GB/s")
        recovering = writing + [(200.0, 540 * MB, 1.0), (215.0, 540 * MB, 1.0)]   # the writer stopped: x0.36
        self.assertAlmostEqual(P.rr_rate(now=216.0, reads=recovering, window=20, stale=60, min_reads=2), 540 * MB)

    def test_one_read_stands_in_until_it_is_stale_then_unknown(self):
        reads = [(100.0, 500 * MB, 1.0)]
        self.assertAlmostEqual(P.rr_rate(now=130.0, reads=reads, window=20, stale=60, min_reads=2), 500 * MB)
        self.assertIsNone(P.rr_rate(now=161.0, reads=reads, window=20, stale=60, min_reads=2))
        self.assertIsNone(P.rr_rate(now=5.0, reads=[], window=20, stale=60, min_reads=2))

    def test_the_ratio_boots_then_follows_and_stays_in_bounds(self):
        self.assertEqual(P.rr_k(None, 0), P.REAL_BOOT)
        self.assertEqual(P.rr_k(0.3, P.REAL_MIN - 1), P.REAL_BOOT)
        self.assertAlmostEqual(P.rr_k(0.3, P.REAL_MIN), 0.3)
        self.assertEqual(P.rr_k(0.001, 10), P.RR_K_MIN); self.assertEqual(P.rr_k(3.0, 10), P.RR_K_MAX)


class TheThreeTests(unittest.TestCase):
    def test_it_pays_only_when_the_drive_time_is_under_the_prefill_saved(self):
        # Llama-3.1: a 4,800-token hit, 128 KB a token = 600 MB; p = 250 us a token -> 1.2 s of prefill, 1.08 s after the tie margin
        self.assertTrue(P.rr_pays(600 * MB, 4800, 750 * MB, 250))                 # quiet drive, k 0.5: 0.8 s
        self.assertFalse(P.rr_pays(600 * MB, 4800, 270 * MB, 250))                # recovering x0.36: 2.2 s
        self.assertFalse(P.rr_pays(600 * MB, 4800, 25 * MB, 250))                 # the other job writing: 24 s
        self.assertFalse(P.rr_pays(600 * MB, 4800, None, 250)); self.assertFalse(P.rr_pays(600 * MB, 4800, 750 * MB, None))

    def test_headroom_protects_a_queued_preload_with_a_later_deadline(self):
        now = 1000.0
        queued = [(now + 4.0, 1000 * MB)]                                         # one preload queued, due in 4 s
        self.assertTrue(P.rr_headroom(queued, now + 2.0, 500 * MB, 500 * MB, now))    # 1.0 s ahead of it + its 2.0 s = 3.0 <= 4.0
        self.assertFalse(P.rr_headroom(queued, now + 2.0, 1200 * MB, 500 * MB, now))  # 2.4 + 2.0 = 4.4 > 4.0: it would be late
        self.assertTrue(P.rr_headroom(queued, now + 9.0, 5000 * MB, 500 * MB, now))   # due after it: served after it, no harm to it
        self.assertFalse(P.rr_headroom(queued, now + 2.0, 500 * MB, 500 * MB, now, wait_s=1.5))   # the drive's wait counts
        self.assertTrue(P.rr_headroom([], now + 2.0, 500 * MB, 500 * MB, now))

    def test_in_flight_the_rest_must_still_fit(self):
        self.assertTrue(P.rr_keep_going(400 * MB, 500 * MB, 1001.0, 1000.0))
        self.assertFalse(P.rr_keep_going(400 * MB, 25 * MB, 1001.0, 1000.0))      # the writer started under it
        self.assertTrue(P.rr_keep_going(400 * MB, None, 1001.0, 1000.0)); self.assertTrue(P.rr_keep_going(400 * MB, 25 * MB, None, 1000.0))


class TheLookupId(unittest.TestCase):
    def test_the_prefill_cost_rides_behind_the_wait_and_the_old_id_still_parses(self):
        lid = P.make_lid("cmpl-9", 4.2, 251.6)
        self.assertEqual(lid, "rlkvpf:cmpl-9|w=4200|p=252")
        self.assertEqual(P.parse_lid(lid), ("cmpl-9", 4.2)); self.assertEqual(P.parse_lid_p(lid), 252.0)
        old = P.make_lid("cmpl-9", 4.2)
        self.assertEqual(old, "rlkvpf:cmpl-9|w=4200"); self.assertEqual(P.parse_lid(old), ("cmpl-9", 4.2)); self.assertIsNone(P.parse_lid_p(old))
        self.assertEqual(P.parse_lid(P.make_lid("cmpl-9")), ("cmpl-9", None))


class TheDecisionAtArrival(unittest.TestCase):
    """The whole path on the fakes: 4 chunks of 150 MB (a 600 MB hit, 1,024 tokens at 256 a chunk -> p is set so it saves 1.2 s)."""
    P_US = 1172.0                                                                 # 1,024 tokens x 1,172 us = 1.2 s

    def setUp(self):
        T.reset(); F._clear_rates(); _clear()
        self.saved = (P.LEVERS, P.RATE_RULE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.READ_BATCH)
        P.LEVERS, P.RATE_RULE, P.WHOLE, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.READ_BATCH = True, True, True, 0.0, False, 0.0, 2
        P._drive_state = lambda: (2000 * MB, 0.05)

    def tearDown(self):
        P.LEVERS, P.RATE_RULE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.READ_BATCH = self.saved
        _clear()

    def _drive(self, mbps, n=3):
        now = time.time()
        with P._lock:
            P._rr_reads.clear()
        for i in range(n):
            P.rr_note_read(int(mbps * MB), 1.0, now=now - i)

    def _offer(self, rid, wait_s=10.0):
        eng, cpu, disk, keys = T.world(n=4, size=150 * MB)
        lid = P.make_lid(rid, wait_s, self.P_US)
        eng.lookup_pins[lid] = {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}
        return P.after_prefetch_lookup(eng, lid, None), eng, lid, cpu

    def test_quiet_drive_starts_the_whole_hit(self):
        self._drive(1500)                                                         # k boots at 0.5: 750 MB/s -> 0.8 s, pays and fits
        n, eng, lid, _ = self._offer("cmpl-1")
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_rr_started"], 1); self.assertIn("cmpl-1", P._pending)
        self.assertIn("cmpl-1", P._rr_queue); self.assertEqual(P.stats["pf_rr_d_mbps"], int(1500 * MB / 1e6))

    def test_the_other_job_writing_refuses_with_no_threshold(self):
        self._drive(50)
        n, eng, lid, _ = self._offer("cmpl-2")
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_rr_skip_pay"], 1); self.assertIn(lid, eng.unpinned); self.assertNotIn("cmpl-2", P._pending)

    def test_the_recovering_drive_is_priced_as_it_is_not_as_it_was(self):
        """j5's failure: the wait is short (50 ms) and the completed promotions' EMA still says the quiet rate -- the old path starts it."""
        for _ in range(P.REAL_MIN):
            P.note_full(750 * MB, 1.0)                                            # the EMA of completed promotions: the quiet drive's
        self._drive(540)                                                          # the drive now: x0.36
        n, eng, lid, _ = self._offer("cmpl-3")
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_rr_skip_pay"], 1)
        P.RATE_RULE, P.RATE_MODE_saved = False, P.RATE_MODE
        P.RATE_MODE = "full"
        try:
            n_old, *_ = self._offer("cmpl-3old")
        finally:
            P.RATE_MODE = P.RATE_MODE_saved; P.RATE_RULE = True
        self.assertEqual(n_old, 4, "the old fit, at the stale rate, starts the same hit into the recovering drive")

    def test_a_hit_that_pays_but_does_not_fit_the_wait_is_refused(self):
        self._drive(1500)
        n, eng, lid, _ = self._offer("cmpl-4", wait_s=0.9)                        # 0.8 x 0.9 = 0.72 s of budget; the hit needs 0.05 + 0.8
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_rr_skip_fit"], 1)

    def test_an_unknown_rate_refuses_and_says_so(self):
        n, eng, lid, _ = self._offer("cmpl-5")
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_rr_no_rate"], 1); self.assertEqual(P.stats["pf_rr_d_mbps"], -1)

    def test_a_second_hit_that_would_make_the_first_late_is_refused(self):
        self._drive(1500)
        n1, *_ = self._offer("cmpl-6", wait_s=1.2)                                # due in 1.2 s; needs 0.85 of its 0.96 s budget
        self.assertEqual(n1, 4)
        n2, eng, lid, _ = self._offer("cmpl-7", wait_s=30.0)                      # the backlog term: fits its own long wait behind the first
        self.assertEqual(n2, 4, "a later deadline is served after the first: no harm to it")
        with P._lock:
            P._rr_queue["cmpl-6"] = (time.time() + 1.2, 600 * MB); P.stats["pf_backlog_bytes"] = 0
        n3, eng, lid, _ = self._offer("cmpl-8", wait_s=1.1)                       # due BEFORE the first, which would then finish at 1.65 s > 1.2
        self.assertEqual(n3, 0); self.assertEqual(P.stats["pf_rr_skip_headroom"], 1)

    def test_at_dequeue_and_in_flight_the_rate_is_read_again(self):
        self._drive(1500)
        n, eng, lid, cpu = self._offer("cmpl-9", wait_s=10.0)
        item = P._pq.get_nowait()
        self._drive(1500)
        calls = []
        real = P._rr_pre_rate

        def pre(now=None):                                                        # the writer starts after the first batch is read
            calls.append(1)
            return 750 * MB if len(calls) <= 1 else 5 * MB
        P._rr_pre_rate = pre
        try:
            got = P.serve_one(item)
        finally:
            P._rr_pre_rate = real
        self.assertEqual(P.stats["pf_rr_abandon"], 1); self.assertEqual(P.stats["pf_rr_abandon_keys"], 2)
        self.assertEqual(len(got), 2, "the first batch stays; the rest was never read")
        self.assertNotIn("cmpl-9", P._rr_queue)
        self.assertEqual(P.stats["pf_rr_k_samples"], 0, "an abandoned preload is not a sample of the ratio")

    def test_a_completed_preload_feeds_the_reads_and_the_ratio(self):
        self._drive(1500)
        n, eng, lid, cpu = self._offer("cmpl-10")
        before = P.stats["pf_rr_reads"]
        got = P.serve_one(P._pq.get_nowait())
        self.assertEqual(len(got), 4); self.assertEqual(P.stats["pf_rr_reads"], before + 2, "two batches of two chunks, each timed")
        self.assertEqual(P.stats["pf_rr_k_samples"], 1)


class OnTheRealClasses(unittest.TestCase):
    BASE = {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_KEY": "t239test", "RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_LEVERS": "1",
            "LMCACHE_MAX_LOCAL_CPU_SIZE": "4"}

    @unittest.skipUnless(os.path.exists(T.LM), "the serving environment is not on this box")
    def test_the_banner_only_under_its_variable(self):
        run = lambda env: (lambda r: r.stdout + r.stderr)(T._run_lm("pass", env))  # noqa: E731
        on = run(dict(self.BASE, RLKV_PREFETCH_RATE_RULE="1", RLKV_PREFETCH_READ_BATCH="4"))
        self.assertIn("PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4", on)
        self.assertNotIn("RATE RULE WARNING", on)
        self.assertNotIn("DRIVE GATE", on); self.assertNotIn("OUTCOME GATE", on)
        off = run(dict(self.BASE))
        self.assertNotIn("RATE RULE", off)
        nobatch = run(dict(self.BASE, RLKV_PREFETCH_RATE_RULE="1"))
        self.assertIn("RATE RULE WARNING", nobatch)


if __name__ == "__main__":
    unittest.main()
