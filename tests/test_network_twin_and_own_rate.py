"""T289 (12-12), the hook: THE SLOWER OF THE TWIN'S VIEW AND THE HOST'S OWN RATE -- RLKV_SCHED_NET_TWIN_OWN=1
(docs/notes/network_twin_and_own_rate_2026-12-12.md). The twin sees the link and nothing else: with another job on the CPU the link
reads free while a remote read takes nine times as long as the constant it is priced at. With the switch, while the flag reads quiet
the remote tier is priced at the smaller of that constant and the worker's own fresh rate -- the fastest of its recent remote reads.

Pinned here, and why:
  * INERT WHEN UNSET: the stats lines of the arms it extends (by fingerprint), the side channel's record, the worker's book, the
    decision line and the choice are what they were; set without the twin or without the worker's current reads it says NOT ACTIVE;
  * THE ESTIMATOR: the fastest read of the window and not the mean -- one read that waited behind a store is no news, one fast read
    ends a slow spell at once; fewer than two reads, or none newer than the window: no own rate, exactly as today;
  * DECISION 1: a slow own rate prices a hit the twin would have loaded (the CPU-busy case's own numbers: 13 chunks at 115 MB/s
    against 364 us a token) and it is recomputed; the line and the counters say so; a busy flag, a hit with nothing remote, an own
    rate at or above the quiet price, a hit whose choice does not change: as today;
  * DECISION 2: the same on the gate's rate (source ownq), from each worker's book; a busy path is priced as before;
  * on both sides a broken or missing record is no record.
Nothing here starts an engine or touches a GPU."""
import collections
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK); sys.path.insert(0, os.path.join(REPO, "tests")); sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401
import test_network_twin_rule as TW  # noqa: E402
import test_network_preload_hook as H  # noqa: E402
import test_network_self_gate as SG  # noqa: E402
import test_rlkv_net_fit as F  # noqa: E402

S, P, NF, MB = F.S, F.P, F.NF, F.MB
HAVE_LM = TW.HAVE_LM
MBPS = 1e6
KEYS = ("sched_net_own_checks", "sched_net_own_none", "sched_net_own_used", "sched_net_own_changed", "sched_net_own_last_mbps")
BASE = {"RLKV_PREFETCH_AT_ARRIVAL": "1", "RLKV_SCHED_RULE": "1", "RLKV_SCHED_NET_TIER": "1", "RLKV_SCHED_DEVQ": "1", "RLKV_SCHED_NET_DEV": "ndgpu0", "RLKV_SCHED_RATE_NOW": "1",
        "RLKV_SCHED_NET_TWIN": "/dev/shm/rlkv_twin_zz_test.json", "RLKV_PREFETCH_NET": "1", "RLKV_PREFETCH_NET_BATCH_LOOKUP": "1", "RLKV_PREFETCH_NET_ROOM_WAIT": "1",
        "RLKV_SCHED_NET_BATCH_LOOKUP": "1"}
# the arms it extends: the stats keys of the rule and of the preload (how many, the md5 of their names in order), from the modules before this change
BEFORE = (("s", BASE, [84, "d5ebdd8607bd3eacf347f50c6c10a095"], [136, "eee307dda96b5b18ec01ec160e075304"]),
          ("e", dict(BASE, RLKV_PREFETCH_NET_TWIN_GATE="fit", RLKV_PREFETCH_NET_FIT_TAIL="1"), [84, "d5ebdd8607bd3eacf347f50c6c10a095"], [177, "e4a18d6fa057245097a2e03b1a08999c"]))
FP = ("import json, rlkv_prefetch as P, rlkv_sched_rule as S\n"
      "print(json.dumps([list(S.stats), list(P.stats), S.NET_TWIN_OWN, S.NET_TWIN_OWN_ON, S.NET_TWIN_OWN_S]))")


def keys_of(env):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "RLKV_"))}; e.update(env)
    r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r)\n" % HOOK + FP], capture_output=True, text=True, env=e, timeout=120)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout)


def fp(keys):
    return [len(keys), hashlib.md5(",".join(keys).encode()).hexdigest()]


# ============================================================================================ inert when unset
class InertWhenUnset(unittest.TestCase):
    def test_the_stats_lines_of_the_arms_it_extends_are_what_they_were(self):
        for name, env, rule, pre in BEFORE:
            for v in (None, "0", "", "yes", "2"):
                a, b, sw, on, _w = keys_of(env if v is None else dict(env, RLKV_SCHED_NET_TWIN_OWN=v))
                self.assertEqual((fp(a), fp(b), sw, on), (rule, pre, False, False), (name, v))

    def test_set_its_counters_follow_every_older_one(self):
        for name, env, rule, pre in BEFORE:
            a, b, sw, on, w = keys_of(dict(env, RLKV_SCHED_NET_TWIN_OWN="1"))
            self.assertEqual((sw, on, w), (True, True, 30.0), name)
            self.assertEqual(tuple(a[-len(KEYS):]), KEYS); self.assertEqual(fp(a[:-len(KEYS)]), rule)
            self.assertEqual(b[-1], "pf_net_gate_ownq_priced"); self.assertEqual(fp(b[:-1]), pre)

    def test_it_acts_only_beside_the_twin_and_the_workers_current_reads(self):
        for gone in ("RLKV_SCHED_NET_TWIN", "RLKV_SCHED_NET_TIER", "RLKV_SCHED_DEVQ", "RLKV_SCHED_NET_DEV", "RLKV_SCHED_RATE_NOW"):
            _a, _b, sw, on, _w = keys_of({k: v for k, v in dict(BASE, RLKV_SCHED_NET_TWIN_OWN="1").items() if k != gone})
            self.assertEqual((sw, on), (True, False), gone)
        self.assertEqual(keys_of(dict(BASE, RLKV_SCHED_NET_TWIN_OWN="1", RLKV_SCHED_NET_TWIN_OWN_WINDOW_S="45"))[4], 45.0)

    def test_this_process_has_it_off(self):
        self.assertFalse(S.NET_TWIN_OWN); self.assertFalse(S.NET_TWIN_OWN_ON); self.assertFalse(P.NET_TWIN_OWN)
        self.assertEqual([k for k in S.stats if "net_own" in k] + [k for k in P.stats if "ownq" in k], [])


# ============================================================================================ the estimator
class TheEstimator(unittest.TestCase):
    NOW = 1000.0

    def f(self, *reads, window=30.0, min_reads=2):
        """reads: (seconds ago, MB/s) -> own_fastest over 16 MB reads, rounded."""
        rs = [(self.NOW - ago, 16 * MBPS, 16.0 / mbps) for ago, mbps in sorted(reads, reverse=True)]
        r = S.own_fastest(self.NOW, rs, window, min_reads)
        return None if r is None else (round(r[0] / MBPS), round(self.NOW - r[1], 3))

    def test_the_fastest_read_of_the_window_and_the_newest_reads_time(self):
        self.assertEqual(self.f((20, 60), (10, 115), (1, 57)), (115, 1.0))
        self.assertEqual(self.f((1, 480), (2, 60), (3, 70)), (480, 1.0), "a read held up behind a store is no news of the path")

    def test_one_fast_read_ends_a_slow_spell_at_once(self):
        slow = [(i, 60) for i in range(2, 30)]
        self.assertEqual(self.f(*slow), (60, 2.0)); self.assertEqual(self.f((0.1, 560), *slow), (560, 0.1))

    def test_the_last_fast_read_counts_until_it_leaves_the_window(self):
        self.assertEqual(self.f((29.9, 560), (5, 60), (1, 62)), (560, 1.0)); self.assertEqual(self.f((30.1, 560), (5, 60), (1, 62)), (62, 1.0))

    def test_fewer_than_the_rules_least_number_of_reads_is_no_rate(self):
        self.assertIsNone(self.f()); self.assertIsNone(self.f((1, 60))); self.assertIsNone(self.f((1, 60), (31, 60)))
        self.assertEqual(S.NOW_MIN, 2); self.assertEqual(self.f((1, 60), min_reads=1), (60, 1.0))

    def test_it_reads_the_workers_own_reads_of_every_kind_by_default(self):
        saved = list(S._now_reads); self.addCleanup(lambda: (S._now_reads.clear(), S._now_reads.extend(saved)))
        S._now_reads.clear(); now = time.time()
        S._now_reads.extend([(now - 3, 16 * MB, 0.2), (now - 2, 208 * MB, 2.0)])
        r = S.own_fastest()
        self.assertAlmostEqual(r[0], 208 * MB / 2.0); self.assertAlmostEqual(r[1], now - 2)

    def test_fresh_by_the_newest_reads_time_and_nothing_unreadable_is_a_rate(self):
        now = self.NOW
        self.assertEqual(S.own_fresh([60e6, now - 29], now), 60e6); self.assertIsNone(S.own_fresh([60e6, now - 31], now))
        self.assertEqual(S.own_fresh([60e6, now - 31], now, 40), 60e6); self.assertEqual(S.own_fresh((60e6, now + 1), now), 60e6)
        for bad in (None, [], [60e6], "x", {}, ["a", "b"], [None, now], [0.0, now], [-1.0, now], 7):
            self.assertIsNone(S.own_fresh(bad, now), bad)
        self.assertEqual(S.own_fresh(json.loads(json.dumps([60e6, now])), now), 60e6, "it crosses the side channel as JSON")


# ============================================================================================ decision 1
class OwnLive(TW.Live):
    """The twin rule's live set-up (a temporary side channel, the twin's file, no sampler thread), with the calibrated 540 MB/s and
    the switch on; the worker's reads are the test's."""
    NAMES = TW.Live.NAMES + ("NET_TWIN_OWN", "NET_TWIN_OWN_ON", "DEVQ_RS_MBPS", "DEVQ_WS_MS", "RATE_NOW")
    ON = True

    def setUp(self):
        super().setUp()
        reads = list(S._now_reads); self.addCleanup(lambda: (S._now_reads.clear(), S._now_reads.extend(reads)))
        S._now_reads.clear()
        S.DEVQ_RS_MBPS, S.DEVQ_WS_MS, S.RATE_NOW = 540.0, 50.0, True
        S._rates.update({"C": None, "S": 60e6, "bytes_per_chunk": 16 * MB}); S._p["ema_us"] = 364.0
        self.switch(self.ON)

    def switch(self, on):
        S.NET_TWIN_OWN = S.NET_TWIN_OWN_ON = on
        for k in KEYS:
            if on:
                S.stats[k] = 0
            else:
                S.stats.pop(k, None)

    def reads(self, *mbps, ago=1.0):
        """The worker's newest reads, 16 MB each, `ago` seconds old and older."""
        now = time.time()
        for j, v in enumerate(mbps):
            S._now_reads.append((now - ago - 0.1 * (len(mbps) - 1 - j), 16 * MB, 16 * MB / (v * MBPS)))

    def quiet(self):
        for i in range(3):
            self.write(time.time() - 0.3 + 0.1 * i, 0.05); S._twin_apply()
        self.assertTrue(S._devq["quiet"])

    def line(self, lid, hc=0, hs=13):
        self.two_ranks(lid, (256 * (hc + hs), hc, hs), (256 * (hc + hs), hc, hs))
        return self.decide(lid, hits=256 * (hc + hs))

    def got(self):
        return tuple(S.stats[k] for k in KEYS[:4])


class TheDecision(OwnLive):
    def test_a_busy_cpu_behind_a_free_link_is_priced_as_the_host_measures_it_and_recomputed(self):
        self.quiet(); self.reads(57, 115, 60, 64)
        line = self.line("rlkv000001")
        self.assertIn(" devq=1 twin=0 own_mbps=115 own_used=1 own_was=all admit_ms=", line)
        self.assertIn(" rS_mbps=115 ", line); self.assertIn(" class=recompute ", line); self.assertIn(" hC=0 hS=13 p_us=364 ", line)
        self.assertEqual(self.got(), (1, 0, 1, 1)); self.assertEqual(S.stats["sched_net_own_last_mbps"], 115)
        self.switch(False)
        self.assertIn(" class=all ", self.line("rlkv000002"), "the case: at 540 MB/s the same hit is loaded")

    def test_the_predicted_time_is_the_reads_at_the_own_rate(self):
        S._p["ema_us"] = 900.0                                        # recomputing dearer than the slow load: loaded, priced at the own rate
        self.quiet(); self.reads(115, 115)
        line = self.line("rlkv000003"); t = int(line.split(" t_load_ms=")[1].split()[0])
        self.assertIn(" class=all ", line); self.assertIn(" own_used=1 admit_ms=", line); self.assertNotIn("own_was", line)
        self.assertEqual(t, int(13 * 16 * MB / 115e6 * 1e3)); self.assertEqual(self.got(), (1, 0, 1, 0), "used, and the choice is the quiet price's too")

    def test_a_cpu_prefix_is_kept_and_only_the_remote_part_is_recomputed(self):
        self.quiet(); self.reads(60, 62)
        line = self.line("rlkv000004", hc=10, hs=6)
        self.assertIn(" class=cpu ", line); self.assertIn(" own_was=all ", line); self.assertIn(" cut=2560 ", line)

    def test_a_read_held_up_behind_a_store_changes_nothing(self):
        self.quiet(); self.reads(560, 60, 58, 61)
        line = self.line("rlkv000005")
        self.assertIn(" devq=1 twin=0 own_mbps=560 admit_ms=", line); self.assertIn(" rS_mbps=540 ", line); self.assertIn(" class=all ", line)
        self.assertEqual(self.got(), (1, 0, 0, 0))

    def test_the_quiet_phases_own_rate_prices_a_little_slower_and_loads_as_before(self):
        S._p["ema_us"] = 240.0
        self.quiet(); self.reads(390, 480, 310)
        line = self.line("rlkv000006")
        self.assertIn(" rS_mbps=480 ", line); self.assertIn(" class=all ", line); self.assertEqual(self.got(), (1, 0, 1, 0))

    def test_one_fast_read_after_the_job_ends_restores_the_quiet_price(self):
        self.quiet(); self.reads(*[60] * 40)
        self.assertIn(" class=recompute ", self.line("rlkv000007"))
        self.reads(555, ago=0.0)
        line = self.line("rlkv000008"); self.assertIn(" class=all ", line); self.assertIn(" rS_mbps=540 ", line)

    def strip(self, line):
        return " ".join(w for w in line.split() if not w.startswith(("req=", "rtt_us=", "rule_us=", "own_mbps=")))

    def test_no_fresh_own_rate_is_exactly_as_without_the_switch(self):
        self.quiet()
        for name, prepare in (("none", lambda: None), ("one read", lambda: self.reads(60)), ("old reads", lambda: self.reads(60, 61, ago=31.0))):
            S._now_reads.clear(); prepare()
            self.switch(False); off = self.line("rlkv000010"); self.switch(True); on = self.line("rlkv000011")
            self.assertIn(" own_mbps=- admit_ms=", on, name); self.assertEqual(self.strip(on), self.strip(off), name); self.assertEqual(self.got(), (1, 1, 0, 0), name)

    def test_a_rate_published_and_not_renewed_goes_stale_in_the_scheduler_too(self):
        self.quiet(); self.reads(60, 61); self.two_ranks("rlkv000012", (3328, 0, 13), (3328, 0, 13))
        for n in os.listdir(S.DIR):                                   # the workers' files as they would read 40 s later
            if n.startswith("rlkv_sched."):
                with open(os.path.join(S.DIR, n)) as fh:
                    rec = json.load(fh)
                rec["own_fast"][1] -= 40.0
                with open(os.path.join(S.DIR, n), "w") as fh:
                    json.dump(rec, fh)
        line = self.decide("rlkv000012"); self.assertIn(" own_mbps=- ", line); self.assertIn(" class=all ", line)

    def test_a_busy_flag_is_priced_as_without_the_switch(self):
        self.write(time.time(), 0.96); S._twin_apply(); self.reads(57, 115, 60)
        self.switch(False); off = self.line("rlkv000013"); self.switch(True); on = self.line("rlkv000014")
        self.assertIn(" devq=0 twin=1 admit_ms=", on); self.assertEqual(self.strip(on), self.strip(off)); self.assertEqual(self.got(), (0, 0, 0, 0))

    def test_a_hit_with_nothing_remote_is_not_counted(self):
        self.quiet(); self.reads(60, 61)
        line = self.line("rlkv000015", hc=13, hs=0)
        self.assertIn(" devq=1 twin=0 admit_ms=", line); self.assertEqual(self.got(), (0, 0, 0, 0))

    def test_a_broken_record_leaves_the_decision_as_it_was(self):
        self.quiet(); self.two_ranks("rlkv000016", (3328, 0, 13), (3328, 0, 13))
        for n in os.listdir(S.DIR):
            if n.startswith("rlkv_sched."):
                with open(os.path.join(S.DIR, n)) as fh:
                    rec = json.load(fh)
                rec["own_fast"] = "broken"
                with open(os.path.join(S.DIR, n), "w") as fh:
                    json.dump(rec, fh)
        line = self.decide("rlkv000016"); self.assertIn(" own_mbps=- ", line); self.assertIn(" class=all ", line)


class SwitchOff(OwnLive):
    ON = False

    def test_the_record_the_split_and_the_line_carry_nothing_of_it(self):
        self.quiet(); self.reads(57, 60)
        line = self.line("rlkv000020")
        for word in ("own_mbps", "own_used", "own_was"):
            self.assertNotIn(word, line)
        self.assertIn(" devq=1 twin=0 admit_ms=", line); self.assertIn(" class=all ", line)
        with open(S._path("0")) as fh:
            self.assertEqual(sorted(json.load(fh)), sorted(("ts", "rank", "r_c_bps", "r_s_bps", "bytes_per_chunk", "wait_s_s", "s_ts", "r_s_last_bps", "t0_s_s", "lookups")))
        self.assertNotIn("own_fast", S.read_split("rlkv000020")[3]); self.assertEqual([k for k in S.stats if "net_own" in k], [])

    def test_on_the_record_carries_it(self):
        self.switch(True); self.reads(57, 60); S.publish("0")
        with open(S._path("0")) as fh:
            rec = json.load(fh)
        self.assertEqual(list(rec)[-1], "own_fast"); self.assertAlmostEqual(rec["own_fast"][0], 60e6, delta=1.0)
        S._now_reads.clear(); S.publish("0")
        with open(S._path("0")) as fh:
            self.assertIsNone(json.load(fh)["own_fast"])


# ============================================================================================ decision 2
class TheGatesRate(unittest.TestCase):
    def rate(self, q, own_fast=None, quiet=540e6, rec=None, own=300e6, age=5.0):
        return P.net_gate_rate(q, rec, own, 1000.0 - age, 1000.0, quiet, 2, 60.0, S.twin_rate, S.twin_busy, own_fast)

    def test_a_quiet_path_is_priced_at_the_smaller_rate(self):
        self.assertEqual(self.rate(1), (540e6, "quiet")); self.assertEqual(self.rate(1, 115e6), (115e6, "ownq"))
        self.assertEqual(self.rate(1, 540e6), (540e6, "quiet")); self.assertEqual(self.rate(1, 900e6), (540e6, "quiet")); self.assertEqual(self.rate(1, 0.0), (540e6, "quiet"))
        self.assertEqual(self.rate(None, 115e6, rec=H.rec(0.02)), (115e6, "ownq"), "no flag: the record's own reading")

    def test_a_busy_path_and_a_gate_without_a_calibrated_rate_are_priced_as_before(self):
        for fast in (None, 20e6, 115e6):
            self.assertEqual(self.rate(0, fast), (300e6, "own")); self.assertEqual(self.rate(0, fast, rec=H.rec(0.96, 400e6), age=120.0), (25e6, "left"))
            self.assertEqual(self.rate(1, fast, quiet=0), (300e6, "own")); self.assertEqual(self.rate(None, fast, rec=H.rec(0.96, 400e6)), (300e6, "own"))

    def test_the_book_carries_the_own_rate_only_when_there_is_one(self):
        with tempfile.TemporaryDirectory() as d:
            for own, want in ((None, None), ([115e6, 999.0], [115e6, 999.0])):
                NF.write_book(d, "k", "0", 5, 16 * MB, 300e6, 1.0, 2.0, now=7.0, own_fast=own)
                with open(NF.book_path(d, "k", "0")) as fh:
                    text = fh.read()
                self.assertEqual(json.loads(text).get("own_fast"), want)
                if own is None:
                    self.assertEqual(text, json.dumps({"t": 7.0, "rank": "0", "backlog": 5, "chunk": 16 * MB, "r_s_bps": 300e6, "s_ts": 1.0, "r_s_last_bps": 2.0}))


class AtArrival(F.FitOn):
    """The scheduler's number at an arrival, on the real rate function: the twin's file is the test's, the books are the workers'."""
    ON = True

    def setUp(self):
        super().setUp()
        P._net_fit_rate = self.fit_saved[1]                           # the real one
        self.s_saved = (S.NET_TWIN_OWN_ON, S.twin_read, S.twin_workers, S.DEVQ_RS_MBPS)
        S.NET_TWIN_OWN_ON = self.ON
        S.twin_read = lambda path, cache, now, stale_s=None: H.rec(0.02); S.twin_workers = lambda now: 2; S.DEVQ_RS_MBPS = 540.0
        with P._lock:
            P.stats["pf_net_gate_ownq_priced"] = 0
        self.lines = []; emit = P._emit; P._emit = self.lines.append; self.addCleanup(lambda: setattr(P, "_emit", emit))
        self.addCleanup(self.s_restore)

    def s_restore(self):
        S.NET_TWIN_OWN_ON, S.twin_read, S.twin_workers, S.DEVQ_RS_MBPS = self.s_saved
        with P._lock:
            P.stats.pop("pf_net_gate_ownq_priced", None)

    def books(self, *own, age=1.0):
        now = time.time()
        for rank, v in enumerate(own):
            NF.write_book(S.DIR, S.KEY, str(rank), 0, 16 * MB, 300e6, now, 300e6, own_fast=None if v is None else [v * MBPS, now - age])
        NF.forget_names()

    def k(self, pred=2.0, quiet=True):
        return P.net_fit_at_arrival("r1", quiet, pred)

    def fit(self, mbps, pred=2.0):
        return NF.fit_chunks(16 * MB, mbps * MBPS, pred, 0, P.FIT_FRAC)

    def test_the_slowest_workers_own_rate_sets_the_number(self):
        self.books(115, 90)
        self.assertEqual(self.k(), self.fit(90)); self.assertLess(self.fit(90), self.fit(540))
        self.assertIn(" q=1 rate_mbps=90 src=ownq ", self.lines[-1]); self.assertEqual(P.stats["pf_net_gate_ownq_priced"], 1); self.assertEqual(P.stats["pf_net_gate_rate_mbps"], 90)

    def test_one_worker_without_a_fresh_one_is_priced_at_the_quiet_rate_and_the_other_decides(self):
        self.books(None, 115); self.assertEqual(self.k(), self.fit(115))
        self.books(None, None); self.assertEqual(self.k(), self.fit(540)); self.assertIn(" src=quiet ", self.lines[-1])
        self.books(115, 90, age=31.0); self.assertEqual(self.k(), self.fit(540)); self.assertIn(" src=quiet ", self.lines[-1])
        self.assertEqual(P.stats["pf_net_gate_ownq_priced"], 1)

    def test_a_busy_flag_is_priced_as_before(self):
        self.books(115, 90); self.assertEqual(self.k(quiet=False), self.fit(300)); self.assertIn(" q=0 rate_mbps=300 src=own ", self.lines[-1])

    def test_off_the_books_rate_is_never_read(self):
        S.NET_TWIN_OWN_ON = False
        self.books(115, 90); self.assertEqual(self.k(), self.fit(540)); self.assertIn(" src=quiet ", self.lines[-1]); self.assertEqual(P.stats["pf_net_gate_ownq_priced"], 0)

    def test_the_workers_book_carries_its_own_rate_only_with_the_switch(self):
        reads = list(S._now_reads); self.addCleanup(lambda: (S._now_reads.clear(), S._now_reads.extend(reads)))
        S._now_reads.clear(); now = time.time(); S._now_reads.extend([(now - 2, 16 * MB, 0.2), (now - 1, 16 * MB, 0.4)])
        for on in (True, False):
            S.NET_TWIN_OWN_ON = on; F.clear_books(); P._net["chunk"] = 16 * MB
            P._net_fit_book(); NF.forget_names()
            b = NF.read_books(S.DIR, S.KEY, time.time(), since=0)
            self.assertEqual(len(b), 1); self.assertEqual("own_fast" in b[0], on)
            if on:
                self.assertAlmostEqual(b[0]["own_fast"][0], 16 * MB / 0.2, delta=1.0)

    def test_the_gate_on_the_worker_itself_reads_its_own_reads(self):
        reads = list(S._now_reads); self.addCleanup(lambda: (S._now_reads.clear(), S._now_reads.extend(reads)))
        S._now_reads.clear(); now = time.time(); S._now_reads.extend([(now - 2, 16e6, 0.2), (now - 1, 16e6, 0.4)])
        real = self.saved[8]                                          # NetOn kept the module's own _net_gate_now
        self.assertEqual(real(1, now)[:2], (80e6, "ownq")); S.NET_TWIN_OWN_ON = False; self.assertEqual(real(1, now)[:2], (540e6, "quiet"))


# ============================================================================================ the safety property, the docs
class TheSafetyProperty(unittest.TestCase):
    with open(os.path.join(HOOK, "rlkv_sched_rule.py")) as _fh:
        SRC = _fh.read()

    def test_it_acts_only_behind_its_switch_and_never_waits(self):
        for name in ("own_fastest", "own_fresh"):
            i = self.SRC.index(f"def {name}("); body = self.SRC[i:self.SRC.index("\ndef ", i + 5)]
            for word in ("sleep(", "open(", "subprocess", "threading"):
                self.assertNotIn(word, body, name)
        self.assertIn("NET_TWIN_OWN_ON = NET_TWIN_OWN and NET_TWIN_ON and RATE_NOW", self.SRC)
        for call, guard in (('rec["own_fast"] = own_fastest()', "if NET_TWIN_OWN_ON:"), ('rates["own_fast"] = rec.get("own_fast")', "if NET_TWIN_OWN_ON:"),
                            ('own = own_fresh(rates.get("own_fast"), time.time())', "if NET_TWIN_OWN_ON and quiet and h_s:")):
            self.assertEqual(self.SRC.count(call), 1, call)
            j = self.SRC.index(call); self.assertIn(guard, self.SRC[max(0, j - 200):j], call)

    def test_the_reads_it_ranks_are_the_remote_tiers(self):
        """Every entry of _now_reads is a read of the disk slot, which under the network tier is the remote backend's (and a preload's
        remote chunk, handed over by rlkv_prefetch._note_rule): nothing of the CPU tier is in it."""
        self.assertEqual(self.SRC.count("_now_reads.append("), 1)
        i = self.SRC.index("note_drive_read(n, dt, sample=False)"); self.assertIn('if tier == "S":', self.SRC[i - 120:i])

    def test_the_variables_are_named_in_the_docs_and_stamped_on_a_banked_arm(self):
        for path in (("lmcache_hook", "README.md"), ("config", "README.md"), ("tools", "run", "provenance.py")):
            with open(os.path.join(REPO, *path)) as fh:
                t = fh.read()
            for v in ("RLKV_SCHED_NET_TWIN_OWN", "RLKV_SCHED_NET_TWIN_OWN_WINDOW_S"):
                self.assertIn(v, t, path)
        with open(os.path.join(REPO, "tools", "run", "provenance.py")) as fh:
            t = fh.read()
        self.assertIn('"RLKV_SCHED_NET_TWIN_OWN"', t); self.assertIn('"RLKV_SCHED_NET_TWIN_OWN_WINDOW_S"', t)


# ============================================================================================ the install and the banners
@unittest.skipUnless(HAVE_LM, "no lmcache venv")
class TheInstallAndTheBanners(unittest.TestCase):
    def run_it(self, env):
        r = TW._run_lm(SG.INSTALL, env)
        self.assertEqual(r.returncode, 0, r.stderr[-1200:])
        return r.stdout + r.stderr

    ARM = dict(H.TWIN, RLKV_SCHED_RATE_NOW="1", RLKV_SCHED_DEVQ_RS_MBPS="540", RLKV_PREFETCH_NET="1")

    def test_unset_no_banner_and_no_counter_names_it(self):
        text = self.run_it(self.ARM)
        for word in ("OWN RATE", "net_own", "ownq"):
            self.assertNotIn(word, text)

    def test_set_it_announces_itself_once_and_the_twins_banner_is_what_it_was(self):
        old = [l for l in self.run_it(self.ARM).splitlines() if "SCHED NET TWIN" in l]
        text = self.run_it(dict(self.ARM, RLKV_SCHED_NET_TWIN_OWN="1"))
        self.assertEqual(text.count("RLKV: SCHED NET TWIN AND OWN RATE ACTIVE window_s=30 min_reads=2 quiet_mbps=540 -- while the busy flag reads quiet"), 1)
        self.assertNotIn("OWN RATE NOT ACTIVE", text)
        self.assertEqual([l for l in text.splitlines() if "SCHED NET TWIN " in l and "OWN RATE" not in l], old)

    def test_without_the_twin_or_the_current_rate_it_says_not_active(self):
        for gone in ("RLKV_SCHED_NET_TWIN", "RLKV_SCHED_RATE_NOW"):
            text = self.run_it({k: v for k, v in dict(self.ARM, RLKV_SCHED_NET_TWIN_OWN="1").items() if k != gone})
            self.assertIn("RLKV: SCHED NET TWIN AND OWN RATE NOT ACTIVE -- RLKV_SCHED_NET_TWIN_OWN=1 needs", text, gone); self.assertNotIn("OWN RATE ACTIVE", text, gone)


if __name__ == "__main__":
    unittest.main()
