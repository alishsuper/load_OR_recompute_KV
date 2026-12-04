"""T244 (11-12): T241's five arms and writer on Qwen3-8B. The runner is T241's with the qwen3 phase of T229 and nothing else; the
launcher holds itself for the user's word, runs three unused sessions and stops after session one on the registered futility check;
the reader applies the registered bars (G2, G1x, G1q), the mechanism predictions (M1-M3) and the outcome; T241's runner is unchanged."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _here_or_outdated(*parts):          # 11-24: the retired tasks' runners moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
sys.path.insert(0, os.path.join(REPO, "tools")); sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_heavy_writer_qwen3 as Q  # noqa: E402
from test_analyze_heavy_writer_llama31 import LOG, SERVE, decisions, preloads  # noqa: E402

RUN = open(os.path.join(REPO, "scripts", "t244_heavy_writer_qwen3.sh")).read()
T241 = open(os.path.join(REPO, "scripts", "t241_heavy_writer_llama31.sh")).read()
T229 = open(_here_or_outdated("scripts", "t229_qwen3_at16.sh")).read()
LAUNCH = open(os.path.join(REPO, "scripts", "gated_t244_launch.sh")).read()


class TheRunner(unittest.TestCase):
    def test_it_is_t241s_outside_the_named_lines(self):
        def same(t):
            t = t[t.index("export TIER_DIR="):]
            return [x for x in t.split("\n") if not re.search(r"t24[14]|T24[14]|phase_qwen3|hiloc4800(T3L)?/requests|OFF_C=|P=w; WL=hiloc4800|P=v; WL=hiloc4800T3L;; esac|[vw][na]_s16b4\)", x)]
        self.assertEqual(same(RUN), same(T241), "the runner departs from T241's outside the named lines")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t244_heavy_writer_qwen3.sh")]).returncode, 0)

    def test_the_qwen3_phase_is_t229s(self):
        line = [x for x in T229.split("\n") if x.startswith("phase_qwen3()")][0].split("#")[0].strip()
        self.assertIn(line, RUN); self.assertIn("MODEL=Qwen/Qwen3-8B;", line); self.assertIn("TP=2; KV_BYTES=4294967296;", line)
        self.assertIn("qwen3) P=w; WL=hiloc4800;; esac", RUN); self.assertIn("qwen3) P=w; WL=hiloc4800;; esac", T229)
        self.assertIn('[ -s "data/workload/hiloc4800/requests.jsonl" ]', RUN)
        self.assertIn('qwen3) OFF_C="RLKV_SCHED_OFFLINE_P_US=286 RLKV_SCHED_OFFLINE_RS_MBPS=291";;', RUN)      # T229's pilot fit; no arm of T244 uses it
        self.assertIn("llama|qwen|llama3|llama31|qwen3) ;;", RUN)

    def test_the_arms_and_the_writer_are_t241s(self):
        self.assertEqual(re.findall(r"\|1000\|([A-Z])", RUN.split('LIST="', 1)[1].split("\n", 1)[0]), list("NAXQJ"))
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=430; COTENANT_FOOT_GB=100", RUN)
        self.assertRegex(RUN, r"(?m)^COTENANT_RATE=max; COTENANT_MODE=fixed ")
        self.assertIn('ENV_J="$ENV_Z $G2_ENV $DRIVE_ENV $NOW_ENV"', RUN)
        self.assertIn("*wn_s16b4) say", RUN); self.assertIn("*wa_s16b4) say", RUN)
        self.assertIn("--unit=rlkv-t244-${ARM}", RUN); self.assertIn("tools/analyze_heavy_writer_qwen3.py", RUN); self.assertNotIn("tools/analyze_heavy_writer_llama31.py", RUN)
        self.assertIn("logs/t244_heavy_writer_${SUFFIX}${PHASE}_chain.log", RUN)

    def test_t241s_runner_is_unchanged(self):
        self.assertNotIn("qwen3", T241); self.assertNotIn("T244", T241)


class TheLauncher(unittest.TestCase):
    def test_it_holds_itself_and_has_no_predecessor(self):
        self.assertIn("[ -f logs/T244_GO ] || touch logs/T244_HOLD", LAUNCH); self.assertIn("while [ -f logs/T244_HOLD ]; do", LAUNCH)
        self.assertNotIn("PRED", LAUNCH); self.assertNotIn("T241", LAUNCH); self.assertNotIn("llama31", LAUNCH)
        self.assertIn("RUNNER=scripts/t244_heavy_writer_qwen3.sh", LAUNCH); self.assertIn("=== T244 FINISHED", LAUNCH)
        self.assertIn("models--Qwen--Qwen3-8B/snapshots", LAUNCH); self.assertIn("systemctl --user reset-failed", LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t244_launch.sh")]).returncode, 0)
        wd = open(os.path.join(REPO, "tools", "launcher_watchdog.sh")).read()
        self.assertNotIn("gated_t244_launch.sh", wd, "T244 is started by hand on the user's word")

    def test_three_unused_sessions_and_the_futility_stop(self):
        self.assertEqual(LAUNCH.count("${RLKV_T244_SESSIONS:-qwen3 a3 forward|qwen3 b3 reverse|qwen3 e3 forward}"), 2)
        self.assertEqual(Q.SESSIONS, ("lm_a3", "lm_b3", "lm_e3"))
        self.assertIn("for S in a3 b3 e3; do for K in n a x q j; do echo lm_${S}w${K}_s16b4", LAUNCH)
        self.assertIn('tools/analyze_heavy_writer_qwen3.py --futility "lm_$SFX"', LAUNCH); self.assertIn('[ "$FU" = 3 ] &&', LAUNCH)
        for other in os.listdir(os.path.join(REPO, "scripts")):
            if other.startswith("gated_") and other != "gated_t244_launch.sh":
                self.assertNotRegex(open(os.path.join(REPO, "scripts", other)).read(), r"lm_(a3|b3|e3)w|qwen3 (a3|b3|e3) ", f"{other} reserves a session name")
        if not os.path.exists(os.path.join(REPO, "logs", "t244_launch.log")):
            for s in ("a3", "b3", "e3"):
                for k in "naxqj":
                    self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"lm_{s}w{k}_s16b4.json")), "the session name is taken")


BASE = {"n": (20.0, 20.0, 20.0, 20.0), "a": (16.0, 60.0, 20.0, 60.0), "x": (16.0, 20.0, 15.0, 20.0), "q": (15.5, 23.0, 14.0, 23.0), "j": (15.4, 19.8, 14.0, 19.8)}
T1 = {"n": "10:10:00", "a": "10:12:00", "x": "10:10:00", "q": "10:12:30", "j": "10:10:30"}      # the first start's stop: q 450 s, j 330 s


class TheReading(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(self.root, "logs"))

    def _session(self, prefix, vals=BASE, shift=0.0, t1=T1):
        for k in "naxqj":
            arm = f"{prefix}w{k}_s16b4"; ph = vals[k]
            res = [{"index": i, "ttft": ph[min(i // 250, 3)] + shift + 0.2 * ((i // 25) % 2), "error": None} for i in range(1000)]
            json.dump({"summary": {"duration_s": 1300.0}, "results": res}, open(os.path.join(self.root, "results", "prefetch_ceiling", f"{arm}.json"), "w"))
            secs = (int(t1[k][3:5]) - 5) * 60 + int(t1[k][6:8])
            open(os.path.join(self.root, "logs", f"cotenant_{arm}.log"), "w").write(LOG.format(t1=t1[k], gb2=430000000000).replace("after 450 s", f"after {secs} s"))
            open(os.path.join(self.root, "logs", f"serve_lmcache_{arm}.log"), "w").write(SERVE[k] + ("" if k in "na" else decisions(3)) + (preloads(45.0) if k == "q" else ""))

    def _read(self, **kw):
        ss = {p: Q.session(p, self.root) for p in Q.SESSIONS}
        return Q.reading({p: s for p, s in ss.items() if s}, **kw)

    def test_the_arm_names_carry_qwen3s_letter_and_the_llama_letter_is_restored(self):
        self._session("lm_a3")
        s = Q.session("lm_a3", self.root)
        self.assertEqual(s["x"]["arm"], "lm_a3wx_s16b4"); self.assertEqual(sorted(s), sorted("naxqj"))
        self.assertEqual(Q.TH.A.LETTER, "v"); self.assertFalse(any(s[k]["bad"] for k in s), {k: s[k]["bad"] for k in s})

    def test_the_pinned_share_is_read_as_reaching_the_cap_not_as_equal_to_it(self):
        """11-12, session a3's plain-preload arm: Qwen3-8B's chunks leave 14.7 MB of the 2 GB cap unused -- T241's equality refused the arm."""
        self._session("lm_a3")
        f = os.path.join(self.root, "logs", "serve_lmcache_lm_a3wq_s16b4.log")
        base = open(f).read()
        for peak, ok in ((2132803584, True), (2147483648, True), (2147483648 - (64 << 20) - 1, False), (2147483649, False), (490733568, False)):
            open(f, "w").write(base.replace("pf_pinned_bytes=2147483648", f"pf_pinned_bytes={peak}"))
            bad = Q.session("lm_a3", self.root)["q"]["bad"]
            self.assertEqual(bad == [], ok, (peak, bad))
        self.assertEqual(Q.TH.PINNED, {"q": 2 << 30, "j": 2 << 30}); self.assertEqual(Q.PIN_SLACK, 64 << 20)
        self.assertIn("AMENDED 11-12", Q.__doc__)

    def test_one_or_two_sessions_read_running(self):
        self._session("lm_a3"); r = self._read()
        self.assertEqual(r["outcome"], "RUNNING"); self.assertIsNone(r["G2"]); self.assertIsNone(r["M2"])

    def test_three_agreeing_sessions_carry_over(self):
        for p, sh in zip(Q.SESSIONS, (0.0, 0.1, -0.1)):
            self._session(p, shift=sh)
        r = self._read()
        self.assertEqual((r["G2"], r["G1x"], r["G1q"]), ("HOLDS",) * 3); self.assertEqual(r["outcome"], "CARRIES OVER")
        self.assertEqual(r["M2"], "HOLDS"); self.assertEqual(r["M3"], "HOLDS")
        self.assertEqual(r["writer_secs"]["lm_a3"], {"q": 450 + 460, "j": 330 + 460})

    def test_a_tie_with_the_plain_preload_is_ahead_of_decision_1_only(self):
        vals = dict(BASE, q=BASE["j"])
        for p in Q.SESSIONS:
            self._session(p, vals=vals)
        r = self._read()
        self.assertEqual((r["G1x"], r["G1q"]), ("HOLDS", "FAILS")); self.assertEqual(r["outcome"], "AHEAD OF DECISION 1 ONLY")

    def test_the_full_system_behind_in_two_sessions_does_not_carry(self):
        behind = dict(BASE, j=(16.2, 20.4, 15.3, 20.4))
        self._session("lm_a3"); self._session("lm_b3", vals=behind); self._session("lm_e3", vals=behind)
        self.assertEqual(self._read()["outcome"], "DOES NOT CARRY")

    def test_decision_1_behind_always_recompute_overrides_and_is_futile(self):
        lost = dict(BASE, x=(21.0, 22.0, 21.0, 22.0))
        for p in Q.SESSIONS:
            self._session(p, vals=lost)
        self.assertEqual(self._read()["outcome"], "DECISION 1 DOES NOT CARRY")
        self.assertTrue(Q.futile(Q.session("lm_a3", self.root)))
        self._session("lm_a3")
        self.assertFalse(Q.futile(Q.session("lm_a3", self.root))); self.assertFalse(Q.futile({}))

    def test_m2_and_m3_fail_when_the_mechanism_is_absent(self):
        same = dict(T1, q=T1["j"])
        for p, sh in zip(Q.SESSIONS, (0.0, 0.5, 0.0)):
            self._session(p, shift=sh, t1=same)
        r = self._read()
        self.assertEqual(r["M2"], "FAILS"); self.assertEqual(r["M3"], "FAILS")

    def test_the_registered_constants_and_the_docstring(self):
        self.assertEqual((Q.M2_RATIO, Q.M3_S, Q.LETTER), (1.15, 0.30, "w"))
        for word in ("G2 ", "G1x", "G1q", "M1 ", "M2 ", "M3 ", "CARRIES OVER", "AHEAD OF DECISION 1 ONLY", "DOES NOT CARRY", "DECISION 1 DOES NOT CARRY", "FUTILITY"):
            self.assertIn(word, Q.__doc__)


if __name__ == "__main__":
    unittest.main()
