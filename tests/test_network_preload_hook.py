"""T281 (12-08), the hook: decision 2's preload from the REMOTE tier, and its gate on the twin -- lmcache_hook/rlkv_prefetch.py.

Pinned here, and why:
  * INERT WHEN UNSET: without RLKV_PREFETCH_NET the stats line has the keys of every arm before, in their order (a fingerprint),
    no banner names the network preload, nothing on the remote backend is wrapped and a lookup id carries no gate flag;
  * the lookup id: the gate's flag rides LAST ("|n=1" quiet, "|n=0" busy) and every older reader of the id still reads its field;
  * the WORKER: the hit's remote chunks (behind its CPU prefix) are fetched ONE AT A TIME through RemoteBackend.get_blocking, put
    into the hot cache and pinned chunk by chunk; the request's admission takes the pins off BEFORE LMCache's own lookup, whatever
    the preload's state, and stops a preload in flight at its next chunk; the pinned budget and a chunk that does not come stop it
    with the prefix kept; a hit with a disk part in front is left to the disk path; the TTL sweep releases a remote preload too;
  * THE GUARD: the promoter waits while a lookup or an admission-time load is in flight on the worker's connection (and a little
    after the last one), for a bounded time -- so a foreground operation never queues behind more than one preload chunk;
  * THE GATE (fake twin records): skip -- no lookup while decision 1's busy flag reads busy; a preload queued while quiet is dropped
    at its start once a fresh record reads busy. deadline -- the rate one worker can expect (the quiet rate; the worker's own fresh
    rate; the twin's left bandwidth over the workers; never above the quiet rate), the whole hit against FIT_FRAC of the predicted
    wait after the backlog, and every refusal counted under its reason. An absent or stale record falls back to the interface's flag
    exactly as decision 1 does (the same _twin_apply, the same _devq);
  * AT ADMISSION the preloaded chunks ARE a CPU hit: on LMCache 0.5.4's real StorageManager, against a real lm:// server, the
    same keys read {RemoteBackend: n} before the preload and {LocalCPUBackend: n} after it;
  * CONTRACTS on the installed LMCache 0.5.4 (every claim the design rests on): one socket and one asyncio lock a connector, the
    connector's get allocates in the CPU tier, no batched get / contains on lm://, a lookup is one EXIST a chunk, the storage manager
    asks the CPU tier first and counts a PREFIX, a pin is a count with a 300 s monitor;
  * the banners and the install on the real classes, with every NOT ACTIVE variant; the effect gate's checks, keyed on banners.
Nothing here starts an engine or touches a GPU; the real server runs on localhost."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK); sys.path.insert(0, os.path.join(REPO, "tests")); sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401
import test_rlkv_prefetch as T  # noqa: E402
import test_network_twin_rule as TW  # noqa: E402
import test_network_tier_kv_server as KV  # noqa: E402

P, S, MB = T.P, T.S, T.MB
LM, HAVE_LM = T.LM, T.HAVE_LM
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "RLKV_"))}
# the stats keys of every arm before T281, in order: 85 keys (computed from the module at the commit before this one)
KEYS_BEFORE = (85, "8380bb145c294b0051b814ff2fb7d7d7")
NET_KEYS = ("pf_net_on", "pf_net_lookups", "pf_net_remote_keys", "pf_net_queued", "pf_net_started", "pf_net_done", "pf_net_partial",
            "pf_net_keys", "pf_net_bytes", "pf_net_ms", "pf_net_fail", "pf_net_stale", "pf_net_admit_done", "pf_net_admit_loading",
            "pf_net_admit_queued", "pf_net_stop_keys", "pf_net_skip_mixed", "pf_net_yields", "pf_net_yield_ms", "pf_net_yield_max_ms",
            "pf_net_yield_timeouts", "pf_net_fg_ops", "pf_net_chunk_bytes", "pf_net_backlog_max_bytes")
GATE_KEYS = ("pf_net_gate", "pf_net_gate_checks", "pf_net_gate_quiet", "pf_net_gate_busy", "pf_net_gate_fallback", "pf_net_gate_skip",
             "pf_net_gate_drop", "pf_net_gate_no_wait", "pf_net_gate_no_rate", "pf_net_gate_blind", "pf_net_gate_fit",
             "pf_net_gate_fit_busy", "pf_net_gate_left_priced", "pf_net_gate_rate_mbps")


class NetOn(unittest.TestCase):
    """The module with the remote preload switched on for one test (and off again after it): its counters added and removed."""
    MODE = ""

    def setUp(self):
        T.reset()
        self.saved = (P.NET, P.NET_ON, P.NET_GATE, dict(P._net), P._start_net_promoter, P.CPU_ROOM, P.NET_LINGER_S, P.NET_YIELD_S,
                      getattr(P, "_net_gate_now"), P.net_gate_flag)
        P.NET = P.NET_ON = True; P.NET_GATE = self.MODE
        P._net.update({"backlog": 0, "chunk": None, "fg": 0, "fg_end": None, "started": False, "mode": self.MODE})
        P._start_net_promoter = lambda: None                      # the tests serve the queue themselves
        P.NET_LINGER_S = 0.0
        with P._lock:
            for k in NET_KEYS + GATE_KEYS:
                P.stats[k] = 0
        while not P._npq.empty():
            P._npq.get_nowait()
        self.addCleanup(self.restore)

    def restore(self):
        (P.NET, P.NET_ON, P.NET_GATE, net, P._start_net_promoter, P.CPU_ROOM, P.NET_LINGER_S, P.NET_YIELD_S, P._net_gate_now,
         P.net_gate_flag) = self.saved
        P._net.clear(); P._net.update(net)
        with P._lock:
            for k in NET_KEYS + GATE_KEYS:
                P.stats.pop(k, None)
            P._pending.clear()
        while not P._npq.empty():
            P._npq.get_nowait()

    def serve(self):
        """Serve everything queued, in the queue's order, on this thread."""
        out = []
        while not P._npq.empty():
            out.append(P.net_serve_one(P._npq.get_nowait()))
        return out


class NObj(T.Obj):
    def get_size(self):
        return self.size


class FakeRemote:
    """get_blocking(key) -> a buffer allocated 'in the CPU tier' (ref 1), or None for a key in `bad`."""
    def __init__(self, size=MB, bad=(), on_get=None, hold_s=0.0):
        self.size, self.bad, self.on_get, self.hold_s = size, set(bad), on_get, hold_s
        self.gets = []; self.times = []; self.flying = 0; self.max_flying = 0; self._l = threading.Lock()

    def get_blocking(self, key):
        with self._l:
            self.flying += 1; self.max_flying = max(self.max_flying, self.flying)
        try:
            self.gets.append(key); self.times.append(time.monotonic())
            if self.hold_s:
                time.sleep(self.hold_s)
            if self.on_get:
                self.on_get(key, len(self.gets))
            return None if key in self.bad else NObj(self.size)
        finally:
            with self._l:
                self.flying -= 1

    def batched_get_blocking(self, keys):
        raise AssertionError("the preload must fetch one chunk at a time, not a batch")


def world(n=4, size=MB, cpu_prefix=0, disk=0, bad=(), on_get=None, rid="r1", lid=None):
    keys = [f"k{i}" for i in range(cpu_prefix + disk + n)]
    cpu = T.FakeCPU(); remote = FakeRemote(size, bad, on_get)
    for k in keys[:cpu_prefix]:
        cpu.hot[k] = NObj(size)
    lid = lid or ("rlkvpf:" + rid)
    pins = {lid: {"LocalCPUBackend": keys[:cpu_prefix], "RemoteBackend": keys[cpu_prefix + disk:]}}
    if disk:
        pins[lid]["LocalDiskBackend"] = keys[cpu_prefix:cpu_prefix + disk]
    eng = T.FakeEngine(cpu, T.FakeDisk({k: T.Meta(size, "/tier/" + k) for k in keys[cpu_prefix:cpu_prefix + disk]}), pins)
    eng.storage_manager.storage_backends["RemoteBackend"] = remote
    return eng, cpu, remote, keys[cpu_prefix + disk:], lid


# ============================================================================================ inert when unset
class InertWhenUnset(unittest.TestCase):
    def run_py(self, env, code):
        e = dict(ENV); e.update(env)
        r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r)\n" % HOOK + code], capture_output=True, text=True, env=e, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return r.stdout

    FP = "import hashlib, json, rlkv_prefetch as P\nprint(json.dumps([len(P.stats), hashlib.md5(','.join(P.stats).encode()).hexdigest(), P.NET, P.NET_ON, P.NET_GATE, [k for k in P.stats if 'net' in k]]))"

    def test_the_stats_line_has_the_keys_of_every_arm_before_in_their_order(self):
        for env in ({}, {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_RULE": "1"},
                    {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_NET_TIER": "1", "RLKV_SCHED_NET_TWIN": "/dev/shm/x.json"}):
            n, md5, net, on, gate, keys = json.loads(self.run_py(env, self.FP))
            self.assertEqual((n, md5), KEYS_BEFORE, env); self.assertEqual((net, on, gate, keys), (False, False, "", []), env)

    def test_this_process_imported_it_unset_and_carries_no_network_key(self):
        self.assertFalse(P.NET); self.assertFalse(P.NET_ON); self.assertEqual(P.NET_GATE, "")
        self.assertEqual([k for k in P.stats if "net" in k], [])
        self.assertNotIn("pf_net", P.stats_line())

    def test_set_the_counters_follow_the_old_ones_and_each_switch_adds_only_its_own(self):
        base = {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_NET_TIER": "1", "RLKV_PREFETCH_NET": "1"}
        n, md5, net, on, gate, keys = json.loads(self.run_py(base, self.FP))
        self.assertEqual((net, on, gate), (True, True, "")); self.assertEqual(tuple(keys), NET_KEYS); self.assertEqual(n, KEYS_BEFORE[0] + len(NET_KEYS))
        n, md5, net, on, gate, keys = json.loads(self.run_py(dict(base, RLKV_PREFETCH_NET_TWIN_GATE="deadline"), self.FP))
        self.assertEqual(gate, "deadline"); self.assertEqual(tuple(keys), NET_KEYS + GATE_KEYS)
        self.assertEqual(json.loads(self.run_py(dict(base, RLKV_PREFETCH_NET_TWIN_GATE="1"), self.FP))[4], "skip")   # 1 = the simple mode
        n, md5, net, on, gate, keys = json.loads(self.run_py({"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_PREFETCH_NET": "1"}, self.FP))
        self.assertEqual((net, on), (True, False), "without RLKV_SCHED_NET_TIER the preload is set but not on")

    def test_unset_the_arrival_sends_the_old_id_and_the_worker_ignores_remote_chunks(self):
        T.reset()
        client = T.FakeClient()
        P.at_arrival(T.sched(4, 4, 3, client), T.req("r9"))
        self.assertEqual(client.calls[0][1], "rlkvpf:r9")
        eng, cpu, remote, keys, lid = world(3)
        self.assertEqual(P.after_prefetch_lookup(eng, lid, 768), 0)
        self.assertEqual(remote.gets, []); self.assertEqual(eng.unpinned, [lid]); self.assertNotIn("r1", P._pending)
        self.assertEqual(P.before_admission(eng, "r1"), 0)


class TheLookupId(unittest.TestCase):
    def test_the_gates_flag_rides_last_and_every_older_field_still_reads(self):
        base = P.make_lid("cmpl-7", 12.5, 310, 1)
        self.assertEqual(base, "rlkvpf:cmpl-7|w=12500|p=310|q=1")
        for quiet, n in ((True, 1), (False, 0)):
            lid = P.net_lid(base, quiet)
            self.assertTrue(lid.endswith("|n=%d" % n)); self.assertEqual(P.parse_lid_n(lid), n)
            self.assertEqual(P.parse_lid(lid), ("cmpl-7", 12.5)); self.assertEqual(P.parse_lid_p(lid), 310.0); self.assertEqual(P.parse_lid_q(lid), 1)
        lid = P.net_lid(P.make_lid("cmpl-8", 3.0), False)
        self.assertEqual(lid, "rlkvpf:cmpl-8|w=3000|n=0"); self.assertEqual(P.parse_lid(lid), ("cmpl-8", 3.0))
        self.assertIsNone(P.parse_lid_p(lid)); self.assertIsNone(P.parse_lid_q(lid))
        self.assertEqual(P.parse_lid(P.net_lid(P.make_lid("cmpl-9"), True)), ("cmpl-9", None))

    def test_no_flag_no_change(self):
        self.assertEqual(P.net_lid("rlkvpf:x|w=5", None), "rlkvpf:x|w=5")
        for lid in ("rlkvpf:a", "rlkvpf:a|w=900", "rlkvpf:a|w=900|p=300", "rlkvpf:a|w=900|p=300|q=0"):
            self.assertIsNone(P.parse_lid_n(lid)); self.assertEqual(P._strip_n(lid), lid)
        self.assertIsNone(P.parse_lid_n("rlkvpf:a|n=x"))


# ============================================================================================ the worker
class TheRemotePreload(NetOn):
    def test_the_remote_chunks_are_fetched_one_at_a_time_in_order_and_pinned(self):
        eng, cpu, remote, keys, lid = world(4, cpu_prefix=2)
        self.assertEqual(P.after_prefetch_lookup(eng, lid, 1536), 4)
        self.assertEqual(P._pending["r1"]["state"], "queued"); self.assertEqual(remote.gets, [])
        self.assertEqual(self.serve(), [keys])
        self.assertEqual(remote.gets, keys); self.assertEqual(remote.max_flying, 1)
        self.assertEqual(sorted(k for k in cpu.hot if k in keys), keys); self.assertEqual(cpu.pins, keys)
        self.assertTrue(all(cpu.hot[k].pinned and cpu.hot[k].ref == 1 for k in keys), "the hot cache holds the only reference")
        ent = P._pending["r1"]
        self.assertEqual((ent["state"], ent["keys"], ent["bytes"], ent["whole"]), ("done", keys, 4 * MB, True))
        st = P.stats
        self.assertEqual((st["pf_net_lookups"], st["pf_net_remote_keys"], st["pf_net_queued"], st["pf_net_started"], st["pf_net_done"]), (1, 4, 1, 1, 1))
        self.assertEqual((st["pf_net_keys"], st["pf_net_bytes"], st["pf_pinned_bytes"], st["pf_net_chunk_bytes"]), (4, 4 * MB, 4 * MB, MB))
        self.assertEqual((st["pf_promoted_keys"], st["pf_promote_bytes"]), (4, 4 * MB), "the old counters count a remote chunk as promoted")
        self.assertEqual(eng.unpinned, [lid], "the prefetch lookup's own pins are released when the preload ends")
        self.assertEqual(P._net["backlog"], 0)

    def test_admission_takes_the_pins_off_before_lmcaches_lookup_and_counts_a_finished_preload(self):
        eng, cpu, remote, keys, lid = world(3)
        P.after_prefetch_lookup(eng, lid, 768); self.serve()
        self.assertEqual(P.before_admission(eng, "r1"), 3)
        self.assertEqual(cpu.unpins, keys); self.assertFalse(any(cpu.hot[k].pinned for k in keys))
        self.assertNotIn("r1", P._pending)
        self.assertEqual((P.stats["pf_net_admit_done"], P.stats["pf_unpinned_at_admission"], P.stats["pf_pinned_bytes"]), (1, 1, 0))
        self.assertEqual(P.before_admission(eng, "r1"), 0, "a second admission lookup finds nothing of ours")

    def test_a_request_admitted_before_its_preload_started_fetches_nothing(self):
        eng, cpu, remote, keys, lid = world(3)
        P.after_prefetch_lookup(eng, lid, 768)
        self.assertEqual(P.before_admission(eng, "r1"), 0)
        self.assertEqual(self.serve(), [[]])
        self.assertEqual(remote.gets, []); self.assertNotIn("r1", P._pending); self.assertEqual(eng.unpinned, [lid])
        self.assertEqual((P.stats["pf_net_admit_queued"], P.stats["pf_net_stale"], P.stats["pf_net_started"]), (1, 1, 0))

    def test_a_request_admitted_mid_preload_stops_it_at_the_next_chunk_and_nothing_stays_pinned(self):
        box = {}

        def on_get(key, n):
            if n == 2:                                            # the admission arrives while the second chunk is on the wire
                box["n"] = P.before_admission(box["eng"], "r1")
        eng, cpu, remote, keys, lid = world(5, on_get=on_get); box["eng"] = eng
        P.after_prefetch_lookup(eng, lid, 1280)
        self.assertEqual(self.serve(), [keys[:1]])
        self.assertEqual(remote.gets, keys[:2], "the chunk in flight is finished, no further one is asked for")
        self.assertEqual(box["n"], 1, "the admission took the one pin the preload had made")
        self.assertEqual(cpu.unpins, keys[:1]); self.assertFalse(any(o.pinned for o in cpu.hot.values()))
        self.assertIn(keys[1], cpu.hot, "the second chunk still lands in the hot cache, unpinned")
        self.assertNotIn("r1", P._pending); self.assertEqual(P.stats["pf_pinned_bytes"], 0)
        self.assertEqual((P.stats["pf_net_admit_loading"], P.stats["pf_net_stop_keys"], P.stats["pf_net_done"]), (1, 3, 0))

    def test_the_pinned_budget_stops_it_with_the_prefix_kept(self):
        eng, cpu, remote, keys, lid = world(6)
        P._pending["r1"] = {"state": "queued", "keys": [], "bytes": 0, "t": time.time(), "net": True, "n": 6, "deadline": None, "whole": False}
        got = P.net_promote(eng, lid, "r1", keys, budget=int(2.5 * MB))
        self.assertEqual(got, keys[:2], "a third chunk would pass the budget: it is not asked for")
        self.assertEqual(remote.gets, keys[:2])
        ent = P._pending["r1"]; self.assertEqual((ent["state"], ent["whole"], len(ent["keys"])), ("done", False, 2))
        self.assertEqual((P.stats["pf_no_room"], P.stats["pf_net_partial"], P.stats["pf_net_done"]), (1, 1, 0))
        self.assertEqual(P.before_admission(eng, "r1"), 2)

    def test_a_chunk_that_does_not_come_ends_it_and_the_prefix_stays(self):
        eng, cpu, remote, keys, lid = world(4, bad=("k2",))
        P.after_prefetch_lookup(eng, lid, 1024)
        self.assertEqual(self.serve(), [keys[:2]])
        self.assertEqual(remote.gets, keys[:3]); self.assertEqual((P.stats["pf_net_fail"], P.stats["pf_read_fail"], P.stats["pf_net_partial"]), (1, 1, 1))

    def test_a_hit_with_a_disk_part_in_front_is_left_to_the_disk_path(self):
        eng, cpu, remote, keys, lid = world(2, disk=2)
        real = P._start_promoter; P._start_promoter = lambda: None
        try:
            self.assertEqual(P.after_prefetch_lookup(eng, lid, 1024), 2)
        finally:
            P._start_promoter = real
        self.assertEqual(P.stats["pf_net_skip_mixed"], 1); self.assertTrue(P._npq.empty()); self.assertEqual(P._q.qsize(), 1)
        self.assertNotIn("net", P._pending["r1"])

    def test_a_cpu_only_hit_queues_nothing(self):
        eng, cpu, remote, keys, lid = world(0, cpu_prefix=3)
        self.assertEqual(P.after_prefetch_lookup(eng, lid, 768), 0)
        self.assertTrue(P._npq.empty()); self.assertEqual(eng.unpinned, [lid]); self.assertEqual(P.stats["pf_net_lookups"], 0)

    def test_the_cpu_tiers_room_holds_for_a_remote_source_too(self):
        P.CPU_ROOM = True; P._cpu_stall["last"] = time.time()
        try:
            eng, cpu, remote, keys, lid = world(3)
            self.assertEqual(P.after_prefetch_lookup(eng, lid, 768), 0)
            self.assertEqual(P.stats["pf_skip_cpu_room"], 1); self.assertTrue(P._npq.empty()); self.assertEqual(eng.unpinned, [lid])
        finally:
            P._cpu_stall["last"] = None

    def test_the_sweep_releases_a_remote_preload_nobody_admitted(self):
        eng, cpu, remote, keys, lid = world(3)
        P.after_prefetch_lookup(eng, lid, 768); self.serve()
        self.assertEqual(P.sweep(cpu, now=time.time() + P.TTL_S + 1), 1)
        self.assertEqual(cpu.unpins, keys); self.assertEqual(P.stats["pf_pinned_bytes"], 0); self.assertEqual(P.stats["pf_expired"], 1)

    def test_its_reads_are_handed_to_the_rules_current_rate_like_a_disk_preloads(self):
        heard = []
        real = P._note_rule; P._note_rule = lambda b, s, now=None: heard.append(b)
        try:
            eng, cpu, remote, keys, lid = world(3)
            P.after_prefetch_lookup(eng, lid, 768); self.serve()
        finally:
            P._note_rule = real
        self.assertEqual(heard, [MB, MB, MB])

    def test_two_requests_are_served_in_arrival_order_and_the_backlog_is_charged(self):
        eng, cpu, remote, keys, lid = world(2)
        P._net["chunk"] = MB
        P.after_prefetch_lookup(eng, lid, 512)
        eng.lookup_pins["rlkvpf:r2"] = {"RemoteBackend": ["m0", "m1", "m2"]}
        P.after_prefetch_lookup(eng, "rlkvpf:r2", 768)
        self.assertEqual(P._net["backlog"], 5 * MB); self.assertEqual(P.stats["pf_net_backlog_max_bytes"], 5 * MB)
        self.serve()
        self.assertEqual(remote.gets, keys + ["m0", "m1", "m2"]); self.assertEqual(P._net["backlog"], 0)


# ============================================================================================ the guard
class TheGuard(NetOn):
    def test_an_idle_connection_costs_nothing(self):
        self.assertLess(P.net_wait_idle(1.0, 0.0), 0.01); self.assertEqual(P.stats["pf_net_yields"], 0)

    def test_the_promoter_waits_while_a_foreground_operation_is_in_flight(self):
        P.net_fg(1)
        threading.Timer(0.25, P.net_fg, args=(-1,)).start()
        dt = P.net_wait_idle(5.0, 0.0)
        self.assertGreaterEqual(dt, 0.2); self.assertLess(dt, 2.0)
        self.assertEqual((P.stats["pf_net_yields"], P.stats["pf_net_yield_timeouts"], P.stats["pf_net_fg_ops"]), (1, 0, 1))
        self.assertGreaterEqual(P.stats["pf_net_yield_max_ms"], 200)

    def test_it_lingers_after_the_last_one_so_an_admissions_load_follows_its_lookup(self):
        P.net_fg(1); P.net_fg(-1)
        dt = P.net_wait_idle(5.0, 0.2)
        self.assertGreaterEqual(dt, 0.15); self.assertLess(dt, 1.0)
        self.assertLess(P.net_wait_idle(5.0, 0.2), 0.05, "the linger is counted from the operation's end, once")

    def test_the_wait_is_bounded(self):
        P.net_fg(1)
        try:
            dt = P.net_wait_idle(0.2, 0.0)
        finally:
            P.net_fg(-1)
        self.assertGreaterEqual(dt, 0.18); self.assertLess(dt, 1.0); self.assertEqual(P.stats["pf_net_yield_timeouts"], 1)

    def test_nested_operations_count(self):
        P.net_fg(1); P.net_fg(1); P.net_fg(-1)
        self.assertEqual(P._net["fg"], 1)
        P.net_fg(-1); P.net_fg(-1)
        self.assertEqual(P._net["fg"], 0, "never below zero")

    def test_no_chunk_is_asked_for_while_an_admission_time_load_is_in_flight(self):
        eng, cpu, remote, keys, lid = world(3)
        P.after_prefetch_lookup(eng, lid, 768)
        P.net_fg(1); t0 = time.monotonic()
        threading.Timer(0.3, P.net_fg, args=(-1,)).start()
        self.serve()
        self.assertEqual(remote.gets, keys); self.assertGreaterEqual(remote.times[0] - t0, 0.25, "the first chunk waited for the load")
        self.assertEqual(remote.max_flying, 1)

    def test_a_foreground_operation_meets_at_most_one_preload_chunk(self):
        """Each chunk takes 50 ms; a 'load' announces itself during the second chunk and stays 150 ms: the third chunk is asked for
        only after it ended."""
        box = {"t_end": None}

        def on_get(key, n):
            if n == 2:
                P.net_fg(1)

                def end():
                    box["t_end"] = time.monotonic(); P.net_fg(-1)
                threading.Timer(0.15, end).start()
        eng, cpu, remote, keys, lid = world(4, on_get=on_get); remote.hold_s = 0.05
        P.after_prefetch_lookup(eng, lid, 1024); self.serve()
        self.assertEqual(remote.gets, keys)
        self.assertGreaterEqual(remote.times[2], box["t_end"] - 0.005)


# ============================================================================================ the gate, pure
def rec(util=0.96, left=400e6, t=None, up=True):
    return {"t": time.time() if t is None else t, "ok": True, "path_util": util, "path_left_bps": left, "path_up": up}


class TheGatesRate(unittest.TestCase):
    Q = 540e6

    def rate(self, q, r, own=None, age=None, workers=2, now=1000.0):
        return P.net_gate_rate(q, r, own, None if age is None else now - age, now, self.Q, workers, 60.0, S.twin_rate, S.twin_busy)

    def test_quiet_is_the_calibrated_quiet_rate(self):
        self.assertEqual(self.rate(1, rec(0.01, 9.9e9)), (540e6, "quiet"))
        self.assertEqual(self.rate(1, None, own=90e6, age=5), (540e6, "quiet"), "the flag says quiet: a slow old sample of our own is not the price")
        self.assertEqual(P.net_gate_rate(1, None, 300e6, 990.0, 1000.0, 0, 2, 60.0, S.twin_rate, S.twin_busy), (300e6, "own"))

    def test_busy_with_a_fresh_sample_of_our_own_is_that_sample(self):
        self.assertEqual(self.rate(0, rec(0.96, 400e6), own=90e6, age=5), (90e6, "own"))

    def test_busy_with_a_stale_sample_is_no_more_than_the_left_bandwidth_over_the_workers(self):
        self.assertEqual(self.rate(0, rec(0.96, 400e6), own=500e6, age=120), (25e6, "left"))       # 400 Mbit/s / 8 / 2 workers
        self.assertEqual(self.rate(0, rec(0.96, 400e6), own=10e6, age=120), (10e6, "own"), "never ABOVE our own slower figure")
        self.assertEqual(self.rate(0, rec(0.96, 400e6)), (25e6, "left"), "no sample of our own at all")
        self.assertEqual(self.rate(0, rec(0.96, 0.0)), (1.0, "left"), "a full link leaves a rate nothing fits")
        self.assertEqual(self.rate(0, rec(0.96, 400e6), workers=1), (50e6, "left"))

    def test_busy_is_never_priced_above_the_quiet_rate(self):
        self.assertEqual(self.rate(0, rec(0.6, 9e9)), (540e6, "left"))
        self.assertEqual(self.rate(0, None, own=900e6, age=5), (540e6, "own"))

    def test_without_a_record_the_flag_alone_decides_and_busy_uses_our_own_rate(self):
        self.assertEqual(self.rate(0, None, own=80e6, age=300), (80e6, "own"))
        self.assertEqual(self.rate(0, None), (None, "none"))
        self.assertEqual(self.rate(None, None, own=80e6, age=5), (80e6, "own"), "no flag, no record: priced as busy")

    def test_without_a_flag_the_fresh_record_reads_for_itself(self):
        self.assertEqual(self.rate(None, rec(0.02, 9.8e9)), (540e6, "quiet"))
        self.assertEqual(self.rate(None, rec(0.96, 400e6)), (25e6, "left"))
        self.assertEqual(self.rate(None, rec(0.02, 9.8e9, up=False))[1], "left", "a path that is down reads busy")


class TheGatesFit(unittest.TestCase):
    def test_the_whole_hit_against_the_share_of_the_wait(self):
        # 13 chunks of 17 MB = 221 MB a worker (a 3,328-token hit of Llama-3.1-8B at TP 2)
        self.assertTrue(P.net_fits(13, 17 * MB, 540e6, 20.0, 0, 0.8))                 # quiet: 0.43 s against 16 s
        self.assertTrue(P.net_fits(13, 17 * MB, 67e6, 20.0, 0, 0.8))                  # the busy share of stage 1: 3.5 s against 16 s
        self.assertFalse(P.net_fits(13, 17 * MB, 67e6, 4.0, 0, 0.8))                  # a short wait: 3.5 s against 3.2 s
        self.assertFalse(P.net_fits(13, 17 * MB, 25e6, 10.0, 0, 0.8))                 # the left bandwidth: 9.3 s against 8 s

    def test_the_preloads_queued_ahead_are_charged_first(self):
        self.assertTrue(P.net_fits(13, 17 * MB, 67e6, 20.0, 600 * MB, 0.8))           # 9.4 s ahead + 3.5 s
        self.assertFalse(P.net_fits(13, 17 * MB, 67e6, 20.0, 900 * MB, 0.8))          # 14.1 s ahead + 3.5 s > 16 s

    def test_an_unknown_size_rate_or_wait_fits_nothing(self):
        for a in ((0, MB, 1e8, 9.0), (3, None, 1e8, 9.0), (3, MB, None, 9.0), (3, MB, 1e8, None), (3, MB, 0, 9.0)):
            self.assertFalse(P.net_fits(*a))

    def test_at_its_start_only_a_fresh_busy_record_drops_a_queued_preload(self):
        busy, quiet = rec(0.96), rec(0.02)
        tb = S.twin_busy
        self.assertFalse(P.net_gate_drop("skip", 1, None, tb, False), "no record: the decision at arrival stands")
        self.assertFalse(P.net_gate_drop("skip", 1, quiet, tb, False))
        self.assertTrue(P.net_gate_drop("skip", 1, busy, tb, True), "skip: nothing starts on a busy path")
        self.assertTrue(P.net_gate_drop("deadline", 1, busy, tb, False), "queued while quiet, it no longer fits at the busy rate")
        self.assertFalse(P.net_gate_drop("deadline", 1, busy, tb, True))
        self.assertFalse(P.net_gate_drop("deadline", 0, busy, tb, False), "weighed on the busy path at arrival already")
        self.assertFalse(P.net_gate_drop("deadline", 1, None, tb, False))


# ============================================================================================ the gate, at arrival (scheduler)
class TheGateAtArrivalSkip(NetOn):
    MODE = "skip"

    def test_no_lookup_while_the_flag_reads_busy(self):
        P.net_gate_flag = lambda now=None: (False, rec(0.96))
        client = T.FakeClient()
        self.assertIsNone(P.at_arrival(T.sched(4, 4, 3, client), T.req("r1")))
        self.assertEqual(client.calls, []); self.assertNotIn("r1", P._sent)
        self.assertEqual((P.stats["pf_net_gate_checks"], P.stats["pf_net_gate_busy"], P.stats["pf_net_gate_skip"], P.stats["pf_sent"]), (1, 1, 1, 0))

    def test_quiet_the_lookup_goes_out_with_the_flag(self):
        P.net_gate_flag = lambda now=None: (True, rec(0.02))
        client = T.FakeClient()
        P.at_arrival(T.sched(4, 4, 3, client), T.req("r1"))
        self.assertEqual(client.calls[0][1], "rlkvpf:r1|n=1")
        self.assertEqual((P.stats["pf_net_gate_quiet"], P.stats["pf_net_gate_skip"], P.stats["pf_net_gate_fallback"], P.stats["pf_sent"]), (1, 0, 0, 1))

    def test_a_flag_from_the_interfaces_counters_is_counted_as_a_fallback(self):
        P.net_gate_flag = lambda now=None: (False, None)
        client = T.FakeClient()
        self.assertIsNone(P.at_arrival(T.sched(4, 4, 3, client), T.req("r1")))
        self.assertEqual((P.stats["pf_net_gate_fallback"], P.stats["pf_net_gate_skip"]), (1, 1))

    def test_a_flag_that_cannot_be_read_gates_nothing_and_never_breaks_an_arrival(self):
        def boom(now=None):
            raise OSError("no flag")
        P.net_gate_flag = boom
        client = T.FakeClient()
        P.at_arrival(T.sched(4, 4, 3, client), T.req("r1"))
        self.assertEqual(client.calls[0][1], "rlkvpf:r1"); self.assertEqual(P.stats["pf_errors"], 1)

    def test_an_idle_engine_is_not_even_asked(self):
        P.net_gate_flag = lambda now=None: self.fail("the gate was read for a request that does not wait")
        P.at_arrival(T.sched(1, 4, 1, T.FakeClient()), T.req("r1"))
        self.assertEqual(P.stats["pf_net_gate_checks"], 0)

    def test_a_preload_queued_while_quiet_is_not_started_once_a_fresh_record_reads_busy(self):
        eng, cpu, remote, keys, lid = world(3, lid="rlkvpf:r1|n=1")
        P.after_prefetch_lookup(eng, lid, 768)
        P._net_gate_now = lambda q, now: (25e6, "left", rec(0.96))
        self.assertEqual(self.serve(), [[]])
        self.assertEqual(remote.gets, []); self.assertEqual(P.stats["pf_net_gate_drop"], 1); self.assertNotIn("r1", P._pending)
        self.assertEqual(eng.unpinned, [lid]); self.assertEqual(P.before_admission(eng, "r1"), 0)

    def test_without_a_fresh_record_at_its_start_it_runs(self):
        eng, cpu, remote, keys, lid = world(3, lid="rlkvpf:r1|n=1")
        P.after_prefetch_lookup(eng, lid, 768)
        P._net_gate_now = lambda q, now: (None, "none", None)
        self.assertEqual(self.serve(), [keys])


class TheGateAtArrivalDeadline(NetOn):
    MODE = "deadline"

    def setUp(self):
        super().setUp()
        with P._lock:
            P._adm.clear()

    def test_no_wait_estimate_no_preload(self):
        P.net_gate_flag = lambda now=None: (True, rec(0.02))
        client = T.FakeClient()
        self.assertIsNone(P.at_arrival(T.sched(4, 4, 3, client), T.req("r1")))
        self.assertEqual(client.calls, []); self.assertEqual(P.stats["pf_net_gate_no_wait"], 1)

    def test_the_lookup_carries_the_predicted_wait_and_the_flag_busy_or_quiet(self):
        now = time.monotonic()
        for i in range(10):
            P.note_admissions(1, now - 10 + i)                    # 10 admissions over ~10 s: about one a second
        for quiet, n in ((True, 1), (False, 0)):
            P.net_gate_flag = lambda now=None, q=quiet: (q, rec(0.02 if q else 0.96))
            client = T.FakeClient()
            P.at_arrival(T.sched(4, 4, 5, client), T.req("r%d" % n))
            lid = client.calls[0][1]
            self.assertRegex(lid, r"^rlkvpf:r%d\|w=\d+\|n=%d$" % (n, n))
            rid, pred = P.parse_lid(lid)
            self.assertEqual(rid, "r%d" % n); self.assertTrue(3.0 < pred < 8.0, pred)      # 4 ahead + itself over ~1 / s
        self.assertEqual((P.stats["pf_net_gate_quiet"], P.stats["pf_net_gate_busy"], P.stats["pf_net_gate_skip"]), (1, 1, 0),
                         "deadline mode never refuses at arrival for busy alone")

    def offer(self, rate, src="quiet", pred_ms=20000, q=1, n=13, chunk=17 * MB, record=None):
        P._net["chunk"] = chunk
        lid = "rlkvpf:r1|w=%d|n=%d" % (pred_ms, q) if pred_ms is not None else "rlkvpf:r1|n=%d" % q
        eng, cpu, remote, keys, lid = world(n, size=chunk or MB, lid=lid)
        P._net_gate_now = lambda qq, now: (rate, src, record)
        return eng, remote, keys, lid, P.after_prefetch_lookup(eng, lid, 256 * n)

    def test_a_hit_that_fits_its_wait_is_queued_quiet_or_busy(self):
        eng, remote, keys, lid, n = self.offer(540e6)
        self.assertEqual(n, 13); self.assertEqual((P.stats["pf_net_gate_fit"], P.stats["pf_net_gate_fit_busy"], P.stats["pf_net_gate_rate_mbps"]), (1, 0, 540))
        self.assertAlmostEqual(P._pending["r1"]["deadline"] - time.time(), 20.0, delta=1.0)
        T.reset(); P._net["backlog"] = 0                         # (the counters start again)
        eng, remote, keys, lid, n = self.offer(67e6, "own", q=0)
        self.assertEqual(n, 13); self.assertEqual((P.stats["pf_net_gate_fit"], P.stats["pf_net_gate_fit_busy"], P.stats["pf_net_gate_skip"]), (1, 1, 0))

    def test_a_hit_that_does_not_fit_is_refused_and_its_lookup_pins_released(self):
        eng, remote, keys, lid, n = self.offer(25e6, "left", pred_ms=10000, q=0)
        self.assertEqual(n, 0); self.assertTrue(P._npq.empty()); self.assertNotIn("r1", P._pending); self.assertEqual(eng.unpinned, [lid])
        self.assertEqual((P.stats["pf_net_gate_skip"], P.stats["pf_net_gate_left_priced"], P.stats["pf_net_gate_fit"], P.stats["pf_net_queued"]), (1, 1, 0, 0))

    def test_the_backlog_can_refuse_what_would_fit_alone(self):
        P._net["backlog"] = 900 * MB
        eng, remote, keys, lid, n = self.offer(67e6, "own", q=0)
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_net_gate_skip"], 1)

    def test_no_rate_no_wait_and_the_first_chunk_ever(self):
        eng, remote, keys, lid, n = self.offer(None, "none", q=0)
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_net_gate_no_rate"], 1)
        T.reset()
        eng, remote, keys, lid, n = self.offer(540e6, pred_ms=None)
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_net_gate_no_wait"], 1)
        T.reset()
        real = P.net_chunk_bytes; P.net_chunk_bytes = lambda: None
        try:
            eng, remote, keys, lid, n = self.offer(540e6, chunk=None)
        finally:
            P.net_chunk_bytes = real
        self.assertEqual(n, 13, "no chunk measured yet on this worker: the first preload measures one"); self.assertEqual(P.stats["pf_net_gate_blind"], 1)

    def test_the_queue_is_served_by_deadline(self):
        P._net["chunk"] = MB
        P._net_gate_now = lambda qq, now: (540e6, "quiet", None)
        eng, cpu, remote, keys, lid = world(2, lid="rlkvpf:r1|w=30000|n=1")
        eng.lookup_pins["rlkvpf:r2|w=5000|n=1"] = {"RemoteBackend": ["m0", "m1"]}
        P.after_prefetch_lookup(eng, lid, 512); P.after_prefetch_lookup(eng, "rlkvpf:r2|w=5000|n=1", 512)
        self.serve()
        self.assertEqual(remote.gets, ["m0", "m1"] + keys, "the request admitted sooner is preloaded first")

    def test_queued_while_quiet_it_is_dropped_at_its_start_if_it_no_longer_fits_the_busy_path(self):
        eng, remote, keys, lid, n = self.offer(540e6, pred_ms=4000)
        P._net_gate_now = lambda qq, now: (25e6, "left", rec(0.96))           # 221 MB at 25 MB/s = 8.8 s against 4 s left
        self.assertEqual(self.serve(), [[]]); self.assertEqual(P.stats["pf_net_gate_drop"], 1); self.assertEqual(remote.gets, [])

    def test_weighed_on_the_busy_path_it_is_not_weighed_again_at_its_start(self):
        eng, remote, keys, lid, n = self.offer(67e6, "own", q=0)
        P._net_gate_now = lambda qq, now: (1.0, "left", rec(0.99, 0.0))
        self.assertEqual(self.serve(), [keys]); self.assertEqual(P.stats["pf_net_gate_drop"], 0)


# ============================================================================================ the gate's flag is decision 1's
class TheFlagIsDecisionOnes(TW.Live):
    """The fixture of the twin's own tests: a state file, the interface's counters, the module's flag saved and restored."""

    def test_a_fresh_busy_record_closes_the_flag_at_once_and_three_quiet_ones_open_it(self):
        t = time.time()
        self.write(t, 0.02); S._devq["quiet"] = True
        self.assertEqual(P.net_gate_flag(t)[0], True)
        self.write(t + 1, 0.96)
        quiet, r = P.net_gate_flag(t + 1)
        self.assertFalse(quiet); self.assertEqual(r["path_util"], 0.96); self.assertEqual(S.stats["sched_net_twin_busy"], 1)
        for i in (2, 3):
            self.write(t + i, 0.02)
            self.assertFalse(P.net_gate_flag(t + i)[0], "the hysteresis is decision 1's: three quiet records")
        self.write(t + 4, 0.02)
        self.assertTrue(P.net_gate_flag(t + 4)[0])

    def test_the_same_record_is_stepped_once_whoever_reads_it_first(self):
        t = time.time(); self.write(t, 0.96)
        P.net_gate_flag(t); S._twin_apply(t); P.net_gate_flag(t)
        self.assertEqual(S.stats["sched_net_twin_reads"], 1)

    def test_a_stale_or_missing_record_leaves_the_flag_to_the_interfaces_counters(self):
        t = time.time()
        self.write(t - 30, 0.96); S._devq["quiet"] = True
        quiet, r = P.net_gate_flag(t)
        self.assertIsNone(r); self.assertTrue(quiet, "the stale record did not touch the flag")
        self.counters[:] = [0, 0]; self.sample(t)
        self.sample(t + 1, 0.8)                                               # the interface itself carries the traffic
        self.assertEqual(P.net_gate_flag(t + 1), (False, None), "the fallback is the flag decision 1 reads")
        os.remove(self.f)
        self.assertEqual(P.net_gate_flag(t + 2), (False, None))

    def test_the_workers_rate_reads_the_same_file_and_decision_ones_rate_mode(self):
        t = time.time(); self.write(t, 0.96, left=400e6)
        S._rates["S"] = 500e6; S._rates_ts["S"] = t - 600
        cache = dict(P._net_twin_cache); P._net_twin_cache.update({"key": None, "rec": None, "t": None})
        try:
            rate, src, r = P._net_gate_now(0, t)
            self.assertEqual((int(rate), src, r["path_util"]), (25000000, "left", 0.96))
            S._rates_ts["S"] = t - 5
            self.assertEqual(P._net_gate_now(0, t)[:2], (500e6, "own"))
            self.assertEqual(P._net_gate_now(1, t)[:2], (float(S.DEVQ_RS_MBPS) * 1e6, "quiet"))
            rate, src, r = P._net_gate_now(0, t + 30)
            self.assertIsNone(r); self.assertEqual(src, "own", "a stale file is no record")
        finally:
            P._net_twin_cache.clear(); P._net_twin_cache.update(cache)

    def test_the_gate_can_act_only_with_the_twin_active(self):
        saved = (P.NET_ON, P.NET_GATE, P._net["mode"])
        try:
            P.NET_ON, P.NET_GATE = True, "deadline"
            P._net["mode"] = None; self.assertEqual(P.net_gate_mode(), "deadline")
            self.twin(False); P._net["mode"] = None; self.assertEqual(P.net_gate_mode(), "")
            self.twin(True); P.NET_GATE = "sometimes"; P._net["mode"] = None; self.assertEqual(P.net_gate_mode(), "")
            P.NET_ON, P.NET_GATE = False, "skip"; P._net["mode"] = None; self.assertEqual(P.net_gate_mode(), "")
        finally:
            P.NET_ON, P.NET_GATE, P._net["mode"] = saved


# ============================================================================================ the safety property
class TheSafetyProperty(unittest.TestCase):
    with open(os.path.join(HOOK, "rlkv_prefetch.py")) as _fh:
        SRC = _fh.read()

    def test_the_remote_promoter_never_sleeps_spins_or_batches(self):
        body = self.SRC[self.SRC.index("def net_gate_mode():"):self.SRC.index("def _start_reporter")]
        code = "\n".join(l for l in body.splitlines() if not l.lstrip().startswith("#"))
        for word in ("time.sleep(", "busy_loop=True", "batched_get", ".sort(", "while True:\n        pass"):
            self.assertNotIn(word, code, word)
        self.assertEqual(code.count("remote.get_blocking(key)"), 2, "one chunk, one call, awaited before the next: the preload's, and the fit's tail's (T288, the same thread)")
        for fn in ("def net_promote(", "def net_serve_tail("):
            one = code[code.index(fn):]; one = one[:one.index("\ndef ")]
            self.assertEqual(one.count("remote.get_blocking(key)"), 1, fn)
        self.assertIn('threading.Thread(target=_net_loop, name="rlkv-prefetch-net", daemon=True)', code)
        self.assertEqual(code.count("threading.Thread("), 1, "ONE promoter for the remote tier: one chunk in flight a worker")

    def test_every_variable_it_reads_is_named_in_the_module_and_the_docs(self):
        with open(os.path.join(HOOK, "README.md")) as fh:
            doc = fh.read()
        with open(os.path.join(REPO, "tools", "run", "provenance.py")) as fh:
            prov = fh.read()
        for v in ("RLKV_PREFETCH_NET", "RLKV_PREFETCH_NET_TWIN_GATE", "RLKV_PREFETCH_NET_YIELD_S", "RLKV_PREFETCH_NET_LINGER_MS"):
            self.assertIn(v, self.SRC); self.assertIn(v, doc, v); self.assertIn('"%s"' % v, prov, v + " is not stamped on a banked arm")

    def test_the_lock_order_cannot_cross_the_cpu_tiers(self):
        """LMCache calls our stall counter INSIDE its cpu_lock (-> our _lock); so nothing of ours may call into the CPU tier while
        holding _lock. The pin under _net_pin_lock is taken outside _lock."""
        body = self.SRC[self.SRC.index("def net_promote("):self.SRC.index("def net_serve_one(")]
        i = body.index("with _net_pin_lock:"); seg = body[i:body.index("obj.ref_count_down()", i)]
        self.assertIn("                if live and cpu.pin(key):", seg)
        self.assertNotRegex(seg, r"with _lock:\n(?:\s{20,}.*\n)*\s{20,}.*cpu\.pin")


# ============================================================================================ the real classes
SRC_CODE = "import inspect, importlib; m = importlib.import_module(%r); print(inspect.getsource(%s))"


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class ContractsOnLMCache054(unittest.TestCase):
    @classmethod
    def src(cls, mod, attr=None):
        r = subprocess.run([LM, "-c", SRC_CODE % (mod, "m" if attr is None else "m." + attr)], capture_output=True, text=True, timeout=300, env=dict(ENV, CUDA_VISIBLE_DEVICES=""))
        assert r.returncode == 0, r.stderr[-1500:]
        return r.stdout

    def test_one_socket_and_one_lock_a_connector_and_its_get_allocates_in_the_cpu_tier(self):
        c = self.src("lmcache.v1.storage_backend.connector.lm_connector", "LMCServerConnector")
        self.assertEqual(c.count("socket.socket(socket.AF_INET, socket.SOCK_STREAM)"), 1)
        self.assertEqual(c.count("self.async_socket_lock = asyncio.Lock()"), 1)
        for m in ("async def exists(", "async def put(", "async def get("):
            body = c[c.index(m):]; body = body[:body.index("\n    async def ", 10)] if "\n    async def " in body[10:] else body
            self.assertIn("async with self.async_socket_lock:", body, m)
        self.assertIn("memory_obj = self.local_cpu_backend.allocate(\n            meta.shape,\n            meta.dtype,\n            meta.fmt,\n        )", c)
        self.assertIn("self.client_socket.recv_into(view[received:], n - received)", c)
        for absent in ("def batched_get(", "def batched_contains(", "def support_batched_get(", "def batched_async_contains("):
            self.assertNotIn(absent, c, "lm:// has no batched call: " + absent)
        for m in ("support_batched_get", "support_batched_contains"):          # the base class's answer, which lm:// does not override
            self.assertTrue(self.src("lmcache.v1.storage_backend.connector.base_connector", "RemoteConnector." + m).rstrip().endswith("return False"), m)

    def test_a_blocking_get_is_one_coroutine_on_the_storage_managers_loop_and_a_load_submits_all_its_chunks_at_once(self):
        r = self.src("lmcache.v1.storage_backend.remote_backend", "RemoteBackend")
        g = r[r.index("def get_blocking("):r.index("def get_blocking_failed_count(")]
        self.assertIn("future = asyncio.run_coroutine_threadsafe(self.connection.get(key), self.loop)", g)
        self.assertIn("memory_obj = future.result(self.config.blocking_timeout_secs)", g)
        self.assertIn("decompressed_memory_obj = self.deserializer.deserialize(memory_obj)", g)
        bg = r[r.index("def batched_get_blocking("):r.index("async def support_batched_async_contains(")]
        self.assertIn("futures = [\n                asyncio.run_coroutine_threadsafe(self.connection.get(key), self.loop)\n                for key in keys\n            ]", bg)
        c = r[r.index("def contains("):r.index("def batched_contains(")]
        self.assertIn("self.connection.exists(key), self.loop", c)
        self.assertIn("if not self.connection.support_batched_contains():\n            return super().batched_contains(keys, pin)", r)
        self.assertRegex(r, r"def pin\(self, key: CacheEngineKey\) -> bool:[\s\S]{0,200}return True")
        self.assertIn("self.loop = asyncio.new_event_loop()", self.src("lmcache.v1.storage_backend.storage_manager", "StorageManager.__init__"))

    def test_a_lookup_is_one_exist_a_chunk_and_the_cpu_tier_is_asked_first_for_a_prefix(self):
        a = self.src("lmcache.v1.storage_backend.abstract_backend", "StorageBackendInterface.batched_contains")
        self.assertIn("for key in keys:\n            if not self.contains(key, pin):\n                break\n            hit_chunks += 1", a)
        m = self.src("lmcache.v1.storage_backend.storage_manager", "StorageManager.batched_contains")
        self.assertIn("block_mapping[backend_name] = keys[:hit_chunks]", m); self.assertIn("keys = keys[hit_chunks:]", m)
        e = self.src("lmcache.v1.cache_engine", "LMCacheEngine.lookup")
        self.assertIn("hit_chunks, block_mapping = self.storage_manager.batched_contains(\n                    keys, search_range, pin\n                )", e)
        self.assertIn("self.lookup_pins[lookup_id] = block_mapping", e)

    def test_a_pin_is_a_count_with_a_monitor_that_outlasts_our_ttl(self):
        mm = self.src("lmcache.v1.memory_management")
        self.assertIn("self.meta.pin_count += 1", mm); self.assertIn("self.meta.pin_count -= 1", mm)
        cfg = self.src("lmcache.v1.config")
        i = cfg.index('"pin_timeout_sec": {'); self.assertIn('"default": 300,', cfg[i:i + 200])
        self.assertLess(P.TTL_S, 300)

    def test_the_cpu_tier_counts_a_failed_eviction_inside_its_lock(self):
        src = self.src("lmcache.v1.storage_backend.local_cpu_backend", "LocalCPUBackend.allocate")
        i = src.index("with self.cpu_lock:"); j = src.index("self.stats_monitor.update_local_cpu_evict_failed_count(")
        self.assertLess(i, j); self.assertLess(j, src.index("if wait_other_requests:"))


INSTALL = r'''
import json, sys, logging
logging.disable(logging.CRITICAL)
import rlkv_sched_rule as S, rlkv_prefetch as P
S.install_sched_rule()
ok = P.install_prefetch(); again = P.install_prefetch()
from lmcache.v1.storage_backend.remote_backend import RemoteBackend
print(P.stats_line())
print(json.dumps({"ok": ok, "again": again, "net_on": P.NET_ON, "gate": P.NET_GATE, "mode": P.net_gate_mode(),
                  "remote_wrapped": bool(RemoteBackend.__dict__.get("_rlkv_pf_net", False)), "keys": list(P.stats)}))
'''
RULE = {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_KEY": "t", "RLKV_SCHED_STATS_PERIOD_S": "0", "RLKV_PREFETCH_AT_ARRIVAL": "1"}
NETT = dict(RULE, RLKV_SCHED_NET_TIER="1", RLKV_SCHED_NET_DEV="ndgpu0", RLKV_SCHED_DEVQ="1")
TWIN = dict(NETT, RLKV_SCHED_NET_TWIN="/dev/shm/rlkv_twin_zz_test.json")


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheInstallAndTheBanners(unittest.TestCase):
    def run_it(self, env):
        r = TW._run_lm(INSTALL, env)
        self.assertEqual(r.returncode, 0, r.stderr[-1200:])
        return json.loads(r.stdout.strip().split("\n")[-1]), r.stdout + r.stderr

    def test_unset_nothing_of_it_is_wrapped_named_or_counted(self):
        for env in (RULE, NETT, TWIN):
            d, text = self.run_it(dict(env))
            self.assertTrue(d["ok"]); self.assertFalse(d["net_on"] or d["remote_wrapped"]); self.assertEqual(d["mode"], "")
            self.assertNotIn("PREFETCH NET", text); self.assertNotIn("pf_net", text); self.assertNotIn("RemoteBackend.batched_get_blocking /", text)
            self.assertEqual((len(d["keys"]), hashlib.md5(",".join(d["keys"]).encode()).hexdigest()), KEYS_BEFORE)

    def test_the_preload_from_the_remote_tier_announces_itself_once(self):
        d, text = self.run_it(dict(TWIN, RLKV_PREFETCH_NET="1"))
        self.assertTrue(d["net_on"] and d["remote_wrapped"] and d["again"]); self.assertEqual(d["mode"], "")
        self.assertEqual(text.count("RLKV: PREFETCH NET ACTIVE -- a waiting request's chunks on the remote backend (RemoteBackend)"), 1)
        self.assertIn("one chunk in flight a worker", text); self.assertNotIn("TWIN GATE", text)
        self.assertEqual(text.count("PREFETCH AT ARRIVAL ACTIVE"), 1)
        self.assertEqual(tuple(k for k in d["keys"] if "net" in k), NET_KEYS)

    def test_each_gate_mode_announces_itself(self):
        for mode, said, phrase in (("deadline", "deadline", "fits 0.80 of the request's predicted wait"), ("skip", "skip", "no preload starts while"),
                                   ("1", "skip", "no preload starts while")):
            d, text = self.run_it(dict(TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE=mode))
            self.assertEqual(d["mode"], said)
            self.assertEqual(text.count("RLKV: PREFETCH NET TWIN GATE ACTIVE mode=%s -- " % said), 1, mode); self.assertIn(phrase, text)
            self.assertNotIn("NOT ACTIVE", text.replace("SCHED NO PROBE ON A BUSY DRIVE NOT ACTIVE", ""))
        d, text = self.run_it(dict(TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE="deadline"))
        self.assertIn("Scheduler.schedule", text, "the deadline gate needs the admission rate: the schedule wrap is installed without the levers")
        self.assertNotIn("PREFETCH LEVERS ACTIVE", text)

    def test_a_switch_without_what_it_needs_says_not_active(self):
        d, text = self.run_it(dict(RULE, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE="skip"))
        self.assertFalse(d["net_on"] or d["remote_wrapped"])
        self.assertIn("RLKV: PREFETCH NET NOT ACTIVE -- RLKV_PREFETCH_NET=1 needs RLKV_SCHED_NET_TIER=1", text)
        self.assertIn("RLKV: PREFETCH NET TWIN GATE NOT ACTIVE", text); self.assertNotIn("PREFETCH NET ACTIVE", text)
        d, text = self.run_it(dict(NETT, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE="deadline"))      # no twin
        self.assertTrue(d["net_on"]); self.assertEqual(d["mode"], "")
        self.assertIn("PREFETCH NET ACTIVE", text); self.assertIn("RLKV: PREFETCH NET TWIN GATE NOT ACTIVE -- RLKV_PREFETCH_NET_TWIN_GATE=deadline needs", text)
        d, text = self.run_it(dict(TWIN, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_TWIN_GATE="sometimes"))    # an unknown mode
        self.assertEqual(d["mode"], ""); self.assertIn("PREFETCH NET TWIN GATE NOT ACTIVE -- RLKV_PREFETCH_NET_TWIN_GATE=sometimes", text)
        d, text = self.run_it(dict(TWIN, RLKV_PREFETCH_NET_TWIN_GATE="skip"))                                # the gate without the preload
        self.assertIn("PREFETCH NET TWIN GATE NOT ACTIVE -- RLKV_PREFETCH_NET_TWIN_GATE needs RLKV_PREFETCH_NET=1", text)
        self.assertNotIn("PREFETCH NET ACTIVE", text)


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
    out["backends"] = list(sm.storage_backends)
    import rlkv_sched_rule as S, rlkv_prefetch as P
    S.install_sched_rule(); out["installed"] = P.install_prefetch()
    keys = [CacheEngineKey("nettier", 1, 0, 1000 + i, torch.bfloat16) for i in range(6)]
    for i, k in enumerate(keys):                                   # six chunks on the server only
        o = cpu.allocate(torch.Size([4, 2, 256, 256]), torch.bfloat16, busy_loop=False)
        memoryview(o.byte_array).cast("B")[:8] = bytes([i + 1]) * 8
        remote.submit_put_task(k, o).result(30); o.ref_count_down()
    for _ in range(100):
        if not remote.put_tasks: break
        time.sleep(0.05)
    n, mapping = sm.batched_contains(list(keys), None, True)
    out["before"] = {k: len(v) for k, v in mapping.items()}
    eng = types.SimpleNamespace(storage_manager=sm, lookup_pins={"rlkvpf:r1": dict(mapping)})
    eng.lookup_unpin = lambda lid: eng.lookup_pins.pop(lid, None)
    out["queued"] = P.after_prefetch_lookup(eng, "rlkvpf:r1", 1536)       # the real promoter thread fetches them
    for _ in range(200):
        if P._pending.get("r1", {}).get("state") == "done": break
        time.sleep(0.05)
    out["state"] = P._pending.get("r1", {}).get("state")
    out["pins"] = [cpu.hot_cache[k].meta.pin_count for k in keys if k in cpu.hot_cache]
    out["refs"] = [cpu.hot_cache[k].get_ref_count() for k in keys if k in cpu.hot_cache]
    out["first"] = [memoryview(cpu.hot_cache[k].byte_array).cast("B")[0] for k in keys if k in cpu.hot_cache]
    out["unpinned"] = P.before_admission(eng, "r1")                        # the admission lookup's first act
    out["pins_after"] = [cpu.hot_cache[k].meta.pin_count for k in keys]
    n2, mapping2 = sm.batched_contains(list(keys), None, True)             # LMCache's own lookup, as at admission
    out["after"] = {k: len(v) for k, v in mapping2.items()}
    objs = sm.batched_get(list(keys), "LocalCPUBackend")                   # the load decision 1 then makes: from CPU memory
    out["loaded_from_cpu"] = sum(1 for o in objs if o is not None)
    out["rule_heard"] = S.stats["sched_now_reads"]
    # the guard on the real backend: a foreground batched get is announced to the promoter
    extra = [CacheEngineKey("nettier", 1, 0, 2000 + i, torch.bfloat16) for i in range(2)]
    for k in extra:
        o = cpu.allocate(torch.Size([4, 2, 256, 256]), torch.bfloat16, busy_loop=False)
        remote.submit_put_task(k, o).result(30); o.ref_count_down()
    seen = []
    real = P.net_fg
    P.net_fg = lambda d: (seen.append(d), real(d))[1]
    got = remote.batched_get_blocking(list(extra))
    out["fg_seen"] = seen; out["fg_got"] = sum(1 for o in got if o is not None)
    out["stats"] = {k: v for k, v in P.stats.items() if k.startswith("pf_net") or k in ("pf_promoted_keys", "pf_pinned_bytes", "pf_errors")}
except Exception:
    out["_error"] = traceback.format_exc()[-1500:]
print("RESULT " + json.dumps(out)); sys.stdout.flush(); os._exit(0)
'''


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class AtAdmissionAPreloadedHitIsACpuHit(unittest.TestCase):
    """LMCache 0.5.4's real StorageManager (LocalCPUBackend + RemoteBackend over lm://) against a real server on localhost."""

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
                   RLKV_SCHED_RATE_NOW="1", RLKV_PREFETCH_AT_ARRIVAL="1", RLKV_PREFETCH_NET="1", RLKV_SCHED_DIR=tempfile.mkdtemp(),
                   RLKV_SCHED_KEY="e2e", RLKV_SCHED_STATS_PERIOD_S="0")
        r = subprocess.run([LM, "-c", E2E], capture_output=True, text=True, timeout=240, env=env, cwd=REPO)
        line = [x for x in r.stdout.splitlines() if x.startswith("RESULT ")]
        cls.res = json.loads(line[-1][7:]) if line else {"_error": (r.stdout + r.stderr)[-2000:]}

    @classmethod
    def tearDownClass(cls):
        cls.proc.kill(); cls.proc.wait(timeout=10)

    def test_it_ran(self):
        self.assertNotIn("_error", self.res, self.res.get("_error"))
        self.assertEqual(self.res["backends"], ["LocalCPUBackend", "RemoteBackend"]); self.assertTrue(self.res["installed"])

    def test_before_the_preload_the_hit_is_remote_and_after_it_the_same_lookup_reads_cpu(self):
        self.assertEqual(self.res.get("before"), {"RemoteBackend": 6}, self.res)
        self.assertEqual(self.res.get("queued"), 6); self.assertEqual(self.res.get("state"), "done")
        self.assertEqual(self.res.get("after"), {"LocalCPUBackend": 6}, "decision 1's split at admission counts the preloaded hit as a CPU hit")
        self.assertEqual(self.res.get("loaded_from_cpu"), 6)

    def test_the_chunks_are_the_servers_bytes_pinned_once_and_held_by_the_hot_cache_alone(self):
        self.assertEqual(self.res.get("first"), [1, 2, 3, 4, 5, 6]); self.assertEqual(self.res.get("pins"), [1] * 6)
        self.assertEqual(self.res.get("refs"), [1] * 6, "the fetch's own reference was dropped")
        self.assertEqual(self.res.get("unpinned"), 6); self.assertEqual(self.res.get("pins_after"), [0] * 6)

    def test_the_counters_and_the_rules_rate(self):
        st = self.res.get("stats", {})
        self.assertEqual((st.get("pf_net_started"), st.get("pf_net_done"), st.get("pf_net_keys"), st.get("pf_net_bytes")), (1, 1, 6, 6 * MB), st)
        self.assertEqual((st.get("pf_net_admit_done"), st.get("pf_pinned_bytes"), st.get("pf_errors")), (1, 0, 0), st)
        self.assertEqual(self.res.get("rule_heard"), 6, "each preload chunk is a read of the slot decision 1 prices")

    def test_an_admission_time_load_on_the_real_backend_is_announced_to_the_promoter(self):
        self.assertEqual(self.res.get("fg_seen"), [1, -1]); self.assertEqual(self.res.get("fg_got"), 2)


# ============================================================================================ the effect gate
class TheEffectGate(unittest.TestCase):
    HEAD = ("RLKV: TERM TIMERS ACTIVE\nRLKV: LMCACHE EVICTION CRASH GUARD ACTIVE\nRLKV: LMCACHE MEASURE MODE ACTIVE (x)\n"
            "config {'remote_url': 'lm://10.78.0.2:65432', 'local_disk': None}\n"
            "RLKV: SCHED NET TIER ACTIVE -- the remote backend (RemoteBackend) is priced in the disk slot; busy flag /sys/class/net/ndgpu0 (x)\n"
            "RLKV: SCHED NET TWIN ACTIVE mode=flag file=/dev/shm/x.json -- x\nRLKV: SCHED RULE ACTIVE -- x\n"
            "RLKV-DEVQ dev=net:ndgpu0 lat_ms=- util=0.96 quiet=0 src=twin\nLMCache hit tokens: 3328\n")
    PF = "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\nRLKV: PREFETCH NET ACTIVE -- a waiting request's chunks on the remote backend (x)\n"
    GATE = "RLKV: PREFETCH NET TWIN GATE ACTIVE mode=%s -- x\n"
    END = "[shutdown] API server: shutdown triggered\n"

    def setUp(self):
        import effect_gate
        self.eg = effect_gate

    def sched(self, twin_busy=120):
        return ("RLKV-SCHED sched_decisions=280 sched_recompute=90 sched_cut_cpu=20 sched_load_all=170 sched_tie=5 sched_split_missing=3 "
                "sched_p_us=280 sched_rule_us_max=900 sched_rtt_us_max=3000 sched_r_s_mbps=500 sched_r_c_mbps=0 sched_net_remote_chunks=900 "
                "sched_net_reads=400 sched_net_bytes=7000000000 sched_net_twin_reads=600 sched_net_twin_busy=%d sched_net_twin_stale=3 "
                "sched_net_twin_errors=0\n" % twin_busy)

    def pf(self, **kw):
        base = dict(pf_sent=120, pf_skipped_idle=30, pf_promoted_keys=300, pf_promote_bytes=5000000000, pf_no_room=2, pf_stale=4,
                    pf_admit_cpu_only=40, pf_admit_mixed=3, pf_admit_disk_only=1, pf_lookup_us_max=4200, pf_errors=0,
                    pf_net_started=30, pf_net_bytes=5000000000, pf_net_keys=300, pf_net_ms=9000, pf_net_queued=32, pf_net_done=24,
                    pf_net_partial=2, pf_net_admit_done=22, pf_net_admit_loading=4, pf_net_admit_queued=2, pf_net_fg_ops=500,
                    pf_net_yields=40, pf_net_yield_max_ms=180)
        base.update(kw)
        return "RLKV-PF-STATS " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"

    def gate(self, **kw):
        base = dict(pf_net_gate_checks=140, pf_net_gate_quiet=90, pf_net_gate_busy=50, pf_net_gate_skip=12, pf_net_gate_drop=1,
                    pf_net_gate_fit=28, pf_net_gate_fit_busy=9, pf_net_gate_fallback=1)
        base.update(kw)
        return " ".join(f"{k}={v}" for k, v in base.items())

    def judge(self, text, n=300):
        v, lines = self.eg._judge("lm_zxvv_s16b4", text, n, lmcache=True)
        return v, [l for l in lines if any(w in l for w in ("preload", "prefetch", "gate", "twin gate", "promot", "CONTROL"))]

    def has(self, lines, kind, needle):
        return any(l.strip().startswith(kind) and needle in l for l in lines)

    def test_the_ungated_arm_must_have_started_preloads_and_moved_bytes_from_the_remote_source(self):
        v, lines = self.judge(self.HEAD + self.PF + self.sched() + self.pf())
        self.assertTrue(self.has(lines, "PASS", "preloads from the remote tier: 30 started, 5.00 GB in 300 chunk(s)"), lines)
        self.assertTrue(self.has(lines, "NOTE", "finished before 22, in flight 4, not started 2"), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        for kw in (dict(pf_net_started=0, pf_net_bytes=0, pf_net_keys=0), dict(pf_net_bytes=0)):
            v, lines = self.judge(self.HEAD + self.PF + self.sched() + self.pf(**kw))
            self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "nothing fetched from the remote source"), lines)

    def test_it_is_not_judged_before_300_and_it_needs_the_network_tiers_banner(self):
        v, lines = self.judge(self.HEAD + self.PF + self.sched() + self.pf(pf_net_started=0, pf_net_bytes=0), n=120)
        self.assertFalse([l for l in lines if "FAIL" in l and "remote" in l], lines)
        v, lines = self.judge(self.HEAD.replace("SCHED NET TIER ACTIVE", "SCHED NET TIER GONE") + self.PF + self.sched() + self.pf())
        self.assertTrue(self.has(lines, "FAIL", "rides on the network tier's banner"), lines)

    def test_behind_the_gate_no_start_yet_is_a_note_while_the_arm_runs_and_a_fail_at_its_end(self):
        zero = dict(pf_net_started=0, pf_net_bytes=0, pf_net_keys=0, pf_promoted_keys=0, pf_admit_cpu_only=0)
        text = self.HEAD + self.PF + self.GATE % "deadline" + self.sched() + self.pf(**zero) + self.gate() + "\n"
        v, lines = self.judge(text)
        self.assertTrue(self.has(lines, "NOTE", "none started yet behind the twin gate"), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        v, lines = self.judge(text + self.END, n=600)
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "nothing fetched from the remote source"), lines)

    def test_the_skip_gate_must_have_refused_once_the_path_was_busy(self):
        text = self.HEAD + self.PF + self.GATE % "skip" + self.sched() + self.pf()
        v, lines = self.judge(text + self.gate() + "\n")
        self.assertTrue(self.has(lines, "PASS", "the skip gate refused preloads on the busy path: 12 at arrival, 1 at their start"), lines)
        self.assertTrue(self.has(lines, "PASS", "the twin gate is consulted at arrival: pf_net_gate_checks=140"), lines)
        v, lines = self.judge(text + self.gate(pf_net_gate_skip=0, pf_net_gate_drop=0) + "\n")
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "the path was busy and nothing was refused"), lines)
        v, lines = self.judge(self.HEAD + self.PF + self.GATE % "skip" + self.sched(twin_busy=4) + self.pf() + self.gate(pf_net_gate_skip=0, pf_net_gate_drop=0) + "\n")
        self.assertFalse([l for l in lines if "FAIL" in l], "no busy phase has passed yet: nothing to refuse")

    def test_the_deadline_gate_must_have_weighed_the_busy_path_but_need_not_have_refused(self):
        text = self.HEAD + self.PF + self.GATE % "deadline" + self.sched() + self.pf()
        v, lines = self.judge(text + self.gate(pf_net_gate_skip=0, pf_net_gate_drop=0) + "\n")
        self.assertFalse([l for l in lines if "FAIL" in l], "a preload that fits its wait on the busy path is the treatment acting: " + "\n".join(lines))
        self.assertTrue(self.has(lines, "PASS", "the deadline gate weighed arrivals on a busy path: 50"), lines)
        self.assertTrue(self.has(lines, "NOTE", "deadline gate: fits 28 (9 on a busy path), does not fit 0"), lines)
        v, lines = self.judge(text + self.gate(pf_net_gate_busy=0) + "\n")
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "the gate never saw the busy path"), lines)
        v, lines = self.judge(text + self.gate(pf_net_gate_checks=0) + "\n")
        self.assertTrue(self.has(lines, "FAIL", "the gate is not on the arrival path"), lines)

    def test_a_gate_or_a_preload_that_is_not_active_fails(self):
        v, lines = self.judge(self.HEAD + self.PF + "RLKV: PREFETCH NET TWIN GATE NOT ACTIVE -- x\n" + self.sched() + self.pf())
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "the twin gate is NOT ACTIVE"), lines)
        v, lines = self.judge(self.HEAD + "RLKV: PREFETCH AT ARRIVAL ACTIVE -- x\nRLKV: PREFETCH NET NOT ACTIVE -- x\n" + self.sched() + self.pf())
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "the remote preload is NOT ACTIVE"), lines)

    def test_an_arm_whose_preload_hid_every_admission_time_remote_load_is_not_failed_for_having_none(self):
        """A treatment that legitimately lives outside a check must be exempted by its property, not by its name."""
        head = self.HEAD + "RLKV: LMCACHE FINISHED-LOAD WAIT ACTIVE (x)\n" + self.PF
        timers = "RLKV-LMCACHE gate stats: term_load_disk=%d term_load_mixed=0 term_load_cpu_only=140 wait_fin_samples=%d\n"
        sched0 = self.sched().replace("sched_net_reads=400", "sched_net_reads=0")

        def pick(text, n=600):
            return [l for l in self.eg._judge("lm_zxvu_s16b4", text, n, lmcache=True)[1] if "whole loads are timed" in l or "remote tier's reads" in l]
        lines = pick(head + sched0 + self.pf() + timers % (0, 0) + self.END)
        self.assertTrue(any(l.strip().startswith("PASS") and "the preload had moved every such hit into CPU memory (300 chunk(s)" in l for l in lines), lines)
        self.assertTrue(any(l.strip().startswith("NOTE") and "0 admission-time read(s) -- the preload fetched 300 chunk(s)" in l for l in lines), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        lines = pick(head + sched0 + self.pf() + timers % (7, 0) + self.END)           # remote loads happened and none was sampled: the old defect
        self.assertTrue(any(l.strip().startswith("FAIL") and "wait_fin_samples=0" in l for l in lines), lines)
        self.assertTrue(any(l.strip().startswith("FAIL") and "remote tier's reads" in l for l in lines), lines)
        lines = pick(head + sched0 + self.pf(pf_net_keys=0, pf_net_started=0, pf_net_bytes=0) + timers % (0, 0) + self.END)
        self.assertTrue(any(l.strip().startswith("FAIL") for l in lines), "a preload that fetched nothing explains nothing: " + "\n".join(lines))
        lines = pick(self.HEAD + "RLKV: LMCACHE FINISHED-LOAD WAIT ACTIVE (x)\n" + sched0 + timers % (0, 0) + self.END)   # the control is not excused
        self.assertTrue(any(l.strip().startswith("FAIL") for l in lines), lines)

    def test_the_control_arm_must_show_no_preload_at_all(self):
        v, lines = self.judge(self.HEAD + self.sched())
        self.assertEqual(lines, [], "decision 1 + the twin alone is asked nothing about a preload")
        v, lines = self.judge(self.HEAD + self.sched() + self.pf())
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "a CONTROL arm shows prefetch counters"), lines)


if __name__ == "__main__":
    unittest.main()
