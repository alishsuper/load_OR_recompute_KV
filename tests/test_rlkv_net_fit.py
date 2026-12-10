"""T285 (12-10), the hook: DECISION 2 FETCHES WHAT FITS -- lmcache_hook/rlkv_net_fit.py and its lines in rlkv_prefetch.py
(RLKV_PREFETCH_NET_TWIN_GATE=fit, RLKV_PREFETCH_NET_SELF_GATE=fit).

Pinned here, and why:
  * THE RULE: K = the largest n with (backlog + n x chunk) / rate within FIT_FRAC of the predicted wait -- the deadline gate's own
    comparison solved for n (a hit the deadline gate would start whole is kept whole; one it would refuse keeps its prefix);
  * ONE NUMBER FOR EVERY WORKER: the scheduler computes it at arrival from the workers' books (backlog, chunk size, rate samples;
    the smallest over the workers) and it rides LAST in the lookup id ("|k="); every older reader of the id still reads its field;
    two workers with different backlogs and rates of their own keep the SAME number of chunks;
  * THE WORKER: the first K remote chunks in order; K >= the hit: whole, exactly as today; K = 0: nothing, the lookup's pins
    released; no number: whole (no chunk measured yet). A cut preload charges the backlog and the pinned budget with what it
    fetches only; it stops at admission, waits for the guard before each chunk, and at its start is CUT AGAIN (not dropped) when
    the path turned busy while it was queued -- dropped only when not one chunk fits the time left;
  * "deadline" and "skip" are untouched: no number in their ids, no counter of the fit in their stats line, their banners;
  * AT ADMISSION a prefix IS a shorter CPU hit: on LMCache 0.5.4's real StorageManager against a real lm:// server on localhost,
    4 of 6 chunks preloaded read {LocalCPUBackend: 4, RemoteBackend: 2}, decision 1 then prices only the 2; a chunk fetched behind
    a gap is not part of the hit (so the chunks must be a contiguous prefix from the first remote chunk);
  * the banners and the install on the real classes; every counter of the fit.
Nothing here starts an engine or touches a GPU; the real server runs on localhost."""
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK); sys.path.insert(0, os.path.join(REPO, "tests")); sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401
import test_rlkv_prefetch as T  # noqa: E402
import test_network_twin_rule as TW  # noqa: E402
import test_network_tier_kv_server as KV  # noqa: E402
import test_network_preload_hook as H  # noqa: E402
import test_network_self_gate as SG  # noqa: E402
import rlkv_net_fit as NF  # noqa: E402

P, S, MB = T.P, T.S, T.MB
LM, HAVE_LM = T.LM, T.HAVE_LM
ENV = H.ENV
CH = 17 * MB                                # one chunk of Llama-3.1-8B on one of two workers


def clear_books():
    for n in os.listdir(S.DIR):
        if n.startswith("rlkv_netfit."):
            os.unlink(os.path.join(S.DIR, n))
    NF.forget_names()


def book(rank, backlog=0, chunk=CH, r_s=None, s_ts=None, last=None):
    NF.write_book(S.DIR, S.KEY, rank, backlog, chunk, r_s, s_ts, last); NF.forget_names()


class FitOn(H.NetOn):
    """The module with the remote preload and the twin gate in fit mode for one test; the scheduler's rate is the test's."""
    MODE = "fit"
    RATE = (540e6, "quiet")

    def setUp(self):
        super().setUp()
        self.fit_saved = (P.NET_FIT, P._net_fit_rate, list(P._adm))
        P.NET_FIT = True
        P._net_fit_rate = lambda q, b, now: self.RATE
        with P._lock:
            P._adm.clear()
            for k in P.FIT_KEYS:
                P.stats[k] = 0
        clear_books()
        self.addCleanup(self.restore_fit)

    def restore_fit(self):
        P.NET_FIT, P._net_fit_rate, adm = self.fit_saved
        with P._lock:
            P._adm.clear(); P._adm.extend(adm)
            for k in P.FIT_KEYS:
                P.stats.pop(k, None)
        clear_books()

    def offer(self, k, n=13, pred_ms=20000, q=1, chunk=CH, rid="r1"):
        P._net["chunk"] = chunk
        lid = "rlkvpf:%s|w=%d|n=%d" % (rid, pred_ms, q) + ("" if k is None else "|k=%d" % k)
        eng, cpu, remote, keys, lid = H.world(n, size=chunk or MB, rid=rid, lid=lid)
        return eng, cpu, remote, keys, lid, P.after_prefetch_lookup(eng, lid, 256 * n)


# ============================================================================================ the rule
class TheRule(unittest.TestCase):
    def test_the_largest_number_of_chunks_inside_the_share_of_the_wait(self):
        self.assertEqual(NF.fit_chunks(CH, 540e6, 20.0, 0, 0.8), 484)             # quiet: 16 s x 540 MB/s over 17.8 MB
        self.assertEqual(NF.fit_chunks(CH, 67e6, 4.0, 0, 0.8), 12)                # 3.2 s x 67 MB/s = 214 MB: 12 chunks, not the 13th
        self.assertEqual(NF.fit_chunks(CH, 25e6, 10.0, 0, 0.8), 11)               # the left bandwidth: 8 s x 25 MB/s = 200 MB
        self.assertEqual(NF.fit_chunks(CH, 25e6, 0.5, 0, 0.8), 0)                 # 10 MB: not even one chunk

    def test_the_preloads_queued_ahead_are_charged_first(self):
        self.assertEqual(NF.fit_chunks(CH, 67e6, 20.0, 600 * MB, 0.8), 24)        # 16 s - 9.4 s ahead = 6.6 s
        self.assertEqual(NF.fit_chunks(CH, 67e6, 20.0, 900 * MB, 0.8), 7)         # 16 s - 14.1 s ahead = 1.9 s: the deadline gate refused this hit
        self.assertEqual(NF.fit_chunks(CH, 67e6, 20.0, 1100 * MB, 0.8), 0)        # the backlog alone passes the share

    def test_an_unknown_size_rate_or_wait_fits_nothing_and_the_cap_holds(self):
        for a in ((None, 1e8, 9.0), (0, 1e8, 9.0), (MB, None, 9.0), (MB, 0, 9.0), (MB, 1e8, None), (MB, 1e8, 0)):
            self.assertEqual(NF.fit_chunks(*a), 0, a)
        self.assertEqual(NF.fit_chunks(MB, 1e12, 100.0), NF.MAX_CHUNKS); self.assertEqual(NF.fit_chunks(MB, 1e12, 100.0, cap=7), 7)

    def test_it_is_the_deadline_gates_own_test_solved_for_n(self):
        rng = random.Random(285)
        for _ in range(4000):
            chunk = rng.choice((MB, CH, 16 * MB + 12345, 144 * 1024 * 256))
            rate = rng.choice((1.0, 25e6, 67e6, 97e6, 270e6, 540e6)) * rng.uniform(0.5, 1.5)
            wait = rng.uniform(0.05, 40.0); backlog = rng.choice((0, rng.randrange(0, 2000 * MB))); frac = rng.choice((0.8, 1.0))
            n = NF.fit_chunks(chunk, rate, wait, backlog, frac, cap=200)
            self.assertEqual(n, P.fit_prefix([chunk] * 200, wait, rate, 0.0, backlog, frac), (chunk, rate, wait, backlog, frac))
            for hit in (1, 13, 26):                              # a hit the deadline gate starts whole is kept whole; one it refuses is not
                self.assertEqual(P.net_fits(hit, chunk, rate, wait, backlog, frac), n >= hit)

    def test_the_cut_a_worker_makes_of_the_schedulers_number(self):
        self.assertEqual(NF.cut(13, None), (13, "blind")); self.assertEqual(NF.cut(13, 0), (0, "none"))
        self.assertEqual(NF.cut(13, 13), (13, "whole")); self.assertEqual(NF.cut(13, 484), (13, "whole")); self.assertEqual(NF.cut(13, 5), (5, "cut"))
        self.assertEqual(NF.cut(26, 13), (13, "cut")); self.assertEqual(NF.cut(1, 1), (1, "whole"))


# ============================================================================================ the lookup id
class TheLookupId(unittest.TestCase):
    def test_the_number_rides_last_and_every_older_field_still_reads(self):
        for pred, p_us, q, n, k in ((None, None, None, 1, 5), (12.345, None, None, 0, 0), (12.345, 287.0, 1, 1, 13), (3.0, 150.0, 0, 0, 1024)):
            lid = NF.with_k(P.net_lid(P.make_lid("cmpl-7-0", pred, p_us, q), n), k)
            self.assertTrue(lid.endswith("|n=%d|k=%d" % (n, k)), lid)
            self.assertEqual(NF.parse_k(lid), k); self.assertEqual(P.parse_lid_n(lid), n)
            self.assertEqual(P.parse_lid(lid), ("cmpl-7-0", None if pred is None else round(pred * 1000) / 1000.0))
            self.assertEqual(P.parse_lid_p(lid), p_us); self.assertEqual(P.parse_lid_q(lid), None if p_us is None else q)
        lid = NF.with_k(P.make_lid("r1", 4.0), 3)                 # no flag (a flag that could not be read): the number still reads
        self.assertEqual((lid, NF.parse_k(lid), P.parse_lid_n(lid), P.parse_lid(lid)), ("rlkvpf:r1|w=4000|k=3", 3, None, ("r1", 4.0)))

    def test_no_number_no_change(self):
        for lid in ("rlkvpf:abc", "rlkvpf:abc|w=1500", "rlkvpf:abc|w=1500|p=287|q=1", "rlkvpf:abc|w=1500|n=1", "rlkvpf:abc|n=0"):
            self.assertIsNone(NF.parse_k(lid)); self.assertEqual(NF.strip_k(lid), lid); self.assertEqual(NF.with_k(lid, None), lid)
        self.assertIsNone(NF.parse_k("rlkvpf:a|n=1|k=x")); self.assertEqual(P.parse_lid_n("rlkvpf:a|n=1|k=x"), 1)
        self.assertEqual(NF.with_k("rlkvpf:a", -3), "rlkvpf:a|k=0")


# ============================================================================================ the workers' books
class TheBooks(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); NF.forget_names(); self.addCleanup(NF.forget_names)

    def test_a_worker_writes_its_numbers_and_the_scheduler_reads_every_rank(self):
        self.assertEqual(NF.read_books(self.d, "arm"), [])
        self.assertTrue(NF.write_book(self.d, "arm", "0", 300 * MB, CH, 97e6, 1000.0, 80e6, now=time.time()))
        self.assertTrue(NF.write_book(self.d, "arm", "1", 0, None, None, None, None)); NF.forget_names()
        self.assertTrue(NF.write_book(self.d, "other", "0", 9 * MB, CH, 1e6, 1.0, 1e6))
        got = NF.read_books(self.d, "arm")
        self.assertEqual([(b["rank"], b["backlog"], b["chunk"], b["r_s_bps"], b["s_ts"], b["r_s_last_bps"]) for b in got],
                         [("0", 300 * MB, CH, 97e6, 1000.0, 80e6), ("1", 0, None, None, None, None)])
        self.assertEqual(sorted(os.listdir(self.d)), ["rlkv_netfit.arm.rank0.json", "rlkv_netfit.arm.rank1.json", "rlkv_netfit.other.rank0.json"],
                         "written atomically: no temporary file is left")

    def test_a_book_from_before_this_engine_started_is_not_read_and_an_old_one_of_this_run_is(self):
        NF.write_book(self.d, "arm", "0", 5 * MB, CH, 1e8, 1.0, 1e8, now=NF.T0 - 1.0)       # an earlier attempt under the same key
        NF.write_book(self.d, "arm", "1", 7 * MB, CH, 1e8, 1.0, 1e8, now=NF.T0 + 0.5); NF.forget_names()
        self.assertEqual([b["rank"] for b in NF.read_books(self.d, "arm", now=NF.T0 + 9999.0)], ["1"],
                         "a book does not go stale by age: it is rewritten whenever its worker's backlog changes")

    def test_an_unreadable_book_or_directory_reads_as_none(self):
        with open(NF.book_path(self.d, "arm", "0"), "w") as fh:
            fh.write("{not json")
        self.assertEqual(NF.read_books(self.d, "arm"), []); NF.forget_names()
        self.assertEqual(NF.read_books(os.path.join(self.d, "absent"), "arm"), [])
        self.assertFalse(NF.write_book(os.path.join(self.d, "absent"), "arm", "0", 0, CH, None, None, None))

    def test_the_number_is_the_slowest_workers(self):
        fast = {"rank": "0", "backlog": 0, "chunk": CH, "r": 540e6}; slow = {"rank": "1", "backlog": 900 * MB, "chunk": CH, "r": 67e6}
        k, det = NF.decide([fast, slow], 20.0, 0.8, lambda b: (b["r"], "own"))
        self.assertEqual((k, det["rank"], det["backlog"], det["rate"]), (7, "1", 900 * MB, 67e6))
        self.assertEqual(NF.decide([fast], 20.0, 0.8, lambda b: (b["r"], "quiet"))[0], 484)
        self.assertEqual(NF.decide([fast, dict(slow, r=None)], 20.0, 0.8, lambda b: (b["r"], "none"))[0], 0, "a worker without a rate fits nothing")
        self.assertEqual(NF.decide([dict(fast, chunk=None), dict(slow, chunk=0)], 20.0, 0.8, lambda b: (b["r"], "own")), (None, None),
                         "no worker has measured a chunk: no number")
        self.assertEqual(NF.decide([], 20.0, 0.8, lambda b: (1e9, "own")), (None, None))
        self.assertEqual(NF.decide([dict(fast, chunk=None), slow], 20.0, 0.8, lambda b: (b["r"], "own"))[0], 7, "the worker that has measured one decides")


# ============================================================================================ the scheduler, at arrival
class AtArrival(FitOn):
    def arrive(self, rid="r1", quiet=True, ahead=5):
        now = time.monotonic()
        with P._lock:
            P._adm.clear()
        for i in range(10):
            P.note_admissions(1, now - 10 + i)                    # about one admission a second: 4 ahead + itself = about 5 s
        P.net_gate_flag = lambda now=None, q=quiet: (q, H.rec(0.02 if q else 0.96))
        client = T.FakeClient()
        P.at_arrival(T.sched(4, 4, ahead, client), T.req(rid))
        return client.calls[0][1]

    def test_the_lookup_carries_the_number_behind_the_wait_and_the_flag(self):
        book("0", 0); book("1", 0)
        lid = self.arrive()
        self.assertRegex(lid, r"^rlkvpf:r1\|w=\d+\|n=1\|k=\d+$")
        pred = P.parse_lid(lid)[1]
        self.assertEqual(NF.parse_k(lid), NF.fit_chunks(CH, 540e6, pred, 0, P.FIT_FRAC)); self.assertGreater(NF.parse_k(lid), 26)
        st = P.stats
        self.assertEqual((st["pf_net_fit_checks"], st["pf_net_fit_sent_none"], st["pf_net_fit_sent_zero"], st["pf_net_fit_books"]), (1, 0, 0, 2))
        self.assertEqual((st["pf_net_gate_checks"], st["pf_net_gate_quiet"], st["pf_net_gate_rate_mbps"]), (1, 1, 540))

    def test_a_busy_path_and_a_backlog_give_a_prefix_and_the_slowest_worker_decides(self):
        self.RATE = (67e6, "own")
        book("0", 0); book("1", 150 * MB)
        lid = self.arrive(quiet=False)
        pred = P.parse_lid(lid)[1]
        want = NF.fit_chunks(CH, 67e6, pred, 150 * MB, P.FIT_FRAC)
        self.assertEqual((NF.parse_k(lid), P.parse_lid_n(lid)), (want, 0)); self.assertTrue(0 < want < 13, want)
        self.assertLess(want, NF.fit_chunks(CH, 67e6, pred, 0, P.FIT_FRAC), "worker 0 alone would have kept more")

    def test_nothing_fits_sends_zero_and_the_lookup_still_goes_out(self):
        self.RATE = (25e6, "left")
        book("0", 2000 * MB)
        lid = self.arrive(quiet=False)
        self.assertEqual(NF.parse_k(lid), 0)
        self.assertEqual((P.stats["pf_net_fit_sent_zero"], P.stats["pf_net_gate_left_priced"], P.stats["pf_sent"]), (1, 1, 1))

    def test_before_any_chunk_is_measured_no_number_is_sent(self):
        lid = self.arrive()                                       # no book at all
        self.assertRegex(lid, r"^rlkvpf:r1\|w=\d+\|n=1$"); self.assertEqual(P.stats["pf_net_fit_sent_none"], 1)
        book("0", 0, chunk=None)                                  # a worker that queued its first preload: no chunk measured yet
        self.assertIsNone(NF.parse_k(self.arrive("r2"))); self.assertEqual(P.stats["pf_net_fit_sent_none"], 2)

    def test_no_rate_fits_nothing_and_is_counted(self):
        self.RATE = (None, "none")
        book("0", 0)
        self.assertEqual(NF.parse_k(self.arrive(quiet=False)), 0)
        self.assertEqual((P.stats["pf_net_gate_no_rate"], P.stats["pf_net_fit_sent_zero"]), (1, 1))

    def test_no_wait_estimate_no_lookup_as_in_deadline_mode(self):
        with P._lock:
            P._adm.clear()
        P.net_gate_flag = lambda now=None: (True, H.rec(0.02))
        client = T.FakeClient()
        self.assertIsNone(P.at_arrival(T.sched(4, 4, 3, client), T.req("r1")))
        self.assertEqual(client.calls, []); self.assertEqual((P.stats["pf_net_gate_no_wait"], P.stats["pf_net_fit_checks"]), (1, 0))

    def test_a_number_that_cannot_be_computed_never_breaks_an_arrival(self):
        book("0", 0)

        def boom(q, b, now):
            raise RuntimeError("no rate today")
        P._net_fit_rate = boom
        lid = self.arrive()
        self.assertIsNone(NF.parse_k(lid)); self.assertEqual(P.stats["pf_errors"], 1); self.assertEqual(P.stats["pf_sent"], 1)

    def test_the_rate_is_the_deadline_gates_on_that_workers_own_numbers_with_the_twin(self):
        _saved, real_read, real_workers = self.fit_saved[1], S.twin_read, S.twin_workers
        P._net_fit_rate = _saved
        now = 1000.0
        try:
            S.twin_workers = lambda now: 2
            S.twin_read = lambda path, cache, now, stale_s=None: H.rec(0.96, 400e6)
            fresh = {"r_s_bps": 90e6, "s_ts": now - 5, "r_s_last_bps": 80e6}; stale = {"r_s_bps": 500e6, "s_ts": now - 120}
            self.assertEqual(P._net_fit_rate(0, fresh, now), P.net_gate_rate(0, H.rec(0.96, 400e6), 90e6, now - 5, now, float(S.DEVQ_RS_MBPS) * 1e6, 2,
                                                                         S.NOW_STALE_S, S.twin_rate, S.twin_busy))
            self.assertEqual(P._net_fit_rate(0, fresh, now)[1], "own")
            self.assertEqual(P._net_fit_rate(0, stale, now), (25e6, "left"), "a stale sample: the twin's left bandwidth over the two workers")
            self.assertEqual(P._net_fit_rate(1, stale, now)[1], "quiet" if S.DEVQ_RS_MBPS else "own")
        finally:
            S.twin_read, S.twin_workers = real_read, real_workers


class AtArrivalWithoutTheTwin(SG.SelfOn):
    def setUp(self):
        super().setUp()
        self.saved_fit = (P.NET_FIT, list(P._adm))
        P.NET_SELF_GATE = "fit"; P._net["mode"] = "fit"; P._net["src"] = "self"; P.NET_FIT = True
        with P._lock:
            for k in P.FIT_KEYS:
                P.stats[k] = 0
        clear_books()
        self.addCleanup(self.restore_fit)

    def restore_fit(self):
        P.NET_FIT, adm = self.saved_fit
        with P._lock:
            P._adm.clear(); P._adm.extend(adm)
            for k in P.FIT_KEYS:
                P.stats.pop(k, None)
        clear_books()

    def test_the_rate_is_the_self_gates_and_no_twin_is_read(self):
        now = time.time()
        fresh = {"r_s_bps": 97e6, "s_ts": now - 3, "r_s_last_bps": 60e6}; old = {"r_s_bps": 97e6, "s_ts": now - 300, "r_s_last_bps": 60e6}
        self.assertEqual(P._net_fit_rate(0, fresh, now), (97e6, "own"))
        self.assertEqual(P._net_fit_rate(1, old, now), (540e6, "quiet")); self.assertEqual(P._net_fit_rate(0, old, now), (60e6, "held"))
        self.assertEqual(P._net_fit_rate(0, dict(old, r_s_last_bps=400e6), now), (270e6, "floor"))

    def test_the_arrival_sends_the_number_from_the_self_flag_and_the_books(self):
        now = time.monotonic()
        for i in range(10):
            P.note_admissions(1, now - 10 + i)
        book("0", 0, r_s=97e6, s_ts=time.time() - 2, last=60e6); book("1", 100 * MB, r_s=80e6, s_ts=time.time() - 2, last=60e6)
        P.net_self_flag = lambda now=None: (False, "self")
        client = T.FakeClient()
        P.at_arrival(T.sched(4, 4, 5, client), T.req("r1"))
        lid = client.calls[0][1]
        pred = P.parse_lid(lid)[1]
        self.assertEqual(NF.parse_k(lid), NF.fit_chunks(CH, 80e6, pred, 100 * MB, P.FIT_FRAC)); self.assertEqual(P.parse_lid_n(lid), 0)
        self.assertEqual((P.stats["pf_net_gate_own_priced"], P.stats["pf_net_fit_checks"], P.stats["pf_net_gate_busy"]), (1, 1, 1))


# ============================================================================================ the worker
class TheWorker(FitOn):
    def test_a_hit_that_does_not_fit_keeps_its_first_k_chunks_in_order(self):
        eng, cpu, remote, keys, lid, n = self.offer(5, q=0)
        self.assertEqual(n, 5)
        ent = P._pending["r1"]
        self.assertEqual((ent["state"], ent["n"], ent["cut"]), ("queued", 13, True))
        self.assertEqual(P._net["backlog"], 5 * CH, "the backlog is charged with the chunks kept, not the chunks asked")
        self.assertEqual(self.serve(), [keys[:5]]); self.assertEqual(remote.gets, keys[:5], "a contiguous prefix from the first remote chunk")
        ent = P._pending["r1"]
        self.assertEqual((ent["state"], ent["keys"], ent["whole"], ent["bytes"]), ("done", keys[:5], False, 5 * CH),
                         "it fetched all it was to fetch, and the hit is in CPU memory IN PART")
        st = P.stats
        self.assertEqual((st["pf_net_fit_cut"], st["pf_net_fit_asked"], st["pf_net_fit_kept"], st["pf_net_fit_whole"], st["pf_net_fit_none"]), (1, 13, 5, 0, 0))
        self.assertEqual((st["pf_net_gate_fit"], st["pf_net_gate_fit_busy"], st["pf_net_gate_skip"], st["pf_net_queued"], st["pf_net_done"]), (1, 1, 0, 1, 1))
        self.assertEqual((st["pf_pinned_bytes"], st["pf_net_keys"], P._net["backlog"]), (5 * CH, 5, 0))
        self.assertEqual(P.before_admission(eng, "r1"), 5); self.assertEqual(cpu.unpins, keys[:5]); self.assertEqual(P.stats["pf_pinned_bytes"], 0)

    def test_a_hit_that_fits_is_fetched_whole_exactly_as_the_deadline_gate_would(self):
        for k in (13, 484):
            T.reset(); P._net["backlog"] = 0
            eng, cpu, remote, keys, lid, n = self.offer(k)
            self.assertEqual(n, 13); self.assertEqual((P._pending["r1"]["n"], P._pending["r1"]["cut"]), (13, False))
            self.assertEqual(P._net["backlog"], 13 * CH)
            self.assertEqual(self.serve(), [keys]); self.assertTrue(P._pending["r1"]["whole"])
            self.assertEqual((P.stats["pf_net_fit_whole"], P.stats["pf_net_fit_cut"], P.stats["pf_net_gate_fit"], P.stats["pf_net_gate_fit_busy"]), (1, 0, 1, 0))
            self.assertAlmostEqual(P._pending["r1"]["deadline"] - time.time(), 20.0, delta=1.5)

    def test_zero_fetches_nothing_and_releases_the_lookups_pins(self):
        eng, cpu, remote, keys, lid, n = self.offer(0, q=0)
        self.assertEqual(n, 0); self.assertTrue(P._npq.empty()); self.assertNotIn("r1", P._pending); self.assertEqual(eng.unpinned, [lid])
        self.assertEqual((P.stats["pf_net_fit_none"], P.stats["pf_net_gate_skip"], P.stats["pf_net_queued"], P._net["backlog"]), (1, 1, 0, 0))
        self.assertEqual(remote.gets, [])

    def test_no_number_is_the_preload_that_measures_a_chunk(self):
        eng, cpu, remote, keys, lid, n = self.offer(None, chunk=None)
        self.assertEqual(n, 13); self.assertEqual((P.stats["pf_net_fit_blind"], P.stats["pf_net_gate_blind"], P.stats["pf_net_fit_cut"]), (1, 1, 0))
        self.assertEqual(self.serve(), [keys]); self.assertEqual(P.stats["pf_net_chunk_bytes"], MB)

    def test_a_cut_preload_takes_from_the_pinned_budget_only_what_it_fetches(self):
        P._net["chunk"] = MB
        eng, cpu, remote, keys, lid = H.world(6, lid="rlkvpf:r1|w=20000|n=0|k=3")
        P.after_prefetch_lookup(eng, lid, 1536)
        item = P._npq.get_nowait()
        self.assertEqual(item[5], keys[:3])
        real = P.budget_bytes; P.budget_bytes = lambda *a, **k: int(3.5 * MB)       # room for three chunks: the whole hit would not fit it
        try:
            self.assertEqual(P.net_serve_one(item), keys[:3])
        finally:
            P.budget_bytes = real
        self.assertEqual((P.stats["pf_no_room"], P.stats["pf_pinned_bytes"], P.stats["pf_net_done"], P.stats["pf_net_partial"]), (0, 3 * MB, 1, 0))

    def test_the_pinned_budget_still_stops_a_cut_preload(self):
        P._net["chunk"] = MB
        eng, cpu, remote, keys, lid = H.world(6, lid="rlkvpf:r1|w=20000|n=0|k=4")
        P.after_prefetch_lookup(eng, lid, 1536)
        item = P._npq.get_nowait()
        real = P.budget_bytes; P.budget_bytes = lambda *a, **k: int(2.5 * MB)
        try:
            self.assertEqual(P.net_serve_one(item), keys[:2])
        finally:
            P.budget_bytes = real
        self.assertEqual((P.stats["pf_no_room"], P.stats["pf_net_partial"]), (1, 1)); self.assertEqual(remote.gets, keys[:2])

    def test_a_request_admitted_mid_preload_still_stops_a_cut_preload_at_the_next_chunk(self):
        box = {}

        def on_get(key, n):
            if n == 2:
                box["n"] = P.before_admission(box["eng"], "r1")
        P._net["chunk"] = MB
        eng, cpu, remote, keys, lid = H.world(8, on_get=on_get, lid="rlkvpf:r1|w=20000|n=1|k=5"); box["eng"] = eng
        P.after_prefetch_lookup(eng, lid, 2048)
        self.assertEqual(self.serve(), [keys[:1]]); self.assertEqual(remote.gets, keys[:2])
        self.assertEqual((box["n"], P.stats["pf_net_admit_loading"], P.stats["pf_net_stop_keys"], P.stats["pf_pinned_bytes"]), (1, 1, 3, 0))
        self.assertNotIn("r1", P._pending)

    def test_the_guard_is_waited_for_before_every_chunk_of_a_cut_preload(self):
        calls = []
        real = P.net_wait_idle; P.net_wait_idle = lambda *a, **k: calls.append(1) or 0.0
        try:
            eng, cpu, remote, keys, lid, n = self.offer(4)
            self.serve()
        finally:
            P.net_wait_idle = real
        self.assertEqual((len(calls), len(remote.gets)), (4, 4))

    def test_the_cpu_tiers_room_is_asked_before_the_cut(self):
        P.CPU_ROOM = True; P._cpu_stall["last"] = time.time()
        try:
            eng, cpu, remote, keys, lid, n = self.offer(5)
            self.assertEqual(n, 0); self.assertEqual((P.stats["pf_skip_cpu_room"], P.stats["pf_net_fit_cut"], P.stats["pf_net_fit_none"]), (1, 0, 0))
        finally:
            P._cpu_stall["last"] = None

    def test_two_workers_with_books_of_their_own_keep_the_same_number_of_chunks(self):
        kept = []
        for backlog, own in ((0, 540e6), (1500 * MB, 20e6)):       # worker 0 idle on a fast path; worker 1 behind a long queue on a slow one
            T.reset(); P._net["backlog"] = backlog
            P._net_gate_now = lambda qq, now, r=own: (r, "own", None)
            eng, cpu, remote, keys, lid, n = self.offer(7, n=26, q=0)
            self.serve(); kept.append((n, remote.gets == keys[:7]))
        self.assertEqual(kept, [(7, True), (7, True)], "the number is the scheduler's, in the id: no worker weighs the hit again at the lookup")

    def test_the_queue_is_served_by_predicted_admission(self):
        P._net["chunk"] = MB
        eng, cpu, remote, keys, lid = H.world(4, lid="rlkvpf:r1|w=30000|n=1|k=2")
        eng.lookup_pins["rlkvpf:r2|w=5000|n=1|k=1"] = {"RemoteBackend": ["m0", "m1"]}
        P.after_prefetch_lookup(eng, lid, 1024); P.after_prefetch_lookup(eng, "rlkvpf:r2|w=5000|n=1|k=1", 512)
        self.assertEqual(P._net["backlog"], 3 * MB)
        self.serve()
        self.assertEqual(remote.gets, ["m0"] + keys[:2])

    def test_the_worker_publishes_its_book_when_its_backlog_changes(self):
        S._rates_ts["S"] = 123.0
        eng, cpu, remote, keys, lid, n = self.offer(5, q=0)
        NF.forget_names()
        b = NF.read_books(S.DIR, S.KEY)
        self.assertEqual([(x["rank"], x["backlog"], x["chunk"], x["s_ts"]) for x in b], [(S._rank(), 5 * CH, CH, 123.0)])
        self.serve(); NF.forget_names()
        self.assertEqual(NF.read_books(S.DIR, S.KEY)[0]["backlog"], 0, "a preload over: the next arrival is not charged for it")

    def test_a_hit_wholly_in_cpu_memory_still_publishes_the_workers_numbers(self):
        P._net["chunk"] = CH
        eng, cpu, remote, keys, lid = H.world(0, cpu_prefix=3, lid="rlkvpf:r1|w=20000|n=1|k=9")
        self.assertEqual(P.after_prefetch_lookup(eng, lid, 768), 0)
        NF.forget_names(); self.assertEqual(len(NF.read_books(S.DIR, S.KEY)), 1)


class AtItsStart(FitOn):
    """A queued preload when the promoter reaches it: cut again, not dropped, when the path turned busy while it waited."""

    def queue(self, k=13, q=1, pred_ms=4000):
        eng, cpu, remote, keys, lid, n = self.offer(k, q=q, pred_ms=pred_ms)
        self.assertEqual(n, min(k, 13))
        return eng, remote, keys

    def test_queued_while_quiet_it_is_cut_to_what_still_fits_the_busy_path(self):
        eng, remote, keys = self.queue()
        P._net_gate_now = lambda qq, now: (25e6, "left", H.rec(0.96))             # 4 s left at 25 MB/s = 100 MB: 5 chunks of 17.8 MB
        self.assertEqual(self.serve(), [keys[:5]]); self.assertEqual(remote.gets, keys[:5])
        st = P.stats
        self.assertEqual((st["pf_net_fit_recut"], st["pf_net_fit_recut_keys"], st["pf_net_gate_drop"], P._net["backlog"]), (1, 8, 0, 0))
        ent = P._pending["r1"]; self.assertEqual((ent["state"], ent["whole"], ent["cut"], len(ent["keys"])), ("done", False, True, 5))

    def test_the_backlog_is_lowered_at_the_cut_not_at_the_end(self):
        eng, remote, keys = self.queue()
        seen = []
        P._net_gate_now = lambda qq, now: (25e6, "left", H.rec(0.96))
        remote.on_get = lambda key, n: seen.append(P._net["backlog"])
        self.serve()
        self.assertEqual(seen[0], 5 * CH); self.assertEqual(P._net["backlog"], 0)

    def test_when_not_one_chunk_fits_the_time_left_it_is_dropped(self):
        eng, remote, keys = self.queue(pred_ms=4000)
        P._net_gate_now = lambda qq, now: (1.0, "left", H.rec(0.99, 0.0))
        self.assertEqual(self.serve(), [[]]); self.assertEqual(remote.gets, [])
        self.assertEqual((P.stats["pf_net_gate_drop"], P.stats["pf_net_fit_recut"], P._net["backlog"]), (1, 1, 0)); self.assertNotIn("r1", P._pending)

    def test_if_it_still_fits_the_busy_path_nothing_changes(self):
        eng, remote, keys = self.queue(pred_ms=20000)
        P._net_gate_now = lambda qq, now: (67e6, "own", H.rec(0.96))              # 20 s x 67 MB/s: the 13 chunks fit
        self.assertEqual(self.serve(), [keys]); self.assertEqual(P.stats["pf_net_fit_recut"], 0); self.assertTrue(P._pending["r1"]["whole"])

    def test_weighed_on_the_busy_path_it_is_not_weighed_again(self):
        eng, remote, keys = self.queue(k=6, q=0)
        P._net_gate_now = lambda qq, now: (1.0, "left", H.rec(0.99, 0.0))
        self.assertEqual(self.serve(), [keys[:6]]); self.assertEqual((P.stats["pf_net_fit_recut"], P.stats["pf_net_gate_drop"]), (0, 0))

    def test_without_a_fresh_busy_record_the_number_at_arrival_stands(self):
        eng, remote, keys = self.queue()
        P._net_gate_now = lambda qq, now: (1.0, "own", None)
        self.assertEqual(self.serve(), [keys])
        T.reset(); P._net["backlog"] = 0
        eng, remote, keys = self.queue()
        P._net_gate_now = lambda qq, now: (1.0, "left", H.rec(0.02))               # a fresh record that reads quiet
        self.assertEqual(self.serve(), [keys]); self.assertEqual(P.stats["pf_net_fit_recut"], 0)

    def test_an_unreadable_path_changes_nothing(self):
        eng, remote, keys = self.queue()

        def boom(qq, now):
            raise OSError("no file")
        P._net_gate_now = boom
        self.assertEqual(self.serve(), [keys])


class AtItsStartWithoutTheTwin(AtArrivalWithoutTheTwin):
    def test_only_a_fresh_slow_read_of_this_worker_cuts_it_again(self):
        P._net["chunk"] = CH
        eng, cpu, remote, keys, lid = H.world(13, size=CH, lid="rlkvpf:r1|w=4000|n=1|k=13")
        self.assertEqual(P.after_prefetch_lookup(eng, lid, 3328), 13)
        P._net_gate_now = lambda qq, now: (270e6, "floor", None)                  # no fresh read: the number at arrival stands
        item = P._npq.get_nowait()
        self.assertEqual(P.net_serve_one(item), keys); self.assertEqual(P.stats["pf_net_fit_recut"], 0)
        T.reset(); P._net["backlog"] = 0
        eng, cpu, remote, keys, lid = H.world(13, size=CH, lid="rlkvpf:r1|w=4000|n=1|k=13")
        P.after_prefetch_lookup(eng, lid, 3328)
        P._net_gate_now = lambda qq, now: (25e6, "own", None)                     # a fresh read below half the quiet rate
        self.assertEqual(P.net_serve_one(P._npq.get_nowait()), keys[:5])
        self.assertEqual((P.stats["pf_net_fit_recut"], P.stats["pf_net_fit_recut_keys"], P.stats["pf_net_gate_drop"]), (1, 8, 0))


# ============================================================================================ the other modes are untouched
class DeadlineAndSkipAreUntouched(H.NetOn):
    MODE = "deadline"

    def test_a_deadline_id_carries_no_number_and_a_number_in_one_is_ignored(self):
        now = time.monotonic()
        with P._lock:
            saved = list(P._adm); P._adm.clear()
        try:
            for i in range(10):
                P.note_admissions(1, now - 10 + i)
            P.net_gate_flag = lambda now=None: (True, H.rec(0.02))
            client = T.FakeClient()
            P.at_arrival(T.sched(4, 4, 5, client), T.req("r1"))
            self.assertRegex(client.calls[0][1], r"^rlkvpf:r1\|w=\d+\|n=1$")
        finally:
            with P._lock:
                P._adm.clear(); P._adm.extend(saved)
        P._net["chunk"] = CH
        P._net_gate_now = lambda qq, now: (25e6, "left", None)                    # 13 chunks at 25 MB/s do not fit 10 s: refused, whatever the id says
        eng, cpu, remote, keys, lid = H.world(13, size=CH, lid="rlkvpf:r1|w=10000|n=0|k=5")
        self.assertEqual(P.after_prefetch_lookup(eng, lid, 3328), 0); self.assertEqual(P.stats["pf_net_gate_skip"], 1)
        self.assertFalse(any(k.startswith("pf_net_fit") for k in P.stats))
        self.assertEqual([n for n in os.listdir(S.DIR) if n.startswith("rlkv_netfit.")], [], "no book is written outside fit mode")

    def run_py(self, env, code):
        e = dict(ENV); e.update(env)
        r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r)\n" % HOOK + code], capture_output=True, text=True, env=e, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return r.stdout

    FP = ("import json, rlkv_prefetch as P\nprint(json.dumps([P.NET_FIT, P.stats.get('pf_net_gate'), [k for k in P.stats if 'net_fit' in k], "
          "P.NET_GATE_MODES, P.NET_SELF_GATE_MODES, len(P.stats)]))")

    def test_the_stats_line_gains_the_fits_counters_only_in_fit_mode(self):
        base = {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_RULE": "1", "RLKV_SCHED_NET_TIER": "1", "RLKV_PREFETCH_NET": "1"}
        n0 = json.loads(self.run_py(base, self.FP))[5]
        for sw, mode, code in (("TWIN", "deadline", 2), ("TWIN", "skip", 1), ("SELF", "deadline", 3)):
            fit, gate, keys, m1, m2, n = json.loads(self.run_py(dict(base, **{"RLKV_PREFETCH_NET_%s_GATE" % sw: mode}), self.FP))
            self.assertEqual((fit, gate, keys), (False, code, []), (sw, mode))
        nd = json.loads(self.run_py(dict(base, RLKV_PREFETCH_NET_TWIN_GATE="deadline"), self.FP))[5]
        for sw, code, same in (("TWIN", 4, "deadline"), ("SELF", 5, "deadline")):
            fit, gate, keys, m1, m2, n = json.loads(self.run_py(dict(base, **{"RLKV_PREFETCH_NET_%s_GATE" % sw: "fit"}), self.FP))
            self.assertEqual((fit, gate, tuple(keys)), (True, code, P.FIT_KEYS), sw)
            ns = json.loads(self.run_py(dict(base, **{"RLKV_PREFETCH_NET_%s_GATE" % sw: same}), self.FP))[5]
            self.assertEqual(n, ns + len(P.FIT_KEYS), "the fit adds its own counters to its gate's, nothing else")
        self.assertEqual((m1, m2), (["skip", "deadline", "fit"], ["deadline", "fit"])); self.assertGreater(nd, n0)
        fit, gate, keys, m1, m2, n = json.loads(self.run_py(dict(base, RLKV_PREFETCH_NET_TWIN_GATE="deadline", RLKV_PREFETCH_NET_SELF_GATE="fit"), self.FP))
        self.assertEqual((fit, gate, keys), (False, 2, []), "beside the twin gate's switch the twin gate's own mode stands")
        self.assertEqual(json.loads(self.run_py({}, self.FP))[:3], [False, None, []])


# ============================================================================================ the safety property
class TheSafetyProperty(unittest.TestCase):
    with open(os.path.join(HOOK, "rlkv_prefetch.py")) as _fh:
        SRC = _fh.read()
    with open(os.path.join(HOOK, "rlkv_net_fit.py")) as _fh:
        FIT_SRC = _fh.read()

    def test_the_fit_adds_no_thread_no_sleep_and_no_batched_read(self):
        code = "\n".join(l for l in self.FIT_SRC.splitlines() if not l.lstrip().startswith("#"))
        for word in ("time.sleep(", "threading.Thread(", "batched_get", "get_blocking", "subprocess", "socket"):
            self.assertNotIn(word, code, word)
        body = self.SRC[self.SRC.index("def _net_fit_rate("):self.SRC.index("def _net_loop():")]
        for word in ("time.sleep(", "threading.Thread(", "get_blocking", "while True"):
            self.assertNotIn(word, body, word)

    def test_every_call_into_the_module_is_behind_the_mode(self):
        """Outside fit mode the only lines of the fit that run are the id's two readers (a string test) and plain comparisons."""
        for line in self.SRC.splitlines():
            if "_net_fit_book()" in line and "def " not in line:
                i = self.SRC.index(line)
                self.assertRegex(self.SRC[max(0, i - 160):i], r"if (NET_FIT|mode == NF\.FIT):\s*(#.*)?\n\s*$", line)
        for call in ("net_fit_at_arrival(rid", "_net_fit_cut(engine", "_net_fit_recut(rid"):
            i = self.SRC.index(call, self.SRC.index("def at_arrival("))
            self.assertIn("mode == NF.FIT:", self.SRC[max(0, i - 420):i], call)

    def test_the_variables_are_named_in_the_docs_and_stamped_on_a_banked_arm(self):
        with open(os.path.join(HOOK, "README.md")) as fh:
            doc = fh.read()
        with open(os.path.join(REPO, "tools", "run", "provenance.py")) as fh:
            prov = fh.read()
        for v in ("RLKV_PREFETCH_NET_TWIN_GATE", "RLKV_PREFETCH_NET_SELF_GATE"):
            self.assertIn('"%s"' % v, prov, v + " is not stamped on a banked arm")
        self.assertIn("RLKV_PREFETCH_NET_TWIN_GATE=fit", doc); self.assertIn("RLKV_PREFETCH_NET_SELF_GATE=fit", doc); self.assertIn("rlkv_net_fit.py", doc)


# ============================================================================================ the real classes
INSTALL = SG.INSTALL
TWIN_FILE = "/dev/shm/rlkv_twin_zz_fit_test.json"


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheInstallAndTheBanners(unittest.TestCase):
    def run_it(self, env):
        r = TW._run_lm(INSTALL, env)
        self.assertEqual(r.returncode, 0, r.stderr[-1200:])
        return json.loads(r.stdout.strip().split("\n")[-1]), r.stdout + r.stderr

    def test_fit_with_the_twin_announces_itself_once(self):
        d, text = self.run_it(dict(H.TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE="fit", RLKV_PREFETCH_FIT_FRAC="0.8"))
        self.assertEqual((d["mode"], d["self"], d["gate"]), ("fit", False, "fit"))
        self.assertEqual(text.count("RLKV: PREFETCH NET TWIN GATE ACTIVE mode=fit -- decision 2 fetches what fits"), 1)
        for phrase in ("once for every worker", "fits 0.80 of the request's predicted wait", "each charged at the chunks it kept",
                       "K rides in the lookup id", "the first K remote chunks of the hit in order", "cut again (not dropped)",
                       "the twin's left bandwidth over the workers", "(T285)"):
            self.assertIn(phrase, text, phrase)
        self.assertIn("Scheduler.schedule", text, "the fit needs the admission rate: the schedule wrap is installed without the levers")
        self.assertNotIn("mode=deadline", text); self.assertNotIn("SELF GATE", text); self.assertNotIn("PREFETCH LEVERS ACTIVE", text)
        self.assertNotIn("PREFETCH NET TWIN GATE NOT ACTIVE", text)
        self.assertIn("pf_net_gate=4", text); self.assertIn("pf_net_fit_cut=0", text); self.assertIn("pf_net_fit_checks=0", text)

    def test_fit_without_the_twin_announces_itself_once(self):
        d, text = self.run_it(dict(SG.SELF, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_SELF_GATE="fit", RLKV_PREFETCH_FIT_FRAC="0.8"))
        self.assertEqual((d["mode"], d["self"], d["gate"]), ("fit", True, ""))
        self.assertEqual(text.count("RLKV: PREFETCH NET SELF GATE ACTIVE mode=fit -- decision 2 fetches what fits"), 1)
        for phrase in ("from the host's own measurements alone", "no twin and no port counter is read", "fits 0.80 of the request's predicted wait"):
            self.assertIn(phrase, text, phrase)
        self.assertNotIn("mode=deadline", text); self.assertNotIn("TWIN GATE", text); self.assertNotIn("SCHED NET TWIN", text)
        self.assertNotIn("NOT ACTIVE", text.replace("SCHED NO PROBE ON A BUSY DRIVE NOT ACTIVE", ""))
        self.assertIn("pf_net_gate=5", text); self.assertIn("pf_net_gate_self=1", text); self.assertIn("pf_net_fit_cut=0", text)

    def test_fit_without_what_it_needs_says_not_active(self):
        d, text = self.run_it(dict(H.NETT, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE="fit"))        # no twin
        self.assertEqual(d["mode"], ""); self.assertIn("PREFETCH NET TWIN GATE NOT ACTIVE -- RLKV_PREFETCH_NET_TWIN_GATE=fit needs skip, deadline or fit, and", text)
        self.assertNotIn("GATE ACTIVE mode=fit", text)
        d, text = self.run_it(dict(H.RULE, RLKV_SCHED_NET_TIER="1", RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_SELF_GATE="fit"))   # no self flag
        self.assertEqual(d["mode"], ""); self.assertIn("PREFETCH NET SELF GATE NOT ACTIVE -- RLKV_PREFETCH_NET_SELF_GATE=fit needs", text)
        d, text = self.run_it(dict(H.TWIN, RLKV_PREFETCH_NET_TWIN_GATE="fit"))                               # the gate without the preload
        self.assertIn("PREFETCH NET TWIN GATE NOT ACTIVE -- RLKV_PREFETCH_NET_TWIN_GATE needs RLKV_PREFETCH_NET=1", text)

    def test_the_older_modes_announce_what_they_announced(self):
        d, text = self.run_it(dict(H.TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE="deadline"))
        self.assertEqual(text.count("RLKV: PREFETCH NET TWIN GATE ACTIVE mode=deadline -- a preload starts only when the whole hit's transfer fits"), 1)
        self.assertNotIn("fetches what fits", text); self.assertNotIn("pf_net_fit", text); self.assertIn("pf_net_gate=2", text)
        d, text = self.run_it(dict(SG.SELF, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_SELF_GATE="deadline"))
        self.assertEqual(text.count("RLKV: PREFETCH NET SELF GATE ACTIVE mode=deadline -- a preload starts only when the whole hit's transfer fits"), 1)
        self.assertNotIn("fetches what fits", text); self.assertNotIn("pf_net_fit", text); self.assertIn("pf_net_gate=3", text)


E2E = r'''
import json, os, sys, time, threading, types, logging, traceback
logging.disable(logging.CRITICAL)
import torch
from lmcache.utils import CacheEngineKey
from lmcache.v1.config import LMCacheEngineConfig
from lmcache.v1.metadata import LMCacheMetadata
from lmcache.v1.event_manager import EventManager
from lmcache.v1.pin_monitor import PinMonitor
from lmcache.v1.storage_backend.storage_manager import StorageManager
out = {}
try:
    cfg = LMCacheEngineConfig.from_env()
    meta = LMCacheMetadata(model_name="nettier", world_size=1, local_world_size=1, worker_id=0, local_worker_id=0,
                           kv_dtype=torch.bfloat16, kv_shape=(4, 2, 256, 4, 64))
    sm = StorageManager(cfg, meta, EventManager()); PinMonitor.GetOrCreate(cfg)
    cpu = sm.storage_backends["LocalCPUBackend"]; remote = sm.storage_backends["RemoteBackend"]
    import rlkv_sched_rule as S, rlkv_prefetch as P, rlkv_net_fit as NF
    S.install_sched_rule(); out["installed"] = P.install_prefetch(); out["mode"] = P.net_gate_mode(); out["self"] = P.net_gate_self()

    def store(base, n):
        keys = [CacheEngineKey("nettier", 1, 0, base + i, torch.bfloat16) for i in range(n)]
        for i, k in enumerate(keys):
            o = cpu.allocate(torch.Size([4, 2, 256, 256]), torch.bfloat16, busy_loop=False)
            memoryview(o.byte_array).cast("B")[:8] = bytes([i + 1]) * 8
            remote.submit_put_task(k, o).result(30); o.ref_count_down()
        for _ in range(100):
            if not remote.put_tasks: break
            time.sleep(0.05)
        return keys

    def wait_done(rid):
        for _ in range(200):
            if P._pending.get(rid, {}).get("state") == "done": break
            time.sleep(0.05)
        return P._pending.get(rid, {}).get("state")
    # ---- request r1: six chunks on the server only; the scheduler's number says four
    keys = store(1000, 6)
    n, mapping = sm.batched_contains(list(keys), None, True)
    out["before"] = {k: len(v) for k, v in mapping.items()}
    lid = "rlkvpf:r1|w=20000|n=0|k=4"
    eng = types.SimpleNamespace(storage_manager=sm, lookup_pins={lid: dict(mapping)})
    eng.lookup_unpin = lambda l: eng.lookup_pins.pop(l, None)
    out["queued"] = P.after_prefetch_lookup(eng, lid, 1536)               # the real promoter thread fetches the prefix
    out["state"] = wait_done("r1")
    ent = P._pending.get("r1", {})
    out["ent"] = [ent.get("n"), ent.get("cut"), ent.get("whole"), len(ent.get("keys", []))]
    out["in_cpu"] = [k in cpu.hot_cache for k in keys]
    out["pins"] = [cpu.hot_cache[k].meta.pin_count for k in keys if k in cpu.hot_cache]
    out["first"] = [memoryview(cpu.hot_cache[k].byte_array).cast("B")[0] for k in keys if k in cpu.hot_cache]
    out["pinned_bytes"] = P.stats["pf_pinned_bytes"]
    out["unpinned"] = P.before_admission(eng, "r1")                        # the admission lookup's first act
    n2, mapping2 = sm.batched_contains(list(keys), None, True)             # LMCache's own lookup, as at admission
    out["after_hits"] = n2; out["after"] = {k: len(v) for k, v in mapping2.items()}
    out["after_cpu_is_prefix"] = [str(k) for k in mapping2.get("LocalCPUBackend", [])] == [str(k) for k in keys[:4]]
    # decision 1 on that split: the CPU prefix is priced as in CPU memory, only the two remote chunks as a remote load or a recompute
    h_c, h_s = len(mapping2.get("LocalCPUBackend", [])), len(mapping2.get("RemoteBackend", []))
    cands = S._cands(6 * 256, h_c, h_s, 256, 16 * 2 ** 20, 250.0, 2e9, 50e6, 0.0)
    out["cands"] = [[c[0], c[1], round(c[3] * 1e6)] for c in cands]
    out["decide"] = list(S.decide(6 * 256, h_c, h_s, 256, 16 * 2 ** 20, 250.0, 2e9, 50e6, 0.0)[:2])
    # ---- request r2: chunks 0 and 2 in CPU memory, chunk 1 not -- a chunk behind a gap is not part of the hit
    keys2 = store(2000, 4)
    P._pending["r2"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time(), "net": True, "n": 4, "deadline": None, "whole": False}
    eng.lookup_pins["rlkvpf:r2"] = {}
    got = P.net_promote(eng, "rlkvpf:r2", "r2", [keys2[0], keys2[2]])
    out["gap_fetched"] = len(got); P.before_admission(eng, "r2")
    n3, mapping3 = sm.batched_contains(list(keys2), None, True)
    out["gap"] = {k: len(v) for k, v in mapping3.items()}; out["gap_hits"] = n3
    # ---- request r3: the number covers the hit -- whole, as the deadline gate would start it; r4: zero -- nothing is fetched
    keys3 = store(3000, 3)
    n, m3 = sm.batched_contains(list(keys3), None, True)
    eng.lookup_pins["rlkvpf:r3|w=20000|n=1|k=9"] = dict(m3)
    out["whole_queued"] = P.after_prefetch_lookup(eng, "rlkvpf:r3|w=20000|n=1|k=9", 768); out["whole_state"] = wait_done("r3")
    out["whole_ent"] = [P._pending["r3"]["whole"], P._pending["r3"]["cut"]]; P.before_admission(eng, "r3")
    out["whole_after"] = {k: len(v) for k, v in sm.batched_contains(list(keys3), None, True)[1].items()}
    keys4 = store(4000, 3)
    n, m4 = sm.batched_contains(list(keys4), None, True)
    eng.lookup_pins["rlkvpf:r4|w=20000|n=0|k=0"] = dict(m4)
    out["none_queued"] = P.after_prefetch_lookup(eng, "rlkvpf:r4|w=20000|n=0|k=0", 768)
    out["none_after"] = {k: len(v) for k, v in sm.batched_contains(list(keys4), None, True)[1].items()}
    out["book"] = NF.read_books(S.DIR, S.KEY)
    out["stats"] = {k: v for k, v in P.stats.items() if k.startswith(("pf_net_fit", "pf_net_gate")) or k in ("pf_net_keys", "pf_net_bytes", "pf_errors", "pf_pinned_bytes")}
except Exception:
    out["_error"] = traceback.format_exc()[-1500:]
print("RESULT " + json.dumps(out, default=str)); sys.stdout.flush(); os._exit(0)
'''


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class AtAdmissionAPrefixIsAShorterCpuHit(unittest.TestCase):
    """LMCache 0.5.4's real StorageManager (LocalCPUBackend + RemoteBackend over lm://) against a real server on localhost, the gate
    without the twin in fit mode (the worker's side is the same with the twin: the number is in the id)."""

    @classmethod
    def setUpClass(cls):
        cls.port = KV.free_pair()
        cls.proc = subprocess.Popen([LM, KV.SERVER, "--host", "127.0.0.1", "--port", str(cls.port), "--cap-gb", "0.5"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=KV.ENV)
        for _ in range(200):
            try:
                if KV.ctl("ping", cls.port)[0] == 0:
                    break
            except (ValueError, IndexError):
                pass
            time.sleep(0.2)
        env = dict(ENV, CUDA_VISIBLE_DEVICES="", PYTHONPATH=HOOK, PYTHONHASHSEED="0", LMCACHE_LOCAL_CPU="True", LMCACHE_MAX_LOCAL_CPU_SIZE="1",
                   LMCACHE_REMOTE_URL="lm://127.0.0.1:%d" % cls.port, LMCACHE_REMOTE_SERDE="naive", RLKV_SCHED_RULE="1", RLKV_SCHED_NET_TIER="1",
                   RLKV_SCHED_RATE_NOW="1", RLKV_SCHED_DEVQ="1", RLKV_SCHED_DEVQ_RS_MBPS="540", RLKV_SCHED_NET_SELF_FLAG="1",
                   RLKV_PREFETCH_AT_ARRIVAL="1", RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_SELF_GATE="fit", RLKV_PREFETCH_FIT_FRAC="0.8",
                   RLKV_SCHED_DIR=tempfile.mkdtemp(), RLKV_SCHED_KEY="e2efit", RLKV_SCHED_STATS_PERIOD_S="0")
        r = subprocess.run([LM, "-c", E2E], capture_output=True, text=True, timeout=240, env=env, cwd=REPO)
        line = [x for x in r.stdout.splitlines() if x.startswith("RESULT ")]
        cls.res = json.loads(line[-1][7:]) if line else {"_error": (r.stdout + r.stderr)[-2000:]}

    @classmethod
    def tearDownClass(cls):
        cls.proc.kill(); cls.proc.wait(timeout=10)

    def test_it_ran_in_fit_mode(self):
        self.assertNotIn("_error", self.res, self.res.get("_error"))
        self.assertTrue(self.res["installed"]); self.assertEqual((self.res["mode"], self.res["self"]), ("fit", True))

    def test_the_first_four_chunks_are_fetched_and_the_last_two_never_asked_for(self):
        r = self.res
        self.assertEqual(r.get("before"), {"RemoteBackend": 6}, r); self.assertEqual((r.get("queued"), r.get("state")), (4, "done"))
        self.assertEqual(r.get("ent"), [6, True, False, 4]); self.assertEqual(r.get("in_cpu"), [True, True, True, True, False, False])
        self.assertEqual(r.get("first"), [1, 2, 3, 4], "the server's bytes, in order from the first chunk"); self.assertEqual(r.get("pins"), [1] * 4)
        self.assertEqual(r.get("pinned_bytes"), 4 * MB, "the pinned budget is charged with the four chunks only"); self.assertEqual(r.get("unpinned"), 4)

    def test_at_admission_lmcache_finds_the_prefix_as_a_cpu_hit_and_the_rest_on_the_remote_tier(self):
        r = self.res
        self.assertEqual(r.get("after"), {"LocalCPUBackend": 4, "RemoteBackend": 2}, "the hit is as long as before; its first four chunks are a CPU hit")
        self.assertEqual(r.get("after_hits"), 6); self.assertTrue(r.get("after_cpu_is_prefix"))

    def test_decision_1_then_prices_only_the_remainder(self):
        c = self.res.get("cands")
        self.assertEqual([x[:2] for x in c], [[0, "recompute"], [4 * 256, "cpu"], [6 * 256, "all"]])
        self.assertEqual(c[1][2], 2 * 256 * 250, "the CPU cut recomputes the two remote chunks' tokens only (250 us a token)")
        self.assertEqual(c[0][2], 6 * 256 * 250); self.assertEqual(c[2][2], 0)
        self.assertEqual(self.res.get("decide"), [4 * 256, "cpu"], "on a slow path the rule loads the prefix from CPU memory and recomputes the rest")

    def test_a_chunk_fetched_behind_a_gap_is_not_part_of_the_hit(self):
        self.assertEqual(self.res.get("gap_fetched"), 2)
        self.assertEqual(self.res.get("gap"), {"LocalCPUBackend": 1, "RemoteBackend": 3}, "the CPU tier's count stops at the first miss: chunk 2 in CPU memory is not used as one")

    def test_a_number_that_covers_the_hit_fetches_it_whole_and_zero_fetches_nothing(self):
        r = self.res
        self.assertEqual((r.get("whole_queued"), r.get("whole_state"), r.get("whole_ent"), r.get("whole_after")), (3, "done", [True, False], {"LocalCPUBackend": 3}))
        self.assertEqual((r.get("none_queued"), r.get("none_after")), (0, {"RemoteBackend": 3}))

    def test_the_counters_and_the_workers_book(self):
        st = self.res.get("stats", {})
        self.assertEqual((st.get("pf_net_fit_cut"), st.get("pf_net_fit_asked"), st.get("pf_net_fit_kept"), st.get("pf_net_fit_whole"), st.get("pf_net_fit_none")),
                         (1, 6, 4, 1, 1), st)
        self.assertEqual((st.get("pf_net_gate"), st.get("pf_net_gate_skip"), st.get("pf_errors"), st.get("pf_pinned_bytes")), (5, 1, 0, 0), st)
        b = self.res.get("book") or [{}]
        self.assertEqual(len(b), 1); self.assertEqual((b[0].get("backlog"), b[0].get("chunk")), (0, MB)); self.assertTrue(b[0].get("r_s_bps"))


if __name__ == "__main__":
    unittest.main()
