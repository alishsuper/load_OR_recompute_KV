"""T288 (12-11), the hook: THE FIT'S TAIL -- lmcache_hook/rlkv_prefetch.py, RLKV_PREFETCH_NET_FIT_TAIL=1 with the remote preload's
gate in fit mode (docs/notes/network_decision2_as_on_the_local_tier_2026-12-11.md). The chunks past the scheduler's number K
are fetched after every first-pass preload of the worker, a chunk at a time, while their request still waits.

Pinned here, and why:
  * INERT WHEN UNSET: the stats line of every arm before (by fingerprint), no banner, no second item in the queue; set without
    the fit it says NOT ACTIVE and changes no fetch;
  * THE ORDER: a tail is served behind every first-pass preload, also one that arrives later; it stops between chunks when one
    arrives, goes back in the queue and goes on where it stopped -- no chunk is asked for twice;
  * THE PINS NEVER LEAK: whatever ends a tail (its last chunk, the admission in the middle of it, the admission before its turn, a
    full budget, a chunk that does not come, an exception, the sweep), the admission takes every pin off exactly once and the
    pinned total returns to what it was -- also in a randomized run with the promoter, the admissions and the sweep on threads;
  * K = 0: the request has an entry that holds no chunk, its tail fetches from the first chunk, its admission is not counted as a
    first-pass preload's; an entry the request already has is kept;
  * a hole in what the first pass pinned, a preload dropped at its start: no tail; a tail is in no book the scheduler reads;
  * on LMCache's real classes: the prefix, then the tail, then the admission finds the hit whole in CPU memory.
Nothing here starts an engine or touches a GPU; the real server runs on localhost."""
import collections
import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK); sys.path.insert(0, os.path.join(REPO, "tests")); sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401
import test_rlkv_prefetch as T  # noqa: E402
import test_network_twin_rule as TW  # noqa: E402
import test_network_preload_hook as H  # noqa: E402
import test_network_self_gate as SG  # noqa: E402
import test_rlkv_net_fit as F  # noqa: E402

P, MB = T.P, T.MB
LM, HAVE_LM, ENV, KV, NF, S = T.LM, T.HAVE_LM, H.ENV, F.KV, F.NF, F.S
TAIL_KEYS = ("pf_net_tail_queued", "pf_net_tail_started", "pf_net_tail_keys", "pf_net_tail_bytes", "pf_net_tail_ms", "pf_net_tail_stale",
             "pf_net_tail_gap", "pf_net_tail_nothing", "pf_net_tail_only_admitted", "pf_net_tail_end_done", "pf_net_tail_end_admitted",
             "pf_net_tail_end_no_room", "pf_net_tail_end_preempted", "pf_net_tail_end_fail")
BASE = {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_RULE": "1", "RLKV_SCHED_NET_TIER": "1", "RLKV_PREFETCH_NET": "1", "RLKV_PREFETCH_NET_BATCH_LOOKUP": "1"}
# the stats keys (how many, the md5 of their names in order) of the arms the new ones extend -- from the module before this change
BEFORE = (("p / q", BASE, (118, "e512bef4abce75af5e1572409e5393a3")),
          ("h", dict(BASE, RLKV_PREFETCH_NET_TWIN_GATE="fit"), (144, "37007da206ab22133a2323f1c2c0eeb1")),
          ("i", dict(BASE, RLKV_PREFETCH_NET_SELF_GATE="fit", RLKV_SCHED_NET_SELF_FLAG="1"), (149, "4f4d887bfa4abf20ee0ee57d10b1b243")),
          ("z", dict(BASE, RLKV_PREFETCH_NET_TWIN_GATE="fit", RLKV_PREFETCH_NET_ROOM_WAIT="1"), (153, "6f3683b82e1cb734cc080abd525df09d")),
          ("s", dict(BASE, RLKV_PREFETCH_NET_ROOM_WAIT="1", RLKV_SCHED_NET_BATCH_LOOKUP="1"), (136, "eee307dda96b5b18ec01ec160e075304")))
FP = ("import hashlib, json, rlkv_prefetch as P\n"
      "print(json.dumps([len(P.stats), hashlib.md5(','.join(P.stats).encode()).hexdigest(), [k for k in P.stats if 'net_tail' in k], P.NET_TAIL, P.NET_TAIL_ON, list(P.stats)]))")


def run_py(env, code):
    e = dict(ENV); e.update(env)
    r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r)\n" % HOOK + code], capture_output=True, text=True, env=e, timeout=120)
    assert r.returncode == 0, r.stderr[-800:]
    return r.stdout


class CountCPU(T.FakeCPU):
    """The CPU tier with a pin COUNT per key, as LMCache keeps it: an unpin of a key that holds no pin is an error."""
    def __init__(self):
        super().__init__(); self.count = collections.Counter(); self.bad = []; self.l = threading.Lock(); self.refuse = set()

    def pin(self, key):
        with self.l:
            if key not in self.hot or key in self.refuse:
                return False
            self.count[key] += 1; self.pins.append(key); return True

    def unpin(self, key):
        with self.l:
            if self.count[key] <= 0:
                self.bad.append(key)
            self.count[key] -= 1; self.unpins.append(key); return True

    def pinned(self):
        with self.l:
            return sorted(k for k, n in self.count.items() if n)


class TailOn(F.FitOn):
    """Fit mode with the tail on for one test: its counters added and removed."""
    ON = True

    def setUp(self):
        super().setUp()
        self.tail_saved = (P.NET_TAIL, P.NET_TAIL_ON, P._emit, P.NET_ROOM_ON)
        P.NET_TAIL = P.NET_TAIL_ON = self.ON
        self.lines = []
        P._emit = self.lines.append
        with P._lock:
            for k in TAIL_KEYS:
                P.stats[k] = 0
        self.cpu, self.remote = CountCPU(), H.FakeRemote(MB)
        self.eng = T.FakeEngine(self.cpu, T.FakeDisk({}), {})
        self.eng.storage_manager.storage_backends["RemoteBackend"] = self.remote
        P._net["chunk"] = MB
        self.addCleanup(self.tail_restore)

    def tail_restore(self):
        P.NET_TAIL, P.NET_TAIL_ON, P._emit, P.NET_ROOM_ON = self.tail_saved
        with P._lock:
            for k in TAIL_KEYS + ("pf_net_tail_on",):
                P.stats.pop(k, None)

    def arrive(self, rid="r1", n=6, k=2, pred_ms=20000, q=1):
        """One arrival's lookup on this worker: n chunks on the remote tier, the scheduler's number k. -> (the hit's keys, what it queued)"""
        keys = ["%s_%02d" % (rid, i) for i in range(n)]
        lid = "rlkvpf:%s|w=%d|n=%d" % (rid, pred_ms, q) + ("" if k is None else "|k=%d" % k)
        self.eng.lookup_pins[lid] = {"LocalCPUBackend": [], "RemoteBackend": list(keys)}
        return keys, P.after_prefetch_lookup(self.eng, lid, 256 * n)

    def serve_first(self):
        return P.net_serve_one(P._npq.get_nowait())

    def queue_is(self):
        """(request, is it a tail) in the order the promoter will take them."""
        return [(it[4], it[0] >= P.NET_TAIL_BASE) for it in sorted(list(P._npq.queue), key=lambda it: it[:2])]

    def nothing_left(self):
        """Every pin taken was taken off once, no entry and no byte is left, no backlog."""
        self.assertEqual(self.cpu.pinned(), []); self.assertEqual(self.cpu.bad, [], "a pin was taken off that was not there")
        self.assertEqual(collections.Counter(self.cpu.pins), collections.Counter(self.cpu.unpins))
        self.assertEqual(P.stats["pf_pinned_bytes"], 0); self.assertEqual(P._net["backlog"], 0); self.assertEqual(P._pending, {})

    def st(self, *names):
        return tuple(P.stats["pf_net_tail_" + n] for n in names)


# ============================================================================================ inert when unset
class InertWhenUnset(unittest.TestCase):
    def test_the_stats_line_of_the_arms_it_extends_is_the_one_it_was(self):
        for name, env, want in BEFORE:
            n, md5, tail, sw, on, _keys = json.loads(run_py(env, FP))
            self.assertEqual((n, md5), want, name); self.assertEqual((tail, sw, on), ([], False, False), name)
        self.assertFalse(P.NET_TAIL); self.assertFalse(P.NET_TAIL_ON); self.assertEqual([k for k in P.stats if "net_tail" in k], [])

    def test_set_its_counters_follow_every_older_one_and_it_is_on_only_with_the_fit(self):
        for name, env, want in BEFORE:
            n, md5, tail, sw, on, keys = json.loads(run_py(dict(env, RLKV_PREFETCH_NET_FIT_TAIL="1"), FP))
            self.assertTrue(sw); self.assertEqual(on, "GATE" in " ".join(env), name)
            self.assertEqual(tuple(tail), ("pf_net_tail_on",) + TAIL_KEYS); self.assertEqual(tuple(keys[-len(tail):]), tuple(tail), "the new keys come last")
            self.assertEqual((n - len(tail), hashlib.md5(",".join(keys[:-len(tail)]).encode()).hexdigest()), want, name)
        for env in (dict(BEFORE[1][1], RLKV_PREFETCH_NET="0"), dict(BASE, RLKV_PREFETCH_NET_TWIN_GATE="deadline")):
            self.assertFalse(json.loads(run_py(dict(env, RLKV_PREFETCH_NET_FIT_TAIL="1"), FP))[4], env)
        for v in ("0", "", "yes", "2"):
            self.assertEqual(json.loads(run_py(dict(BEFORE[1][1], RLKV_PREFETCH_NET_FIT_TAIL=v), FP))[:2], list(BEFORE[1][2]), v)


class UnsetTheFitIsAsBuilt(TailOn):
    ON = False

    def test_a_cut_hit_queues_its_prefix_only_and_a_hit_with_nothing_that_fits_nothing(self):
        keys, n = self.arrive("r1", 6, 2); none, m = self.arrive("r2", 6, 0)
        self.assertEqual((n, m, self.queue_is()), (2, 0, [("r1", False)])); self.assertNotIn("r2", P._pending)
        self.assertEqual(self.serve(), [keys[:2]]); self.assertEqual(self.remote.gets, keys[:2])
        self.assertEqual(self.st("queued", "started"), (0, 0)); self.assertFalse([l for l in self.lines if "act=tail" in l or "NET-TAIL" in l])
        self.assertEqual(P.before_admission(self.eng, "r1"), 2); self.nothing_left()


# ============================================================================================ the tail
class TheTail(TailOn):
    def test_the_prefix_first_then_the_rest_and_the_admission_takes_every_pin_off_once(self):
        keys, n = self.arrive("r1", 6, 2)
        self.assertEqual((n, self.queue_is()), (2, [("r1", False), ("r1", True)]))
        self.assertEqual(P._net["backlog"], 2 * MB, "only the prefix is charged: the next arrival's number is what it was")
        self.assertEqual(self.serve_first(), keys[:2]); ent = P._pending["r1"]
        self.assertEqual((ent["state"], ent["cut"], ent["whole"], len(ent["keys"])), ("done", True, False, 2)); self.assertEqual(P._net["backlog"], 0)
        self.serve_first()
        self.assertEqual(self.remote.gets, keys, "in the hit's order, each once")
        self.assertEqual((ent["keys"], ent["whole"], P.stats["pf_pinned_bytes"]), (keys, True, 6 * MB))
        self.assertEqual(self.st("queued", "started", "keys", "bytes", "end_done", "stale"), (1, 1, 4, 4 * MB, 1, 0))
        self.assertEqual((P.stats["pf_net_keys"], P.stats["pf_net_started"], P.stats["pf_net_done"]), (2, 1, 1), "the first pass's counters are its own")
        self.assertRegex([l for l in self.lines if "NET-TAIL" in l][0], r"^RLKV-PF-NET-TAIL req=r1 keys=4 got=4 pinned=4 bytes=%d ms=\d+ end=done pinned_total_gb=" % (4 * MB))
        self.assertTrue(P._npq.empty())
        self.assertEqual(P.before_admission(self.eng, "r1"), 6)
        self.assertIn("RLKV-PF-NET-ADM req=r1 state=done pinned=6 of=6 bytes=%d" % (6 * MB), self.lines)
        self.assertEqual(P.before_admission(self.eng, "r1"), 0, "a second admission lookup finds nothing of ours"); self.nothing_left()
        self.assertEqual(len(self.eng.unpinned), 1, "the lookup's own pins are released once, by the first pass")

    def test_a_hit_kept_whole_and_one_without_a_number_have_no_tail(self):
        for rid, k in (("r1", 6), ("r2", 9), ("r3", None)):
            self.arrive(rid, 6, k)
        self.assertEqual([t for _r, t in self.queue_is()], [False] * 3); self.assertEqual(self.st("queued"), (0,))

    def test_every_first_pass_preload_is_served_before_any_tail_also_one_that_arrives_later(self):
        a, _ = self.arrive("r1", 5, 2, pred_ms=1000); b, _ = self.arrive("r2", 5, 3, pred_ms=90000)
        self.assertEqual(self.queue_is(), [("r1", False), ("r2", False), ("r1", True), ("r2", True)])
        self.serve_first(); c, _ = self.arrive("r3", 4, 4, pred_ms=100000)                # the last to be admitted of all, and still before the tails
        self.serve()
        self.assertEqual(self.remote.gets, a[:2] + b[:3] + c + a[2:] + b[3:])
        self.assertEqual(self.st("queued", "started", "keys", "end_done", "end_preempted"), (2, 2, 5, 2, 0))
        for r, n in (("r1", 5), ("r2", 5), ("r3", 4)):
            self.assertEqual(P.before_admission(self.eng, r), n)
        self.nothing_left()

    def test_a_first_pass_preload_that_arrives_stops_the_tail_before_its_next_chunk_and_the_tail_goes_on_where_it_stopped(self):
        a, _ = self.arrive("r1", 6, 2); self.serve_first()
        box = {}

        def on_get(key, n):
            if key == a[3]:                                       # while the tail's second chunk is on the wire
                box["b"], _ = self.arrive("r2", 3, 3)
        self.remote.on_get = on_get
        self.serve_first()
        self.assertEqual(self.remote.gets, a[:4]); self.assertEqual(self.st("end_preempted", "keys"), (1, 2))
        self.assertEqual(self.queue_is(), [("r2", False), ("r1", True)]); self.assertEqual(len(P._pending["r1"]["keys"]), 4)
        self.serve()
        self.assertEqual(self.remote.gets, a[:4] + box["b"] + a[4:], "no chunk is asked for twice")
        self.assertEqual(self.st("queued", "started", "keys", "end_done", "end_preempted"), (1, 2, 4, 1, 1))
        P.before_admission(self.eng, "r1"); P.before_admission(self.eng, "r2"); self.nothing_left()

    def test_an_admission_in_the_middle_of_it_takes_the_prefix_and_the_tails_pins_once_and_the_chunk_on_the_wire_stays_unpinned(self):
        box = {}
        keys, _ = self.arrive("r1", 8, 2); self.serve_first()

        def on_get(key, n):
            if key == keys[5]:
                box["n"] = P.before_admission(self.eng, "r1")
        self.remote.on_get = on_get
        self.serve()
        self.assertEqual(box["n"], 5, "the prefix's two and the tail's three"); self.assertEqual(self.remote.gets, keys[:6])
        self.assertEqual(self.cpu.unpins, keys[:5]); self.assertIn(keys[5], self.cpu.hot); self.nothing_left()
        self.assertEqual(self.st("end_admitted", "keys"), (1, 4)); self.assertEqual(P.stats["pf_net_admit_done"], 1)
        self.assertTrue(all(o.ref == 1 for o in self.cpu.hot.values()), "the hot cache holds the only reference")

    def test_an_admission_before_its_turn_or_between_two_turns_leaves_it_stale(self):
        keys, _ = self.arrive("r1", 6, 2); self.serve_first()
        self.assertEqual(P.before_admission(self.eng, "r1"), 2); self.serve()
        self.assertEqual(self.remote.gets, keys[:2]); self.assertEqual(self.st("stale", "started"), (1, 0)); self.nothing_left()
        b, _ = self.arrive("r2", 6, 2); self.serve_first()
        self.remote.on_get = lambda key, n: self.arrive("r3", 2, 2) if key == b[2] else None
        self.serve_first(); self.remote.on_get = None             # preempted by r3 after one chunk
        self.assertEqual(P.before_admission(self.eng, "r2"), 3); self.serve(); P.before_admission(self.eng, "r3")
        self.assertEqual(self.st("stale", "end_preempted"), (2, 1)); self.assertNotIn(b[3], self.remote.gets); self.nothing_left()

    def test_an_admission_before_the_first_pass_started_leaves_both_stale(self):
        self.arrive("r1", 6, 2)
        self.assertEqual(P.before_admission(self.eng, "r1"), 0); self.serve()
        self.assertEqual(self.remote.gets, []); self.assertEqual(self.st("stale"), (1,)); self.nothing_left()

    def test_a_full_budget_ends_it_for_good_it_never_waits_and_is_no_first_pass_end_for_room(self):
        real = P.budget_bytes
        for room_on in (False, True):                             # the first pass waits for room (T286); a tail never
            P.NET_ROOM_ON = room_on; P.budget_bytes = lambda: 4 * MB
            rid = "r%d" % room_on
            try:
                keys, _ = self.arrive(rid, 6, 2); t0 = time.monotonic(); self.serve()
            finally:
                P.budget_bytes = real
            self.assertLess(time.monotonic() - t0, 1.0)
            self.assertEqual([g for g in self.remote.gets if g.startswith(rid)], keys[:4]); self.assertTrue(P._npq.empty(), "not queued again")
            self.assertEqual(P.stats["pf_no_room"], 0, "the effect gate holds an end for room without a wait against the first pass")
            self.assertEqual(P.before_admission(self.eng, rid), 4); self.nothing_left()
        self.assertEqual(self.st("end_no_room"), (2,))

    def test_a_chunk_that_does_not_come_ends_it_and_the_prefix_stays(self):
        self.remote.bad = {"r1_03"}
        keys, _ = self.arrive("r1", 6, 2); self.serve()
        self.assertEqual(self.remote.gets, keys[:4]); self.assertEqual(self.st("end_fail", "keys"), (1, 1)); self.assertFalse(P._pending["r1"]["whole"])
        self.assertEqual(P.before_admission(self.eng, "r1"), 3); self.nothing_left()

    def test_a_first_pass_that_ended_short_is_continued_from_there_and_one_with_a_hole_is_not(self):
        self.remote.bad = {"r1_01"}
        keys, _ = self.arrive("r1", 6, 3); self.serve_first(); self.remote.bad = set(); self.serve()
        self.assertEqual(P._pending["r1"]["keys"], keys); self.assertEqual(self.st("keys", "gap"), (5, 0))
        P.before_admission(self.eng, "r1")
        self.cpu.refuse = {"r2_00"}                               # its first chunk could not be pinned: what follows is behind a hole
        b, _ = self.arrive("r2", 6, 3); self.serve()
        self.assertEqual(P._pending["r2"]["keys"], b[1:3]); self.assertEqual(self.st("gap", "started"), (1, 1))
        self.assertEqual(P.before_admission(self.eng, "r2"), 2); self.nothing_left()

    def test_a_preload_dropped_at_its_start_has_no_tail(self):
        P._net_gate_now = lambda q, now: (1.0, "left", H.rec(0.99, 0.0))            # queued quiet, busy at its start, nothing fits the time left
        self.arrive("r1", 6, 2); self.serve()
        self.assertEqual(self.remote.gets, []); self.assertEqual((P.stats["pf_net_gate_drop"],) + self.st("stale"), (1, 1)); self.nothing_left()

    def test_a_prefix_cut_again_at_its_start_is_continued_from_where_it_ended(self):
        P._net_gate_now = lambda q, now: (25e6, "left", H.rec(0.96))
        P._net["chunk"] = F.CH; self.remote.size = F.CH
        keys, n = self.arrive("r1", 13, 9, pred_ms=4000); self.assertEqual(n, 9)
        self.assertEqual(self.serve_first(), keys[:5])
        self.serve(); self.assertEqual(P._pending["r1"]["keys"], keys); self.assertEqual(P.before_admission(self.eng, "r1"), 13); self.nothing_left()

    def test_an_exception_in_it_breaks_nothing_and_its_pins_wait_for_the_admission(self):
        keys, _ = self.arrive("r1", 6, 2); self.serve_first()

        def boom(key, n):
            if key == keys[4]:
                raise RuntimeError("x")
        self.remote.on_get = boom
        self.assertEqual(self.serve(), [[]]); self.assertEqual(P.stats["pf_errors"], 1)
        self.assertTrue([l for l in self.lines if l.startswith("RLKV-PF-NET-TAIL failed for r1")])
        self.assertEqual(P.before_admission(self.eng, "r1"), 4); self.nothing_left()

    def test_it_waits_for_the_guard_before_every_chunk(self):
        seen = []
        real = P.net_wait_idle; P.net_wait_idle = lambda *a, **k: seen.append(len(self.remote.gets))
        try:
            self.arrive("r1", 5, 2); self.serve()
        finally:
            P.net_wait_idle = real
        self.assertEqual(seen, [0, 1, 2, 3, 4])

    def test_its_reads_are_samples_of_the_path_like_any_preloads(self):
        heard = []
        real = P._note_rule; P._note_rule = lambda b, s, now=None: heard.append(b)
        try:
            self.arrive("r1", 5, 2); self.serve()
        finally:
            P._note_rule = real
        self.assertEqual(heard, [MB] * 5)

    def test_it_is_in_no_number_the_scheduler_reads(self):
        self.arrive("r1", 6, 2); self.serve_first()
        box = []
        self.remote.on_get = lambda key, n: (P._net_fit_book(), box.append([b["backlog"] for b in NF.read_books(S.DIR, S.KEY, time.time())]))
        NF.forget_names(); self.serve()
        self.assertEqual(box, [[0]] * 4, "a worker busy with a tail publishes no backlog"); self.assertEqual(P.stats["pf_net_backlog_max_bytes"], 2 * MB)


# ============================================================================================ nothing fits: the whole hit is a tail
class NothingFits(TailOn):
    def test_the_request_gets_an_entry_that_holds_nothing_and_its_tail_fetches_from_the_first_chunk(self):
        keys, n = self.arrive("r1", 4, 0)
        self.assertEqual((n, self.queue_is(), P._net["backlog"]), (0, [("r1", True)], 0))
        ent = P._pending["r1"]; self.assertEqual((ent["state"], ent["keys"], ent["tail_only"], ent["n"]), ("done", [], True, 4))
        self.assertEqual(len(self.eng.unpinned), 1, "the lookup's pins went with the refusal")
        self.assertTrue([l for l in self.lines if "act=skip why=nothing_fits" in l]); self.assertIn("RLKV-PF-NET req=r1 act=tail keys=4 alone=1", self.lines)
        self.serve()
        self.assertEqual(self.remote.gets, keys); self.assertTrue(ent["whole"])
        self.assertEqual(P.before_admission(self.eng, "r1"), 4); self.nothing_left()
        self.assertEqual(self.st("only_admitted", "end_done"), (1, 1))
        self.assertEqual((P.stats["pf_net_admit_done"], P.stats["pf_unpinned_at_admission"], P.stats["pf_net_queued"]), (0, 0, 0), "no first-pass preload")

    def test_admitted_before_its_turn_or_in_the_middle(self):
        self.arrive("r1", 4, 0); self.assertEqual(P.before_admission(self.eng, "r1"), 0); self.serve()
        self.assertEqual((self.remote.gets, self.st("stale", "only_admitted")), ([], (1, 1))); self.nothing_left()
        b, _ = self.arrive("r2", 4, 0)
        self.remote.on_get = lambda key, n: P.before_admission(self.eng, "r2") if key == b[2] else None
        self.serve(); self.assertEqual(self.remote.gets, b[:3]); self.assertEqual(self.st("end_admitted"), (1,)); self.nothing_left()

    def test_nobody_admits_it_the_sweep_takes_its_entry_and_its_pins_and_the_tail_is_stale(self):
        keys, _ = self.arrive("r1", 4, 0)
        self.assertEqual(P.sweep(self.cpu, now=time.time() + P.TTL_S + 1), 1); self.serve()
        self.assertEqual((self.remote.gets, self.st("stale")), ([], (1,))); self.nothing_left()
        b, _ = self.arrive("r2", 4, 0)                            # swept in the middle of it
        self.remote.on_get = lambda key, n: P.sweep(self.cpu, now=time.time() + P.TTL_S + 1) if key == b[2] else None
        self.serve(); self.assertEqual(self.remote.gets, b[:3]); self.assertEqual(self.st("end_admitted"), (1,)); self.nothing_left()
        self.assertEqual(P.before_admission(self.eng, "r2"), 0, "its admission finds nothing of ours")

    def test_a_chunk_of_a_tail_keeps_its_request_from_being_swept(self):
        keys, _ = self.arrive("r1", 4, 2); self.serve_first()
        with P._lock:
            P._pending["r1"]["t"] = time.time() - P.TTL_S + 5     # nearly old enough
        self.serve()
        self.assertEqual(P.sweep(self.cpu, now=time.time() + 10), 0); self.assertEqual(P.before_admission(self.eng, "r1"), 4); self.nothing_left()

    def test_an_entry_the_request_already_has_is_kept_with_its_pins(self):
        keys, _ = self.arrive("r1", 6, 2); self.serve_first()    # the first lookup's prefix is pinned, its tail queued
        again, n = self.arrive("r1", 6, 0)                        # the same request looked up again, and nothing fits now
        self.assertEqual(n, 0); ent = P._pending["r1"]; self.assertEqual(ent["keys"], keys[:2]); self.assertNotIn("tail_only", ent)
        self.serve()
        self.assertEqual(self.remote.gets, keys, "two tails of one request fetch no chunk twice"); self.assertEqual(self.st("nothing"), (1,))
        self.assertEqual(P.before_admission(self.eng, "r1"), 6); self.nothing_left()


# ============================================================================================ threads: the pins never leak
class ThePinsNeverLeak(TailOn):
    def setUp(self):
        super().setUp()
        saved = P.NET_ROOM_MAX_S
        P.NET_ROOM_MAX_S = 0.15                                   # a first-pass fetch may wait for room (T286), as in the arms that carry the tail
        with P._lock:
            for k in P.ROOM_KEYS:
                P.stats[k] = 0

        def back():
            P.NET_ROOM_MAX_S = saved
            with P._lock:
                for k in P.ROOM_KEYS:
                    P.stats.pop(k, None)
        self.addCleanup(back)

    def run_once(self, seed):
        rng = random.Random(seed)
        P.NET_ROOM_ON = bool(seed % 2)
        self.remote.on_get = lambda key, n: time.sleep(rng.choice((0.0, 0.0005, 0.002)))
        real = P.budget_bytes; P.budget_bytes = lambda: (30 if seed < 2 else 9) * MB      # ample, then short of room
        stop = threading.Event(); failed = []

        def promote():
            while not stop.is_set() or not P._npq.empty():
                try:
                    item = P._npq.get(timeout=0.02)
                except Exception:  # noqa: BLE001 -- empty
                    continue
                try:
                    P.net_serve_one(item)
                except Exception as exc:  # noqa: BLE001
                    failed.append(repr(exc))

        def sweep():
            while not stop.is_set():
                P.sweep(self.cpu, now=time.time() + (P.TTL_S + 1 if rng.random() < 0.1 else 0)); time.sleep(0.004)
        ts = [threading.Thread(target=promote), threading.Thread(target=sweep)]
        try:
            for t in ts:
                t.start()
            live = []
            for i in range(60):
                n = rng.randrange(1, 9); rid = "s%dr%d" % (seed, i)
                self.arrive(rid, n, rng.choice((0, 0, rng.randrange(0, n + 1), n, None)), pred_ms=rng.randrange(100, 9000)); live.append(rid)
                time.sleep(rng.choice((0.0, 0.001, 0.004)))
                while len(live) > 8 or (live and rng.random() < 0.4):
                    P.before_admission(self.eng, live.pop(rng.randrange(len(live))))
            for rid in live:
                P.before_admission(self.eng, rid)
            stop.set()
            for t in ts:
                t.join(20)
        finally:
            stop.set(); P.budget_bytes = real
        self.assertEqual(failed, [])
        with P._lock:                                             # a request whose first pass was never started keeps an "admitted" entry until the promoter takes it up: it has
            left = {r: e["state"] for r, e in P._pending.items()}
        self.assertEqual(left, {}, seed)

    def test_a_randomized_run_with_the_promoter_the_admissions_and_the_sweep_on_threads(self):
        for seed in range(4):
            self.run_once(seed)
        self.nothing_left(); self.assertEqual(P.stats["pf_errors"], 0)
        self.assertGreater(self.st("queued")[0], 30); self.assertGreater(self.st("keys")[0], 0); self.assertGreater(P.stats["pf_net_room_waits"], 0)
        ends = sum(self.st("end_done", "end_admitted", "end_no_room", "end_preempted", "end_fail"))
        self.assertEqual(ends, self.st("started")[0], "every turn has one end")
        self.assertEqual(self.st("queued")[0] + self.st("end_preempted")[0], sum(self.st("started", "stale", "gap", "nothing")), "every tail queued was taken up")


# ============================================================================================ the safety properties
class TheSafetyProperty(unittest.TestCase):
    with open(os.path.join(HOOK, "rlkv_prefetch.py")) as _fh:
        SRC = _fh.read()

    def test_it_acts_only_behind_its_switch_fetches_one_chunk_at_a_time_and_never_sleeps(self):
        i = self.SRC.index("def net_serve_tail("); body = self.SRC[i:self.SRC.index("\ndef ", i + 5)]
        self.assertNotIn("time.sleep(", body); self.assertNotIn("batched_get", body); self.assertEqual(body.count("remote.get_blocking(key)"), 1)
        self.assertIn("NET_TAIL_ON = NET_ON and NET_TAIL and NET_FIT", self.SRC)
        seg = body[body.index("with _net_pin_lock:"):body.index("obj.ref_count_down()")]       # the CPU tier is called holding no _lock (LMCache calls ours inside its own)
        self.assertLess(seg.index("live = not gone()"), seg.index("cpu.pin(key)")); self.assertLess(seg.index("cpu.pin(key)"), seg.index("with _lock:"))
        for call, guard in (("net_serve_tail(item)\n", "if NET_TAIL_ON and _when >= NET_TAIL_BASE:"), ("_net_tail_queue(engine, lid, rid, all_keys, deadline, now, q, True)", "if NET_TAIL_ON:"),
                            ("_net_tail_queue(engine, lid, rid, all_keys, deadline, now, q, False)", "if NET_TAIL_ON and mode == NF.FIT and len(keys) < asked:")):
            self.assertEqual(self.SRC.count(call), 1, call)
            j = self.SRC.index(call); self.assertIn(guard, self.SRC[max(0, j - 160):j], call)

    def test_the_variable_is_named_in_the_docs_and_stamped_on_a_banked_arm(self):
        for path in (("lmcache_hook", "README.md"), ("config", "README.md"), ("tools", "run", "provenance.py")):
            with open(os.path.join(REPO, *path)) as fh:
                self.assertIn("RLKV_PREFETCH_NET_FIT_TAIL", fh.read(), path)


# ============================================================================================ the install and the banners
@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheInstallAndTheBanners(unittest.TestCase):
    def run_it(self, env):
        r = TW._run_lm(SG.INSTALL, env)
        self.assertEqual(r.returncode, 0, r.stderr[-1200:])
        return json.loads(r.stdout.strip().split("\n")[-1]), r.stdout + r.stderr

    def test_unset_no_banner_and_no_counter_names_it(self):
        for env in (dict(H.TWIN, RLKV_PREFETCH_NET="1"), dict(H.TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE="fit")):
            _d, text = self.run_it(env)
            self.assertNotIn("FIT TAIL", text); self.assertNotIn("pf_net_tail", text)

    def test_with_the_fit_of_either_gate_it_announces_itself_once_and_the_gates_banner_is_what_it_was(self):
        for env, gate in ((dict(H.TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE="fit"), "TWIN"),
                          (dict(SG.SELF, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_SELF_GATE="fit"), "SELF")):
            d, text = self.run_it(dict(env, RLKV_PREFETCH_NET_FIT_TAIL="1"))
            self.assertEqual(d["mode"], "fit"); self.assertEqual(text.count("RLKV: PREFETCH NET FIT TAIL ACTIVE -- the chunks of a hit past the number that fits (K)"), 1)
            self.assertEqual(text.count(f"RLKV: PREFETCH NET {gate} GATE ACTIVE mode=fit -- decision 2 fetches what fits"), 1)
            self.assertIn("pf_net_tail_on=1", text); self.assertNotIn("FIT TAIL NOT ACTIVE", text)

    def test_without_the_fit_or_the_preload_it_says_not_active(self):
        for env in (dict(H.TWIN, RLKV_PREFETCH_NET="1"), dict(H.TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE="deadline"), dict(H.RULE)):
            _d, text = self.run_it(dict(env, RLKV_PREFETCH_NET_FIT_TAIL="1"))
            self.assertIn("RLKV: PREFETCH NET FIT TAIL NOT ACTIVE -- RLKV_PREFETCH_NET_FIT_TAIL=1 needs the remote preload active and its gate in fit mode", text)
            self.assertNotIn("FIT TAIL ACTIVE", text); self.assertIn("pf_net_tail_on=0", text)


# ============================================================================================ the real classes
E2E = F.E2E[:F.E2E.index("    # ---- request r1: six chunks")] + r'''
    out["tail_on"] = P.NET_TAIL_ON
    eng = types.SimpleNamespace(storage_manager=sm, lookup_pins={})
    eng.lookup_unpin = lambda l: eng.lookup_pins.pop(l, None)

    def look(rid, base, n, k):
        keys = store(base, n)
        lid = "rlkvpf:%s|w=20000|n=0|k=%d" % (rid, k)
        eng.lookup_pins[lid] = dict(sm.batched_contains(list(keys), None, True)[1])
        return keys, P.after_prefetch_lookup(eng, lid, 256 * n)

    def wait_tail(rid, n):
        for _ in range(200):
            if len(P._pending.get(rid, {}).get("keys", ())) >= n: break
            time.sleep(0.05)
        time.sleep(0.2)
    pins = lambda keys: [cpu.hot_cache[k].meta.pin_count for k in keys if k in cpu.hot_cache]
    for name, rid, base, k in (("cut", "r1", 1000, 2), ("none", "r2", 2000, 0)):
        keys, queued = look(rid, base, 5, k)
        wait_tail(rid, 5)
        ent = P._pending.get(rid, {})
        r = out[name] = {"queued": queued, "keys": len(ent.get("keys", ())), "whole": ent.get("whole"), "pins": pins(keys), "pinned_bytes": P.stats["pf_pinned_bytes"],
                         "first": [memoryview(cpu.hot_cache[x].byte_array).cast("B")[0] for x in keys if x in cpu.hot_cache]}
        r["unpinned"] = P.before_admission(eng, rid); r["pins_after"] = pins(keys)
        n2, m2 = sm.batched_contains(list(keys), None, True)         # LMCache's own lookup, as at admission: it pins the five itself
        r["after"] = {a: len(b) for a, b in m2.items()}; r["pins_lookup"] = pins(keys); r["pinned_after"] = P.stats["pf_pinned_bytes"]
    out["stats"] = {k: v for k, v in P.stats.items() if k.startswith("pf_net_tail") or k in ("pf_errors", "pf_net_admit_done", "pf_net_keys")}
    out["backlog"] = P._net["backlog"]
except Exception:
    out["_error"] = traceback.format_exc()[-1500:]
print("RESULT " + json.dumps(out, default=str)); sys.stdout.flush(); os._exit(0)
'''


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class OnTheRealClasses(unittest.TestCase):
    """LMCache 0.5.4's real StorageManager against a real server on localhost, the real promoter thread: five chunks, K = 2 and K = 0."""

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
                   RLKV_PREFETCH_NET_FIT_TAIL="1", RLKV_PREFETCH_NET_ROOM_WAIT="1",
                   RLKV_SCHED_DIR=tempfile.mkdtemp(), RLKV_SCHED_KEY="e2etail", RLKV_SCHED_STATS_PERIOD_S="0")
        r = subprocess.run([LM, "-c", E2E], capture_output=True, text=True, timeout=240, env=env, cwd=REPO)
        line = [x for x in r.stdout.splitlines() if x.startswith("RESULT ")]
        cls.res = json.loads(line[-1][7:]) if line else {"_error": (r.stdout + r.stderr)[-2000:]}

    @classmethod
    def tearDownClass(cls):
        cls.proc.kill(); cls.proc.wait(timeout=10)

    def test_the_prefix_then_the_tail_and_at_admission_the_hit_is_whole_in_cpu_memory_with_lmcaches_own_pins_only(self):
        r = self.res
        self.assertNotIn("_error", r, r.get("_error")); self.assertEqual((r["mode"], r["tail_on"]), ("fit", True))
        for name, queued in (("cut", 2), ("none", 0)):
            x = r[name]
            self.assertEqual((x["queued"], x["keys"], x["whole"], x["pins"], x["pinned_bytes"], x["first"]), (queued, 5, True, [1] * 5, 5 * MB, [1, 2, 3, 4, 5]), name)
            self.assertEqual((x["unpinned"], x["pins_after"], x["pinned_after"]), (5, [0] * 5, 0), name)
            self.assertEqual((x["after"], x["pins_lookup"]), ({"LocalCPUBackend": 5}, [1] * 5), name)
        st = r["stats"]
        self.assertEqual((st["pf_net_tail_queued"], st["pf_net_tail_started"], st["pf_net_tail_keys"], st["pf_net_tail_end_done"], st["pf_net_tail_only_admitted"]),
                         (2, 2, 8, 2, 1), st)
        self.assertEqual((st["pf_errors"], st["pf_net_keys"], st["pf_net_admit_done"], r["backlog"]), (0, 2, 1, 0), st)


if __name__ == "__main__":
    unittest.main()
