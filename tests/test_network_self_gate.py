"""T281 (12-09, the registration's addendum), arms c and d: the two rows WITHOUT the twin.
  c  decision 1 + always preload: arm b's flag from its own remote reads (RLKV_SCHED_NET_SELF_FLAG=1) beside the remote preload
     (RLKV_PREFETCH_NET=1), not gated;
  d  decision 1 + decision 2: c + the deadline gate on the host's own measurements (RLKV_PREFETCH_NET_SELF_GATE=deadline) --
     lmcache_hook/rlkv_prefetch.py.

Pinned here, and why:
  * THE RATE (net_self_gate_rate): the worker's own rate while its last remote read is fresh (60 s, the twin gate's freshness),
    never above the quiet rate; with no fresh read the quiet rate while the self flag reads quiet; while it reads busy the last
    read held when it was a slow one, else F x the quiet rate (the self flag's slow threshold); no flag reads as busy;
  * the FLAG at arrival is the rule's self flag as decision 1 last stepped it, carried in the lookup id like the twin's ("|n=");
    no twin file and no port counter is read on either side;
  * the same FIT test as arm v (net_fits against 0.8 of the predicted wait after the backlog), every refusal under its reason and
    every pricing under its source; at its start a queued preload is dropped only by the worker's own FRESH slow read;
  * EXCLUSIVE with the twin: beside RLKV_SCHED_NET_TWIN or RLKV_PREFETCH_NET_TWIN_GATE the switch says NOT ACTIVE (and the twin
    gate, where it can act, acts exactly as before);
  * INERT WHEN UNSET: the stats line and the banners are those of the arm without the switch (arm c carries no gate key);
  * A PRELOAD'S READ IS A SAMPLE FOR THE SELF FLAG (arm c's question): under the self flag a preload's read carries its own rate
    into r_s_last_bps; without it the flag would be stepped by the read's time with the last LOAD's rate. Without the self flag
    (every earlier arm) nothing changes;
  * the effect gate's checks, keyed on the banner; the variable is stamped and documented.
Nothing here starts an engine or touches a GPU."""
import hashlib
import json
import os
import sys
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK); sys.path.insert(0, os.path.join(REPO, "tests")); sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401
import test_rlkv_prefetch as T  # noqa: E402
import test_network_twin_rule as TW  # noqa: E402
import test_network_preload_hook as H  # noqa: E402

P, S, MB = T.P, T.S, T.MB
HAVE_LM = T.HAVE_LM
Q = 540e6
SELF_GATE_KEYS = ("pf_net_gate_self", "pf_net_gate_own_priced", "pf_net_gate_quiet_priced", "pf_net_gate_held_priced", "pf_net_gate_floor_priced")


# ============================================================================================ the rate, a pure function
class TheRate(unittest.TestCase):
    def rate(self, q, own=None, age=None, last=None, quiet=Q, frac=0.5, now=1000.0):
        return P.net_self_gate_rate(q, own, None if age is None else now - age, last, now, quiet, frac, 60.0)

    def test_a_fresh_sample_of_the_workers_own_is_the_rate_whatever_the_flag_says(self):
        self.assertEqual(self.rate(1, own=400e6, age=5, last=90e6), (400e6, "own"))
        self.assertEqual(self.rate(0, own=67e6, age=59, last=500e6), (67e6, "own"))
        self.assertEqual(self.rate(None, own=67e6, age=0), (67e6, "own"))
        self.assertEqual(self.rate(1, own=67e6, age=5), (67e6, "own"), "quiet by the flag, slow by the worker's own fresh read: the read is the price")

    def test_it_is_never_priced_above_the_quiet_rate(self):
        self.assertEqual(self.rate(1, own=900e6, age=5), (Q, "own")); self.assertEqual(self.rate(0, own=900e6, age=5), (Q, "own"))

    def test_fresh_means_the_twin_gates_sixty_seconds(self):
        self.assertEqual(self.rate(1, own=67e6, age=60)[1], "own"); self.assertEqual(self.rate(1, own=67e6, age=61), (Q, "quiet"))
        self.assertEqual(S.NOW_STALE_S, 60.0, "the freshness the worker passes is decision 1's NOW_STALE_S, as arm v's gate does")

    def test_no_fresh_sample_and_a_quiet_flag_is_the_quiet_paths_rate(self):
        self.assertEqual(self.rate(1), (Q, "quiet"))
        self.assertEqual(self.rate(1, own=45e6, age=300, last=45e6), (Q, "quiet"), "an old slow read is not the price of a path the flag calls quiet")

    def test_busy_with_no_fresh_sample_holds_the_last_slow_read(self):
        self.assertEqual(self.rate(0, own=200e6, age=300, last=45e6), (45e6, "held"), "the last read alone, not the stale average")
        self.assertEqual(self.rate(0, last=269e6), (269e6, "held"))

    def test_busy_with_no_slow_sample_is_the_slow_threshold(self):
        self.assertEqual(self.rate(0), (270e6, "floor"), "no read at all: F x the quiet rate, the fastest a path the flag calls busy can be")
        self.assertEqual(self.rate(0, own=500e6, age=300, last=500e6), (270e6, "floor"), "the last read was a fast one: nothing slow to hold")
        self.assertEqual(self.rate(0, last=270e6), (270e6, "floor"), "exactly at the bar is not slow (the self flag's own rule)")
        self.assertEqual(self.rate(0, frac=0.3), (162e6, "floor"))

    def test_no_flag_at_all_is_read_as_busy(self):
        self.assertEqual(self.rate(None), (270e6, "floor")); self.assertEqual(self.rate(None, last=80e6), (80e6, "held"))

    def test_without_a_calibrated_quiet_rate_only_the_workers_own_rate_can_price(self):
        self.assertEqual(self.rate(1, own=300e6, age=300, quiet=0), (300e6, "own")); self.assertEqual(self.rate(0, quiet=0), (None, "none"))
        self.assertEqual(self.rate(0, own=300e6, age=5, quiet=None), (300e6, "own"))

    def test_the_slow_bar_is_the_self_flags_own(self):
        """What the gate calls a slow read is what self_step calls a slow sample: one definition."""
        for mbps in (100, 269, 270, 400):
            st = {"quiet": True, "run": 0}
            slow = S.self_step(st, 1.0, mbps * 1e6, Q, 0.5, 2) == "slow"
            self.assertEqual(self.rate(0, last=mbps * 1e6)[1] == "held", slow, mbps)


class TheDropAtItsStart(unittest.TestCase):
    def test_only_the_workers_own_fresh_slow_read_drops_a_preload_weighed_on_a_quiet_path(self):
        slow_at = 270e6
        self.assertTrue(P.net_self_gate_drop(1, "own", 60e6, slow_at, False), "queued while quiet; the worker now reads slow and it no longer fits")
        self.assertFalse(P.net_self_gate_drop(1, "own", 60e6, slow_at, True), "it still fits at the slow rate")
        self.assertFalse(P.net_self_gate_drop(0, "own", 60e6, slow_at, False), "weighed on the busy path at arrival already")
        self.assertFalse(P.net_self_gate_drop(1, "own", 400e6, slow_at, False), "a fresh read that is not slow stops nothing")
        for src in ("held", "floor", "quiet", "none"):
            self.assertFalse(P.net_self_gate_drop(1, src, 60e6, slow_at, False), src + ": no FRESH read, the decision at arrival stands")
        self.assertFalse(P.net_self_gate_drop(1, "own", None, slow_at, False)); self.assertFalse(P.net_self_gate_drop(1, "own", 60e6, 0, False))
        self.assertTrue(P.net_self_gate_drop(None, "own", 60e6, slow_at, False), "no flag at arrival: as the twin gate, it may still be dropped")


# ============================================================================================ which gate acts
class SelfOn(H.NetOn):
    """The module with the remote preload and the gate without the twin switched on for one test; the rule's self flag on, no twin."""
    MODE = "deadline"
    S_NAMES = ("NET_SELF", "NET_SELF_ON", "NET_SELF_FRAC", "NET_TWIN", "NET_TWIN_ON", "DEVQ_RS_MBPS", "RATE_NOW", "twin_read")
    S_DICTS = ("_rates", "_rates_ts", "_rates_last", "_devq")

    def setUp(self):
        super().setUp()
        self.s_saved = {n: getattr(S, n) for n in self.S_NAMES}; self.s_dicts = {n: dict(getattr(S, n)) for n in self.S_DICTS}
        self.p_saved = (P.NET_SELF_GATE, P.net_self_flag, list(S._now_reads), list(P._adm))
        P.NET_GATE = ""; P.NET_SELF_GATE = "deadline"; P._net["mode"] = "deadline"; P._net["src"] = "self"
        S.NET_SELF = S.NET_SELF_ON = True; S.NET_SELF_FRAC = 0.5; S.NET_TWIN = ""; S.NET_TWIN_ON = False; S.DEVQ_RS_MBPS = 540.0
        S.twin_read = lambda *a, **k: self.fail("the twin's file was read by the gate without the twin")
        S._now_reads.clear()
        with P._lock:
            P._adm.clear()
            for k in SELF_GATE_KEYS:
                P.stats[k] = 0
        self.addCleanup(self.restore_self)

    def restore_self(self):
        for n, v in self.s_saved.items():
            setattr(S, n, v)
        for n, v in self.s_dicts.items():
            d = getattr(S, n); d.clear(); d.update(v)
        P.NET_SELF_GATE, P.net_self_flag, reads, adm = self.p_saved
        S._now_reads.clear(); S._now_reads.extend(reads)
        with P._lock:
            P._adm.clear(); P._adm.extend(adm)
            for k in SELF_GATE_KEYS:
                P.stats.pop(k, None)


class WhichGateActs(SelfOn):
    def mode(self):
        P._net["mode"] = None
        return P.net_gate_mode(), P.net_gate_self()

    def test_the_gate_without_the_twin_needs_the_preload_the_self_flag_and_a_known_mode(self):
        self.assertEqual(self.mode(), ("deadline", True)); self.assertEqual(P.stats["pf_net_gate_self"], 1)
        S.NET_SELF_ON = False; self.assertEqual(self.mode(), ("", False))
        S.NET_SELF_ON = True; P.NET_SELF_GATE = "skip"; self.assertEqual(self.mode(), ("", False), "only the deadline test exists without the twin")
        P.NET_SELF_GATE = "1"; self.assertEqual(self.mode(), ("", False))
        P.NET_SELF_GATE = "deadline"; P.NET_ON = False; self.assertEqual(self.mode(), ("", False))

    def test_beside_the_twin_gates_switch_it_is_refused_and_the_twin_gate_acts_as_before(self):
        P.NET_GATE = "deadline"
        self.assertEqual(self.mode(), ("", False), "the twin gate's switch without the twin: neither gate acts")
        S.NET_TWIN_ON = True; S.NET_SELF_ON = False                       # the twin's switch set: the self flag is refused by the rule
        self.assertEqual(self.mode(), ("deadline", False), "the twin gate, exactly as before this switch existed")
        P.NET_GATE = "skip"; self.assertEqual(self.mode(), ("skip", False))

    def test_beside_the_twins_switch_the_self_flag_is_not_active_so_neither_is_the_gate(self):
        """rlkv_sched_rule refuses the self flag beside RLKV_SCHED_NET_TWIN (NET_SELF_ON = NET_SELF and ... and not NET_TWIN)."""
        with open(os.path.join(HOOK, "rlkv_sched_rule.py")) as fh:
            self.assertIn("NET_SELF_ON = NET_SELF and NET_TIER and DEVQ and not NET_TWIN\n", fh.read())
        S.NET_SELF_ON = False; S.NET_TWIN_ON = True
        self.assertEqual(self.mode(), ("", False))

    def test_with_the_switch_unset_nothing_of_it_acts(self):
        P.NET_SELF_GATE = ""
        self.assertEqual(self.mode(), ("", False))
        P.NET_GATE = "deadline"; S.NET_TWIN_ON = True; S.NET_SELF_ON = False
        self.assertEqual(self.mode(), ("deadline", False))


# ============================================================================================ at arrival (scheduler)
class AtArrival(SelfOn):
    def admit_one_a_second(self):
        now = time.monotonic()
        for i in range(10):
            P.note_admissions(1, now - 10 + i)

    def test_the_lookup_carries_the_self_flag_as_decision_one_last_stepped_it(self):
        self.admit_one_a_second()
        P.net_gate_flag = lambda now=None: self.fail("the twin's flag reader was called by the gate without the twin")
        for quiet, n in ((True, 1), (False, 0)):
            S._devq["quiet"] = quiet
            client = T.FakeClient()
            P.at_arrival(T.sched(4, 4, 5, client), T.req("r%d" % n))
            lid = client.calls[0][1]
            self.assertRegex(lid, r"^rlkvpf:r%d\|w=\d+\|n=%d$" % (n, n))
            self.assertEqual(P.parse_lid_n(lid), n); self.assertTrue(3.0 < P.parse_lid(lid)[1] < 8.0)
        self.assertEqual((P.stats["pf_net_gate_checks"], P.stats["pf_net_gate_quiet"], P.stats["pf_net_gate_busy"]), (2, 1, 1))
        self.assertEqual((P.stats["pf_net_gate_fallback"], P.stats["pf_net_gate_skip"]), (0, 0), "no port fallback exists here; busy alone refuses nothing")

    def test_the_flag_is_read_not_stepped_and_no_port_or_twin_is_touched(self):
        before = dict(S._devq); S._devq["quiet"] = False
        real = S._devq_start; S._devq_start = lambda: self.fail("the port sampler was started by the gate without the twin")
        try:
            self.assertEqual(P.net_self_flag(), (False, "self"))
        finally:
            S._devq_start = real
        self.assertEqual({k: v for k, v in S._devq.items() if k != "quiet"}, {k: v for k, v in before.items() if k != "quiet"})

    def test_no_wait_estimate_no_preload(self):
        S._devq["quiet"] = True
        client = T.FakeClient()
        self.assertIsNone(P.at_arrival(T.sched(4, 4, 3, client), T.req("r1")))
        self.assertEqual(client.calls, []); self.assertEqual(P.stats["pf_net_gate_no_wait"], 1)

    def test_a_flag_that_cannot_be_read_gates_nothing_and_never_breaks_an_arrival(self):
        self.admit_one_a_second()

        def boom(now=None):
            raise RuntimeError("no flag")
        P.net_self_flag = boom
        client = T.FakeClient()
        P.at_arrival(T.sched(4, 4, 5, client), T.req("r7"))
        self.assertRegex(client.calls[0][1], r"^rlkvpf:r7\|w=\d+$", "no flag in the id: the worker prices it as busy")
        self.assertEqual(P.stats["pf_errors"], 1)


# ============================================================================================ on the worker
class OnTheWorker(SelfOn):
    def reads(self, last_mbps, age, window_mbps=None, now=None):
        """The worker's remote reads as the rule holds them: the last read's own rate, its time, and the current-rate window."""
        now = time.time() if now is None else now
        S._rates_last["S"] = last_mbps * 1e6; S._rates_ts["S"] = now - age
        S._rates["S"] = (window_mbps or last_mbps) * 1e6
        S.RATE_NOW = True; S._now_reads.clear()
        S._now_reads.append((now - age, int((window_mbps or last_mbps) * 1e6), 1.0))
        return now

    def test_the_workers_rate_is_decision_ones_current_rate_while_fresh_then_the_flag_decides(self):
        now = self.reads(60, age=5)
        self.assertEqual(P._net_gate_now(0, now), (60e6, "own", None)); self.assertEqual(P._net_gate_now(1, now), (60e6, "own", None))
        now = self.reads(60, age=300)
        self.assertEqual(P._net_gate_now(1, now), (540e6, "quiet", None)); self.assertEqual(P._net_gate_now(0, now), (60e6, "held", None))
        now = self.reads(500, age=300)
        self.assertEqual(P._net_gate_now(0, now), (270e6, "floor", None)); self.assertEqual(P._net_gate_now(None, now), (270e6, "floor", None))
        S._rates_last["S"] = None; S._rates_ts["S"] = None; S._rates["S"] = None; S._now_reads.clear()
        self.assertEqual(P._net_gate_now(0, now), (270e6, "floor", None)); self.assertEqual(P._net_gate_now(1, now), (540e6, "quiet", None))

    def offer(self, pred_ms=20000, q=1, n=13, chunk=17 * MB):
        P._net["chunk"] = chunk
        lid = "rlkvpf:r1|w=%d|n=%d" % (pred_ms, q)
        eng, cpu, remote, keys, lid = H.world(n, size=chunk, lid=lid)
        return eng, remote, keys, lid, P.after_prefetch_lookup(eng, lid, 256 * n)

    def test_a_hit_that_fits_is_queued_and_counted_under_the_rates_source(self):
        self.reads(500, age=300)                                              # no fresh read
        eng, remote, keys, lid, n = self.offer(q=1)                           # quiet: 221 MB at 540 MB/s against 16 s
        self.assertEqual(n, 13)
        self.assertEqual((P.stats["pf_net_gate_fit"], P.stats["pf_net_gate_fit_busy"], P.stats["pf_net_gate_quiet_priced"], P.stats["pf_net_gate_rate_mbps"]), (1, 0, 1, 540))
        T.reset(); P._net["backlog"] = 0
        for k in SELF_GATE_KEYS:
            P.stats[k] = 0
        self.reads(67, age=5)                                                 # busy, a fresh slow read: 3.5 s against 16 s
        eng, remote, keys, lid, n = self.offer(q=0)
        self.assertEqual(n, 13)
        self.assertEqual((P.stats["pf_net_gate_fit"], P.stats["pf_net_gate_fit_busy"], P.stats["pf_net_gate_own_priced"], P.stats["pf_net_gate_left_priced"]), (1, 1, 1, 0))

    def test_a_hit_that_does_not_fit_the_held_slow_rate_is_refused_and_its_pins_released(self):
        self.reads(25, age=300)                                               # busy, the last read was 25 MB/s: 9.3 s against 8 s
        eng, remote, keys, lid, n = self.offer(pred_ms=10000, q=0)
        self.assertEqual(n, 0); self.assertTrue(P._npq.empty()); self.assertNotIn("r1", P._pending); self.assertEqual(eng.unpinned, [lid])
        self.assertEqual((P.stats["pf_net_gate_skip"], P.stats["pf_net_gate_held_priced"], P.stats["pf_net_gate_fit"], P.stats["pf_net_queued"]), (1, 1, 0, 0))

    def test_busy_without_any_slow_read_is_weighed_at_the_slow_threshold(self):
        self.reads(500, age=300)
        eng, remote, keys, lid, n = self.offer(pred_ms=1000, q=0)             # 221 MB at 270 MB/s = 0.82 s against 0.8 s
        self.assertEqual(n, 0); self.assertEqual((P.stats["pf_net_gate_skip"], P.stats["pf_net_gate_floor_priced"]), (1, 1))
        T.reset(); P._net["backlog"] = 0; P.stats["pf_net_gate_floor_priced"] = 0
        eng, remote, keys, lid, n = self.offer(pred_ms=1100, q=0)             # against 0.88 s
        self.assertEqual(n, 13); self.assertEqual((P.stats["pf_net_gate_fit_busy"], P.stats["pf_net_gate_floor_priced"]), (1, 1))

    def test_the_backlog_is_charged_first_as_in_arm_v(self):
        self.reads(67, age=5); P._net["backlog"] = 900 * MB
        eng, remote, keys, lid, n = self.offer(q=0)
        self.assertEqual(n, 0); self.assertEqual(P.stats["pf_net_gate_skip"], 1)

    def test_queued_while_quiet_it_is_dropped_at_its_start_by_the_workers_own_fresh_slow_read(self):
        self.reads(500, age=300)
        eng, remote, keys, lid, n = self.offer(pred_ms=4000, q=1)             # fits on the quiet path
        self.assertEqual(n, 13)
        self.reads(25, age=1)                                                 # 221 MB at 25 MB/s = 8.8 s against 4 s left
        self.assertEqual(self.serve(), [[]]); self.assertEqual(P.stats["pf_net_gate_drop"], 1); self.assertEqual(remote.gets, [])
        self.assertNotIn("r1", P._pending); self.assertEqual(eng.unpinned, [lid])

    def test_without_a_fresh_slow_read_at_its_start_it_runs(self):
        self.reads(500, age=300)
        eng, remote, keys, lid, n = self.offer(pred_ms=4000, q=1)
        self.reads(25, age=300)                                               # an old slow read is not a reason
        self.assertEqual(self.serve(), [keys]); self.assertEqual(P.stats["pf_net_gate_drop"], 0)

    def test_weighed_on_the_busy_path_it_is_not_weighed_again_at_its_start(self):
        self.reads(67, age=5)
        eng, remote, keys, lid, n = self.offer(q=0)
        self.reads(1, age=1)
        self.assertEqual(self.serve(), [keys]); self.assertEqual(P.stats["pf_net_gate_drop"], 0)


# ============================================================================================ a preload's read and the self flag
class APreloadsReadIsASampleForTheSelfFlag(unittest.TestCase):
    """Arm c's question. The self flag judges r_s_last_bps (the LAST read's own rate) whenever the sample's time s_ts is new. A
    preload's read stamps s_ts (note_drive_read, sample=True); only under the self flag does it also carry its own rate."""

    def setUp(self):
        self.saved = (S.NET_SELF_ON, S.RATE_NOW, dict(S._rates_ts), dict(S._rates_last), list(S._now_reads), S.stats["sched_now_reads"])
        S.RATE_NOW = True; S._rates_last["S"] = 500e6; S._rates_ts["S"] = 100.0
        self.addCleanup(self.restore)

    def restore(self):
        S.NET_SELF_ON, S.RATE_NOW, ts, last, reads, n = self.saved
        S._rates_ts.clear(); S._rates_ts.update(ts); S._rates_last.clear(); S._rates_last.update(last)
        S._now_reads.clear(); S._now_reads.extend(reads); S.stats["sched_now_reads"] = n

    def test_under_the_self_flag_the_preloads_read_carries_its_own_rate(self):
        S.NET_SELF_ON = True
        P._note_rule(17 * MB, 0.4, 200.0)                                     # one preload chunk: 17 MB in 0.4 s = 44.6 MB/s
        self.assertEqual(S._rates_ts["S"], 200.0); self.assertAlmostEqual(S._rates_last["S"], 17 * MB / 0.4)
        st = {"quiet": True, "run": 0}
        self.assertEqual(S.self_step(st, S._rates_ts["S"], S._rates_last["S"], Q, 0.5, 2), "slow", "the flag hears the slow preload read")
        P._note_rule(17 * MB, 0.03, 201.0)                                    # the path cleared: 17 MB in 30 ms
        self.assertEqual(S.self_step(st, S._rates_ts["S"], S._rates_last["S"], Q, 0.5, 2), "fast", "and a fast one clears it without a probe")

    def test_without_it_one_slow_load_and_one_fast_preload_chunk_would_have_counted_as_two_slow_samples(self):
        """What the same two steps read before the change (and still read in every arm without the self flag)."""
        S.NET_SELF_ON = False
        S._rates_last["S"] = 45e6; S._rates_ts["S"] = 100.0                   # one slow admission-time load
        st = {"quiet": True, "run": 0}
        S.self_step(st, S._rates_ts["S"], S._rates_last["S"], Q, 0.5, 2)
        P._note_rule(17 * MB, 0.03, 200.0)                                    # a fast preload chunk: only its time arrives
        self.assertEqual((S._rates_ts["S"], S._rates_last["S"]), (200.0, 45e6))
        self.assertEqual(S.self_step(st, S._rates_ts["S"], S._rates_last["S"], Q, 0.5, 2), "slow"); self.assertFalse(st["quiet"])

    def test_the_arms_without_the_self_flag_are_untouched(self):
        S.NET_SELF_ON = False
        P._note_rule(17 * MB, 0.4, 200.0)
        self.assertEqual((S._rates_ts["S"], S._rates_last["S"]), (200.0, 500e6), "u and v: the time as before, the last LOAD's rate as before")
        S.NET_SELF_ON = True; S.RATE_NOW = False
        P._note_rule(17 * MB, 0.4, 300.0)
        self.assertEqual((S._rates_ts["S"], S._rates_last["S"]), (200.0, 500e6), "without the current rate a preload's read was never handed over")

    def test_the_rules_own_reads_do_not_take_this_path(self):
        """A load or a probe is recorded with sample=False and its rate comes from _note_rate, net of nothing new."""
        S.NET_SELF_ON = True
        S.note_drive_read(17 * MB, 0.4, 200.0, sample=False)
        self.assertEqual((S._rates_ts["S"], S._rates_last["S"]), (100.0, 500e6))
        with open(os.path.join(HOOK, "rlkv_sched_rule.py")) as fh:
            src = fh.read()
        self.assertIn("note_drive_read(n, dt, sample=False)", src)
        body = src[src.index("def note_drive_read("):src.index("def now_rate(")]
        self.assertIn("    if sample and RATE_NOW:\n        if NET_SELF_ON or NET_EITHER_ON:", body)
        self.assertLess(body.index('_rates_last["S"] = nbytes / seconds'), body.index('_rates_ts["S"] = now'),
                        "the rate before the time: a record published in between must not pair a new time with the old rate")

    def test_the_remote_promoter_hands_every_chunk_it_fetched_to_that_path(self):
        with open(os.path.join(HOOK, "rlkv_prefetch.py")) as fh:
            src = fh.read()
        body = src[src.index("def net_promote("):src.index("def net_serve_one(")]
        self.assertEqual(body.count("_note_rule(size, dt)"), 1)
        self.assertIn("S.note_drive_read(nbytes, seconds, now)", src[src.index("def _note_rule("):src.index("_from_rule = [False]")])


# ============================================================================================ inert when unset
class InertWhenUnset(H.InertWhenUnset):
    FP = ("import hashlib, json, rlkv_prefetch as P\nprint(json.dumps([len(P.stats), hashlib.md5(','.join(P.stats).encode()).hexdigest(), "
          "P.NET_SELF_GATE, [k for k in P.stats if 'net' in k]]))")
    C = {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_NET_TIER": "1", "RLKV_SCHED_DEVQ": "1", "RLKV_SCHED_NET_SELF_FLAG": "1", "RLKV_PREFETCH_NET": "1"}

    def test_the_stats_line_has_the_keys_of_every_arm_before_in_their_order(self):
        for env in ({}, {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_RULE": "1"},
                    {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_NET_TIER": "1", "RLKV_SCHED_DEVQ": "1", "RLKV_SCHED_NET_SELF_FLAG": "1"}):
            n, md5, sg, keys = json.loads(self.run_py(env, self.FP))
            self.assertEqual((n, md5), H.KEYS_BEFORE, env); self.assertEqual((sg, keys), ("", []), env)

    def test_this_process_imported_it_unset_and_carries_no_key_of_it(self):
        self.assertEqual(P.NET_SELF_GATE, ""); self.assertEqual(P._net.get("src"), "")
        self.assertFalse([k for k in P.stats if k in SELF_GATE_KEYS]); self.assertFalse(P.net_gate_self())

    def test_set_the_counters_follow_the_old_ones_and_each_switch_adds_only_its_own(self):
        n, md5, sg, keys = json.loads(self.run_py(self.C, self.FP))                                # arm c: the preload beside the self flag
        self.assertEqual(sg, ""); self.assertEqual(tuple(keys), H.NET_KEYS, "arm c carries the preload's keys and no gate key")
        n, md5, sg, keys = json.loads(self.run_py(dict(self.C, RLKV_PREFETCH_NET_SELF_GATE="deadline"), self.FP))   # arm d
        self.assertEqual(sg, "deadline"); self.assertEqual(tuple(keys), H.NET_KEYS + H.GATE_KEYS + SELF_GATE_KEYS)
        self.assertEqual(n, H.KEYS_BEFORE[0] + len(H.NET_KEYS) + len(H.GATE_KEYS) + len(SELF_GATE_KEYS))
        v = self.run_py(dict(self.C, RLKV_PREFETCH_NET_SELF_GATE="deadline"), "import rlkv_prefetch as P\nprint(P.stats['pf_net_gate'], P.stats['pf_net_gate_self'])")
        self.assertEqual(v.split(), ["3", "0"], "3 = the deadline test without the twin; the 1 is set when the gate can act")
        tw = dict(self.C, RLKV_PREFETCH_NET_TWIN_GATE="deadline")                                  # arm v's keys are arm v's
        self.assertEqual(tuple(json.loads(self.run_py(tw, self.FP))[3]), H.NET_KEYS + H.GATE_KEYS)
        both = json.loads(self.run_py(dict(tw, RLKV_PREFETCH_NET_SELF_GATE="deadline"), self.FP))
        self.assertEqual(tuple(both[3]), H.NET_KEYS + H.GATE_KEYS + SELF_GATE_KEYS)
        v = self.run_py(dict(tw, RLKV_PREFETCH_NET_SELF_GATE="deadline"), "import rlkv_prefetch as P\nprint(P.stats['pf_net_gate'])")
        self.assertEqual(v.strip(), "2", "beside the twin gate's switch the twin gate's own code stands")

    def test_unset_the_arrival_sends_the_old_id_and_the_worker_ignores_remote_chunks(self):
        T.reset()
        client = T.FakeClient()
        P.at_arrival(T.sched(4, 4, 3, client), T.req("r9"))
        self.assertEqual(client.calls[0][1], "rlkvpf:r9")


# ============================================================================================ the real classes
SELF = dict(H.RULE, RLKV_SCHED_NET_TIER="1", RLKV_SCHED_DEVQ="1", RLKV_SCHED_DEVQ_RS_MBPS="540", RLKV_SCHED_RATE_NOW="1", RLKV_SCHED_PROBE_S="15",
            RLKV_SCHED_NET_SELF_FLAG="1")
INSTALL = H.INSTALL.replace('"mode": P.net_gate_mode(),', '"mode": P.net_gate_mode(), "self": P.net_gate_self(), "self_on": S.NET_SELF_ON,')


@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheInstallAndTheBanners(unittest.TestCase):
    def run_it(self, env):
        r = TW._run_lm(INSTALL, env)
        self.assertEqual(r.returncode, 0, r.stderr[-1200:])
        return json.loads(r.stdout.strip().split("\n")[-1]), r.stdout + r.stderr

    def test_arm_c_the_self_flag_beside_the_ungated_preload_is_accepted(self):
        d, text = self.run_it(dict(SELF, RLKV_PREFETCH_NET="1"))
        self.assertTrue(d["ok"] and d["net_on"] and d["remote_wrapped"] and d["self_on"]); self.assertEqual((d["mode"], d["self"]), ("", False))
        self.assertEqual(text.count("RLKV: PREFETCH NET ACTIVE -- "), 1); self.assertEqual(text.count("RLKV: SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=540 probe_s=15 "), 1)
        self.assertNotIn("TWIN GATE", text); self.assertNotIn("SELF GATE", text); self.assertNotIn("SCHED NET TWIN", text)
        self.assertNotIn("NOT ACTIVE", text.replace("SCHED NO PROBE ON A BUSY DRIVE NOT ACTIVE", ""))
        self.assertEqual(tuple(k for k in d["keys"] if "net" in k and k.startswith("pf_")), H.NET_KEYS)

    def test_arm_d_the_gate_without_the_twin_announces_itself_once(self):
        d, text = self.run_it(dict(SELF, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_SELF_GATE="deadline", RLKV_PREFETCH_FIT_FRAC="0.8"))
        self.assertEqual((d["mode"], d["self"], d["gate"]), ("deadline", True, ""))
        self.assertEqual(text.count("RLKV: PREFETCH NET SELF GATE ACTIVE mode=deadline -- "), 1)
        for phrase in ("fits 0.80 of the request's predicted wait", "from the host's own measurements alone", "under 60 s old", "the calibrated quiet rate (540 MB/s)",
                       "the last slow read held, else 0.50 of the quiet rate", "no twin and no port counter is read"):
            self.assertIn(phrase, text, phrase)
        self.assertIn("Scheduler.schedule", text, "the deadline test needs the admission rate: the schedule wrap is installed without the levers")
        self.assertNotIn("PREFETCH LEVERS ACTIVE", text); self.assertNotIn("TWIN GATE", text); self.assertNotIn("SCHED NET TWIN", text)
        self.assertNotIn("NOT ACTIVE", text.replace("SCHED NO PROBE ON A BUSY DRIVE NOT ACTIVE", ""))
        self.assertIn("pf_net_gate=3", text); self.assertIn("pf_net_gate_self=1", text)

    def test_beside_the_twin_or_its_gate_or_without_what_it_needs_it_says_not_active(self):
        base = dict(SELF, RLKV_PREFETCH_NET="1", RLKV_PREFETCH_NET_SELF_GATE="deadline")
        refused = "RLKV: PREFETCH NET SELF GATE NOT ACTIVE -- RLKV_PREFETCH_NET_SELF_GATE=deadline needs deadline and RLKV_SCHED_NET_SELF_FLAG active"
        d, text = self.run_it(dict(base, RLKV_SCHED_NET_DEV="ndgpu0", RLKV_SCHED_NET_TWIN="/dev/shm/rlkv_twin_zz_test.json"))     # beside the twin
        self.assertEqual((d["mode"], d["self"]), ("", False)); self.assertIn(refused, text); self.assertIn("SCHED NET SELF FLAG NOT ACTIVE", text)
        self.assertNotIn("PREFETCH NET SELF GATE ACTIVE", text)
        d, text = self.run_it(dict(base, RLKV_SCHED_NET_DEV="ndgpu0", RLKV_SCHED_NET_TWIN="/dev/shm/rlkv_twin_zz_test.json", RLKV_PREFETCH_NET_TWIN_GATE="deadline"))
        self.assertEqual((d["mode"], d["self"]), ("deadline", False), "the twin gate acts, as in arm v")
        self.assertEqual(text.count("RLKV: PREFETCH NET TWIN GATE ACTIVE mode=deadline -- "), 1); self.assertIn(refused, text)
        d, text = self.run_it(dict(base, RLKV_PREFETCH_NET_TWIN_GATE="deadline"))                  # beside the twin gate's switch, no twin
        self.assertEqual((d["mode"], d["self"]), ("", False)); self.assertIn(refused, text); self.assertIn("PREFETCH NET TWIN GATE NOT ACTIVE", text)
        env = dict(base); env.pop("RLKV_SCHED_NET_SELF_FLAG")                                     # without the self flag
        d, text = self.run_it(env)
        self.assertEqual(d["mode"], ""); self.assertIn(refused, text)
        d, text = self.run_it(dict(base, RLKV_PREFETCH_NET_SELF_GATE="skip"))                      # an unknown mode
        self.assertEqual(d["mode"], ""); self.assertIn("PREFETCH NET SELF GATE NOT ACTIVE -- RLKV_PREFETCH_NET_SELF_GATE=skip needs deadline", text)
        env = dict(base); env.pop("RLKV_PREFETCH_NET")                                            # the gate without the preload
        d, text = self.run_it(env)
        self.assertIn("PREFETCH NET SELF GATE NOT ACTIVE -- RLKV_PREFETCH_NET_SELF_GATE needs RLKV_PREFETCH_NET=1", text)
        self.assertNotIn("PREFETCH NET ACTIVE", text)
        env = dict(base); env.pop("RLKV_SCHED_NET_TIER")                                          # the preload set but not on
        d, text = self.run_it(env)
        self.assertIn("PREFETCH NET SELF GATE NOT ACTIVE -- the preload from the remote tier is not active", text)

    def test_unset_nothing_of_it_is_named_or_counted(self):
        for env in (SELF, dict(SELF, RLKV_PREFETCH_NET="1")):
            d, text = self.run_it(dict(env))
            self.assertNotIn("SELF GATE", text); self.assertNotIn("pf_net_gate", text); self.assertEqual((d["mode"], d["self"]), ("", False))
        d, text = self.run_it(dict(SELF))
        self.assertEqual((len(d["keys"]), hashlib.md5(",".join(d["keys"]).encode()).hexdigest()), H.KEYS_BEFORE)


# ============================================================================================ the effect gate
class TheEffectGate(unittest.TestCase):
    HEAD = ("RLKV: TERM TIMERS ACTIVE\nRLKV: LMCACHE EVICTION CRASH GUARD ACTIVE\nRLKV: LMCACHE MEASURE MODE ACTIVE (x)\n"
            "config {'remote_url': 'lm://10.78.0.2:65432', 'local_disk': None}\n"
            "RLKV: SCHED NET TIER ACTIVE -- the remote backend (RemoteBackend) is priced in the disk slot; busy flag the rule's own remote reads (RLKV_SCHED_NET_SELF_FLAG) (x)\n"
            "RLKV: SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=540 probe_s=15 -- x\nRLKV: SCHED RULE ACTIVE -- x\n"
            "RLKV-DEVQ dev=self:remote lat_ms=- util=0.12 quiet=0 src=self last_mbps=66 run=2\nLMCache hit tokens: 3328\n")
    PF = H.TheEffectGate.PF
    GATE = "RLKV: PREFETCH NET SELF GATE ACTIVE mode=deadline -- x\n"
    END = H.TheEffectGate.END

    def setUp(self):
        import effect_gate
        self.eg = effect_gate
        self.h = H.TheEffectGate("test_the_control_arm_must_show_no_preload_at_all")

    def sched(self, samples=140):
        return ("RLKV-SCHED sched_decisions=280 sched_recompute=90 sched_cut_cpu=20 sched_load_all=170 sched_tie=5 sched_split_missing=3 "
                "sched_p_us=280 sched_rule_us_max=900 sched_rtt_us_max=3000 sched_r_s_mbps=500 sched_r_c_mbps=0 sched_net_remote_chunks=900 "
                "sched_net_reads=400 sched_net_bytes=7000000000 sched_probe=9 sched_net_self_samples=%d sched_net_self_slow=22 "
                "sched_net_self_streaks=6 sched_net_self_flips=10 sched_net_self_probes=7 sched_net_self_last_mbps=512\n" % samples)

    def gate(self, **kw):
        base = dict(pf_net_gate=3, pf_net_gate_self=1, pf_net_gate_checks=140, pf_net_gate_quiet=90, pf_net_gate_busy=50, pf_net_gate_skip=12,
                    pf_net_gate_drop=1, pf_net_gate_fit=28, pf_net_gate_fit_busy=9, pf_net_gate_blind=1, pf_net_gate_no_rate=0,
                    pf_net_gate_own_priced=20, pf_net_gate_quiet_priced=14, pf_net_gate_held_priced=5, pf_net_gate_floor_priced=2)
        base.update(kw)
        return " ".join(f"{k}={v}" for k, v in base.items()) + "\n"

    def judge(self, text, n=300, name="lm_zxvd_s16b4"):
        v, lines = self.eg._judge(name, text, n, lmcache=True)
        return v, [l for l in lines if any(w in l for w in ("preload", "prefetch", "gate", "promot", "CONTROL", "self flag", "busy flag", "weighed"))]

    def has(self, lines, kind, needle):
        return any(l.strip().startswith(kind) and needle in l for l in lines)

    def test_arm_c_must_have_started_preloads_and_moved_bytes_and_its_flag_must_have_been_fed(self):
        v, lines = self.judge(self.HEAD + self.PF + self.sched() + self.h.pf(), name="lm_zxvc_s16b4")
        self.assertTrue(self.has(lines, "PASS", "preloads from the remote tier: 30 started, 5.00 GB in 300 chunk(s)"), lines)
        self.assertTrue(self.has(lines, "PASS", "the rule's own remote reads feed its busy flag: 140 sample(s)"), lines)
        self.assertTrue(self.has(lines, "PASS", "the self flag is the flag's only source"), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines); self.assertFalse([l for l in lines if "without the twin" in l], "arm c has no gate")
        v, lines = self.judge(self.HEAD + self.PF + self.sched() + self.h.pf(pf_net_started=0, pf_net_bytes=0, pf_net_keys=0), name="lm_zxvc_s16b4")
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "nothing fetched from the remote source"), "not gated: a zero fails at once")

    def test_arm_d_the_gate_must_ride_on_the_self_flag_be_consulted_and_have_weighed_a_hit(self):
        v, lines = self.judge(self.HEAD + self.PF + self.GATE + self.sched() + self.h.pf() + self.gate())
        self.assertTrue(self.has(lines, "PASS", "the gate without the twin rides on the self flag's banner and reads no twin"), lines)
        self.assertTrue(self.has(lines, "PASS", "the gate without the twin is consulted at arrival: pf_net_gate_checks=140 (the self flag read quiet 90, busy 50)"), lines)
        self.assertTrue(self.has(lines, "PASS", "the workers weighed hits against their predicted waits: 41 (fits 28, 9 of them on a busy path; does not fit 12"), lines)
        self.assertTrue(self.has(lines, "NOTE", "priced at: the worker's own fresh rate 20, the quiet rate 14, the last slow read held 5, the slow threshold 2"), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        self.assertFalse([l for l in lines if "twin gate" in l], "the twin gate's own checks are not asked of it")

    def test_a_refusal_is_not_required_but_a_gate_off_the_arrival_path_fails(self):
        text = self.HEAD + self.PF + self.GATE + self.sched() + self.h.pf()
        v, lines = self.judge(text + self.gate(pf_net_gate_skip=0, pf_net_gate_drop=0))
        self.assertFalse([l for l in lines if "FAIL" in l], "a preload that fits its wait is the treatment acting: " + "\n".join(lines))
        v, lines = self.judge(text + self.gate(pf_net_gate_checks=0))
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "the gate is not on the arrival path"), lines)

    def test_no_hit_weighed_is_a_note_while_the_arm_runs_and_a_fail_at_its_end(self):
        zero = dict(pf_net_gate_fit=0, pf_net_gate_fit_busy=0, pf_net_gate_skip=0, pf_net_gate_blind=0, pf_net_gate_no_rate=0)
        none = dict(pf_net_started=0, pf_net_bytes=0, pf_net_keys=0, pf_promoted_keys=0, pf_admit_cpu_only=0)
        text = self.HEAD + self.PF + self.GATE + self.sched() + self.h.pf(**none) + self.gate(**zero)
        v, lines = self.judge(text)
        self.assertTrue(self.has(lines, "NOTE", "no hit weighed yet; judged at the end of the arm"), lines)
        self.assertTrue(self.has(lines, "NOTE", "none started yet behind the gate without the twin"), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)
        v, lines = self.judge(text + self.END, n=600)
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "no hit weighed"), lines)
        self.assertTrue(self.has(lines, "FAIL", "nothing fetched from the remote source"), lines)

    def test_beside_a_twin_or_not_active_it_fails(self):
        twin = "RLKV: SCHED NET TWIN ACTIVE mode=flag file=/dev/shm/x.json -- x\n"
        v, lines = self.judge(self.HEAD + twin + self.PF + self.GATE + self.sched() + self.h.pf() + self.gate())
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "rides on the self flag's banner and reads no twin"), lines)
        v, lines = self.judge(self.HEAD + self.PF + "RLKV: PREFETCH NET SELF GATE NOT ACTIVE -- x\n" + self.sched() + self.h.pf())
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "the gate without the twin is NOT ACTIVE"), lines)

    def test_arm_b_still_must_show_no_preload_at_all(self):
        v, lines = self.judge(self.HEAD + self.sched() + self.h.pf(), name="lm_zxvb_s16b4")
        self.assertEqual(v, "FAIL"); self.assertTrue(self.has(lines, "FAIL", "a CONTROL arm shows prefetch counters"), lines)
        v, lines = self.judge(self.HEAD + self.sched(), name="lm_zxvb_s16b4")
        self.assertFalse([l for l in lines if "FAIL" in l], lines)


# ============================================================================================ stamped and documented
class TheVariable(unittest.TestCase):
    def test_it_is_read_in_the_module_stamped_on_a_banked_arm_and_named_in_the_docs(self):
        v = "RLKV_PREFETCH_NET_SELF_GATE"
        for path in (os.path.join(HOOK, "rlkv_prefetch.py"), os.path.join(HOOK, "README.md"), os.path.join(REPO, "config", "README.md")):
            with open(path) as fh:
                self.assertIn(v, fh.read(), path)
        with open(os.path.join(REPO, "tools", "run", "provenance.py")) as fh:
            self.assertIn('"%s"' % v, fh.read(), v + " is not stamped on a banked arm")

    def test_the_gate_reads_no_twin_no_port_and_starts_no_thread(self):
        with open(os.path.join(HOOK, "rlkv_prefetch.py")) as fh:
            src = fh.read()
        for a, b in (("def net_self_gate_rate(", "def net_self_gate_drop("), ("def net_self_gate_drop(", "def net_fits("), ("def net_self_flag(", "def net_gate_flag(")):
            body = "\n".join(l for l in src[src.index(a):src.index(b)].splitlines() if not l.lstrip().startswith("#"))
            code = body.split('"""')[0] + body.split('"""')[2]
            for word in ("twin", "net_bytes", "threading", "sleep", "open(", "_devq_start", "_twin_apply"):
                self.assertNotIn(word, code, (a, word))


if __name__ == "__main__":
    unittest.main()
