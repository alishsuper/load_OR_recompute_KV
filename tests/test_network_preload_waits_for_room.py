"""T286 (12-11), the hook: a fetch from the remote tier that finds the pinned budget full WAITS for room instead of ending --
lmcache_hook/rlkv_prefetch.py, RLKV_PREFETCH_NET_ROOM_WAIT=1 (docs/notes/network_preload_waits_for_room_2026-12-11.md).

Pinned here, and why:
  * INERT WHEN UNSET: for the environment of every arm that existed before, the stats line has the same keys in the same order
    (fingerprints taken from the module before this change), no banner names the wait, the fetch's log line ends where it ended,
    and a fetch that finds no room ends at once, counted pf_no_room, exactly as built;
  * the switch without the remote preload says NOT ACTIVE, counts nothing, and changes no fetch;
  * THE WAIT: the promoter waits on a condition (never a sleep, never a spin) and holds the module's lock only to look; it goes
    on when an admission took pins off -- the fetch then finishes whole; it stops when its own request is admitted, with nothing
    left pinned; after the cap it ends no_room as before with the prefix kept; a fetch queued behind a full budget waits too
    (as built, each such fetch ended with nothing);
  * the waited time is in the fetch's line (room_waits, room_ms) and NOT in the rate the promotions are priced at;
  * every wait is counted under its end, and the fetches that waited and then finished are counted;
  * the just-in-time start stays refused beside the remote preload (the logs' case: waiting for room does better there in every run replayed).
Nothing here starts an engine or touches a GPU."""
import hashlib
import json
import os
import subprocess
import sys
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

P, MB = T.P, T.MB
HAVE_LM = T.HAVE_LM
ENV = H.ENV
ROOM_KEYS = ("pf_net_room_waits", "pf_net_room_got", "pf_net_room_admitted", "pf_net_room_timeouts", "pf_net_room_wait_ms",
             "pf_net_room_wait_max_ms", "pf_net_room_fetches", "pf_net_room_done")
BASE = {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_RULE": "1", "RLKV_SCHED_NET_TIER": "1", "RLKV_PREFETCH_NET": "1"}
# the stats keys (how many, the md5 of their names in order) of the arms that existed before this change, each by the switches
# that shape its stats line -- taken from the module at the commit before this one
BEFORE = (("no switch", {}, (85, "8380bb145c294b0051b814ff2fb7d7d7")),
          ("u / c: always preload", BASE, (109, "8adeaf7733a855990a49336dfa2722e4")),
          ("p / q: + the arrival lookup in one exchange", dict(BASE, RLKV_PREFETCH_NET_BATCH_LOOKUP="1"), (118, "e512bef4abce75af5e1572409e5393a3")),
          ("v: the twin's deadline gate", dict(BASE, RLKV_PREFETCH_NET_TWIN_GATE="deadline"), (123, "035c78a50ea298579e17c35708a729fb")),
          ("y: v + the lookup", dict(BASE, RLKV_PREFETCH_NET_TWIN_GATE="deadline", RLKV_PREFETCH_NET_BATCH_LOOKUP="1"), (132, "90296409d64e6a2ee58c924baee8be30")),
          ("d: the gate without the twin", dict(BASE, RLKV_PREFETCH_NET_SELF_GATE="deadline", RLKV_SCHED_NET_SELF_FLAG="1"), (128, "ae7e6f2cdcdd54c8f21ebf07cfff191f")),
          ("r: p + the lookup skip", dict(BASE, RLKV_PREFETCH_NET_BATCH_LOOKUP="1", RLKV_PREFETCH_NET_LOOKUP_SKIP="1"), (125, "fe400ac5350cd1d9a6ed940169678e94")),
          ("p with the admission-time lookup", dict(BASE, RLKV_PREFETCH_NET_BATCH_LOOKUP="1", RLKV_SCHED_NET_BATCH_LOOKUP="1"), (127, "d5ca402b7b81bd67eb56cf9d0e05eecc")),
          ("the just-in-time start on the local tier", {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_RULE": "1", "RLKV_PREFETCH_LEVERS": "1",
                                                      "RLKV_PREFETCH_JIT": "1", "RLKV_PREFETCH_PIN_ACCT": "1"}, (105, "5c86a9e8367844742954c60e4a40d38b")))
FP = ("import hashlib, json, rlkv_prefetch as P\n"
      "print(json.dumps([len(P.stats), hashlib.md5(','.join(P.stats).encode()).hexdigest(), [k for k in P.stats if 'net_room' in k], "
      "P.NET_ROOM, P.NET_ROOM_ON, P.NET_ROOM_MAX_S, P.JIT_ON]))")


def run_py(env, code):
    e = dict(ENV); e.update(env)
    r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r)\n" % HOOK + code], capture_output=True, text=True, env=e, timeout=120)
    assert r.returncode == 0, r.stderr[-800:]
    return r.stdout


def pend(rid, n):
    P._pending[rid] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time(), "net": True, "n": n, "deadline": None, "whole": False}


class RoomOn(H.NetOn):
    """The remote preload on, and the wait for room on for one test: its counters added and removed."""
    ON = True

    def setUp(self):
        super().setUp()
        self.room_saved = (P.NET_ROOM, P.NET_ROOM_ON, P.NET_ROOM_MAX_S, P.NET_ROOM_POLL_S, P._emit)
        P.NET_ROOM = P.NET_ROOM_ON = self.ON; P.NET_ROOM_MAX_S = 5.0
        self.lines = []
        P._emit = self.lines.append
        if self.ON:
            with P._lock:
                P.stats["pf_net_room_on"] = 1
                for k in ROOM_KEYS:
                    P.stats[k] = 0
        self.addCleanup(self.room_restore)

    def room_restore(self):
        P.NET_ROOM, P.NET_ROOM_ON, P.NET_ROOM_MAX_S, P.NET_ROOM_POLL_S, P._emit = self.room_saved
        with P._lock:
            for k in ("pf_net_room_on",) + ROOM_KEYS:
                P.stats.pop(k, None)

    def held(self, eng, cpu, n=2, rid="r0"):
        """Another request's finished preload holding n chunks of the budget (pinned until its admission)."""
        keys = ["h%s_%d" % (rid, i) for i in range(n)]
        for k in keys:
            cpu.hot[k] = H.NObj(MB); cpu.hot[k].pin()
        with P._lock:
            P._pending[rid] = {"state": "done", "keys": list(keys), "bytes": n * MB, "t": time.time(), "net": True, "n": n, "deadline": None, "whole": True}
            P.stats["pf_pinned_bytes"] += n * MB
        return keys

    def w_line(self, rid="r1"):
        return [l for l in self.lines if l.startswith("RLKV-PF-NET-W req=%s " % rid)]


# ============================================================================================ inert when unset
class InertWhenUnset(unittest.TestCase):
    def test_the_stats_line_of_every_arm_before_has_the_keys_it_had_in_their_order(self):
        for name, env, want in BEFORE:
            n, md5, room, sw, on, _max, _jit = json.loads(run_py(env, FP))
            self.assertEqual((n, md5), want, name); self.assertEqual((room, sw, on), ([], False, False), name)

    def test_this_process_imported_it_unset_and_carries_no_key_of_the_wait(self):
        self.assertFalse(P.NET_ROOM); self.assertFalse(P.NET_ROOM_ON)
        self.assertEqual([k for k in P.stats if "net_room" in k], []); self.assertNotIn("pf_net_room", P.stats_line())

    def test_set_its_counters_follow_every_older_one_and_it_is_on_only_with_the_remote_preload(self):
        n, md5, room, sw, on, mx, _jit = json.loads(run_py(dict(BASE, RLKV_PREFETCH_NET_ROOM_WAIT="1"), FP))
        self.assertEqual((sw, on, mx), (True, True, 30.0)); self.assertEqual(tuple(room), ("pf_net_room_on",) + ROOM_KEYS)
        self.assertEqual(n, 109 + 1 + len(ROOM_KEYS))
        keys = json.loads(run_py(dict(BASE, RLKV_PREFETCH_NET_ROOM_WAIT="1"), "import json, rlkv_prefetch as P\nprint(json.dumps([list(P.stats), P.stats['pf_net_room_on']]))"))
        self.assertEqual(tuple(keys[0][-(1 + len(ROOM_KEYS)):]), ("pf_net_room_on",) + ROOM_KEYS, "the new keys come last"); self.assertEqual(keys[1], 1)
        self.assertEqual(hashlib.md5(",".join(keys[0][:109]).encode()).hexdigest(), BEFORE[1][2][1], "the keys before them are arm u's, in order")
        n, md5, room, sw, on, mx, _jit = json.loads(run_py({"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_RULE": "1", "RLKV_PREFETCH_NET_ROOM_WAIT": "1",
                                                           "RLKV_PREFETCH_NET_ROOM_WAIT_S": "12"}, FP))
        self.assertEqual((sw, on, mx), (True, False, 12.0), "without the remote preload the switch is set and not on")
        n, md5, room, sw, on, mx, _jit = json.loads(run_py(dict(BASE, RLKV_PREFETCH_NET="0", RLKV_PREFETCH_NET_ROOM_WAIT="1"), FP))
        self.assertEqual((sw, on), (True, False))

    def test_any_other_value_of_the_switch_is_off(self):
        for v in ("0", "", "yes", "true", "2"):
            n, md5, room, sw, on, _mx, _jit = json.loads(run_py(dict(BASE, RLKV_PREFETCH_NET_ROOM_WAIT=v), FP))
            self.assertEqual((n, md5, room, sw, on), BEFORE[1][2] + ([], False, False), v)

    def test_the_just_in_time_start_stays_refused_beside_the_remote_preload(self):
        env = dict(BASE, RLKV_PREFETCH_LEVERS="1", RLKV_PREFETCH_JIT="1", RLKV_PREFETCH_NET_ROOM_WAIT="1")
        self.assertFalse(json.loads(run_py(env, FP))[6], "the logs' case: a start held for the clock does worse on the remote tier than waiting for room")


class UnsetTheFetchIsAsBuilt(RoomOn):
    ON = False

    def test_a_fetch_that_finds_no_room_ends_at_once_and_its_line_ends_where_it_ended(self):
        eng, cpu, remote, keys, lid = H.world(6)
        pend("r1", 6)
        t0 = time.monotonic()
        got = P.net_promote(eng, lid, "r1", keys, budget=int(2.5 * MB))
        self.assertLess(time.monotonic() - t0, 0.5)
        self.assertEqual(got, keys[:2]); self.assertEqual(remote.gets, keys[:2])
        self.assertEqual((P.stats["pf_no_room"], P.stats["pf_net_partial"], P.stats["pf_net_done"]), (1, 1, 0))
        line = self.w_line()
        self.assertEqual(len(line), 1)
        self.assertRegex(line[0], r"^RLKV-PF-NET-W req=r1 keys=6 got=2 pinned=2 bytes=%d ms=\d+ end=no_room pinned_total_gb=0\.00$" % (2 * MB))
        self.assertEqual([k for k in P.stats if "net_room" in k], [])

    def test_the_switch_set_without_the_remote_preload_changes_no_fetch(self):
        P.NET_ROOM = True                                         # set, and NET_ROOM_ON False: what the module computes without the preload
        eng, cpu, remote, keys, lid = H.world(4)
        pend("r1", 4)
        self.assertEqual(P.net_promote(eng, lid, "r1", keys, budget=int(1.5 * MB)), keys[:1])
        self.assertEqual(P.stats["pf_no_room"], 1); self.assertNotIn("room_", self.w_line()[0])


# ============================================================================================ the wait
class TheWait(RoomOn):
    def test_room_that_is_there_costs_no_wait(self):
        eng, cpu, remote, keys, lid = H.world(3)
        pend("r1", 3)
        self.assertEqual(P.net_promote(eng, lid, "r1", keys, budget=10 * MB), keys)
        self.assertEqual([P.stats[k] for k in ROOM_KEYS], [0] * len(ROOM_KEYS))
        self.assertRegex(self.w_line()[0], r" end=done pinned_total_gb=0\.00 room_waits=0 room_ms=0$")

    def test_it_goes_on_when_an_admission_took_pins_off_and_the_fetch_finishes_whole(self):
        eng, cpu, remote, keys, lid = H.world(3)
        self.held(eng, cpu, 2)                                    # r0, admitted sooner, holds 2 of the 3 chunks of room
        pend("r1", 3)
        box = {}
        threading.Timer(0.3, lambda: box.update(n=P.before_admission(eng, "r0"))).start()
        t0 = time.monotonic()
        got = P.net_promote(eng, lid, "r1", keys, budget=3 * MB)
        dt = time.monotonic() - t0
        self.assertEqual(got, keys, "the whole hit, where the fetch as built kept one chunk")
        self.assertGreaterEqual(dt, 0.25); self.assertLess(dt, 2.0, "woken by the admission, not by the cap")
        self.assertEqual(box["n"], 2)
        ent = P._pending["r1"]; self.assertEqual((ent["state"], ent["whole"], len(ent["keys"])), ("done", True, 3))
        st = P.stats
        self.assertEqual((st["pf_no_room"], st["pf_net_done"], st["pf_net_partial"]), (0, 1, 0))
        self.assertEqual((st["pf_net_room_waits"], st["pf_net_room_got"], st["pf_net_room_admitted"], st["pf_net_room_timeouts"]), (1, 1, 0, 0))
        self.assertEqual((st["pf_net_room_fetches"], st["pf_net_room_done"]), (1, 1))
        self.assertGreaterEqual(st["pf_net_room_wait_ms"], 250); self.assertEqual(st["pf_net_room_wait_max_ms"], st["pf_net_room_wait_ms"])
        self.assertEqual(st["pf_pinned_bytes"], 3 * MB, "r0's two chunks left the budget, r1's three are in it")
        self.assertRegex(self.w_line()[0], r" end=done pinned_total_gb=\d\.\d\d room_waits=1 room_ms=\d+$")
        self.assertEqual(remote.gets, keys, "no chunk was asked for twice and none while it waited")

    def test_it_is_woken_by_the_admission_not_by_its_own_clock(self):
        P.NET_ROOM_POLL_S = 3.0                                    # were it only looking by its clock, it would take 3 s
        eng, cpu, remote, keys, lid = H.world(2)
        self.held(eng, cpu, 2)
        pend("r1", 2)
        threading.Timer(0.2, P.before_admission, args=(eng, "r0")).start()
        t0 = time.monotonic()
        self.assertEqual(P.net_promote(eng, lid, "r1", keys, budget=2 * MB), keys)
        self.assertLess(time.monotonic() - t0, 1.5)

    def test_room_the_sweep_made_is_found_within_the_look_interval(self):
        P.NET_ROOM_POLL_S = 0.05
        eng, cpu, remote, keys, lid = H.world(2)
        self.held(eng, cpu, 2)
        with P._lock:
            P._pending["r0"]["t"] = time.time() - 10 * P.TTL_S     # nobody admitted r0: the sweep takes its pins off, and notifies nobody
        pend("r1", 2)
        threading.Timer(0.2, P.sweep, args=(cpu,)).start()
        t0 = time.monotonic()
        self.assertEqual(P.net_promote(eng, lid, "r1", keys, budget=2 * MB), keys)
        self.assertLess(time.monotonic() - t0, 1.5)
        self.assertEqual((P.stats["pf_net_room_got"], P.stats["pf_expired"]), (1, 1))

    def test_its_own_admission_ends_the_wait_and_nothing_stays_pinned_for_it(self):
        eng, cpu, remote, keys, lid = H.world(4)
        self.held(eng, cpu, 2)
        pend("r1", 4)
        box = {}
        threading.Timer(0.3, lambda: box.update(n=P.before_admission(eng, "r1"))).start()
        t0 = time.monotonic()
        got = P.net_promote(eng, lid, "r1", keys, budget=3 * MB)
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual(got, keys[:1]); self.assertEqual(remote.gets, keys[:1], "nothing was fetched after the admission")
        self.assertEqual(box["n"], 1, "the admission took the one pin the fetch had made")
        self.assertNotIn("r1", P._pending); self.assertFalse(cpu.hot[keys[0]].pinned)
        st = P.stats
        self.assertEqual((st["pf_net_room_waits"], st["pf_net_room_admitted"], st["pf_net_room_got"], st["pf_net_room_timeouts"]), (1, 1, 0, 0))
        self.assertEqual((st["pf_no_room"], st["pf_net_admit_loading"], st["pf_net_stop_keys"]), (0, 1, 3))
        self.assertEqual((st["pf_net_room_fetches"], st["pf_net_room_done"]), (1, 0))
        self.assertEqual(st["pf_pinned_bytes"], 2 * MB, "only r0's pins are left in the budget")
        self.assertRegex(self.w_line()[0], r" end=admitted pinned_total_gb=\d\.\d\d room_waits=1 room_ms=\d+$")

    def test_after_the_cap_it_ends_no_room_as_built_with_the_prefix_kept(self):
        P.NET_ROOM_MAX_S = 0.3
        eng, cpu, remote, keys, lid = H.world(5)
        self.held(eng, cpu, 2)
        pend("r1", 5)
        t0 = time.monotonic()
        got = P.net_promote(eng, lid, "r1", keys, budget=3 * MB)
        dt = time.monotonic() - t0
        self.assertGreaterEqual(dt, 0.28); self.assertLess(dt, 1.5)
        self.assertEqual(got, keys[:1])
        ent = P._pending["r1"]; self.assertEqual((ent["state"], ent["whole"], len(ent["keys"])), ("done", False, 1))
        st = P.stats
        self.assertEqual((st["pf_no_room"], st["pf_net_partial"], st["pf_net_room_timeouts"], st["pf_net_room_got"]), (1, 1, 1, 0))
        self.assertRegex(self.w_line()[0], r" end=no_room pinned_total_gb=\d\.\d\d room_waits=1 room_ms=\d+$")
        self.assertEqual(P.before_admission(eng, "r1"), 1)

    def test_a_hit_that_alone_exceeds_the_budget_does_not_wait_for_what_only_its_own_admission_frees(self):
        eng, cpu, remote, keys, lid = H.world(5)
        P._net["chunk"] = MB
        pend("r1", 5)
        t0 = time.monotonic()
        got = P.net_promote(eng, lid, "r1", keys, budget=int(2.5 * MB))                 # nobody else holds a pin: the room cannot come back
        self.assertLess(time.monotonic() - t0, 0.5)
        self.assertEqual(got, keys[:2])
        self.assertEqual((P.stats["pf_no_room"], P.stats["pf_net_room_waits"], P.stats["pf_net_partial"]), (1, 0, 1))
        self.assertRegex(self.w_line()[0], r" end=no_room pinned_total_gb=0\.00 room_waits=0 room_ms=0$")

    def test_a_fetch_queued_behind_a_full_budget_waits_too_where_as_built_it_ended_with_nothing(self):
        eng, cpu, remote, keys, lid = H.world(2)
        self.held(eng, cpu, 2)
        P._net["chunk"] = MB
        self.assertEqual(P.after_prefetch_lookup(eng, lid, 512), 2)
        eng.lookup_pins["rlkvpf:r2"] = {"RemoteBackend": ["m0", "m1"]}
        self.assertEqual(P.after_prefetch_lookup(eng, "rlkvpf:r2", 512), 2)
        real_budget = P.budget_bytes; P.budget_bytes = lambda *a, **k: 2 * MB
        try:
            threading.Timer(0.2, P.before_admission, args=(eng, "r0")).start()          # room for r1
            threading.Timer(0.5, P.before_admission, args=(eng, "r1")).start()          # r1 admitted: room for r2
            out = self.serve()
        finally:
            P.budget_bytes = real_budget
        self.assertEqual(out, [keys, ["m0", "m1"]], "both fetched whole, in arrival order")
        st = P.stats
        self.assertEqual((st["pf_no_room"], st["pf_net_done"], st["pf_net_room_fetches"], st["pf_net_room_done"]), (0, 2, 2, 2))
        self.assertEqual(st["pf_net_admit_done"], 2)

    def test_the_waited_time_is_not_in_the_rate_a_finished_fetch_is_priced_at(self):
        heard = []
        real = P.note_full; P.note_full = lambda nbytes, seconds: heard.append((nbytes, seconds))
        try:
            eng, cpu, remote, keys, lid = H.world(2)
            self.held(eng, cpu, 2)
            pend("r1", 2)
            threading.Timer(0.4, P.before_admission, args=(eng, "r0")).start()
            self.assertEqual(P.net_promote(eng, lid, "r1", keys, budget=2 * MB), keys)
        finally:
            P.note_full = real
        self.assertEqual(len(heard), 1); self.assertEqual(heard[0][0], 2 * MB)
        self.assertLess(heard[0][1], 0.2, "0.4 s of it was the wait for room")

    def test_the_wait_alone_room_admitted_and_timeout(self):
        pend("r1", 3)
        with P._lock:
            P.stats["pf_pinned_bytes"] = 2 * MB
        self.assertEqual(P.net_room_wait("r1", MB, 3 * MB, max_s=1.0)[0], "room")
        why, dt = P.net_room_wait("r1", MB, 2 * MB, max_s=0.15, poll_s=0.02)
        self.assertEqual(why, "timeout"); self.assertGreaterEqual(dt, 0.14); self.assertLess(dt, 0.6)
        P._pending["r1"]["state"] = "admitted"
        self.assertEqual(P.net_room_wait("r1", MB, 2 * MB, max_s=1.0)[0], "admitted")
        P._pending.pop("r1")
        self.assertEqual(P.net_room_wait("r1", MB, 2 * MB, max_s=1.0)[0], "admitted", "an entry that is gone is an admission")
        st = P.stats
        self.assertEqual((st["pf_net_room_waits"], st["pf_net_room_got"], st["pf_net_room_timeouts"], st["pf_net_room_admitted"]), (4, 1, 1, 2))
        with P._lock:
            P.stats["pf_pinned_bytes"] = 0

    def test_while_it_waits_the_modules_lock_is_free_and_the_connection_is_idle(self):
        eng, cpu, remote, keys, lid = H.world(2)
        self.held(eng, cpu, 2)
        P._net["chunk"] = MB                                      # a chunk's size is known: the first chunk already finds no room
        pend("r1", 2)
        seen = {}

        def look():
            ok = P._lock.acquire(timeout=0.2)
            seen["lock"] = ok
            if ok:
                P._lock.release()
            seen["flying"] = remote.flying; seen["gets"] = list(remote.gets)
            P.before_admission(eng, "r0")
        threading.Timer(0.25, look).start()
        self.assertEqual(P.net_promote(eng, lid, "r1", keys, budget=2 * MB), keys)
        self.assertTrue(seen["lock"]); self.assertEqual((seen["flying"], seen["gets"]), (0, []))


# ============================================================================================ the safety properties
class TheSafetyProperty(unittest.TestCase):
    with open(os.path.join(HOOK, "rlkv_prefetch.py")) as _fh:
        SRC = _fh.read()

    def body(self, a, b):
        s = self.SRC[self.SRC.index(a):self.SRC.index(b)]
        return "\n".join(l for l in s.splitlines() if not l.lstrip().startswith("#"))

    def test_the_wait_is_on_a_condition_with_a_bound_and_never_a_sleep_or_a_spin(self):
        code = self.body("def net_room_wait(", "def net_promote(")
        self.assertNotIn("time.sleep(", code); self.assertIn("_room_cv.wait(min(left, poll_s))", code)
        self.assertIn("if left <= 0:\n                break", code, "the cap ends it")
        self.assertEqual(code.count("while True:"), 1)

    def test_the_lock_order_is_the_condition_then_the_modules_lock_and_the_admission_notifies_holding_neither(self):
        code = self.body("def net_room_wait(", "def net_promote(")
        self.assertLess(code.index("with _room_cv:"), code.index("with _lock:"))
        adm = self.body("def _net_before_admission(", "def _net_start(")
        i = adm.index("if NET_ROOM_ON:")
        self.assertIn("with _room_cv:\n            _room_cv.notify_all()", adm[i:])
        self.assertGreater(i, adm.index("cpu.unpin(key)"), "after the pins are off")
        seg = adm[i:adm.index("_emit(", i)]
        self.assertNotIn("_lock", seg.replace("_room_cv", "")); self.assertNotIn("_net_pin_lock", seg)
        self.assertEqual(self.SRC.count("_room_cv.notify_all()"), 1)

    def test_nothing_of_it_runs_unless_the_switch_is_on(self):
        prom = self.body("def net_promote(", "def net_serve_one(")
        self.assertIn("if room > budget and NET_ROOM_ON and len(pinned) * est + est <= budget:", prom)
        self.assertEqual(prom.count("net_room_wait("), 1)
        self.assertIn('" room_waits=%d room_ms=%d" % (room_n, int(room_s * 1e3)) if NET_ROOM_ON else ""', prom)
        self.assertIn("if room > budget:\n                with _lock:\n                    stats[\"pf_no_room\"] += 1\n                end = \"no_room\"; break", prom,
                      "the end as built is still there, for the switch off and for the cap")
        self.assertIn('NET_ROOM_ON = NET_ON and NET_ROOM', self.SRC)
        self.assertIn('if NET_ROOM:                                # only with the switch set, so the stats line is unchanged without it', self.SRC)

    def test_every_variable_it_reads_is_named_in_the_module_the_docs_and_the_stamp(self):
        with open(os.path.join(HOOK, "README.md")) as fh:
            doc = fh.read()
        with open(os.path.join(REPO, "config", "README.md")) as fh:
            cfg = fh.read()
        with open(os.path.join(REPO, "tools", "run", "provenance.py")) as fh:
            prov = fh.read()
        for v in ("RLKV_PREFETCH_NET_ROOM_WAIT", "RLKV_PREFETCH_NET_ROOM_WAIT_S"):
            self.assertIn(v, self.SRC); self.assertIn(v, doc, v); self.assertIn(v, cfg, v)
            self.assertIn('"%s"' % v, prov, v + " is not stamped on a banked arm")


# ============================================================================================ the install and the banners
INSTALL = H.INSTALL.replace('"keys": list(P.stats)}))', '"keys": list(P.stats), "room": [P.NET_ROOM, P.NET_ROOM_ON]}))')


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheInstallAndTheBanners(unittest.TestCase):
    def run_it(self, env):
        r = TW._run_lm(INSTALL, env)
        self.assertEqual(r.returncode, 0, r.stderr[-1200:])
        return json.loads(r.stdout.strip().split("\n")[-1]), r.stdout + r.stderr

    def test_unset_no_banner_and_no_counter_names_it(self):
        for env in (H.RULE, H.NETT, H.TWIN, dict(H.TWIN, RLKV_PREFETCH_NET="1"), dict(H.TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE="deadline"),
                    dict(H.TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_BATCH_LOOKUP="1")):
            d, text = self.run_it(dict(env))
            self.assertEqual(d["room"], [False, False]); self.assertNotIn("ROOM WAIT", text); self.assertNotIn("pf_net_room", text)

    def test_set_with_the_remote_preload_it_announces_itself_once_with_its_cap(self):
        d, text = self.run_it(dict(H.TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_ROOM_WAIT="1"))
        self.assertEqual(d["room"], [True, True])
        self.assertEqual(text.count("RLKV: PREFETCH NET ROOM WAIT ACTIVE max_s=30 -- a fetch from the remote tier that finds the pinned budget full waits"), 1)
        self.assertIn("no wait and no rate is forecast", text); self.assertNotIn("ROOM WAIT NOT ACTIVE", text)
        self.assertEqual(text.count("RLKV: PREFETCH NET ACTIVE -- "), 1, "the preload's own banner is the one it was")
        self.assertIn("pf_net_room_on=1", text)
        d, text = self.run_it(dict(H.TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_ROOM_WAIT="1", RLKV_PREFETCH_NET_ROOM_WAIT_S="12"))
        self.assertIn("PREFETCH NET ROOM WAIT ACTIVE max_s=12 -- ", text)

    def test_beside_either_gate_and_the_lookup_in_one_exchange_it_is_active_and_they_are_what_they_were(self):
        for extra, said in (({"RLKV_PREFETCH_NET_TWIN_GATE": "deadline"}, "PREFETCH NET TWIN GATE ACTIVE mode=deadline"),
                            ({"RLKV_PREFETCH_NET_BATCH_LOOKUP": "1"}, "PREFETCH NET BATCH LOOKUP ACTIVE timeout_ms=300")):
            d, text = self.run_it(dict(H.TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_ROOM_WAIT="1", LMCACHE_REMOTE_URL="lm://127.0.0.1:65432", **extra))
            self.assertEqual(d["room"], [True, True]); self.assertIn("PREFETCH NET ROOM WAIT ACTIVE max_s=30", text); self.assertIn(said, text)

    def test_set_without_the_remote_preload_it_says_not_active(self):
        for env in (dict(H.RULE, RLKV_PREFETCH_NET_ROOM_WAIT="1"), dict(H.RULE, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_ROOM_WAIT="1")):
            d, text = self.run_it(env)
            self.assertEqual(d["room"], [True, False])
            self.assertIn("RLKV: PREFETCH NET ROOM WAIT NOT ACTIVE -- RLKV_PREFETCH_NET_ROOM_WAIT=1 needs the remote preload active", text)
            self.assertNotIn("ROOM WAIT ACTIVE", text.replace("ROOM WAIT NOT ACTIVE", "")); self.assertIn("pf_net_room_on=0", text)


# ============================================================================================ the real classes
E2E = r"""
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
    import rlkv_sched_rule as S, rlkv_prefetch as P
    S.install_sched_rule(); out["installed"] = P.install_prefetch()
    out["budget"] = P.budget_bytes(); out["room_on"] = P.NET_ROOM_ON
    ka = [CacheEngineKey("nettier", 1, 0, 1000 + i, torch.bfloat16) for i in range(4)]     # request r1's hit: four chunks of 1 MiB
    kb = [CacheEngineKey("nettier", 1, 0, 2000 + i, torch.bfloat16) for i in range(4)]     # request r2's
    for i, k in enumerate(ka + kb):                                  # on the server only
        o = cpu.allocate(torch.Size([4, 2, 256, 256]), torch.bfloat16, busy_loop=False)
        memoryview(o.byte_array).cast("B")[:8] = bytes([i + 1]) * 8
        remote.submit_put_task(k, o).result(30); o.ref_count_down()
    for _ in range(100):
        if not remote.put_tasks: break
        time.sleep(0.05)
    eng = types.SimpleNamespace(storage_manager=sm, lookup_pins={})
    eng.lookup_unpin = lambda lid: eng.lookup_pins.pop(lid, None)
    def state(rid):
        e = P._pending.get(rid) or {}
        return e.get("state"), len(e.get("keys", ())), e.get("whole")
    n, ma = sm.batched_contains(list(ka), None, True); eng.lookup_pins["rlkvpf:r1"] = dict(ma)
    P.after_prefetch_lookup(eng, "rlkvpf:r1", 1024)                  # r1 arrives first: the real promoter thread fetches its four chunks
    for _ in range(200):
        if state("r1")[0] == "done": break
        time.sleep(0.05)
    out["r1"] = state("r1")
    n, mb = sm.batched_contains(list(kb), None, True); eng.lookup_pins["rlkvpf:r2"] = dict(mb)
    P.after_prefetch_lookup(eng, "rlkvpf:r2", 1024)                  # r2: two chunks fit the budget of six beside r1's four
    time.sleep(1.2)
    out["r2_while_r1_waits"] = state("r2"); out["pinned_while"] = P.stats["pf_pinned_bytes"]
    out["unpinned_r1"] = P.before_admission(eng, "r1")               # r1 is admitted: its pins leave the budget
    for _ in range(100):
        if state("r2")[0] == "done": break
        time.sleep(0.05)
    out["r2_after"] = state("r2"); out["pinned_after"] = P.stats["pf_pinned_bytes"]
    out["r2_pins"] = [cpu.hot_cache[k].meta.pin_count for k in kb if k in cpu.hot_cache]
    n2, m2 = sm.batched_contains(list(kb), None, True)               # LMCache's own lookup, as at r2's admission (after ours took the pins)
    out["unpinned_r2"] = P.before_admission(eng, "r2")
    out["r2_lookup"] = {k: len(v) for k, v in m2.items()}
    out["stats"] = {k: v for k, v in P.stats.items() if k.startswith("pf_net_room") or k in ("pf_no_room", "pf_net_done", "pf_net_partial", "pf_pinned_bytes", "pf_errors")}
except Exception:
    out["_error"] = traceback.format_exc()[-1500:]
print("RESULT " + json.dumps(out)); sys.stdout.flush(); os._exit(0)
"""


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class OnTheRealClasses(unittest.TestCase):
    """LMCache 0.5.4's real StorageManager (LocalCPUBackend + RemoteBackend over lm://) against a real server on localhost, the real
    promoter thread: a pinned budget of six chunks, r1's four chunks preloaded, then r2's four. As built r2 keeps two; with the wait
    it finishes once r1 is admitted."""
    KV = H.KV

    @classmethod
    def setUpClass(cls):
        cls.port = cls.KV.free_pair()
        cls.proc = subprocess.Popen([H.LM, cls.KV.SERVER, "--host", "127.0.0.1", "--port", str(cls.port), "--cap-gb", "0.5"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=cls.KV.ENV)
        for _ in range(200):
            try:
                if cls.KV.ctl("ping", cls.port)[0] == 0:
                    break
            except (ValueError, IndexError):
                pass
            time.sleep(0.2)
        cls.res = {}
        for name, extra in (("built", {}), ("wait", {"RLKV_PREFETCH_NET_ROOM_WAIT": "1"})):
            cls.KV.ctl("clear", cls.port)
            env = dict(ENV, CUDA_VISIBLE_DEVICES="", PYTHONPATH=HOOK, PYTHONHASHSEED="0", LMCACHE_LOCAL_CPU="True", LMCACHE_MAX_LOCAL_CPU_SIZE="1",
                       LMCACHE_REMOTE_URL="lm://127.0.0.1:%d" % cls.port, LMCACHE_REMOTE_SERDE="naive", RLKV_SCHED_RULE="1", RLKV_SCHED_NET_TIER="1",
                       RLKV_SCHED_RATE_NOW="1", RLKV_PREFETCH_AT_ARRIVAL="1", RLKV_PREFETCH_NET="1", RLKV_PREFETCH_PIN_FRAC="0.005859375",   # 6 MiB of the 1 GB tier
                       RLKV_SCHED_DIR=__import__("tempfile").mkdtemp(), RLKV_SCHED_KEY="e2eroom", RLKV_SCHED_STATS_PERIOD_S="0", **extra)
            r = subprocess.run([H.LM, "-c", E2E], capture_output=True, text=True, timeout=240, env=env, cwd=REPO)
            line = [x for x in r.stdout.splitlines() if x.startswith("RESULT ")]
            cls.res[name] = json.loads(line[-1][7:]) if line else {"_error": (r.stdout + r.stderr)[-2000:]}

    @classmethod
    def tearDownClass(cls):
        cls.proc.kill(); cls.proc.wait(timeout=10)

    def test_both_ran_with_a_budget_of_six_chunks(self):
        for name in ("built", "wait"):
            r = self.res[name]
            self.assertNotIn("_error", r, r.get("_error")); self.assertTrue(r["installed"]); self.assertEqual(r["budget"], 6 * MB)
            self.assertEqual(r["r1"], ["done", 4, True], name)
        self.assertFalse(self.res["built"]["room_on"]); self.assertTrue(self.res["wait"]["room_on"])

    def test_as_built_the_second_requests_fetch_ends_for_room_with_two_chunks(self):
        r = self.res["built"]
        self.assertEqual(r["r2_while_r1_waits"], ["done", 2, False]); self.assertEqual(r["r2_after"], ["done", 2, False], "r1's admission brings nothing back")
        self.assertEqual((r["stats"]["pf_no_room"], r["stats"]["pf_net_partial"], r["stats"]["pf_net_done"]), (1, 1, 1))
        self.assertEqual(r["r2_lookup"], {"LocalCPUBackend": 2, "RemoteBackend": 2}, "at its admission half of r2's hit is still on the remote tier")
        self.assertEqual([k for k in r["stats"] if "room" in k], ["pf_no_room"])

    def test_with_the_wait_it_holds_at_two_chunks_and_finishes_when_the_first_request_is_admitted(self):
        r = self.res["wait"]
        self.assertEqual(r["r2_while_r1_waits"], ["loading", 2, False], "waiting, not ended"); self.assertEqual(r["pinned_while"], 6 * MB)
        self.assertEqual(r["unpinned_r1"], 4)
        self.assertEqual(r["r2_after"], ["done", 4, True]); self.assertEqual(r["pinned_after"], 4 * MB); self.assertEqual(r["r2_pins"], [1] * 4)
        self.assertEqual(r["r2_lookup"], {"LocalCPUBackend": 4}, "at its admission r2's whole hit is a CPU hit")
        self.assertEqual(r["unpinned_r2"], 4)
        st = r["stats"]
        self.assertEqual((st["pf_no_room"], st["pf_net_done"], st["pf_net_partial"], st["pf_errors"], st["pf_pinned_bytes"]), (0, 2, 0, 0, 0))
        self.assertEqual((st["pf_net_room_on"], st["pf_net_room_waits"], st["pf_net_room_got"], st["pf_net_room_admitted"], st["pf_net_room_timeouts"]), (1, 1, 1, 0, 0))
        self.assertEqual((st["pf_net_room_fetches"], st["pf_net_room_done"]), (1, 1)); self.assertGreaterEqual(st["pf_net_room_wait_ms"], 800)


if __name__ == "__main__":
    unittest.main()
