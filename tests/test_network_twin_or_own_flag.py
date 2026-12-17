"""12-17, THE PATH IS BUSY WHEN EITHER SAYS SO -- RLKV_SCHED_NET_TWIN_OR_SELF=1 (docs/notes/network_twin_or_own_flag_2026-12-17.md), arms
sb and eb. With the CPU busy the twin reads the link free; the arms that used it then priced the path as quiet and lost 2 s to the same
decisions on the host's own loads.

Pinned here, and why:
  * INERT WHEN UNSET, and NOT ACTIVE without the twin, without the current rate, or beside the own rate's switch (two prices for one case);
  * DECISION 1: two slow own reads turn the path busy although the twin reads quiet -- the published rate AND the measured wait are the
    price (the 50 ms of a quiet path was half of the loss); one fast read clears it; a busy twin is busy whatever the own reads say;
  * the probe, the way a busy own flag clears, is sent while the twin reads quiet and withheld while it reads busy;
  * DECISION 2: the gate's flag is the same one; its rate is the worker's own fresh one, then the twin's left bandwidth;
  * THE ARMS differ from s and e in the one switch; the preflight, the launcher, the effect gate and the reader know them.
Nothing here starts an engine or touches a GPU."""
import io
import json
import os
import re
import subprocess
import sys
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "lmcache_hook")); sys.path.insert(0, os.path.join(REPO, "tests")); sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401
import analyze_network_preload as R  # noqa: E402
import test_network_preload_experiment as PE  # noqa: E402
import test_network_preload_hook as H  # noqa: E402
import test_network_twin_and_own_rate as OW  # noqa: E402
import test_network_twin_and_own_rate_experiment as OE  # noqa: E402

S, P, MB = OW.S, OW.P, OW.MB
KEYS = ("samples", "slow", "flips", "own_busy", "probes")
NOTE = os.path.join(REPO, "docs", "notes", "network_twin_or_own_flag_2026-12-17.md")
SWITCH = "RLKV_SCHED_NET_TWIN_OR_SELF=1"
EB = dict(OW.BASE, RLKV_PREFETCH_NET_TWIN_GATE="fit", RLKV_PREFETCH_NET_FIT_TAIL="1")


class TheSwitch(unittest.TestCase):
    def on(self, env):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "RLKV_"))}; e.update(env)
        r = subprocess.run([sys.executable, "-c", "import sys, json; sys.path.insert(0, %r)\nimport rlkv_sched_rule as S, rlkv_prefetch as P\n"
                            "print(json.dumps([S.NET_EITHER_ON, list(S.stats), list(P.stats)]))" % os.path.join(REPO, "lmcache_hook")],
                           capture_output=True, text=True, env=e, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        return json.loads(r.stdout)

    def test_unset_nothing_is_added_and_set_only_its_five_counters_are(self):
        off, on = self.on(EB), self.on(dict(EB, RLKV_SCHED_NET_TWIN_OR_SELF="1"))
        self.assertEqual((off[0], on[0]), (False, True))
        self.assertEqual([k for k in on[1] if k not in off[1]], ["sched_net_either_" + k for k in KEYS]); self.assertEqual(on[2], off[2])

    def test_it_acts_only_with_the_twin_and_the_current_rate_and_never_beside_the_own_rate(self):
        for bad in ({"RLKV_SCHED_NET_TWIN": ""}, {"RLKV_SCHED_RATE_NOW": "0"}, {"RLKV_SCHED_NET_TWIN_OWN": "1"}):
            self.assertFalse(self.on(dict(EB, RLKV_SCHED_NET_TWIN_OR_SELF="1", **bad))[0], bad)


class EitherLive(OW.OwnLive):
    ON = False                               # the own rate's switch stays off

    def setUp(self):
        super().setUp()
        saved = (S.NET_EITHER_ON, dict(S._own_flag), dict(S._rates_last), dict(S._rates_ts), S.PROBE_S, dict(S._probe))
        self.addCleanup(self.back, saved)
        S.NET_EITHER_ON = True; S._own_flag.clear(); S._own_flag.update({"quiet": True, "busy_since": None})
        for k in KEYS:
            S.stats["sched_net_either_" + k] = 0

    def back(self, saved):
        S.NET_EITHER_ON, S.PROBE_S = saved[0], saved[4]
        for d, v in ((S._own_flag, saved[1]), (S._rates_last, saved[2]), (S._rates_ts, saved[3]), (S._probe, saved[5])):
            d.clear(); d.update(v)
        for k in KEYS:
            S.stats.pop("sched_net_either_" + k, None)

    def sample(self, mbps, ago=1.0):
        """The worker's newest remote read, as note_drive_read leaves it."""
        S._rates_last["S"] = mbps * 1e6; S._rates_ts["S"] = time.time() - ago

    def count(self):
        return tuple(S.stats["sched_net_either_" + k] for k in KEYS)


for _n in [n for n in dir(OW.OwnLive) if n.startswith("test_")]:
    setattr(EitherLive, _n, None)


class TheDecision(EitherLive):
    def slow(self):
        self.sample(40, ago=2.0); self.line("rlkv000901"); self.sample(41, ago=1.0)

    def test_two_slow_reads_make_the_path_busy_although_the_twin_reads_quiet(self):
        self.quiet(); self.sample(40, ago=2.0)
        first = self.line("rlkv000901")
        self.assertIn(" devq=1 twin=0 self=0 ", first); self.assertIn(" class=all ", first); self.assertIn(" rS_mbps=540 ", first)
        self.sample(41, ago=1.0); line = self.line("rlkv000902")
        self.assertIn(" devq=0 twin=0 self=1 ", line); self.assertIn(" rS_mbps=60 ", line, "the published rate, not the quiet path's")
        self.assertNotIn(" class=all ", line); self.assertEqual(self.count()[:4], (2, 2, 1, 1)); self.assertTrue(S._devq["quiet"], "the twin's own flag is left alone")

    def test_the_wait_is_the_measured_one_not_the_quiet_paths(self):
        gate = S._gate_wait_s; self.addCleanup(lambda: setattr(S, "_gate_wait_s", gate)); S._gate_wait_s = lambda: 2.4
        self.quiet(); self.slow(); line = self.line("rlkv000902"); self.assertIn(" waitS_ms=2400 ", line)
        self.sample(500, ago=0.0); self.assertIn(" waitS_ms=50 ", self.line("rlkv000903"))

    def test_one_fast_read_clears_it(self):
        self.quiet(); self.slow(); self.line("rlkv000902"); self.sample(300, ago=0.0)
        line = self.line("rlkv000903"); self.assertIn(" devq=1 twin=0 self=0 ", line); self.assertIn(" class=all ", line)

    def test_a_busy_twin_is_busy_whatever_the_own_reads_say(self):
        self.write(time.time(), 0.96); S._twin_apply(); self.sample(500, ago=1.0)
        line = self.line("rlkv000904"); self.assertIn(" devq=0 twin=1 self=0 ", line); self.assertEqual(self.count()[3], 0, "own_busy counts only what the twin missed")

    def test_the_probe_goes_out_while_only_the_own_flag_is_busy_and_not_into_a_link_the_twin_shows_busy(self):
        saved = S.DEVQ_NOPROBE; self.addCleanup(lambda: setattr(S, "DEVQ_NOPROBE", saved)); S.DEVQ_NOPROBE = True
        S.PROBE_S = 15.0; S._probe["last"] = 0.0
        self.quiet(); S._own_flag["quiet"] = False; self.sample(40, ago=20.0)
        self.assertIn(" class=probe ", self.line("rlkv000905")); self.assertEqual(self.count()[4], 1)
        S._probe["last"] = 0.0; self.write(time.time(), 0.96); S._twin_apply()
        self.assertNotIn(" class=probe ", self.line("rlkv000906"))

    def test_off_the_line_and_the_choice_are_what_they_were(self):
        S.NET_EITHER_ON = False; self.quiet(); self.slow(); line = self.line("rlkv000907")
        self.assertNotIn(" self=", line); self.assertIn(" class=all ", line); self.assertEqual(self.count(), (0, 0, 0, 0, 0))

    def test_a_preloads_read_is_a_sample_with_its_own_rate(self):
        self.sample(500, ago=5.0); S.note_drive_read(16 * MB, 16 * MB / 50e6); self.assertAlmostEqual(S._rates_last["S"], 50e6, delta=1)

    def test_decision_2s_flag_is_the_same_one(self):
        self.quiet(); self.assertTrue(P.net_gate_flag()[0]); S._own_flag["quiet"] = False
        self.assertFalse(P.net_gate_flag()[0]); S.NET_EITHER_ON = False; self.assertTrue(P.net_gate_flag()[0])

    def test_a_broken_sample_never_breaks_a_decision(self):
        self.assertTrue(S.either_apply({"s_ts": "x", "r_s_last_bps": "y"}))


class TheGatesRate(unittest.TestCase):
    def rate(self, q, rec=None, own=26e6, age=5.0, last=26e6):
        return P.net_either_gate_rate(q, rec, own, 1000.0 - age, last, 1000.0, 540e6, 2, 0.5, 60.0, S.twin_rate, S.twin_busy)

    def test_the_own_fresh_rate_first_then_the_twins_left_bandwidth_then_the_own_flag(self):
        self.assertEqual(self.rate(1), (26e6, "own")); self.assertEqual(self.rate(0, H.rec(0.96, 400e6)), (26e6, "own"))
        self.assertEqual(self.rate(0, H.rec(0.96, 400e6), own=300e6, age=120.0), (25e6, "left"))
        self.assertEqual(self.rate(1, H.rec(0.02), age=120.0), (540e6, "quiet")); self.assertEqual(self.rate(0, H.rec(0.02), age=120.0), (26e6, "held"))


class TheArms(unittest.TestCase):
    def test_each_is_the_arm_it_extends_plus_the_one_switch(self):
        e = PE.TheRunnersArms("test_the_control_is_stage_twos_arm_t_word_for_word").envs(kinds=OE.OLDER + OE.MINE + ("SB", "EB"))
        e = {k: {x.replace(f"lm_zzv{k}_s16b4", "lm_zzv_s16b4") for x in v} for k, v in e.items()}
        for a, b in (("S", "SB"), ("E", "EB")):
            self.assertEqual((e[b] - e[a], e[a] - e[b]), ({SWITCH}, set()))
        self.assertEqual([k for k in OE.OLDER + OE.MINE if any("NET_TWIN_OR_SELF" in x for x in e[k])], [])

    @unittest.skipUnless(OE.HAVE_LM, "no lmcache venv")
    def test_the_real_preflight_passes_and_fails_an_arm_without_its_switch(self):
        t = PE.read(OE.RUNNER); body = t[t.index("KV_HOST=10.78.0.2"):t.index("arm_env()")]
        defs = "\n".join(ln for ln in body.splitlines() if (re.match(r"^[A-Z_]+=", ln) and "$(" not in ln) or ln.startswith("twin_file()"))
        fns = t[t.index("arm_env()"):t.index("PRE_OK=1\nfor K in T U V B C D K N A; do")]
        mine = t[t.index('\nEITHER_KINDS="SB EB"\n'):t.index('[ "$PRE_OK" = 1 ] || { say "ABORT: the treatment preflight FAILED for the arms of the two busy flags')]
        go = lambda f: OE.bash('say() { echo "SAY $*"; }\n' + defs + "\n" + f + "\nPRE_OK=1\n" + mine + '\necho "PRE_OK=$PRE_OK"\n', cwd=REPO, timeout=900).stdout  # noqa: E731
        said = go(fns); self.assertIn("PRE_OK=1", said, said[-2500:]); self.assertNotIn("differ in", said)
        a = 'EB) echo "$(arm_env E "$2") $EITHER_ENV"'; self.assertEqual(fns.count(a), 1)
        said = go(fns.replace(a, 'EB) echo "$(arm_env E "$2")"')); self.assertIn("PRE_OK=0", said); self.assertIn("E and EB differ in ''", said)

    def test_the_drive_runner_runs_the_session_in_the_order_named(self):
        L = OE.TheLists("test_a_session_runs_the_cells_it_names_in_their_order_and_backwards_when_reversed")
        said = L.stage4_list({"RLKV_T282_ARMS": "eb l sb w n a"}, kinds='OWN_KINDS="SO EO"\nEITHER_KINDS="SB EB"\n')
        self.assertIn("LIST=" + " ".join(f"lm_zxv{k}_s16b4|{k.upper()}" for k in "eb l sb w n a".split()) + "\n", said)
        t = PE.read(OE.RUNNER); self.assertLess(t.index('\nEITHER_KINDS="SB EB"\n'), t.index('\nif [ "$MODE" = pilot ]; then\n  NREQ='), "in the part the drive runner loads")
        self.assertIn('case "$2" in SB|EB) ctl exists', PE.read(OE.DRIVE_RUNNER))

    def test_the_launcher_asks_for_its_registration_and_the_tree_has_it(self):
        t = PE.read(OE.DRIVE_LAUNCHER); i = t.index("EITHER_NOTE="); seg = t[i:t.index('case " ${RLKV_T282_ARMS:-} " in *" z "*|*" j "*)', i)]
        go = lambda seg, arms: OE.bash('stop() { echo "STOP $1"; exit 1; }\nLIB=experiments/network_tier/run_network_preload.sh\nSESSIONS_STR="zz9 forward"\n' + seg + "echo PASSED\n", cwd=REPO, env={"RLKV_T282_ARMS": arms}).stdout  # noqa: E731
        self.assertEqual(go(seg, "eb l sb w n a"), "PASSED\n"); self.assertEqual(go(seg, "so eo"), "PASSED\n")
        gone = seg.replace("network_twin_or_own_flag_2026-12-17.md", "no_such_note.md")
        self.assertIn("does not read 'Status: BINDING'", go(gone, "eb")); self.assertEqual(go(gone, "so eo"), "PASSED\n")


class TheEffectGate(OE.TheEffectGate):
    ARM = "lm_zxveb_s16b4"
    BANNER = "RLKV: SCHED NET TWIN OR OWN FLAG ACTIVE k=2 -- x\n"

    def line(self, **kw):
        base = dict(samples=900, slow=500, flips=20, own_busy=150, probes=9); base.update(kw)
        return "RLKV-SCHED " + " ".join(f"sched_net_either_{k}={v}" for k, v in base.items()) + "\n"

    def said(self, text, **kw):
        keep = OE.TheEffectGate.judge
        cwd_lines = []
        judge = self.eg._judge
        self.eg._judge = lambda *a, **k: (lambda r: (cwd_lines.extend(r[1]), r)[1])(judge(*a, **k))
        try:
            keep(self, text, **kw)
        finally:
            self.eg._judge = judge
        return [x for x in cwd_lines if "busy flag" in x and ("two busy flags" in x or "beside the twin" in x)]

    def test_used_passes_never_used_fails_only_at_the_end_of_a_cpu_busy_run(self):
        ok = self.said(self.base() + self.BANNER + self.line(), schedule=OE.CPU)
        self.assertEqual(len(ok), 2, ok); self.assertFalse([x for x in ok if "FAIL" in x], ok)
        idle = self.base() + self.BANNER + self.line(own_busy=0)
        self.assertFalse([x for x in self.said(idle, schedule=OE.CPU) if "FAIL" in x])
        self.assertTrue([x for x in self.said(idle + self.END, n=2000, schedule=OE.CPU) if "FAIL" in x])
        self.assertFalse([x for x in self.said(idle + self.END, n=2000, schedule=OE.LINK) if "FAIL" in x])
        self.assertTrue([x for x in self.said(self.base() + "RLKV: SCHED NET TWIN OR OWN FLAG NOT ACTIVE -- x\n") if "FAIL" in x])
        self.assertEqual(self.said(self.base()), [])


for _n in [n for n in dir(OE.TheEffectGate) if n.startswith("test_") and n not in TheEffectGate.__dict__]:
    setattr(TheEffectGate, _n, None)


class TheReader(unittest.TestCase):
    def test_eb_minus_each_other_arm_and_nothing_without_eb(self):
        ttft = {"eb": 10.0, "l": 12.0, "sb": 13.0}
        saved = (R.S1.ttft_by_index, R.A.schedule_of, R.own_table); self.addCleanup(lambda: (setattr(R.S1, "ttft_by_index", saved[0]), setattr(R.A, "schedule_of", saved[1]), setattr(R, "own_table", saved[2])))
        R.own_table = lambda arm, root=None: None; R.A.schedule_of = lambda arm, root=None: (list("qtqcqxqcqx"), 200, "")
        run = set(ttft)
        kind = lambda arm: re.search(r"v([a-z]+)_s16b4", arm).group(1)  # noqa: E731
        R.S1.ttft_by_index = lambda arm, root=None: {i: ttft[kind(arm)] + (i % 7) * 0.1 for i in range(2000)} if kind(arm) in run else {}
        out = io.StringIO(); r = R.either_report(["lm_zz1"], out=lambda s: out.write(s + "\n"), n=50)
        self.assertAlmostEqual(r["readings"]["whole"]["readings"]["eb_l"]["d"][0], -2.0); self.assertEqual(r["readings"]["whole"]["readings"]["eb_sb"]["verdict"], "HELPS")
        self.assertNotIn("eb_w", r["readings"]["whole"]["readings"]); self.assertIn("eb - l", out.getvalue())
        run.discard("eb"); self.assertIsNone(R.either_report(["lm_zz1"], out=lambda s: None, n=50))


class TheDocuments(unittest.TestCase):
    def test_the_registration_names_the_switch_the_order_and_what_fails(self):
        t = " ".join(PE.read(NOTE).split())
        for s in ("Status: BINDING", SWITCH, "eb l sb w n a", "**fails if** eb - l is not below -2 SE", "one session in one order", "chosen after lm_wg1 was read"):
            self.assertIn(s, t)
        self.assertIn("RLKV_SCHED_NET_TWIN_OR_SELF", PE.read(os.path.join(REPO, "tools", "run", "provenance.py")))
        self.assertIn("SCHED NET TWIN OR OWN FLAG ACTIVE", PE.read(os.path.join(REPO, "tools", "run", "rebuild_provenance.py")))


if __name__ == "__main__":
    unittest.main()
