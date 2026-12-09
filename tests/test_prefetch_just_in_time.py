"""T283 (2026-12-09, step 26b) -- the preload started JUST IN TIME, and the pinned-memory accounting, in lmcache_hook/rlkv_prefetch.py.

Pinned here, and why:
  * INERT WHEN UNSET: without RLKV_PREFETCH_JIT and RLKV_PREFETCH_PIN_ACCT the stats line has the keys of every arm before, in their
    order (a fingerprint), and no banner of either; each switch adds only its own keys, behind the old ones;
  * THE RULE: start = max(now, predicted admission - estimated read time - margin). A long wait is delayed; a wait shorter than read
    time + margin starts at once; an unknown wait or rate starts at once;
  * a held preload is in NO book of the drive's queue (the fit's backlog, the headroom test's queue) and pins no CPU memory (the
    lookup's pins on the hit's CPU chunks are released, the disk chunks' kept); at its start time it goes to the same deadline queue,
    earliest deadline first, and only then enters the books;
  * a request ADMITTED BEFORE ITS PRELOAD'S START gets no preload: counted (pf_jit_never), nothing pinned, the lookup's pins
    released, the entry gone; the releaser drops it later without a second count;
  * the outcome at admission is counted (done / not done) and an arm without the switch counts none of it;
  * refused (NOT ACTIVE, with a banner) without the levers and beside the outcome gate, the defer and the remote preload;
  * THE ACCOUNTING: the integral of the pinned bytes over time is exact on a fake clock, through the real promote / admission path;
  * the effect gate keys on the banners: present but not acting fails; an arm without the banner carrying a delayed start fails;
  * every variable is stamped.
"""
import contextlib
import hashlib
import io
import json
import os
import queue
import subprocess
import sys
import time
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK); sys.path.insert(0, os.path.join(REPO, "tests")); sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import test_rlkv_prefetch as T  # noqa: E402
import test_prefetch_full_rate as F  # noqa: E402
import effect_gate as G  # noqa: E402

P = T.P
MB = T.MB
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("RLKV_", "LMCACHE_"))}
KEYS_BEFORE = (85, "8380bb145c294b0051b814ff2fb7d7d7")       # the stats line of every arm before T281 / T283 (tests/test_network_preload_hook.py)
ACCT_KEYS = ("pf_acct", "pf_budget_bytes", "pf_pin_mbs", "pf_hold_mbs", "pf_pin_peak_bytes", "pf_hold_peak_bytes", "pf_acct_ms")
JIT_KEYS = ("pf_jit_on", "pf_jit_margin_ms", "pf_jit_delayed", "pf_jit_at_once", "pf_jit_never", "pf_jit_released", "pf_jit_gone",
            "pf_jit_delay_ms_sum", "pf_jit_delay_ms_max", "pf_jit_held_bytes", "pf_jit_held_max_bytes", "pf_jit_done_at_adm", "pf_jit_late_at_adm")
FULL_SYSTEM = {"RLKV_SCHED_RULE": "1", "RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_PIN_FRAC": "0.5", "RLKV_PREFETCH_LEVERS": "1",
               "RLKV_PREFETCH_RATE": "full", "RLKV_PREFETCH_WHOLE": "1", "RLKV_PREFETCH_RATE_RULE": "1", "RLKV_PREFETCH_READ_BATCH": "4",
               "RLKV_PREFETCH_RR_DEVQ": "1"}


def run_py(env, code):
    e = dict(ENV); e.update(env)
    r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r)\n" % HOOK + code], capture_output=True, text=True, env=e, timeout=120)
    assert r.returncode == 0, r.stderr[-800:]
    return r.stdout


FP = ("import hashlib, json, rlkv_prefetch as P\n"
      "old = [k for k in P.stats if not k.startswith(('pf_jit', 'pf_acct', 'pf_budget', 'pf_pin_', 'pf_hold_'))]\n"
      "print(json.dumps([len(P.stats), hashlib.md5(','.join(P.stats).encode()).hexdigest(), P.JIT, P.JIT_ON, P.PIN_ACCT, "
      "[k for k in P.stats if k not in old], list(P.stats)[:len(old)] == old, P.stats.get('pf_budget_bytes'), P.stats.get('pf_jit_margin_ms')]))")


class InertWhenUnset(unittest.TestCase):
    def test_the_stats_line_has_the_keys_of_every_arm_before_in_their_order(self):
        for env in ({}, {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_RULE": "1"}, FULL_SYSTEM,
                    dict(FULL_SYSTEM, RLKV_PREFETCH_JIT="0", RLKV_PREFETCH_PIN_ACCT="0", RLKV_PREFETCH_JIT_MARGIN_S="9")):
            n, md5, jit, on, acct, new, _first, bud, mg = json.loads(run_py(env, FP))
            self.assertEqual((n, md5), KEYS_BEFORE, env)
            self.assertEqual((jit, on, acct, new, bud, mg), (False, False, False, [], None, None), env)

    def test_this_process_imported_it_unset_and_carries_no_key_of_either(self):
        self.assertFalse(P.JIT); self.assertFalse(P.JIT_ON); self.assertFalse(P.PIN_ACCT)
        self.assertEqual([k for k in P.stats if k in JIT_KEYS + ACCT_KEYS], [])
        self.assertNotIn("pf_jit", P.stats_line()); self.assertNotIn("pf_pin_mbs", P.stats_line())

    def test_each_switch_adds_only_its_own_keys_behind_the_old_ones(self):
        n, md5, jit, on, acct, new, first, bud, mg = json.loads(run_py(dict(FULL_SYSTEM, RLKV_PREFETCH_PIN_ACCT="1", LMCACHE_MAX_LOCAL_CPU_SIZE="2"), FP))
        self.assertEqual((jit, on, acct), (False, False, True)); self.assertEqual(tuple(new), ACCT_KEYS); self.assertTrue(first)
        self.assertEqual(n, KEYS_BEFORE[0] + len(ACCT_KEYS)); self.assertEqual(bud, 1024 ** 3, "half of a 2 GB tier")
        n, md5, jit, on, acct, new, first, bud, mg = json.loads(run_py(dict(FULL_SYSTEM, RLKV_PREFETCH_JIT="1"), FP))
        self.assertEqual((jit, on, acct), (True, True, False)); self.assertEqual(tuple(new), JIT_KEYS); self.assertTrue(first)
        self.assertEqual(mg, 4000, "the margin defaults to the replay's 4 s")
        n, md5, jit, on, acct, new, first, bud, mg = json.loads(run_py(dict(FULL_SYSTEM, RLKV_PREFETCH_JIT="1", RLKV_PREFETCH_PIN_ACCT="1",
                                                                            RLKV_PREFETCH_JIT_MARGIN_S="2.5", LMCACHE_MAX_LOCAL_CPU_SIZE="4"), FP))
        self.assertEqual(tuple(new), ACCT_KEYS + JIT_KEYS); self.assertEqual((bud, mg), (2 * 1024 ** 3, 2500))

    def test_it_is_not_on_without_the_levers_or_beside_what_it_is_refused_with(self):
        base = dict(FULL_SYSTEM, RLKV_PREFETCH_JIT="1")
        on = lambda env: json.loads(run_py(env, FP))[2:4]  # noqa: E731
        self.assertEqual(on(base), [True, True])
        self.assertEqual(on({k: v for k, v in base.items() if k != "RLKV_PREFETCH_LEVERS"}), [True, False])
        self.assertEqual(on(dict(base, RLKV_PREFETCH_OUTCOME="0.8")), [True, False])
        self.assertEqual(on(dict(base, RLKV_PREFETCH_DEFER="measured")), [True, False])
        self.assertEqual(on(dict(base, RLKV_PREFETCH_NET="1")), [True, False])
        self.assertEqual(on({k: v for k, v in base.items() if k != "RLKV_PREFETCH_AT_ARRIVAL"}), [True, False])

    def test_every_variable_is_stamped(self):
        with open(os.path.join(REPO, "tools", "run", "provenance.py")) as fh:
            prov = fh.read()
        for v in ("RLKV_PREFETCH_JIT", "RLKV_PREFETCH_JIT_MARGIN_S", "RLKV_PREFETCH_PIN_ACCT"):
            self.assertIn('"%s"' % v, prov, v)

    def test_unset_the_paths_are_the_old_ones(self):
        """Each new branch sits behind its switch: `if JIT_ON` / `if PIN_ACCT` -- and unset, an accepted preload goes straight to the
        deadline queue with its books, as before."""
        with open(os.path.join(HOOK, "rlkv_prefetch.py")) as fh:
            src = fh.read()
        self.assertEqual(src.count("    if JIT_ON:  "), 2, "the two starts (the throughput rule's, the levers')")
        self.assertEqual(src.count("if PIN_ACCT:\n"), 7, "the five changes of the pinned or in-flight bytes, the reporter, the banner")
        body = src.split("def before_admission", 1)[1].split("\ndef ", 1)[0]
        self.assertIn('if JIT_ON and ent.get("jit_held"):', body); self.assertIn("if JIT_ON and held is None:", body)


class TheRule(unittest.TestCase):
    def test_a_long_wait_is_delayed_to_end_the_margin_before_the_predicted_admission(self):
        start, delay = P.jit_start_at(1000.0, 1018.0, 0.8, margin_s=4.0)          # an 18 s wait, a 0.8 s read
        self.assertAlmostEqual(start, 1013.2); self.assertAlmostEqual(delay, 13.2)
        self.assertAlmostEqual(start + 0.8 + 4.0, 1018.0, msg="the read ends the margin before the predicted admission")

    def test_a_wait_shorter_than_read_time_plus_margin_starts_at_once(self):
        self.assertEqual(P.jit_start_at(1000.0, 1004.0, 0.8, margin_s=4.0), (1000.0, 0.0))      # 4.0 < 4.8
        self.assertEqual(P.jit_start_at(1000.0, 1004.8, 0.8, margin_s=4.0), (1000.0, 0.0))      # exactly: no delay
        self.assertEqual(P.jit_start_at(1000.0, 1000.5, 3.0, margin_s=4.0), (1000.0, 0.0))
        s, d = P.jit_start_at(1000.0, 1004.9, 0.8, margin_s=4.0)
        self.assertAlmostEqual(d, 0.1, places=6)

    def test_an_unknown_wait_or_read_time_starts_at_once(self):
        self.assertEqual(P.jit_start_at(1000.0, None, 0.8, margin_s=4.0), (1000.0, 0.0))
        self.assertEqual(P.jit_start_at(1000.0, 1018.0, None, margin_s=4.0), (1000.0, 0.0))

    def test_the_margin_is_the_variable_and_never_negative(self):
        self.assertEqual(P.JIT_MARGIN_S, 4.0)
        self.assertAlmostEqual(P.jit_start_at(0.0, 20.0, 1.0)[0], 15.0)                         # the default margin
        self.assertAlmostEqual(P.jit_start_at(0.0, 20.0, 1.0, margin_s=-3.0)[0], 19.0)          # a negative margin is no margin

    def test_the_read_time_is_the_drives_wait_plus_bytes_over_the_priced_rate(self):
        self.assertAlmostEqual(P.jit_est_read_s(600 * MB, 750 * MB, 0.05), 0.85)
        self.assertAlmostEqual(P.jit_est_read_s(600 * MB, 750 * MB), 0.8)
        self.assertIsNone(P.jit_est_read_s(600 * MB, None, 0.05)); self.assertIsNone(P.jit_est_read_s(600 * MB, 0, 0.05))


def _clear():
    with P._lock:
        P._rr_reads.clear(); P._rr_queue.clear(); P._rr_k["k"] = None
        P._inflight_alloc[0] = 0
    with P._jit_cv:
        del P._jit_heap[:]
    while not P._pq.empty():
        P._pq.get_nowait()


class Fakes(unittest.TestCase):
    """The throughput rule's path on the fakes (as tests/test_prefetch_rate_rule.py): 4 chunks of 150 MB, a drive at 1,500 MB/s, k boots
    at 0.5 -> a preload priced at 750 MB/s: 0.8 s + the drive's wait 0.05 s = 0.85 s estimated read."""
    P_US = 1172.0
    JIT, ACCT = True, False

    def setUp(self):
        T.reset(); F._clear_rates(); _clear()
        self.saved = (P.LEVERS, P.RATE_RULE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.READ_BATCH, P.JIT_ON, P.PIN_ACCT,
                      P._promoter_started, P._jit_started[0], P.time, dict(P._acct))
        P.LEVERS, P.RATE_RULE, P.WHOLE, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.READ_BATCH = True, True, True, 0.0, False, 0.0, 2
        P._drive_state = lambda: (2000 * MB, 0.05)
        P._promoter_started = True; P._jit_started[0] = True          # no thread: the queue and the held preloads are inspected here
        self.real_pq = P._pq; P._pq = queue.PriorityQueue()           # a queue of this test's own: no promoter of an earlier module reads it
        P.JIT_ON, P.PIN_ACCT = self.JIT, self.ACCT
        self.added = [k for k in JIT_KEYS + ACCT_KEYS if k not in P.stats]
        for k in self.added:
            P.stats[k] = 0
        P._acct.update(t=None, t0=None, pin=0.0, hold=0.0)
        self.out = io.StringIO(); self.cm = contextlib.redirect_stdout(self.out); self.cm.__enter__()

    def tearDown(self):
        self.cm.__exit__(None, None, None)
        (P.LEVERS, P.RATE_RULE, P.WHOLE, P._drive_state, P.OUTCOME, P.CPU_ROOM, P.DRIVE_MS, P.READ_BATCH, P.JIT_ON, P.PIN_ACCT,
         P._promoter_started, P._jit_started[0], P.time, acct) = self.saved
        P._acct.clear(); P._acct.update(acct)
        P._pq = self.real_pq
        for k in self.added:                                          # the other modules' fingerprint of this process stays true
            P.stats.pop(k, None)
        _clear(); T.reset()

    def drive(self, mbps=1500, n=3):
        now = time.time()
        with P._lock:
            P._rr_reads.clear()
        for i in range(n):
            P.rr_note_read(int(mbps * MB), 1.0, now=now - i)

    def offer(self, rid, wait_s, cpu_prefix=0):
        eng, cpu, disk, keys = T.world(n=4, size=150 * MB)
        lid = P.make_lid(rid, wait_s, self.P_US)
        self.unpinned_cpu = []
        eng.storage_manager.batched_unpin = lambda ks, locs: self.unpinned_cpu.append((list(ks), list(locs)))
        eng.lookup_pins.clear()
        eng.lookup_pins[lid] = {"LocalCPUBackend": ["c%d" % i for i in range(cpu_prefix)], "LocalDiskBackend": list(keys)}
        return P.after_prefetch_lookup(eng, lid, None), eng, lid, cpu


class TheStartJustInTime(Fakes):
    def test_a_long_wait_is_held_out_of_every_book_and_pins_nothing(self):
        self.drive()
        t0 = time.time()
        n, eng, lid, cpu = self.offer("cmpl-1", 18.0, cpu_prefix=2)
        self.assertEqual(n, 4, "accepted: the tests at arrival are the old ones")
        self.assertTrue(P._pq.empty(), "not in the deadline queue yet")
        ent = P._pending["cmpl-1"]
        self.assertTrue(ent["jit_held"]); self.assertEqual(ent["state"], "queued")
        self.assertEqual((P.stats["pf_jit_delayed"], P.stats["pf_jit_at_once"], P.stats["pf_rr_started"]), (1, 0, 1))
        self.assertEqual(P.stats["pf_backlog_bytes"], 0, "a held preload is not in the fit's backlog")
        self.assertNotIn("cmpl-1", P._rr_queue, "nor in the headroom test's queue")
        self.assertEqual(P.stats["pf_jit_held_bytes"], 600 * MB)
        start_at = P._jit_heap[0][0]
        self.assertAlmostEqual(start_at - t0, 18.0 - 0.85 - 4.0, delta=0.2)       # the rule, with the rate the preload was priced at
        self.assertAlmostEqual(P.stats["pf_jit_delay_ms_sum"] / 1000.0, 13.15, delta=0.2)
        self.assertEqual(P.stats["pf_jit_delay_ms_max"], P.stats["pf_jit_delay_ms_sum"])
        self.assertEqual(self.unpinned_cpu, [(["c0", "c1"], ["LocalCPUBackend"])], "the lookup's pins on CPU chunks are released at once")
        self.assertEqual(list(eng.lookup_pins[lid]), ["LocalDiskBackend"], "the disk chunks stay pinned against eviction")
        self.assertEqual(eng.unpinned, []); self.assertEqual(cpu.allocs, []); self.assertEqual(P.stats["pf_pinned_bytes"], 0)
        self.assertRegex(self.out.getvalue(), r"RLKV-PF-JIT req=cmpl-1 delay_ms=13\d\d\d est_read_ms=8[45]\d pred_wait_ms=1[78]\d\d\d bytes=%d" % (600 * MB))

    def test_at_its_start_time_it_joins_the_deadline_queue_and_the_books_and_is_promoted(self):
        self.drive()
        n, eng, lid, cpu = self.offer("cmpl-2", 18.0)
        start_at = P._jit_heap[0][0]
        self.assertEqual(P.jit_release_due(now=start_at - 0.5), 0, "not yet")
        self.assertTrue(P._pq.empty()); self.assertEqual(P.stats["pf_jit_released"], 0)
        self.assertEqual(P.jit_release_due(now=start_at + 0.01), 1)
        self.assertEqual(P.stats["pf_jit_released"], 1); self.assertEqual(P.stats["pf_jit_held_bytes"], 0)
        self.assertEqual(P.stats["pf_backlog_bytes"], 600 * MB); self.assertIn("cmpl-2", P._rr_queue)
        self.assertNotIn("jit_held", P._pending["cmpl-2"])
        self.drive()
        got = P.serve_one(P._pq.get_nowait())
        self.assertEqual(len(got), 4); self.assertEqual(P._pending["cmpl-2"]["state"], "done")
        self.assertEqual(P.stats["pf_pinned_bytes"], 600 * MB); self.assertEqual(P.stats["pf_backlog_bytes"], 0)
        self.assertEqual(P.before_admission(eng, "cmpl-2"), 4)
        self.assertEqual((P.stats["pf_jit_done_at_adm"], P.stats["pf_jit_late_at_adm"], P.stats["pf_jit_never"]), (1, 0, 0))
        self.assertEqual(P.stats["pf_pinned_bytes"], 0)

    def test_a_short_wait_starts_at_once_exactly_as_without_the_switch(self):
        self.drive()
        n, eng, lid, cpu = self.offer("cmpl-3", 3.0)                              # 3.0 s < 0.85 + 4: no time to hold it
        self.assertEqual(n, 4)
        self.assertEqual((P.stats["pf_jit_delayed"], P.stats["pf_jit_at_once"], P.stats["pf_rr_started"]), (0, 1, 1))
        self.assertEqual(P._jit_heap, []); self.assertNotIn("jit_held", P._pending["cmpl-3"])
        self.assertEqual(P.stats["pf_backlog_bytes"], 600 * MB); self.assertIn("cmpl-3", P._rr_queue)
        self.assertEqual(self.unpinned_cpu, [], "the lookup's pins are released by the promotion, as before")
        item = P._pq.get_nowait()
        self.assertEqual(item[4], "cmpl-3"); self.assertEqual(len(item), 7, "the deadline queue's item is the old one")

    def test_admitted_before_its_start_it_gets_no_preload_and_is_counted_once(self):
        self.drive()
        n, eng, lid, cpu = self.offer("cmpl-4", 18.0)
        start_at = P._jit_heap[0][0]
        self.assertEqual(P.before_admission(eng, "cmpl-4"), 0)
        self.assertEqual(P.stats["pf_jit_never"], 1)
        self.assertNotIn("cmpl-4", P._pending); self.assertIn(lid, eng.unpinned, "the disk chunks' pins are released at the admission")
        self.assertEqual((P.stats["pf_jit_done_at_adm"], P.stats["pf_jit_late_at_adm"]), (0, 0), "never started is its own count")
        self.assertEqual(P.stats["pf_unpinned_at_admission"], 0); self.assertEqual(P.stats["pf_stale"], 0)
        self.assertEqual(P.jit_release_due(now=start_at + 1.0), 0, "the releaser drops it")
        self.assertEqual((P.stats["pf_jit_gone"], P.stats["pf_jit_released"], P.stats["pf_jit_never"]), (1, 0, 1))
        self.assertTrue(P._pq.empty()); self.assertEqual(P.stats["pf_jit_held_bytes"], 0); self.assertEqual(P.stats["pf_backlog_bytes"], 0)
        self.assertEqual(cpu.allocs, [], "nothing was read"); self.assertEqual(cpu.pins, []); self.assertEqual(P.stats["pf_pinned_bytes"], 0)
        self.assertEqual(P.before_admission(eng, "cmpl-4"), 0); self.assertEqual(P.stats["pf_jit_never"], 1)

    def test_admitted_after_its_release_and_before_its_read_it_is_late_and_stale(self):
        self.drive()
        n, eng, lid, cpu = self.offer("cmpl-5", 18.0)
        P.jit_release_due(now=P._jit_heap[0][0] + 0.01)
        self.assertEqual(P.before_admission(eng, "cmpl-5"), 0)
        self.assertEqual((P.stats["pf_jit_late_at_adm"], P.stats["pf_jit_done_at_adm"], P.stats["pf_jit_never"]), (1, 0, 0))
        self.assertEqual(P.serve_one(P._pq.get_nowait()), [])
        self.assertEqual(P.stats["pf_stale"], 1); self.assertNotIn("cmpl-5", P._pending); self.assertEqual(cpu.pins, [])

    def test_an_entry_that_expired_while_held_is_dropped_and_its_pins_released(self):
        self.drive()
        n, eng, lid, cpu = self.offer("cmpl-6", 18.0)
        self.assertEqual(P.sweep(cpu, now=time.time() + 500.0), 0)                # the entry is past its TTL: gone, nothing was pinned
        self.assertNotIn("cmpl-6", P._pending)
        self.assertEqual(P.jit_release_due(now=time.time() + 600.0), 0)
        self.assertEqual(P.stats["pf_jit_gone"], 1); self.assertIn(lid, eng.unpinned); self.assertEqual(P.stats["pf_jit_held_bytes"], 0)

    def test_held_preloads_are_released_by_start_time_and_served_earliest_deadline_first(self):
        self.drive()
        for rid, w in (("cmpl-a", 30.0), ("cmpl-b", 12.0), ("cmpl-c", 20.0)):
            self.assertEqual(self.offer(rid, w)[0], 4)
        self.assertEqual([h[2][4] for h in sorted(P._jit_heap)], ["cmpl-b", "cmpl-c", "cmpl-a"])
        now = time.time()
        self.assertEqual(P.jit_release_due(now=now + 12.0 - 4.85 + 0.2), 1)       # only b is due
        self.assertEqual(P.jit_release_due(now=now + 60.0), 2)
        self.assertEqual([P._pq.get_nowait()[4] for _ in range(3)], ["cmpl-b", "cmpl-c", "cmpl-a"], "the deadline queue: earliest deadline first")

    def test_a_held_preload_is_not_charged_to_the_next_arrivals_fit(self):
        """The fit charges the drive's queue. Held, the first preload is not in it: a second hit whose own read fits its wait is accepted
        -- with the first one's bytes in the backlog (as at arrival, unstarted) the same hit is refused."""
        self.drive()
        self.assertEqual(self.offer("cmpl-7", 18.0)[0], 4)
        n2 = self.offer("cmpl-8", 1.7)[0]                                         # budget 0.8 x 1.7 = 1.36 s; own read 0.85 s; with 600 MB ahead 1.65 s
        self.assertEqual(n2, 4); self.assertEqual(P.stats["pf_rr_skip_fit"], 0)
        P.JIT_ON = False
        _clear(); T.reset()
        for k in self.added:
            P.stats[k] = 0
        self.drive()
        self.assertEqual(self.offer("cmpl-7", 18.0)[0], 4)                        # at arrival: queued at once, in the backlog
        self.assertEqual(self.offer("cmpl-8", 1.7)[0], 0); self.assertEqual(P.stats["pf_rr_skip_fit"], 1)

    def test_without_the_switch_nothing_is_held_and_no_counter_moves(self):
        P.JIT_ON = False
        self.drive()
        n, eng, lid, cpu = self.offer("cmpl-9", 18.0)
        self.assertEqual(n, 4); self.assertEqual(P._jit_heap, [])
        self.assertEqual(P._pq.get_nowait()[4], "cmpl-9"); self.assertEqual(P.stats["pf_backlog_bytes"], 600 * MB)
        self.assertEqual(P.before_admission(eng, "cmpl-9"), 0)
        self.assertEqual([P.stats[k] for k in JIT_KEYS], [0] * len(JIT_KEYS))
        self.assertNotIn("RLKV-PF-JIT", self.out.getvalue())

    def test_the_levers_alone_hold_too_at_the_fits_rate(self):
        P.RATE_RULE = False
        t0 = time.time()
        n, eng, lid, cpu = self.offer("cmpl-10", 18.0)                            # the fit's rate: R_S 2,000 MB/s -> 0.3 s + the wait 0.05 s
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_jit_delayed"], 1); self.assertEqual(P.stats["pf_backlog_bytes"], 0)
        self.assertAlmostEqual(P._jit_heap[0][0] - t0, 18.0 - 0.35 - 4.0, delta=0.2)
        self.assertFalse(P._jit_heap[0][3], "not under the throughput rule: no headroom queue")
        P.jit_release_due(now=P._jit_heap[0][0] + 0.01)
        self.assertEqual(P.stats["pf_backlog_bytes"], 600 * MB); self.assertNotIn("cmpl-10", P._rr_queue)

    def test_the_releaser_thread_releases_by_the_wall_clock(self):
        self.drive()
        P._jit_started[0] = False
        real = P.JIT_MARGIN_S
        P.JIT_MARGIN_S = 1.0
        try:
            n, eng, lid, cpu = self.offer("cmpl-11", 2.3)                         # held ~0.45 s (2.3 - 0.85 - 1.0)
            self.assertEqual(P.stats["pf_jit_delayed"], 1); self.assertTrue(P._pq.empty())
            item = P._pq.get(timeout=60.0)                            # generous: the suite may share the box with other work
        finally:
            P.JIT_MARGIN_S = real
        self.assertEqual(item[4], "cmpl-11"); self.assertEqual(P.stats["pf_jit_released"], 1)
        self.assertGreaterEqual(time.time(), item[0] - 2.3 + 0.3, "not before its start time")


class ThePinnedMemoryOverTime(Fakes):
    JIT, ACCT = False, True

    def clock(self, t):
        self.t = [t]
        P.time = types.SimpleNamespace(time=lambda: self.t[0], monotonic=time.monotonic, sleep=time.sleep)

    def test_the_tick_integrates_the_level_held_since_the_last_one(self):
        with P._lock:
            P._acct_tick(now=100.0)
            P.stats["pf_pinned_bytes"] = 1024 ** 3; P._inflight_alloc[0] = 512 * MB
            P._acct_tick(now=110.0)                                               # 1 GiB pinned (+ 0.5 GiB in flight) for 10 s
            P.stats["pf_pinned_bytes"] = 0; P._inflight_alloc[0] = 0
            P._acct_tick(now=200.0)                                               # then nothing for 90 s
        self.assertEqual(P.stats["pf_pin_mbs"], int(1024 ** 3 * 10 / 1e6)); self.assertEqual(P.stats["pf_hold_mbs"], int(1.5 * 1024 ** 3 * 10 / 1e6))
        self.assertEqual(P.stats["pf_pin_peak_bytes"], 1024 ** 3); self.assertEqual(P.stats["pf_hold_peak_bytes"], 1024 ** 3 + 512 * MB)
        self.assertEqual(P.stats["pf_acct_ms"], 100000)

    def test_through_the_real_path_a_preload_pinned_for_ten_seconds(self):
        self.drive()
        self.clock(time.time())
        t0 = self.t[0]
        n, eng, lid, cpu = self.offer("cmpl-20", 18.0)                            # at arrival (no just-in-time start in this arm)
        self.assertEqual(len(P.serve_one(P._pq.get_nowait())), 4)
        self.assertEqual(P.stats["pf_pinned_bytes"], 600 * MB)
        self.t[0] = t0 + 10.0
        self.assertEqual(P.before_admission(eng, "cmpl-20"), 4)
        self.assertEqual(P.stats["pf_pin_mbs"], int(600 * MB * 10 / 1e6)); self.assertEqual(P.stats["pf_pin_peak_bytes"], 600 * MB)
        self.assertEqual(P.stats["pf_hold_mbs"], P.stats["pf_pin_mbs"], "on this clock the read took no time")
        self.assertEqual(P.stats["pf_hold_peak_bytes"], 600 * MB, "the buffers in flight were seen at the tick that ended them")
        with P._lock:
            P._acct_tick(now=t0 + 60.0)
        self.assertEqual(P.stats["pf_pin_mbs"], int(600 * MB * 10 / 1e6), "nothing pinned after the admission")
        self.assertEqual(P.stats["pf_acct_ms"], 60000)

    def test_a_just_in_time_preload_pins_for_seconds_where_the_arrival_one_pins_for_the_wait(self):
        """The experiment's second outcome on the fakes: the same request, admitted 18 s after arrival -- pinned 18 s at arrival, ~4.85 s
        when its read starts just in time."""
        got = {}
        for jit in (False, True):
            _clear(); T.reset()
            for k in self.added:
                P.stats[k] = 0
            P._acct.update(t=None, t0=None, pin=0.0, hold=0.0)
            P.JIT_ON = jit
            self.drive(); self.clock(time.time()); t0 = self.t[0]
            n, eng, lid, cpu = self.offer("cmpl-21", 18.0)
            if jit:
                self.t[0] = P._jit_heap[0][0]
                self.assertEqual(P.jit_release_due(now=self.t[0]), 1)
                self.drive()
            self.assertEqual(len(P.serve_one(P._pq.get_nowait(), now=time.time())), 4)
            self.t[0] = t0 + 18.0
            P.before_admission(eng, "cmpl-21")
            got[jit] = P.stats["pf_pin_mbs"]
        self.assertAlmostEqual(got[False], 600 * MB * 18.0 / 1e6, delta=5); self.assertAlmostEqual(got[True], 600 * MB * 4.85 / 1e6, delta=150)
        self.assertLess(got[True], 0.3 * got[False])

    def test_without_the_switch_the_tick_is_never_called(self):
        P.PIN_ACCT = False
        self.drive()
        n, eng, lid, cpu = self.offer("cmpl-22", 18.0)
        P.serve_one(P._pq.get_nowait()); P.before_admission(eng, "cmpl-22")
        self.assertIsNone(P._acct["t"]); self.assertEqual(P.stats["pf_pin_mbs"], 0)


class OnTheRealClasses(unittest.TestCase):
    BASE = dict(FULL_SYSTEM, RLKV_SCHED_KEY="t283test", LMCACHE_MAX_LOCAL_CPU_SIZE="2")

    @unittest.skipUnless(os.path.exists(T.LM), "the serving environment is not on this box")
    def test_the_banners_only_under_their_variables(self):
        run = lambda env: (lambda r: r.stdout + r.stderr)(T._run_lm("pass", env))  # noqa: E731
        off = run(dict(self.BASE))
        self.assertIn("PREFETCH AT ARRIVAL ACTIVE", off); self.assertIn("pinned at most 1.0 GB of the 2 GB tier", off)
        self.assertNotIn("JUST IN TIME", off); self.assertNotIn("PINNED MEMORY ACCOUNTING", off)
        on = run(dict(self.BASE, RLKV_PREFETCH_JIT="1", RLKV_PREFETCH_JIT_MARGIN_S="4", RLKV_PREFETCH_PIN_ACCT="1"))
        self.assertIn("PREFETCH JUST IN TIME ACTIVE margin_s=4 ", on); self.assertNotIn("JUST IN TIME NOT ACTIVE", on)
        self.assertIn("PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=1073741824 ", on)
        self.assertIn("PREFETCH RATE RULE ACTIVE", on)
        acct = run(dict(self.BASE, RLKV_PREFETCH_PIN_ACCT="1", LMCACHE_MAX_LOCAL_CPU_SIZE="4"))
        self.assertIn("PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=2147483648 ", acct); self.assertNotIn("JUST IN TIME", acct)
        refused = run(dict(self.BASE, RLKV_PREFETCH_JIT="1", RLKV_PREFETCH_OUTCOME="0.8"))
        self.assertIn("PREFETCH JUST IN TIME NOT ACTIVE", refused); self.assertNotIn("JUST IN TIME ACTIVE", refused)


# ------------------------------------------------------------------------------------------------------------- the effect gate
def serve_text(jit=True, delayed=40, done=30, never=5, acct=True, budget=1073741824, stat_budget=None, pin_mbs=5000, shutdown=False):
    lines = ["model='unsloth/Llama-3.1-8B-Instruct'", "RLKV: SCHED RULE ACTIVE", "RLKV: TERM TIMERS ACTIVE", "RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE",
             "RLKV: PREFETCH AT ARRIVAL ACTIVE -- pinned at most 1.0 GB of the 2 GB tier",
             "RLKV: PREFETCH LEVERS ACTIVE", "RLKV: PREFETCH RATE RULE ACTIVE window_s=20 stale_s=60 min_reads=2 batch=4"]
    if jit:
        lines.append("RLKV: PREFETCH JUST IN TIME ACTIVE margin_s=4 -- held (T283)")
    if acct:
        lines.append("RLKV: PREFETCH PINNED MEMORY ACCOUNTING ACTIVE budget_bytes=%d -- accounting only (T283)" % budget)
    st = ("pf_sent=300 pf_promoted_keys=900 pf_admit_cpu_only=120 pf_admits_seen=300 pf_fit_checked=200 pf_rr_checks=200 pf_rr_started=90 "
          "pf_rr_reads=400 pf_disk_keys=5000 pf_full_samples=50 pf_unpinned_at_admission=%d pf_stale=4" % done)
    if acct:
        st += " pf_acct=1 pf_budget_bytes=%d pf_pin_mbs=%d pf_hold_mbs=%d pf_pin_peak_bytes=900000000" % (budget if stat_budget is None else stat_budget, pin_mbs, pin_mbs + 9)
    if jit or delayed:
        st += (" pf_jit_on=1 pf_jit_delayed=%d pf_jit_at_once=3 pf_jit_never=%d pf_jit_released=%d pf_jit_gone=%d pf_jit_done_at_adm=%d "
               "pf_jit_late_at_adm=2 pf_jit_delay_ms_sum=%d pf_jit_delay_ms_max=15000" % (delayed, never, max(0, delayed - never), never, done, delayed * 13000))
    lines.append("(Worker_TP0 pid=11) RLKV-PF-STATS pf_on=1 " + st)
    if shutdown:
        lines.append("[shutdown] API server: shutdown triggered")
    return "\n".join(lines) + "\n"


def jit_lines(text, n=300):
    v, lines = G._judge("lm_zxvj2_s16b4", text, n, lmcache=True)
    return [l for l in lines if "just-in-time" in l or "just in time" in l or "pinned" in l or "pf_jit" in l]


class TheEffectGate(unittest.TestCase):
    def fails(self, text, n=300):
        return [l for l in jit_lines(text, n) if l.startswith("  FAIL")]

    def test_a_just_in_time_arm_that_acts_passes(self):
        got = jit_lines(serve_text())
        self.assertEqual([l for l in got if l.startswith("  FAIL")], [])
        self.assertTrue(any("pf_jit_delayed=40" in l and l.startswith("  PASS") for l in got), got)
        self.assertTrue(any("pf_jit_done_at_adm=30" in l and l.startswith("  PASS") for l in got), got)
        self.assertTrue(any("pf_budget_bytes=1073741824" in l and l.startswith("  PASS") for l in got), got)
        self.assertTrue(any("pf_pin_mbs=5000" in l and l.startswith("  PASS") for l in got), got)

    def test_present_but_nothing_held_fails_at_the_end_and_is_a_note_before_anything_was_accepted(self):
        ended = serve_text(delayed=0, done=0, never=0, shutdown=True)
        self.assertTrue(any("nothing was held" in l for l in self.fails(ended)), jit_lines(ended))
        live = serve_text(delayed=0, done=0, never=0).replace("pf_jit_at_once=3", "pf_jit_at_once=0")
        self.assertEqual([l for l in self.fails(live) if "pf_jit" in l], [])
        self.assertTrue(any(l.startswith("  NOTE") and "no preload accepted yet" in l for l in jit_lines(live)))

    def test_held_but_none_done_at_admission_fails(self):
        t = serve_text(delayed=40, done=0, never=40, shutdown=True)
        self.assertTrue(any("pf_jit_done_at_adm=0" in l for l in self.fails(t)), jit_lines(t))

    def test_nothing_is_judged_before_300_requests(self):
        self.assertEqual([l for l in jit_lines(serve_text(delayed=0, done=0), n=100) if "pf_jit" in l], [])

    def test_the_switch_refused_fails(self):
        t = serve_text(jit=False, delayed=0) + "RLKV: PREFETCH JUST IN TIME NOT ACTIVE -- needs the levers (T283)\n"
        self.assertTrue(any("NOT ACTIVE" in l for l in self.fails(t)))

    def test_an_arrival_time_arm_shows_no_delayed_start(self):
        clean = serve_text(jit=False, delayed=0)
        self.assertEqual(self.fails(clean), [])
        dirty = serve_text(jit=False, delayed=7)
        self.assertTrue(any("without the just-in-time banner shows pf_jit_delayed=7" in l for l in self.fails(dirty)), jit_lines(dirty))

    def test_the_budget_in_the_stats_must_be_the_banners(self):
        t = serve_text(stat_budget=2147483648)
        self.assertTrue(any("pf_budget_bytes=2147483648 (banner 1073741824)" in l for l in self.fails(t)), jit_lines(t))

    def test_pinned_preloads_with_an_integral_that_never_moved_fail(self):
        self.assertTrue(any("the integral never moved" in l for l in self.fails(serve_text(pin_mbs=0))))

    def test_an_arm_without_either_banner_is_judged_as_before(self):
        plain = serve_text(jit=False, delayed=0, acct=False)
        self.assertEqual(jit_lines(plain), [l for l in jit_lines(plain) if "pf_jit" not in l and "pf_budget" not in l and "pf_pin_mbs" not in l])


if __name__ == "__main__":
    unittest.main()
