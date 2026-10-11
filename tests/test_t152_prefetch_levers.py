"""T152 (2026-10-11): the prefetch's three levers -- lmcache_hook/rlkv_prefetch.py with RLKV_PREFETCH_LEVERS=1.

Pinned here, and why:
  * (a) the wait is PREDICTED by Little's law from the scheduler's own admissions (ahead + 1 over admissions per second in the
    window); no rate yet means no lookup at all -- a prefetch that cannot say whether it fits is T150's blind one;
  * the prediction travels inside the lookup id and parses back; a T150 id (no prediction) still parses to its request id;
  * (a)+(b) the worker promotes only the PREFIX of the hit's disk chunks whose transfer, priced as the rule prices a load (W_S plus
    bytes over R_S), fits the share of the predicted wait, AFTER the promotions already queued ahead are charged; nothing fits or
    no drive rate: the prefetch lookup's pins are released at once and nothing is queued;
  * (c) a deadline queue served by parallel promoters: a request admitted before its turn is stale, one whose deadline can no
    longer be met is trimmed or skipped, the backlog is released either way; parallel promoters never overrun the pinned budget;
  * the predictor is measured at admission (predicted against actual wait);
  * with the levers OFF the module is T150's (tests/test_rlkv_prefetch.py runs unchanged), and the effect gate asks a levers arm
    for its two counters at 300 requests.
"""
import os
import sys
import threading
import time
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "lmcache_hook")); sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import test_rlkv_prefetch as T  # noqa: E402  (the fakes and reset)
P, S = T.P, T.S
MB = T.MB


class Levers(unittest.TestCase):
    def setUp(self):
        T.reset()
        with P._lock:
            P._adm.clear(); P.stats["pf_backlog_bytes"] = 0
        while not P._pq.empty():
            P._pq.get_nowait()
        self._lev = P.LEVERS; P.LEVERS = True
        self._rs, self._ws = S._rates.get("S"), S._gate_wait_s
        S._rates["S"] = 1000 * MB; S._gate_wait_s = lambda: 0.0     # 1,000 MB/s per read, no drive wait

    def tearDown(self):
        P.LEVERS = self._lev; S._rates["S"] = self._rs; S._gate_wait_s = self._ws


class TheWaitPredictor(Levers):
    def test_no_rate_before_enough_admissions_then_admissions_per_second(self):
        P.note_admissions(3, now=100.0)
        self.assertIsNone(P.admission_rate(now=101.0))
        P.note_admissions(5, now=104.0)
        self.assertAlmostEqual(P.admission_rate(now=104.0), 8 / 4.0)
        self.assertIsNone(P.admission_rate(now=170.0, window=60), "admissions older than the window are dropped")

    def test_littles_law_ahead_plus_one_over_the_rate(self):
        self.assertAlmostEqual(P.predicted_wait_s(9, 2.0), 5.0)
        self.assertAlmostEqual(P.predicted_wait_s(0, 4.0), 0.25)
        self.assertIsNone(P.predicted_wait_s(3, None)); self.assertIsNone(P.predicted_wait_s(3, 0))

    def test_the_prediction_travels_in_the_lookup_id(self):
        lid = P.make_lid("rlkv000123", 4.2)
        self.assertEqual(lid, "rlkvpf:rlkv000123|w=4200")
        self.assertEqual(P.parse_lid(lid), ("rlkv000123", 4.2))
        self.assertEqual(P.parse_lid("rlkvpf:rlkv000123"), ("rlkv000123", None), "a T150 id still parses")
        self.assertEqual(P.make_lid("r1"), "rlkvpf:r1")

    def test_no_rate_means_no_lookup(self):
        c = T.FakeClient()
        self.assertIsNone(P.at_arrival(T.sched(4, 4, 3, c), T.req("r1")))
        self.assertEqual(c.calls, []); self.assertEqual(P.stats["pf_no_rate"], 1)

    def test_with_a_rate_the_lookup_carries_the_predicted_wait_and_the_note_measures_it(self):
        P.note_admissions(20, now=time.monotonic() - 10)            # 20 admissions over the last 10 s: 2 per second
        c = T.FakeClient()
        P.at_arrival(T.sched(4, 4, 5, c), T.req("r1"))               # 4 ahead -> (4 + 1) / 2 = 2.5 s
        self.assertEqual(len(c.calls), 1)
        rid, pred = P.parse_lid(c.calls[0][1])
        self.assertEqual(rid, "r1"); self.assertAlmostEqual(pred, 2.5, delta=0.3)
        t_arr, pred_ms = P._sent["r1"]
        with P._lock:
            P._sent["r1"] = (t_arr - 3.0, pred_ms)                   # admitted three seconds after arrival
        self.assertEqual(P.pf_note("r1", 13, 0), " pf=1")
        self.assertEqual(P.stats["pf_pred_n"], 1)
        self.assertAlmostEqual(P.stats["pf_actual_ms_sum"] / 1000.0, 3.0, delta=0.2)
        self.assertEqual(P.stats["pf_abs_err_ms_sum"], abs(P.stats["pf_actual_ms_sum"] - P.stats["pf_pred_ms_sum"]))


class TheFit(Levers):
    def test_the_prefix_that_fits_the_share_of_the_wait(self):
        sizes = [100 * MB] * 10                                      # 0.1 s each at 1,000 MB/s
        self.assertEqual(P.fit_prefix(sizes, 1.0, 1000 * MB, frac=0.8), 8)
        self.assertEqual(P.fit_prefix(sizes, 1.0, 1000 * MB, wait_s=0.3, frac=0.8), 5, "the drive's own wait comes first")
        self.assertEqual(P.fit_prefix(sizes, 1.0, 1000 * MB, backlog_bytes=400 * MB, frac=0.8), 4, "(b) the backlog is charged first")
        self.assertEqual(P.fit_prefix(sizes, 0.05, 1000 * MB, frac=0.8), 0)
        self.assertEqual(P.fit_prefix(sizes, 1.0, None), 0); self.assertEqual(P.fit_prefix(sizes, None, 1000 * MB), 0)

    def _lookup(self, n, size, pred_s):
        eng, cpu, disk, keys = T.world(n=n, size=size)
        lid = P.make_lid("r1", pred_s)
        eng.lookup_pins = {lid: {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}}
        P._promoter_started = True                                    # keep the promoters out: inspect the queue
        return eng, keys, lid, P.after_prefetch_lookup(eng, lid, 13)

    def test_a_hit_that_fits_in_part_is_trimmed_and_queued_by_deadline(self):
        eng, keys, lid, n = self._lookup(10, 100 * MB, 0.5)          # 0.4 s budget: four chunks
        self.assertEqual(n, 4); self.assertEqual(P.stats["pf_trimmed"], 1); self.assertEqual(P.stats["pf_fit_checked"], 1)
        deadline, _seq, _e, qlid, rid, qkeys, nbytes = P._pq.get_nowait()
        self.assertEqual((qlid, rid, qkeys, nbytes), (lid, "r1", keys[:4], 400 * MB))
        self.assertAlmostEqual(deadline, time.time() + 0.5, delta=0.5)
        self.assertEqual(P.stats["pf_backlog_bytes"], 400 * MB); self.assertEqual(eng.unpinned, [])

    def test_nothing_fits_releases_the_pins_at_once(self):
        eng, keys, lid, n = self._lookup(3, 1000 * MB, 0.5)
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_skip_no_fit"], 1); self.assertEqual(eng.unpinned, [lid]); self.assertTrue(P._pq.empty())

    def test_no_drive_rate_releases_the_pins_at_once(self):
        S._rates["S"] = None
        eng, keys, lid, n = self._lookup(3, MB, 5.0)
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_skip_no_rate"], 1); self.assertEqual(eng.unpinned, [lid])

    def test_the_backlog_shrinks_the_next_fit(self):
        self._lookup(10, 100 * MB, 0.5)                                # queues 400 MB
        eng, keys, lid, n = self._lookup(10, 100 * MB, 0.5)            # 0.4 s budget - 0.4 s backlog: nothing
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_skip_no_fit"], 1)


class TheDeadlineQueue(Levers):
    def _item(self, n=4, size=100 * MB, deadline_in=5.0, state="queued"):
        eng, cpu, disk, keys = T.world(n=n, size=size)
        lid = P.make_lid("r1", deadline_in)
        eng.lookup_pins = {lid: {"LocalCPUBackend": [], "LocalDiskBackend": list(keys)}}
        with P._lock:
            P._pending["r1"] = {"state": state, "keys": [], "bytes": 0, "t": time.time()}
            P.stats["pf_backlog_bytes"] += n * size
        return (time.time() + deadline_in, 1, eng, lid, "r1", keys, n * size), eng, cpu, keys

    def test_an_admitted_request_is_stale_and_its_backlog_released(self):
        item, eng, cpu, keys = self._item(state="admitted")
        self.assertEqual(P.serve_one(item), []); self.assertEqual(P.stats["pf_stale"], 1)
        self.assertEqual(P.stats["pf_backlog_bytes"], 0); self.assertIn(item[3], eng.unpinned); self.assertEqual(cpu.pins, [])

    def test_a_missed_deadline_is_skipped_and_a_tight_one_trimmed(self):
        item, eng, cpu, keys = self._item(deadline_in=-1.0)
        self.assertEqual(P.serve_one(item), []); self.assertEqual(P.stats["pf_skip_late"], 1)
        self.assertEqual(P.stats["pf_backlog_bytes"], 0); self.assertIn(item[3], eng.unpinned)
        T.reset(); P.stats["pf_backlog_bytes"] = 0
        item, eng, cpu, keys = self._item(deadline_in=0.25)            # 0.25 s at 0.1 s per chunk: two of four
        stored = P.serve_one(item)
        self.assertEqual(stored, keys[:2]); self.assertEqual(P.stats["pf_backlog_bytes"], 0)

    def test_a_feasible_request_is_promoted_whole(self):
        item, eng, cpu, keys = self._item(deadline_in=10.0)
        self.assertEqual(P.serve_one(item), keys); self.assertEqual(sorted(cpu.pins), sorted(keys))

    def test_parallel_promoters_never_overrun_the_pinned_budget(self):
        class SlowDisk(T.FakeDisk):
            def _load_chunk_into_memory(self, key, path, memory_obj):
                time.sleep(0.05); return super()._load_chunk_into_memory(key, path, memory_obj)
        stored = []
        def run(rid):
            keys = [f"{rid}-k{i}" for i in range(4)]
            disk = SlowDisk({k: T.Meta(MB, f"/t/{k}") for k in keys}); cpu = T.FakeCPU()
            eng = T.FakeEngine(cpu, disk, {"rlkvpf:" + rid: {"LocalDiskBackend": keys}})
            with P._lock:
                P._pending[rid] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time()}
            stored.append(P.promote(eng, "rlkvpf:" + rid, rid, keys, budget=5 * MB))
        ts = [threading.Thread(target=run, args=(f"r{i}",)) for i in range(2)]
        for t in ts: t.start()
        for t in ts: t.join()
        self.assertLessEqual(sum(len(x) for x in stored) * MB, 5 * MB, "two promoters, one budget")
        self.assertEqual(P._inflight_alloc[0], 0)


class TheSwitch(unittest.TestCase):
    def test_every_lever_variable_is_stamped_and_off_by_default(self):
        src = open(os.path.join(REPO, "lmcache_hook", "rlkv_prefetch.py")).read()
        for v in ("RLKV_PREFETCH_LEVERS", "RLKV_PREFETCH_FIT_FRAC", "RLKV_PREFETCH_PARALLEL", "RLKV_PREFETCH_RATE_WINDOW_S"):
            self.assertIn(v, src)
        self.assertIn('LEVERS = os.environ.get("RLKV_PREFETCH_LEVERS", "0") == "1"', src)
        self.assertIn("PREFETCH LEVERS ACTIVE", src)

    def test_with_the_levers_off_the_t150_queue_is_used(self):
        T.reset(); lev = P.LEVERS; P.LEVERS = False
        try:
            eng, cpu, disk, keys = T.world(n=3)
            P._promoter_started = True
            self.assertEqual(P.after_prefetch_lookup(eng, "rlkvpf:r1", 13), 3)
            self.assertFalse(P._q.empty()); self.assertTrue(P._pq.empty())
        finally:
            P.LEVERS = lev
            while not P._q.empty():
                P._q.get_nowait()


@unittest.skipUnless(T.HAVE_LM, "no lmcache venv")
class OnTheRealClasses(unittest.TestCase):
    def test_the_scheduler_output_names_its_admissions_and_the_install_wraps_schedule(self):
        code = T.INSTALL_CODE.replace('print(json.dumps({', 'print(json.dumps({"schedule_wrapped": Scheduler.schedule.__module__ == "rlkv_prefetch", '
                                                         '"new_reqs": "scheduled_new_reqs" in __import__("vllm.v1.core.sched.output", fromlist=["x"]).SchedulerOutput.__dataclass_fields__, ')
        r = T._run_lm(code, {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_LEVERS": "1", "RLKV_SCHED_RULE": "1", "RLKV_SCHED_KEY": "t152"})
        self.assertIn("PREFETCH LEVERS ACTIVE", r.stdout, r.stdout + r.stderr)
        import json
        out = json.loads([l for l in r.stdout.splitlines() if l.startswith("{")][-1])
        self.assertTrue(out["schedule_wrapped"]); self.assertTrue(out["new_reqs"]); self.assertTrue(out["first"]); self.assertTrue(out["second"])

    def test_without_the_levers_schedule_is_not_wrapped(self):
        code = T.INSTALL_CODE.replace('print(json.dumps({', 'print(json.dumps({"schedule_wrapped": Scheduler.schedule.__module__ == "rlkv_prefetch", ')
        r = T._run_lm(code, {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_RULE": "1", "RLKV_SCHED_KEY": "t152"})
        import json
        out = json.loads([l for l in r.stdout.splitlines() if l.startswith("{")][-1])
        self.assertFalse(out["schedule_wrapped"]); self.assertNotIn("PREFETCH LEVERS ACTIVE", r.stdout)


class TheEffectGate(T.TheEffectGate):
    LEV = "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\nRLKV: PREFETCH LEVERS ACTIVE -- x\n"

    def test_a_levers_arm_with_its_two_counters_passes_and_reports_the_predictor(self):
        v, lines = self.judge(self.HEAD + self.LEV + self.SCHED + self.pf(pf_admits_seen=400, pf_fit_checked=90, pf_skip_no_fit=30,
                                                                          pf_pred_n=80, pf_pred_ms_sum=400000, pf_actual_ms_sum=480000, pf_abs_err_ms_sum=120000))
        self.assertFalse(any("FAIL" in x and "lever" in x.lower() for x in lines), lines)
        self.assertTrue(self._has(lines, "PASS  the levers fit each hit to its predicted wait: pf_fit_checked=90"), lines)
        self.assertTrue(self._has(lines, "the wait predictor at admission: predicted 5.00 s, actual 6.00 s, mean absolute error 1.50 s over 80"), lines)

    def test_a_levers_arm_that_never_weighed_a_hit_or_never_saw_an_admission_fails(self):
        for kw, needle in ((dict(pf_admits_seen=400, pf_fit_checked=0), "pf_fit_checked=0"), (dict(pf_admits_seen=0, pf_fit_checked=5), "pf_admits_seen=0")):
            v, lines = self.judge(self.HEAD + self.LEV + self.SCHED + self.pf(**kw))
            self.assertEqual(v, "FAIL", lines); self.assertTrue(self._has(lines, needle), lines)

    def test_a_t150_arm_is_not_asked_for_the_levers(self):
        v, lines = self.judge(self.HEAD + "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\n" + self.SCHED + self.pf())
        self.assertFalse(any("lever" in x.lower() for x in lines), lines)


if __name__ == "__main__":
    unittest.main()
