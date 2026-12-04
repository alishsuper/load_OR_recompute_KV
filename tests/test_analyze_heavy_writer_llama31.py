"""tools/analysis/analyze_heavy_writer_llama31.py (11-11): the reader of T241, the heavy decoupled-writer pilot -- the nine predictions written before the run, each
HOLDS / FAILS / not readable from one synthetic session, and the registered outcome line for every case."""
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import analyze_heavy_writer_llama31 as T  # noqa: E402

LOG = """10:00:00 DRIVER START phase_reqs=250 max_gb_per_start=430 rate_mbps=max mode=fixed feed=f dir=d
10:05:00 COTENANT ON at feed 250 (writer pid 1; fixed: max MB/s up to 430 GB)
DONE 430000000000 1 0 ''
{t1} WRITER STOPPED BY ITSELF at feed 431 after 450 s (its cap) -- not restarted in this phase
{t1} COTENANT OFF at feed 431 (fixed: the writer reached its cap)
10:20:00 COTENANT ON at feed 750 (writer pid 2; fixed: max MB/s up to 430 GB)
DONE {gb2} 1 0 ''
10:27:40 WRITER STOPPED BY ITSELF at feed 933 after 460 s (its cap) -- not restarted in this phase
10:27:40 COTENANT OFF at feed 933 (fixed: the writer reached its cap)
10:30:00 DRIVER END
"""
RULE = "RLKV: SCHED RULE ACTIVE\nRLKV: SCHED CURRENT RATE ACTIVE\n"
SERVE = {"n": "config {'min_retrieve_tokens': 8192}\n", "a": "config {'min_retrieve_tokens': 0}\n", "x": RULE,
         "q": RULE + "RLKV: PREFETCH AT ARRIVAL ACTIVE\nstats pf_pinned_bytes=2147483648 pf_promote_bytes=90000000000\n",
         "j": RULE + "RLKV: PREFETCH AT ARRIVAL ACTIVE\nRLKV: PREFETCH LEVERS ACTIVE\nRLKV: PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8\n"
              "RLKV: PREFETCH DRIVE GATE ACTIVE limit_ms=500\nstats pf_pinned_bytes=2147483648 pf_promote_bytes=60000000000 pf_skip_drive=700\n"}
# whole-run means by phase (Q1, W1, Q2, W2) of a session in which every prediction holds
ROOM = {"n": (18.0, 18.0, 18.0, 18.0), "a": (16.0, 40.0, 20.0, 40.0), "x": (14.5, 18.5, 13.0, 18.5), "q": (14.0, 22.0, 12.5, 22.0), "j": (14.0, 18.2, 12.4, 18.2)}


def decisions(resume_after):
    """Decision lines on disk hits from the writer's stop (431) on: `resume_after` recomputes, then loads."""
    return "".join(f"(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{431 + n:06d}-0-ab L=6761 gpu=0 hits=3328 hC=0 hS=13 p_us=250 cut=3328 "
                   f"class={'recompute' if n < resume_after else 'all'} tie=0\n" for n in range(60))


def preloads(mbps):
    """Rank 0's preload lines for requests of both writer phases at the given speed (218 MB each)."""
    ms = int(218103808 / 1e6 / mbps * 1e3)
    return "".join(f"(Worker_TP0 pid=2) RLKV-PF-W req=cmpl-rlkv{i:06d}-0-ab disk_keys=13 promoted=13 pinned=13 bytes=218103808 ms={ms} pinned_total_gb=0.20\n"
                   for i in list(range(260, 290)) + list(range(760, 790)))


class OneSyntheticSession(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(self.root, "logs"))

    def _arm(self, k, phases, serve=None, t1="10:12:30", gb2=430000000000, resume=3, mbps=45.0):
        arm = T.A.arm_name("lm_i5", k)
        res = [{"index": i, "ttft": phases[min(i // 250, 3)] + 0.2 * ((i // 25) % 2), "error": None} for i in range(1000)]
        json.dump({"summary": {"duration_s": 1300.0}, "results": res}, open(os.path.join(self.root, "results", "prefetch_ceiling", f"{arm}.json"), "w"))
        open(os.path.join(self.root, "logs", f"cotenant_{arm}.log"), "w").write(LOG.format(t1=t1, gb2=gb2))
        text = (SERVE[k] if serve is None else serve) + ("" if k in "na" else decisions(resume)) + (preloads(mbps) if k == "q" else "")
        open(os.path.join(self.root, "logs", f"serve_lmcache_{arm}.log"), "w").write(text)

    def _session(self, vals=ROOM, **kw):
        for k, v in vals.items():
            self._arm(k, v, **kw.get(k, {}))
        return T.reading("lm_i5", self.root)

    def test_every_prediction_holds_and_the_setting_has_room(self):
        r = self._session()
        self.assertEqual(r["bad"], [])
        self.assertEqual({k: v[0] for k, v in r["predictions"].items()}, {f"P{i}": "HOLDS" for i in range(1, 10)})
        self.assertEqual(r["outcome"], ["ROOM"])
        self.assertIn("45 MB/s over 60 preloads", r["predictions"]["P1"][1]); self.assertIn("x 3 of 60", r["predictions"]["P4"][1])
        lines = []; T.report("lm_i5", self.root, out=lines.append)
        self.assertTrue(any(x.startswith("OUTCOME: ROOM") for x in lines)); self.assertTrue(any(x.startswith("P8: HOLDS -- j - q -1.9") for x in lines))
        self.assertTrue(any("430 / 430; 450 / 460" in x for x in lines))

    def test_a_usable_drive_is_no_stress_whatever_else_holds(self):
        r = self._session(q={"mbps": 400.0})
        self.assertEqual(r["predictions"]["P1"][0], "FAILS"); self.assertEqual(r["outcome"], ["NO STRESS"])

    def test_writes_unequal_in_time_or_in_bytes(self):
        r = self._session(a={"t1": "10:15:00"})                                   # 600 s against 450-460: 1.33
        self.assertEqual(r["predictions"]["P2"][0], "FAILS"); self.assertEqual(r["outcome"], ["UNEQUAL WRITES"])
        self.assertIn("longest / shortest 1.33", r["predictions"]["P2"][1])
        r = self._session(a={"gb2": 300000000000})                                # a start cut at 300 GB: the arm is not read either
        self.assertEqual(r["predictions"]["P2"][0], "FAILS"); self.assertEqual(r["outcome"], ["UNEQUAL WRITES"])
        self.assertEqual(r["predictions"]["P3"][0], "not readable"); self.assertTrue(any("bytes per start" in b for b in r["bad"]))

    def test_a_plain_preload_that_is_not_punished_leaves_no_room_for_goal_1(self):
        r = self._session({**ROOM, "q": (14.0, 18.6, 12.5, 18.6)})               # q - x in the writer phases +0.1; j - q -0.3
        st = {k: v[0] for k, v in r["predictions"].items()}
        self.assertEqual((st["P1"], st["P2"], st["P6"], st["P8"]), ("HOLDS", "HOLDS", "FAILS", "FAILS"))
        self.assertEqual(r["outcome"], ["NO ROOM FOR GOAL 1"])

    def test_decision_1_first_is_added_when_the_fix_does_not_hold(self):
        r = self._session(x={"resume": 40})
        self.assertEqual(r["predictions"]["P4"][0], "FAILS"); self.assertEqual(r["outcome"], ["ROOM", "DECISION 1 FIRST"])
        r = self._session({**ROOM, "n": (18.0, 16.0, 18.0, 16.0)})               # x - n in the writer phases +2.5
        self.assertEqual(r["predictions"]["P5"][0], "FAILS"); self.assertEqual(r["outcome"], ["ROOM", "DECISION 1 FIRST"])
        r = self._session(j={"resume": 99})                                       # never three loads in a row inside the 60 decisions
        self.assertIn("j never", r["predictions"]["P4"][1])

    def test_p9_reads_a_band_and_p7_p3_their_sides(self):
        r = self._session({**ROOM, "j": (14.5, 18.5, 13.0, 18.6), "a": (14.5, 20.0, 13.0, 20.0)})
        st = {k: v[0] for k, v in r["predictions"].items()}
        self.assertEqual((st["P3"], st["P7"], st["P9"]), ("FAILS", "FAILS", "FAILS"))     # a - x +0.75; j - x +0.05 in the writer phases, +0.03 whole
        r = self._session({**ROOM, "j": (12.0, 18.2, 11.0, 18.2)})                         # j - x -1.3 whole: outside the band on the other side
        self.assertEqual(r["predictions"]["P9"][0], "FAILS"); self.assertEqual(r["predictions"]["P8"][0], "HOLDS")

    def test_missing_or_unregistered_arms_are_not_read(self):
        for k in "nax":
            self._arm(k, ROOM[k])
        r = T.reading("lm_i5", self.root)
        self.assertEqual(r["outcome"], ["NOT READABLE"]); self.assertEqual(r["predictions"]["P5"][0], "HOLDS")
        self.assertIn("q not banked", r["predictions"]["P1"][1]); self.assertIn("j not banked", r["predictions"]["P2"][1])
        self._arm("q", ROOM["q"]); self._arm("j", ROOM["j"], serve=SERVE["j"].replace("2147483648", "1073741824"))   # arm j ran with 1 GB pinned
        r = T.reading("lm_i5", self.root)
        self.assertTrue(any("pinned" in b for b in r["bad"])); self.assertEqual(r["predictions"]["P8"][0], "not readable")
        self.assertEqual(r["outcome"], ["NOT READABLE"]); self.assertIn("j did not run as registered", r["predictions"]["P8"][1])
        self._arm("j", ROOM["j"]); self._arm("n", ROOM["n"], serve=SERVE["a"]); self._arm("q", ROOM["q"], serve=SERVE["q"] + "RLKV: PREFETCH RATE RULE ACTIVE\n")
        r = T.reading("lm_i5", self.root)
        self.assertTrue(any("min_retrieve_tokens [0], registered 8192" in b for b in r["bad"]))
        self.assertTrue(any("PREFETCH RATE RULE ACTIVE present" in b for b in r["bad"])); self.assertEqual(r["outcome"], ["NOT READABLE"])


class TheRegisteredNumbers(unittest.TestCase):
    def test_the_thresholds_and_the_arms(self):
        self.assertEqual(T.KINDS, ("n", "a", "x", "q", "j")); self.assertEqual((T.CAP_GB, T.CAP_TOL, T.SECS_SPREAD), (430, 0.02, 1.15))
        self.assertEqual((T.P1_MBPS, T.P3_S, T.P4_RESUME, T.P5_S, T.P6_S, T.P7_S, T.P8_S, T.P9_LO, T.P9_HI), (100.0, 5.0, 10, 1.0, 1.0, 0.0, -1.0, -0.9, -0.2))
        self.assertEqual(T.PINNED, {"q": 2 << 30, "j": 2 << 30})

    def test_the_outcome_table(self):
        P = {f"P{i}": ("HOLDS", "") for i in range(1, 10)}
        self.assertEqual(T.outcome(P), ["ROOM"])
        self.assertEqual(T.outcome({**P, "P1": ("FAILS", ""), "P2": ("FAILS", ""), "P8": ("FAILS", "")}), ["NO STRESS"])
        self.assertEqual(T.outcome({**P, "P2": ("FAILS", ""), "P6": ("FAILS", "")}), ["UNEQUAL WRITES"])
        self.assertEqual(T.outcome({**P, "P8": ("FAILS", "")}), ["NO ROOM FOR GOAL 1"])
        self.assertEqual(T.outcome({**P, "P6": ("FAILS", ""), "P5": ("FAILS", "")}), ["NO ROOM FOR GOAL 1", "DECISION 1 FIRST"])
        self.assertEqual(T.outcome({**P, "P8": ("not readable", "")}), ["NOT READABLE"])
        self.assertEqual(T.outcome({**P, "P3": ("FAILS", ""), "P7": ("FAILS", ""), "P9": ("FAILS", "")}), ["ROOM"])   # reported, not in the outcome
        self.assertEqual(set(T.MEANING), {"ROOM", "NO STRESS", "UNEQUAL WRITES", "NO ROOM FOR GOAL 1", "DECISION 1 FIRST", "NOT READABLE"})

    def test_the_writer_is_judged_against_430_gb_not_t238s_320(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d)
        p = os.path.join(d, "c.log"); open(p, "w").write(LOG.format(t1="10:12:30", gb2=430000000000))
        w = T.writer(p)
        self.assertTrue(w["ok"], w["why"]); self.assertEqual(w["secs"], [450, 460]); self.assertEqual([round(g) for g in w["gb"]], [430, 430])
        import analyze_fixed_writer_pilot as TP
        self.assertFalse(TP.writer_check(p)["ok"]); self.assertEqual((TP.CAP_GB, TP.V2_MAX_S), (320, 421))             # T238's own check is unchanged
        open(p, "w").write(LOG.format(t1="10:12:30", gb2=430000000000).replace("10:20:00 COTENANT ON", "10:19:00 OVERLAP: the previous writer still runs at feed 750\n10:20:00 COTENANT ON"))
        self.assertIn("OVERLAP", T.writer(p)["why"])

    def test_preload_speeds_come_from_rank_0_in_the_writer_phases(self):
        t = preloads(50.0) + preloads(50.0).replace("Worker_TP0", "Worker_TP1") + \
            "(Worker_TP0 pid=2) RLKV-PF-W req=cmpl-rlkv000100-0-ab disk_keys=13 promoted=13 pinned=13 bytes=218103808 ms=100 pinned_total_gb=0.20\n"
        sp = T.preload_speeds(t)
        self.assertEqual(len(sp), 60); self.assertAlmostEqual(sp[0], 50.0, delta=0.6)
        self.assertEqual(len(T.preload_speeds(t, lambda i: i < 250)), 1)


class TheAddendumsReading(unittest.TestCase):
    """11-11 22:15: two more sessions -- R1-R4 and the registered outcome from the per-request differences of each session and their pool."""
    @staticmethod
    def _ses(n, a, x, q, j, noise=0.0):
        import random
        rng = random.Random(7)
        mk = lambda m: {i: m + rng.uniform(-noise, noise) for i in range(1000)}  # noqa: E731
        under = lambda i: 250 <= i < 400  # noqa: E731
        out = {k: {"by": mk(v), "bad": [], "whole": v, "under": under} for k, v in zip("naxqj", (n, a, x, q, j))}
        for k in "xqj":                                      # engine = TTFT - a 12 s wait, 0.5 s more while the writer runs in arm q only
            out[k]["eng"] = {i: t - 12.0 + (0.5 if k == "q" and under(i) else 0.0) for i, t in out[k]["by"].items()}
        return out

    def test_it_replicates_when_both_new_sessions_and_the_pools_agree(self):
        ss = {"lm_i5": self._ses(18.6, 21.8, 15.55, 15.54, 14.98, 0.5), "lm_g5": self._ses(18.5, 22.0, 15.6, 15.5, 14.9, 0.5), "lm_h5": self._ses(18.7, 21.5, 15.5, 15.6, 15.0, 0.5)}
        r = T.replication(ss)
        self.assertEqual((r["R1_jx"], r["R1_jq"], r["R2"], r["R3"], r["R4"], r["outcome"]), ("HOLDS",) * 5 + ("REPLICATES",))
        self.assertAlmostEqual(r["diffs"]["jx"]["pool"][0], -0.59, delta=0.05); self.assertEqual(r["sessions_read"], ["lm_g5", "lm_h5", "lm_i5"])
        self.assertAlmostEqual(r["spread"]["j"], 0.1, places=6)

    def test_ahead_of_decision_1_only_when_the_plain_preload_ties(self):
        ss = {"lm_i5": self._ses(18.6, 21.8, 15.55, 14.95, 14.98), "lm_g5": self._ses(18.5, 22.0, 15.6, 14.88, 14.9), "lm_h5": self._ses(18.7, 21.5, 15.5, 14.97, 15.0)}
        r = T.replication(ss)
        self.assertEqual((r["R1_jx"], r["R2"], r["R3"], r["outcome"]), ("HOLDS", "HOLDS", "FAILS", "AHEAD OF DECISION 1 ONLY"))

    def test_it_does_not_replicate_when_j_is_behind_x_in_a_new_session_and_it_is_running_until_both_banked(self):
        ss = {"lm_i5": self._ses(18.6, 21.8, 15.55, 15.54, 14.98), "lm_g5": self._ses(18.5, 22.0, 15.0, 15.5, 15.4), "lm_h5": self._ses(18.7, 21.5, 15.5, 15.6, 15.0)}
        self.assertEqual(T.replication(ss)["outcome"], "DOES NOT REPLICATE")
        del ss["lm_h5"]
        r = T.replication(ss)
        self.assertEqual(r["outcome"], "RUNNING"); self.assertIsNone(r["R2"]); self.assertIn("lm_g5", r["diffs"]["jx"]["per"])
        self.assertEqual((T.R2_S, T.R4_S), (-0.30, -1.0))

    def test_engine_time_is_read_whole_and_by_the_writers_true_state(self):
        ss = {"lm_i5": self._ses(18.6, 21.8, 15.5, 15.5, 15.0), "lm_g5": self._ses(18.5, 22.0, 15.5, 15.5, 15.0)}
        e = T.replication(ss)["engine"]
        self.assertAlmostEqual(e["qx_writer"]["pool"][0], 0.5, places=6); self.assertAlmostEqual(e["qx_quiet"]["pool"][0], 0.0, places=6)
        self.assertAlmostEqual(e["qx_whole"]["pool"][0], 0.5 * 150 / 1000, places=6); self.assertAlmostEqual(e["jx_whole"]["per"]["lm_g5"][0], -0.5, places=6)
        serve = "RLKV-DEC req=cmpl-rlkv000007-0-ab L=6775 gpu=0 hits=3328 hC=13 hS=0 class=cpu admit_ms=12000\nRLKV-DEC req=cmpl-rlkv000008-0-cd L=6775 hits=0 hC=0 admit_ms=9000\n"
        self.assertEqual(T.engine_times(serve, {7: 13.5, 8: 11.0}), {7: 1.5})
        u = T.writer_running("21:35 COTENANT ON at feed 251 (writer pid 1; fixed)\n21:40 WRITER STOPPED BY ITSELF at feed 413 after 283 s\n21:40 COTENANT OFF at feed 413 (fixed)\n21:46 COTENANT ON at feed 751 (x)\n")
        self.assertEqual([u(i) for i in (250, 251, 412, 413, 751, 999)], [False, True, True, False, True, True])


if __name__ == "__main__":
    unittest.main()
