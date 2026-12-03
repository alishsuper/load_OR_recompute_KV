"""T246 (11-12): T241's setting on Mistral-7B-v0.3 with six arms (the five + the estimate). The runner is T244's with a mistral phase,
the Mistral-cut workload and the arm list; the launcher always holds itself, runs the pilot or three unused sessions and fits the
estimate's constants from the pilot; the reader adds the estimate to goal 2; T244's runner is unchanged."""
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
import analyze_heavy_writer_mistral as M  # noqa: E402
from test_analyze_heavy_writer_llama31 import LOG, SERVE, decisions, preloads  # noqa: E402

RUN = open(os.path.join(REPO, "scripts", "t246_heavy_writer_mistral.sh")).read()
T244 = open(os.path.join(REPO, "scripts", "t244_heavy_writer_qwen3.sh")).read()
LAUNCH = open(os.path.join(REPO, "scripts", "gated_t246_launch.sh")).read()


class TheRunner(unittest.TestCase):
    def test_it_is_t244s_outside_the_named_lines(self):
        def same(t):
            t = t[t.index("export TIER_DIR="):]
            return [x for x in t.split("\n") if not re.search(r"t24[46]|T24[46]|phase_mistral|hiloc4800(MiL)?/requests|OFF_C=|P=w; WL=hiloc4800;; (mistral|esac)|LIST=|RLKV_T246_KINDS|[wm][na]_s16b4\)", x)]
        self.assertEqual(same(RUN), same(T244), "the runner departs from T244's outside the named lines")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t246_heavy_writer_mistral.sh")]).returncode, 0)

    def test_the_mistral_phase(self):
        self.assertIn('phase_mistral() { MODEL=mistralai/Mistral-7B-Instruct-v0.3; TP=2; KV_BYTES=4294967296; LM_DISK_GB=200; SERVE_CMD="serve --tokenizer-mode hf"; }', RUN)
        self.assertIn("mistral) P=m; WL=hiloc4800MiL;; esac", RUN); self.assertIn('[ -s "data/workload/hiloc4800MiL/requests.jsonl" ]', RUN)
        self.assertIn(".venv_lmcache/bin/vllm $SERVE_CMD \"$MODEL\"", RUN)                       # the phase's tokenizer mode reaches the engine's command line
        self.assertLess(RUN.index("SERVE_CMD=serve "), RUN.index("\nphase_$PHASE\n"))             # the phase is applied after the default
        man = json.load(open(os.path.join(REPO, "data", "workload", "hiloc4800MiL", "manifest.json")))
        self.assertEqual((man["serving_model_tokenizer"], man["target_input_tokens"], man["derived_from"], man["n_requests"]),
                         ("mistralai/Mistral-7B-Instruct-v0.3", 6800, "hiloc4800L", 4800))
        self.assertLessEqual(man["measured_max_input_tokens"], 6800)

    def test_six_arms_by_default_and_a_selection_for_the_pilot(self):
        self.assertIn('for K in ${RLKV_T246_KINDS:-n a e x q j}; do LIST="$LIST ${LMP}${P}${K}_s16b4|4|stoch_a_w16|${WL}|1000|${K^^}"; done', RUN)
        for k in "NAEXQJ":
            self.assertIn(f'{k}) E="$ENV_{k}";;', RUN)
        self.assertIn('mistral) OFF_C="${RLKV_T246_OFF_C:-RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2198}";;', RUN)
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", RUN); self.assertRegex(RUN, r"(?m)^COTENANT_RATE=max; COTENANT_MODE=fixed ")
        r = subprocess.run(["bash", "-c", 'LMP=lm_f3; P=m; WL=hiloc4800MiL; ' + [x for x in RUN.split("\n") if x.startswith('LIST=""; for K in')][0].split("   #")[0] + '; echo $LIST'],
                           capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "RLKV_T246_KINDS"})   # the pilot's gate exports it (11-12)
        self.assertEqual(re.findall(r"lm_f3m([a-z])_s16b4\|4\|stoch_a_w16\|hiloc4800MiL\|1000\|([A-Z])", r.stdout), [(k, k.upper()) for k in "naexqj"])

    def test_the_selection_takes_the_pilots_single_arm(self):
        line = [x for x in RUN.split("\n") if x.startswith('LIST=""; for K in')][0].split("   #")[0]
        r = subprocess.run(["bash", "-c", 'LMP=lm_n3; P=m; WL=hiloc4800MiL; ' + line + '; echo $LIST'], capture_output=True, text=True, env=dict(os.environ, RLKV_T246_KINDS="x"))
        self.assertEqual(r.stdout.split(), ["lm_n3mx_s16b4|4|stoch_a_w16|hiloc4800MiL|1000|X"])

    def test_t244s_runner_is_unchanged(self):
        self.assertNotIn("mistral", T244); self.assertNotIn("T246", T244)


class TheLauncher(unittest.TestCase):
    def test_it_always_holds_itself_and_is_started_by_hand(self):
        self.assertIn("[ -f logs/T246_GO ] || touch logs/T246_HOLD", LAUNCH); self.assertIn("while [ -f logs/T246_HOLD ]; do", LAUNCH)
        self.assertIn("RUNNER=scripts/t246_heavy_writer_mistral.sh", LAUNCH); self.assertIn("=== T246 FINISHED", LAUNCH)
        self.assertIn("model-0000[123]-of-00003.safetensors", LAUNCH); self.assertIn("for W in hiloc4800MiL; do", LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t246_launch.sh")]).returncode, 0)
        self.assertNotIn("gated_t246_launch.sh", open(os.path.join(REPO, "tools", "launcher_watchdog.sh")).read())
        self.assertFalse(os.path.exists(os.path.join(REPO, "logs", "T246_GO")) and not os.path.exists(os.path.join(REPO, "logs", "t246_launch.log")),
                         "logs/T246_GO exists before any launch: the user has not given the word")

    def test_three_unused_sessions_the_pilots_name_and_the_estimates_constants(self):
        self.assertEqual(LAUNCH.count("${RLKV_T246_SESSIONS:-mistral f3 forward|mistral k3 reverse|mistral m3 forward}"), 3)
        self.assertEqual((M.SESSIONS, M.PILOT, M.LETTER), (("lm_f3", "lm_k3", "lm_m3"), "lm_n3", "m"))
        self.assertIn("tools/analyze_heavy_writer_mistral.py --offc", LAUNCH); self.assertIn("run the pilot first", LAUNCH)
        self.assertLess(LAUNCH.index("tools/analyze_heavy_writer_mistral.py --offc"), LAUNCH.index('for SESSION in "${SESSIONS[@]}"; do'))
        self.assertIn("export RLKV_T246_KINDS RLKV_T246_OFF_C", LAUNCH)
        for other in os.listdir(os.path.join(REPO, "scripts")):
            if other.startswith("gated_") and other != "gated_t246_launch.sh":
                self.assertNotRegex(open(os.path.join(REPO, "scripts", other)).read(), r"lm_(f3|k3|m3|n3)m|mistral (f3|k3|m3|n3) ", f"{other} reserves a session name")
        if not os.path.exists(os.path.join(REPO, "logs", "t246_launch.log")):
            for s in ("f3", "k3", "m3", "n3"):
                for k in "naexqj":
                    self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"lm_{s}m{k}_s16b4.json")), "the session name is taken")


EST = "RLKV: SCHED RULE ACTIVE\nRLKV: SCHED OFFLINE ESTIMATE ACTIVE\nstats sched_decisions=60 sched_offline_decisions=60\n"
BASE = {"n": (18.5, 18.5, 18.5, 18.5), "a": (14.7, 30.0, 12.0, 30.0), "e": (14.7, 29.0, 12.0, 29.0), "x": (14.6, 17.0, 13.5, 17.0), "q": (14.1, 19.0, 12.4, 19.0), "j": (14.1, 16.8, 12.4, 16.8)}
T1 = {"n": "10:10:00", "a": "10:12:00", "e": "10:12:00", "x": "10:10:00", "q": "10:12:30", "j": "10:10:30"}


class TheReading(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(self.root, "logs"))

    def _session(self, prefix, vals=BASE, kinds="naexqj", est=EST):
        for k in kinds:
            arm = f"{prefix}m{k}_s16b4"; ph = vals[k]
            res = [{"index": i, "ttft": ph[min(i // 250, 3)] + 0.2 * ((i // 25) % 2), "error": None} for i in range(1000)]
            json.dump({"summary": {"duration_s": 1300.0}, "results": res}, open(os.path.join(self.root, "results", "prefetch_ceiling", f"{arm}.json"), "w"))
            secs = (int(T1[k][3:5]) - 5) * 60 + int(T1[k][6:8])
            open(os.path.join(self.root, "logs", f"cotenant_{arm}.log"), "w").write(LOG.format(t1=T1[k], gb2=430000000000).replace("after 450 s", f"after {secs} s"))
            text = est if k == "e" else SERVE[k] + ("" if k in "na" else decisions(3)) + (preloads(45.0) if k == "q" else "")
            open(os.path.join(self.root, "logs", f"serve_lmcache_{arm}.log"), "w").write(text)

    def _read(self):
        ss = {p: M.session(p, self.root) for p in M.SESSIONS}
        return M.reading({p: s for p, s in ss.items() if s})

    def test_six_arms_are_read_under_mistrals_letter_and_the_other_letters_are_restored(self):
        self._session("lm_f3"); s = M.session("lm_f3", self.root)
        self.assertEqual(sorted(s), sorted("naexqj")); self.assertEqual(s["e"]["arm"], "lm_f3me_s16b4"); self.assertEqual(s["j"]["arm"], "lm_f3mj_s16b4")
        self.assertFalse(any(s[k]["bad"] for k in s), {k: s[k]["bad"] for k in s})
        self.assertEqual((M.TQ.LETTER, M.TH.A.LETTER), ("w", "v"))

    def test_three_agreeing_sessions_reach_both_goals_and_the_estimate_is_part_of_goal_2(self):
        for p in M.SESSIONS:
            self._session(p)
        r = self._read()
        self.assertEqual((r["G2"], r["G1x"], r["G1q"], r["outcome"]), ("HOLDS", "HOLDS", "HOLDS", "BOTH GOALS"))
        self.assertLess(r["diffs"]["xe"]["pool"][0], -3)
        shutil.rmtree(self.root); os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(self.root, "logs"))
        for p in M.SESSIONS:
            self._session(p, vals=dict(BASE, e=BASE["x"]))                       # the estimate as fast as decision 1: goal 2 is not reached
        r = self._read()
        self.assertEqual(r["G2"], "FAILS"); self.assertEqual(r["outcome"], "INCONCLUSIVE")

    def test_the_other_outcomes(self):
        for p in M.SESSIONS:
            self._session(p, vals=dict(BASE, q=BASE["j"]))
        self.assertEqual(self._read()["outcome"], "GOAL 2, AHEAD OF DECISION 1 ONLY")
        for p in M.SESSIONS:
            self._session(p, vals=dict(BASE, j=BASE["x"]))
        self.assertEqual(self._read()["outcome"], "GOAL 2 ONLY")
        for p in M.SESSIONS:
            self._session(p, vals=dict(BASE, x=(19.5, 20.0, 19.5, 20.0)))
        self.assertEqual(self._read()["outcome"], "DECISION 1 DOES NOT CARRY")

    def test_a_session_without_the_estimate_reads_running(self):
        self._session("lm_f3"); self._session("lm_k3"); self._session("lm_m3", kinds="naxqj")
        r = self._read(); self.assertEqual(r["outcome"], "RUNNING"); self.assertIsNone(r["G2"])

    def test_the_constants_come_from_the_pilots_first_250_requests(self):
        self.assertEqual(M.offc(self.root), "NONE")
        lines = "".join(f"(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-ab L=6770 gpu=0 hits=3328 hC=0 hS=13 p_us={240 + i % 7} rC_mbps=0 rS_mbps={2000 + 10 * (i % 5)} cut=3328 class=all tie=0\n"
                        for i in range(100, 200))
        late = "".join(f"(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-ab L=6770 gpu=0 hits=3328 hC=0 hS=13 p_us=900 rC_mbps=0 rS_mbps=40 cut=3328 class=recompute tie=0\n" for i in range(300, 500))
        open(os.path.join(self.root, "logs", "serve_lmcache_lm_n3mx_s16b4.log"), "w").write(lines + late)
        self.assertEqual(M.offc(self.root), "RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2020")

    def test_the_registration_is_in_the_docstring(self):
        for w in ("THE PILOT", "G2 ", "G1x", "G1q", "BOTH GOALS", "GOAL 2 ONLY", "GOAL 2, AHEAD OF DECISION 1 ONLY", "DECISION 1 DOES NOT CARRY", "FUTILITY", "NOT RUN before the user's word"):
            self.assertIn(w, M.__doc__)
        self.assertEqual(M.P_BAND, (200, 300))


if __name__ == "__main__":
    unittest.main()
