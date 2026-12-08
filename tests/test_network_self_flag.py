"""T281 (12-08), arm b: the network tier's busy flag from the rule's OWN remote reads -- RLKV_SCHED_NET_SELF_FLAG in
lmcache_hook/rlkv_sched_rule.py ("the smarter blind rule", the hardest fair baseline against the twin).

Pinned here, and why:
  * the STREAK: busy only after K new samples in a row below FRAC of the quiet path's rate; one sample at or above it ends the
    streak and reads quiet at once; a sample is new only when its time changed (the scheduler reads the same record many times);
  * in a DECISION: while its flag reads quiet a remote hit is priced at the quiet rate and loaded (stage 2's blind arm did that for
    ever); after K slow samples the same hit is priced as measured and recomputed; a fast sample brings the quiet pricing back;
  * the PROBE is the way back: with the flag busy and the last sample older than the probe period, a hit the rule would decline
    loads one remote chunk -- and RLKV_SCHED_DEVQ_NOPROBE does not withhold it in this mode (it still does for every other flag);
  * no port counter and no twin is read, and no sampler thread is started;
  * INERT WHEN UNSET: the stats line's keys and the banners are those of the arm without the switch;
  * EXCLUSIVE with the twin: both set, the twin is the flag's source and this switch says NOT ACTIVE; without the network tier or
    DEVQ it says NOT ACTIVE;
  * the effect gate, keyed on the banner."""
import json
import os
import sys
import time
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "lmcache_hook")); sys.path.insert(0, os.path.join(REPO, "tests")); sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401
import test_network_twin_rule as TW  # noqa: E402

S = TW.S
Q = 540e6
SELF_KEYS = ("sched_net_self_samples", "sched_net_self_slow", "sched_net_self_streaks", "sched_net_self_flips", "sched_net_self_probes",
             "sched_net_self_last_mbps")


def st(quiet=True):
    return {"quiet": quiet, "run": 0, "lat_ms": None, "util": None, "busy_since": None}


class TheStreak(unittest.TestCase):
    def step(self, s, ts, mbps, k=2, frac=0.5):
        return S.self_step(s, ts, mbps * 1e6, Q, frac, k)

    def test_busy_only_after_k_slow_samples_in_a_row(self):
        s = st()
        self.assertEqual(self.step(s, 1.0, 90), "slow"); self.assertTrue(s["quiet"], "one slow read is not a busy path")
        self.assertEqual(s["self_run"], 1)
        self.assertEqual(self.step(s, 2.0, 60), "slow"); self.assertFalse(s["quiet"]); self.assertEqual(s["busy_since"], 2.0)
        self.assertEqual(self.step(s, 3.0, 45), "slow"); self.assertFalse(s["quiet"]); self.assertEqual(s["busy_since"], 2.0)

    def test_a_fast_sample_between_two_slow_ones_ends_the_streak(self):
        s = st()
        self.step(s, 1.0, 90); self.assertEqual(self.step(s, 2.0, 500), "fast"); self.assertEqual(s["self_run"], 0)
        self.step(s, 3.0, 90); self.assertTrue(s["quiet"], "the streak started again from one")

    def test_one_sample_at_or_above_the_bar_reads_quiet_at_once(self):
        s = st(False)
        self.assertEqual(self.step(s, 1.0, 270), "fast"); self.assertTrue(s["quiet"])          # exactly at the bar: 0.5 x 540
        s = st(False)
        self.assertEqual(self.step(s, 1.0, 269), "slow"); self.assertFalse(s["quiet"])

    def test_the_same_sample_read_again_is_not_a_new_one(self):
        s = st()
        self.step(s, 1.0, 90)
        for _ in range(5):
            self.assertIsNone(self.step(s, 1.0, 90))
        self.assertTrue(s["quiet"]); self.assertEqual(s["self_run"], 1)

    def test_nothing_to_judge_is_no_sample(self):
        s = st()
        self.assertIsNone(S.self_step(s, None, 90e6, Q)); self.assertIsNone(S.self_step(s, 1.0, None, Q)); self.assertIsNone(S.self_step(s, 1.0, 90e6, 0))
        self.assertNotIn("self_run", s)

    def test_k_and_the_fraction_are_settings(self):
        s = st()
        self.step(s, 1.0, 90, k=1); self.assertFalse(s["quiet"])
        s = st()
        for i in range(3):
            self.step(s, float(i), 90, k=4)
        self.assertTrue(s["quiet"]); self.step(s, 9.0, 90, k=4); self.assertFalse(s["quiet"])
        s = st(False)
        self.assertEqual(self.step(s, 1.0, 200, frac=0.3), "fast")

    def test_the_defaults_come_from_constants_the_rule_already_has(self):
        self.assertFalse(S.NET_SELF); self.assertFalse(S.NET_SELF_ON)
        self.assertEqual(S.NET_SELF_K, S.NOW_MIN); self.assertEqual(S.NET_SELF_K, 2)
        self.assertEqual(S.NET_SELF_FRAC, 0.5); self.assertEqual(S.NET_SELF_FRAC, S.NET_UTIL); self.assertEqual(S.NET_SELF_FRAC, S.NET_TWIN_UTIL)


class InADecision(TW.Live):
    """The twin tests' fixture (the module's state saved and restored), switched to the self flag: no twin, no port."""
    NAMES = TW.Live.NAMES + ("NET_SELF", "NET_SELF_ON", "NET_SELF_K", "NET_SELF_FRAC", "DEVQ_RS_MBPS", "DEVQ_WS_MS", "_emit")
    DICTS = TW.Live.DICTS + ("_probe", "_rates_last")

    def setUp(self):
        super().setUp()
        self.twin(False)
        S.NET_SELF = S.NET_SELF_ON = True; S.NET_SELF_K, S.NET_SELF_FRAC = 2, 0.5
        S.NET_DEV = ""; S.DEVQ_DEV = "self:remote"; S.DEVQ_RS_MBPS = 540.0; S.DEVQ_WS_MS = 50.0; S.DEVQ_NOPROBE = True
        S.net_bytes = lambda *a, **k: self.fail("a port counter was read under the self flag")
        S._devq.update({"quiet": True, "started": False})
        S._devq.pop("self_ts", None); S._devq.pop("self_run", None)
        for k in SELF_KEYS:
            S.stats[k] = 0
        self.n = 0; self.said = []
        S._emit = self.said.append

    def go(self, last_mbps, age=1.0, ts=None):
        """One decision on a hit of 13 remote chunks; the worker's newest remote read ran at last_mbps, `age` seconds ago (or at ts)."""
        self.n += 1; lid = "rlkv%06d" % self.n
        S._rates.update({"S": last_mbps * 1e6, "bytes_per_chunk": 18.4e6})
        S._rates_ts["S"] = (time.time() - age) if ts is None else ts; S._rates_last["S"] = last_mbps * 1e6
        self.two_ranks(lid, (3328, 0, 13), (3328, 0, 13))
        S._stash["adapter"] = types.SimpleNamespace(config=types.SimpleNamespace(min_retrieve_tokens=0))
        S._stash["num_computed"] = 0; S._stash["arrival"] = None
        client = types.SimpleNamespace(reqs_status={}, lookup=lambda token_ids, lookup_id, request_configs=None: 3328)
        del self.said[:]
        S._decide_at_lookup(client, client.lookup, list(range(3435)), lid)
        line = [l for l in self.said if l.startswith("RLKV-DEC ")][0]
        return line.split(" class=")[1].split()[0], int(line.split(" rS_mbps=")[1].split()[0]), int(line.split(" devq=")[1].split()[0])

    def test_quiet_it_prices_the_quiet_rate_and_loads_then_two_slow_loads_turn_it_busy_and_it_recomputes(self):
        self.assertEqual(self.go(520), ("all", 540, 1))
        self.assertEqual(self.go(60), ("all", 540, 1), "one slow read is not trusted yet: stage 2's blind arm stayed here for ever")
        self.assertEqual(self.go(45), ("recompute", 45, 0), "the second in a row: priced as measured")
        self.assertIn("RLKV-DEVQ dev=self:remote lat_ms=- util=0.08 quiet=0 src=self last_mbps=45 run=2", self.said)
        self.assertEqual((S.stats["sched_net_self_samples"], S.stats["sched_net_self_slow"], S.stats["sched_net_self_streaks"], S.stats["sched_net_self_flips"]), (3, 2, 1, 1))
        self.assertEqual(S.stats["sched_devq_transitions"] - self.saved_d["stats"]["sched_devq_transitions"], 1)
        self.assertEqual(S.stats["sched_net_self_last_mbps"], 45)

    def test_busy_it_holds_on_the_same_sample_and_one_fast_sample_clears_it(self):
        self.go(60); self.go(45)
        ts = time.time() - 2
        for _ in range(3):                                               # no new read between these decisions
            self.assertEqual(self.go(45, ts=ts)[0::2], ("recompute", 0))
        self.assertEqual(S.stats["sched_net_self_samples"], 3, "the same record read three times is one sample")
        self.assertEqual(self.go(480), ("all", 540, 1))
        self.assertIn("RLKV-DEVQ dev=self:remote lat_ms=- util=0.89 quiet=1 src=self last_mbps=480 run=0", self.said)
        self.assertEqual(S.stats["sched_net_self_flips"], 2)

    def test_the_probe_is_sent_on_a_busy_flag_although_noprobe_is_set(self):
        S.PROBE_S = 15.0; S._probe["last"] = 0.0
        self.go(60); self.go(45)
        self.assertFalse(S._devq["quiet"])
        held0 = S.stats["sched_probe_devq_held"]
        self.go(45, age=20.0)                                            # the last sample is 20 s old: a probe is due
        self.assertTrue(any(" class=probe " in l for l in self.said), self.said)
        self.assertEqual((S.stats["sched_net_self_probes"], S.stats["sched_probe_devq_held"] - held0), (1, 0))
        self.go(45, age=20.0)                                            # none again inside the period
        self.assertFalse(any(" class=probe " in l for l in self.said))
        self.assertEqual(self.go(500, age=0.5)[0::2], ("all", 1), "the probe's read came back fast: quiet again, the hit is loaded")

    def test_without_the_self_flag_the_same_busy_flag_withholds_the_probe(self):
        S.NET_SELF_ON = False; S.DEVQ_DEV = "net:kvnet0"; S.PROBE_S = 15.0; S._probe["last"] = 0.0
        S._devq["quiet"] = False; S._devq["started"] = True
        held0 = S.stats["sched_probe_devq_held"]
        self.go(45, age=20.0)
        self.assertFalse(any(" class=probe " in l for l in self.said))
        self.assertEqual(S.stats["sched_probe_devq_held"] - held0, 1)

    def test_no_sampler_thread_and_no_counter(self):
        import threading
        before = {t.name for t in threading.enumerate()}
        S._devq["started"] = False; S._devq_start()
        self.assertTrue(S._devq["started"]); self.assertEqual({t.name for t in threading.enumerate()} - before, set())
        S._devq_sample_once(time.time())                                 # (net_bytes fails the test if it is read)

    def test_a_broken_record_never_breaks_a_decision(self):
        self.assertIsNone(S.self_apply({"s_ts": "x", "r_s_last_bps": "y"}))
        self.assertIsNone(S.self_apply({}))


INSTALL = r'''
import json, os, sys, logging
logging.disable(logging.CRITICAL)
import rlkv_sched_rule as S
ok = S.install_sched_rule()
print(S.stats_line())
print(json.dumps({"installed": ok, "self": S.NET_SELF, "on": S.NET_SELF_ON, "twin_on": S.NET_TWIN_ON, "devq_dev": S.DEVQ_DEV, "k": S.NET_SELF_K,
                  "frac": S.NET_SELF_FRAC, "keys": list(S.stats)}))
'''


@unittest.skipUnless(TW.HAVE_LM, "needs .venv_lmcache")
class TheInstall(unittest.TestCase):
    BASE = {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_KEY": "t", "RLKV_SCHED_STATS_PERIOD_S": "0", "RLKV_SCHED_NET_TIER": "1", "RLKV_SCHED_DEVQ": "1",
            "RLKV_SCHED_DEVQ_RS_MBPS": "540", "RLKV_SCHED_PROBE_S": "15", "RLKV_SCHED_DEVQ_NOPROBE": "1"}

    def run_it(self, env):
        r = TW._run_lm(INSTALL, env)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout.strip().split("\n")[-1]), r.stdout + r.stderr

    def test_unset_the_arm_is_exactly_the_arm_without_it(self):
        d, text = self.run_it(dict(self.BASE, RLKV_SCHED_NET_DEV="ndgpu0"))
        self.assertFalse(d["self"] or d["on"]); self.assertEqual(d["devq_dev"], "net:ndgpu0")
        self.assertNotIn("SELF FLAG", text); self.assertNotIn("sched_net_self", text)
        d2, text2 = self.run_it(dict(self.BASE, RLKV_SCHED_NET_DEV="ndgpu0", RLKV_SCHED_NET_SELF_FLAG="1"))
        self.assertEqual([k for k in d2["keys"] if "net_self" not in k], d["keys"], "the counters before it keep their order")
        self.assertEqual(tuple(k for k in d2["keys"] if "net_self" in k), SELF_KEYS)

    def test_set_it_announces_itself_once_and_reads_no_port(self):
        d, text = self.run_it(dict(self.BASE, RLKV_SCHED_NET_SELF_FLAG="1"))
        self.assertTrue(d["on"]); self.assertEqual((d["devq_dev"], d["k"], d["frac"]), ("self:remote", 2, 0.5))
        self.assertEqual(text.count("RLKV: SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=540 probe_s=15 -- "), 1)
        self.assertIn("below 270 MB/s a worker", text); self.assertIn("a due probe is NOT withheld", text)
        self.assertIn("busy flag the rule's own remote reads (RLKV_SCHED_NET_SELF_FLAG)", text)
        self.assertNotIn("busy flag /sys/class/net/", text); self.assertNotIn("NOT ACTIVE --", text.replace("SELF FLAG ACTIVE", ""))
        d, text = self.run_it(dict(self.BASE, RLKV_SCHED_NET_SELF_FLAG="1", RLKV_SCHED_NET_SELF_K="3", RLKV_SCHED_NET_SELF_FRAC="0.4", RLKV_SCHED_PROBE_S="0"))
        self.assertIn("SCHED NET SELF FLAG ACTIVE k=3 frac=0.40", text); self.assertIn("WARNING: RLKV_SCHED_PROBE_S is 0, a busy flag can never clear", text)

    def test_beside_the_twin_it_is_refused_and_the_twin_keeps_the_flag(self):
        d, text = self.run_it(dict(self.BASE, RLKV_SCHED_NET_SELF_FLAG="1", RLKV_SCHED_NET_DEV="ndgpu0", RLKV_SCHED_NET_TWIN="/dev/shm/rlkv_twin_zz_test.json"))
        self.assertFalse(d["on"]); self.assertTrue(d["twin_on"]); self.assertEqual(d["devq_dev"], "net:ndgpu0")
        self.assertIn("RLKV: SCHED NET SELF FLAG NOT ACTIVE -- ", text); self.assertIn("refused together with RLKV_SCHED_NET_TWIN", text)
        self.assertIn("SCHED NET TWIN ACTIVE mode=flag", text); self.assertNotIn("SCHED NET SELF FLAG ACTIVE", text)

    def test_without_the_network_tier_or_the_quiet_pricing_it_is_not_active(self):
        for drop in ("RLKV_SCHED_NET_TIER", "RLKV_SCHED_DEVQ"):
            env = dict(self.BASE, RLKV_SCHED_NET_SELF_FLAG="1"); env.pop(drop)
            d, text = self.run_it(env)
            self.assertFalse(d["on"], drop); self.assertIn("SCHED NET SELF FLAG NOT ACTIVE", text); self.assertNotEqual(d["devq_dev"], "self:remote")


class TheEffectGate(unittest.TestCase):
    HEAD = ("RLKV: LMCACHE EVICTION CRASH GUARD ACTIVE\nRLKV: LMCACHE MEASURE MODE ACTIVE (x)\nconfig {'remote_url': 'lm://10.78.0.2:65432', 'local_disk': None}\n"
            "RLKV: SCHED NET TIER ACTIVE -- the remote backend (RemoteBackend) is priced in the disk slot; busy flag the rule's own remote reads (RLKV_SCHED_NET_SELF_FLAG) (x)\n"
            "RLKV: SCHED RULE ACTIVE -- x\nLMCache hit tokens: 3328\n")
    SELF = "RLKV: SCHED NET SELF FLAG ACTIVE k=2 frac=0.50 quiet_mbps=540 probe_s=15 -- x\n"
    END = "[shutdown] API server: shutdown triggered\n"

    def judge(self, text, n=300):
        import effect_gate
        v, lines = effect_gate._judge("lm_zxvb_s16b4", text, n, lmcache=True)
        return v, [l for l in lines if "self flag" in l or "own remote reads" in l]

    def sched(self, **kw):
        base = dict(sched_decisions=280, sched_net_remote_chunks=900, sched_net_reads=400, sched_net_bytes=7000000000, sched_net_self_samples=140,
                    sched_net_self_slow=22, sched_net_self_streaks=6, sched_net_self_flips=10, sched_net_self_probes=7)
        base.update(kw)
        return "RLKV-SCHED " + " ".join(f"{k}={v}" for k, v in base.items()) + "\n"

    def test_a_flag_that_was_fed_passes_and_its_counters_are_shown(self):
        v, lines = self.judge(self.HEAD + self.SELF + self.sched())
        self.assertTrue(any(l.strip().startswith("PASS") and "140 sample(s), 22 slow in 6 streak(s), 10 flip(s), 7 probe(s)" in l for l in lines), lines)
        self.assertTrue(any(l.strip().startswith("PASS") and "the flag's only source" in l for l in lines), lines)
        self.assertTrue(any(l.strip().startswith("NOTE") and "no sampler" in l for l in lines), lines)
        self.assertFalse([l for l in lines if "FAIL" in l], lines)

    def test_a_flag_never_fed_is_a_note_while_the_arm_runs_and_a_fail_at_its_end(self):
        text = self.HEAD + self.SELF + self.sched(sched_net_self_samples=0, sched_net_self_slow=0, sched_net_self_flips=0)
        v, lines = self.judge(text)
        self.assertTrue(any(l.strip().startswith("NOTE") and "no sample yet" in l for l in lines), lines)
        v, lines = self.judge(text + self.END, n=600)
        self.assertTrue(any(l.strip().startswith("FAIL") and "no sample yet" in l for l in lines), lines)

    def test_beside_the_twin_or_not_active_it_fails(self):
        v, lines = self.judge(self.HEAD + self.SELF + "RLKV: SCHED NET TWIN ACTIVE mode=flag file=x -- x\n" + self.sched())
        self.assertTrue(any(l.strip().startswith("FAIL") and "only source" in l for l in lines), lines)
        v, lines = self.judge(self.HEAD + "RLKV: SCHED NET SELF FLAG NOT ACTIVE -- x\n" + self.sched())
        self.assertEqual(v, "FAIL"); self.assertTrue(any("the self flag is NOT ACTIVE" in l for l in lines), lines)

    def test_an_arm_without_the_banner_is_not_asked(self):
        v, lines = self.judge(self.HEAD.replace("the rule's own remote reads (RLKV_SCHED_NET_SELF_FLAG)", "off") + self.sched())
        self.assertEqual(lines, [])


if __name__ == "__main__":
    unittest.main()
