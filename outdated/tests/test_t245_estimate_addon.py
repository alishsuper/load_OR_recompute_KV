"""T245 (11-12): the estimate add-on in the heavy-writer setting. The runner is T244's with three arms (n e x) and the estimate's
constants refitted in this setting; the launcher waits for T244, holds itself, runs one unused session a model; the reader applies
the registered bars per model; T244's runner is unchanged."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_offline_estimate_heavy_writer as E  # noqa: E402
from test_analyze_heavy_writer_llama31 import LOG, SERVE  # noqa: E402

RUN = open(os.path.join(REPO, "scripts", "t245_estimate_addon.sh")).read()
T244 = open(os.path.join(REPO, "scripts", "t244_heavy_writer_qwen3.sh")).read()
LAUNCH = open(os.path.join(REPO, "scripts", "gated_t245_launch.sh")).read()


class TheRunner(unittest.TestCase):
    def test_it_is_t244s_outside_the_named_lines(self):
        def same(t):
            t = t[t.index("export TIER_DIR="):]
            return [x for x in t.split("\n") if not re.search(r"t24[45]|T24[45]|OFF_C=|LIST=|\[?[vw]+\]?n_s16b4\)", x)]
        self.assertEqual(same(RUN), same(T244), "the runner departs from T244's outside the named lines")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t245_estimate_addon.sh")]).returncode, 0)

    def test_three_arms_with_the_estimate_in_always_loads_slot(self):
        line = RUN.split('LIST="', 1)[1].split("\n", 1)[0]
        self.assertEqual(re.findall(r"\|1000\|([A-Z])", line), list("NEX"))
        self.assertEqual(re.findall(r"\$\{LMP\}\$\{P\}([a-z])_s16b4", line), list("nex"))
        self.assertIn('E) E="$ENV_E";;', RUN); self.assertIn('ENV_E="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $FIX_ENV $OFF_ENV"', RUN)
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", RUN); self.assertRegex(RUN, r"(?m)^COTENANT_RATE=max; COTENANT_MODE=fixed ")

    def test_the_constants_are_the_refitted_ones_and_match_the_reader(self):
        self.assertIn('llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2198";;', RUN)
        self.assertIn('qwen3) OFF_C="RLKV_SCHED_OFFLINE_P_US=267 RLKV_SCHED_OFFLINE_RS_MBPS=1376";;', RUN)
        self.assertEqual(E.OFFC, {"v": (243, 2198), "w": (267, 1376)})
        self.assertIn("RLKV_SCHED_OFFLINE_WS_MS=0 RLKV_SCHED_OFFLINE_T0_MS=60", RUN)

    def test_the_refit_follows_the_registered_rule_on_the_first_sessions(self):
        """T225's rule: the medians of p and R_S over the quiet part of a decision-1 arm -- here the first 250 requests of i5's / a3's arm x."""
        import statistics as st
        for arm, want in (("lm_i5vx_s16b4", (243, 2198)), ("lm_a3wx_s16b4", (267, 1376))):
            f = os.path.join(REPO, "logs", f"serve_lmcache_{arm}.log")
            if not os.path.exists(f):
                self.skipTest("the first sessions' logs are not on this tree")
            ps, rs = [], []
            for line in open(f, errors="ignore"):
                m = re.search(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S* .*?p_us=(\d+) rC_mbps=\d+ rS_mbps=(\d+)", line)
                if m and int(m.group(1)) < 250:
                    ps.append(int(m.group(2)))
                    if int(m.group(3)) > 0:
                        rs.append(int(m.group(3)))
            self.assertEqual((round(st.median(ps)), round(st.median(rs))), want, arm)

    def test_t244s_runner_is_unchanged(self):
        self.assertNotIn("T245", T244); self.assertIn('qwen3) OFF_C="RLKV_SCHED_OFFLINE_P_US=286 RLKV_SCHED_OFFLINE_RS_MBPS=291";;', T244)
        self.assertEqual(re.findall(r"\|1000\|([A-Z])", T244.split('LIST="', 1)[1].split("\n", 1)[0]), list("NAXQJ"))


class TheLauncher(unittest.TestCase):
    def test_it_waits_for_a_new_t244_marker_and_holds_itself(self):
        self.assertIn("PRED=T244; PREDLOG=logs/t244_launch.log; N0=$(grep -cE", LAUNCH)
        self.assertIn('-gt "${N0:-0}" ]; do sleep 60; done', LAUNCH)
        self.assertIn("[ -f logs/T245_GO ] || touch logs/T245_HOLD", LAUNCH); self.assertIn("while [ -f logs/T245_HOLD ]; do", LAUNCH)
        self.assertIn("RUNNER=scripts/t245_estimate_addon.sh", LAUNCH); self.assertIn("=== T245 FINISHED", LAUNCH)
        self.assertNotIn("futility", LAUNCH.split("RC_ALL=0", 1)[1]); self.assertNotIn("T244_HOLD", LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t245_launch.sh")]).returncode, 0)
        self.assertNotIn("gated_t245_launch.sh", open(os.path.join(REPO, "tools", "launcher_watchdog.sh")).read())

    def test_one_unused_session_a_model(self):
        self.assertEqual(LAUNCH.count("${RLKV_T245_SESSIONS:-llama31 c3 forward|qwen3 d3 forward}"), 2)
        self.assertEqual([(p, l) for _, p, l, _ in E.SESSIONS], [("lm_c3", "v"), ("lm_d3", "w")])
        self.assertIn("for K in n e x; do echo lm_c3v${K}_s16b4 lm_d3w${K}_s16b4; done", LAUNCH)
        for other in os.listdir(os.path.join(REPO, "scripts")):
            if other.startswith("gated_") and other != "gated_t245_launch.sh":
                self.assertNotRegex(open(os.path.join(REPO, "scripts", other)).read(), r"lm_c3v|lm_d3w|llama31 c3 |qwen3 d3 ", f"{other} reserves a session name")
        if not os.path.exists(os.path.join(REPO, "logs", "t245_launch.log")):
            for arm in ("lm_c3vn", "lm_c3ve", "lm_c3vx", "lm_d3wn", "lm_d3we", "lm_d3wx"):
                self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"{arm}_s16b4.json")), "the session name is taken")


EST = ("RLKV: SCHED RULE ACTIVE\nRLKV: SCHED OFFLINE ESTIMATE ACTIVE\nstats sched_decisions=60 sched_offline_decisions=60\n"
       + "".join(f"(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-ab L=6761 gpu=0 hits=3328 hC=0 hS=13 p_us=267 rC_mbps=0 rS_mbps=1376 cut=3328 class=all tie=0\n"
                 for i in list(range(100, 130)) + list(range(300, 330))))
VALS = {"n": 20.0, "e": 24.0, "x": 17.1}


class TheReading(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(self.root, "logs"))

    def _session(self, vals=VALS, est=EST, kinds="nex"):
        for k in kinds:
            arm = f"lm_d3w{k}_s16b4"
            res = [{"index": i, "ttft": vals[k] + 0.2 * ((i // 25) % 2), "error": None} for i in range(1000)]
            json.dump({"summary": {"duration_s": 1300.0}, "results": res}, open(os.path.join(self.root, "results", "prefetch_ceiling", f"{arm}.json"), "w"))
            open(os.path.join(self.root, "logs", f"cotenant_{arm}.log"), "w").write(LOG.format(t1="10:12:30", gb2=430000000000))
            open(os.path.join(self.root, "logs", f"serve_lmcache_{arm}.log"), "w").write(est if k == "e" else SERVE[k])
        return E.session("lm_d3", "w", self.root)

    def test_a_clean_session_beats_the_estimate_and_the_letter_is_restored(self):
        s = self._session(); r = E.reading(s, -2.88)
        self.assertEqual({k: s[k]["bad"] for k in s}, {"n": [], "e": [], "x": []}); self.assertEqual(s["e"]["arm"], "lm_d3we_s16b4")
        self.assertEqual((r["E1"], r["E2"], r["outcome"]), ("HOLDS", "HOLDS", "BEATS THE ESTIMATE"))
        self.assertEqual(s["e"]["loaded"], {"quiet": 1.0, "writer": 1.0}); self.assertEqual(E.TH.A.LETTER, "v")

    def test_each_outcome(self):
        self.assertEqual(E.reading(self._session(dict(VALS, e=17.1)), -2.88)["outcome"], "TIES THE ESTIMATE")
        self.assertEqual(E.reading(self._session(dict(VALS, e=15.0)), -2.88)["outcome"], "BEHIND THE ESTIMATE")
        self.assertEqual(E.reading(self._session(dict(VALS, x=19.5)), -2.88)["outcome"], "NOT THE SETTING")
        self._session(); os.remove(os.path.join(self.root, "results", "prefetch_ceiling", "lm_d3wx_s16b4.json"))
        self.assertEqual(E.reading(E.session("lm_d3", "w", self.root), -2.88)["outcome"], "RUNNING")

    def test_an_estimate_arm_that_is_not_the_estimate_is_not_read(self):
        s = self._session(est=EST.replace("sched_offline_decisions=60", "sched_offline_decisions=41"))
        self.assertIn("41.0 of 60.0 decisions priced from the constants", s["e"]["bad"]); self.assertEqual(E.reading(s, -2.88)["outcome"], "RUNNING")
        s = self._session(est=EST + "RLKV: SCHED CURRENT RATE ACTIVE\n"); self.assertIn("SCHED CURRENT RATE ACTIVE present", s["e"]["bad"])
        s = self._session(est=EST.replace("p_us=267", "p_us=286")); self.assertTrue(any("registered p 267" in b for b in s["e"]["bad"]))

    def test_the_registration_is_in_the_docstring(self):
        for w in ("E1 ", "E2 ", "BEATS THE ESTIMATE", "TIES THE ESTIMATE", "BEHIND THE ESTIMATE", "NOT THE SETTING", "p 243 us", "p 267 us"):
            self.assertIn(w, E.__doc__)
        self.assertEqual(E.E2_S, 1.0)


if __name__ == "__main__":
    unittest.main()
