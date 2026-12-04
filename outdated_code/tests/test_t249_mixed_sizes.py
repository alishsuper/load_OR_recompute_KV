"""T249 (11-13): requests of mixed sizes beside the heavy writer. The runner is T241's outside the named lines (the workload, the
writer's 215 GB, four arms); the launcher runs three unused sessions behind a NEW T242 marker and releases the estimate sessions'
hold when it ends; the reader pools three sessions with the registered bars and describes the result by cached-prefix size."""
import json
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _here_or_outdated(*parts):          # 11-24: the retired tasks' runners moved under outdated_code/, same paths below it
    p = os.path.join(REPO, *parts)
    return p if os.path.exists(p) else os.path.join(REPO, "outdated_code", *parts)
sys.path.insert(0, os.path.join(REPO, "tools"))
import t249_analysis as S  # noqa: E402


def _read(*p):
    with open(_here_or_outdated(*p)) as fh:
        return fh.read()


RUN, T241, LAUNCH = _read("scripts", "t249_mixed_sizes_llama31.sh"), _read("scripts", "t241_heavy_writer_llama31.sh"), _read("scripts", "gated_t249_launch.sh")
SFX = ('q4', 'r4', 's4')
SESS = "llama31 q4 forward|llama31 r4 reverse|llama31 s4 forward"


def sess(n, a, x, j=None, bad=()):
    by = lambda v: {i: v + 0.2 * ((i // 25) % 2) for i in range(1000)}  # noqa: E731
    d = {k: {"by": by(v), "whole": v + 0.1, "bad": list(bad) if k == "a" else []} for k, v in (("n", n), ("a", a), ("x", x))}
    if j is not None:
        d["j"] = {"by": by(j), "whole": j + 0.1, "bad": []}
    return d


class TheRunner(unittest.TestCase):
    def test_it_is_t241s_outside_the_named_lines(self):
        def same(t):
            t = t[t.index("export TIER_DIR="):]
            return [x for x in t.split("\n") if not re.search(r"t24[19]|T24[19]|LIST=|COTENANT_MAX_GB[= ]|hiloc4800T3[LM]", x)]
        self.assertEqual(same(RUN), same(T241), "the runner departs from T241's outside the named lines")
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t249_mixed_sizes_llama31.sh")]).returncode, 0)
        self.assertNotIn("T249", T241)

    def test_the_two_named_changes_and_four_arms(self):
        self.assertIn("llama31) P=v; WL=hiloc4800T3M;; esac", RUN); self.assertIn('[ -s "data/workload/hiloc4800T3M/requests.jsonl" ]', RUN)
        self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=215; COTENANT_FOOT_GB=100", RUN); self.assertRegex(RUN, r"(?m)^COTENANT_RATE=max; COTENANT_MODE=fixed ")
        self.assertIn('[ "$COTENANT_RATE" = max ] && [ "$COTENANT_MAX_GB" = 215 ] && [ "$COTENANT_MODE" = fixed ]', RUN)
        line = RUN.split('LIST="', 1)[1].split("\n", 1)[0]
        self.assertEqual(re.findall(r"\|1000\|([A-Z])", line.split("   #")[0]), list("NAXJ"))
        self.assertEqual(S.CAP_GB, 215); self.assertEqual(S.KINDS, ("n", "a", "x", "j"))
        r = subprocess.run(["bash", os.path.join(REPO, "scripts", "t249_mixed_sizes_llama31.sh"), "qwen3", "zz", "forward"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2); self.assertIn("phase must be llama31", r.stdout)

    def test_the_workload_is_the_mixed_one_and_fits_the_window(self):
        m = json.loads(_read("data", "workload", "hiloc4800T3M", "manifest.json"))
        self.assertEqual(m["mixed_doc_budget"], [128, 3328]); self.assertEqual(m["derived_from"], "hiloc4800L")
        self.assertLess(m["measured_max_input_tokens"], 8192); self.assertGreaterEqual(m["n_requests"], 1000)
        self.assertEqual(m["serving_model_tokenizer"], json.loads(_read("data", "workload", "hiloc4800T3L", "manifest.json"))["serving_model_tokenizer"])


class TheLauncher(unittest.TestCase):
    def test_it_waits_for_a_new_t242_marker_and_holds_itself(self):
        self.assertIn("PRED=T242; PREDLOG=logs/t242_launch.log; N0=$(grep -cE", LAUNCH); self.assertIn('-gt "${N0:-0}" ]; do sleep 60; done', LAUNCH)
        self.assertIn("[ -f logs/T249_GO ] || touch logs/T249_HOLD", LAUNCH); self.assertIn("while [ -f logs/T249_HOLD ]; do", LAUNCH)
        self.assertEqual(LAUNCH.count("RUNNER=scripts/t249_mixed_sizes_llama31.sh"), 2); self.assertIn("=== T249 FINISHED", LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t249_launch.sh")]).returncode, 0)
        self.assertNotIn("gated_t249_launch.sh", _read("tools", "launcher_watchdog.sh"))

    def test_it_releases_the_estimate_sessions_however_it_ends(self):
        """T247's launcher is armed behind the same T242 marker and is a running script: it is held by logs/T247_HOLD, which THIS
        launcher removes when it finishes, is not run, or is refused -- and it raises no alert of its own before an arm."""
        self.assertIn('release() { rm -f "$MAIN/logs/T247_HOLD";', LAUNCH)
        self.assertRegex(LAUNCH, r'(?m)^stop\(\) \{ say "ABORT: \$1"; echo "=== T249 NOT RUN: \$1 ===" >> "\$LOG"; release; exit 1; \}')
        self.assertNotIn("T249_LAUNCH_FAILED", LAUNCH)
        self.assertIn('echo "=== T249 NOT RUN: the chain gate refused ===" >> "$LOG"; release; exit 1', LAUNCH)
        self.assertRegex(LAUNCH, r'=== T249 FINISHED \(worst runner exit \$RC_ALL\) ===" >> "\$LOG"\nrelease\n')
        t247 = _read("scripts", "gated_t247_launch.sh")
        self.assertIn("PRED=T242; PREDLOG=logs/t242_launch.log;", t247); self.assertIn("while [ -f logs/T247_HOLD ]; do", t247)

    def test_three_unused_sessions(self):
        self.assertEqual(LAUNCH.count("${RLKV_T249_SESSIONS:-" + SESS + "}"), 2)
        self.assertEqual(S.SESSIONS, tuple(f"lm_{s}" for s in SFX))
        self.assertIn("echo " + " ".join(f"lm_{s}v${{K}}_s16b4" for s in SFX), LAUNCH)
        pat = "|".join([f"lm_{s}v" for s in SFX] + [f"llama31 {s} " for s in SFX])
        for other in os.listdir(os.path.join(REPO, "scripts")):
            if other.startswith("gated_") and other != "gated_t249_launch.sh":
                self.assertNotRegex(_read("scripts", other), pat, f"{other} reserves a session name")
        if not os.path.exists(os.path.join(REPO, "logs", "t249_launch.log")):
            for s in SFX:
                for k in "naxj":
                    self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"lm_{s}v{k}_s16b4.json")), "the session name is taken")


class TheReading(unittest.TestCase):
    def test_three_sessions_pooled_carry(self):
        r = S.reading({"a": sess(10.0, 13.0, 8.6, 8.4), "b": sess(10.1, 12.5, 8.8, 8.9), "c": sess(9.9, 13.5, 8.5, 8.5)})
        self.assertEqual((r["M1"], r["M2"], r["M3"], r["outcome"]), ("HOLDS", "HOLDS", "HOLDS", "CARRIES"))
        self.assertAlmostEqual(r["xn"][0], -(1.4 + 1.3 + 1.4) / 3, places=6); self.assertEqual(r["xa"][2:], (3, 3))

    def test_pool_is_one_weight_a_session(self):
        self.assertEqual(S.pool([(-6.0, 3.0), (-4.0, 4.0)]), (-5.0, 2.5, 2, 2)); self.assertIsNone(S.pool([]))

    def test_each_other_outcome(self):
        self.assertEqual(S.reading({"a": sess(10.0, 13.0, 8.6), "b": sess(10.0, 13.0, 8.6)})["outcome"], "RUNNING")
        self.assertEqual(S.reading({"a": sess(10.0, 13.0, 8.6), "b": sess(10.0, 13.0, 8.6), "c": sess(10.0, 13.0, 8.6, bad=["x"])})["outcome"], "RUNNING")
        r = S.reading({"a": sess(10.0, 13.0, 8.6), "b": sess(10.0, 13.0, 8.6), "c": sess(10.0, 8.0, 8.6)})          # one session behind always-load
        self.assertEqual((r["M1"], r["M2"], r["M3"], r["outcome"]), ("HOLDS", "FAILS", None, "CARRIES AGAINST ONE BASELINE"))
        self.assertEqual(S.reading({k: sess(10.0, 9.0, 10.5) for k in "abc"})["outcome"], "DOES NOT CARRY")
        r = S.reading({k: sess(10.0, 13.0, 8.6, 9.6) for k in "abc"})
        self.assertEqual((r["M3"], r["outcome"]), ("FAILS", "CARRIES; DECISION 2 BEHIND"))

    def test_the_size_classes_from_the_decision_lines(self):
        text = "\n".join(f"(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv{i:06d}-0-abcd L=3000 gpu=0 hits={h} hC=0 hS=4 p_us=276 cut={h} class={c} tie=0"
                          for i, (h, c) in enumerate(((0, "none"), (512, "recompute"), (768, "all"), (1536, "all"), (4096, "all"), (2048, "probe"), (512, "recompute"))))
        dec = S.decisions(text); self.assertEqual(dec[4], (4096, "all")); self.assertEqual(len(dec), 7)
        t = S.by_size(dec, lambda i: i >= 5)
        self.assertEqual(t[("under 1,024", "quiet")], (2, 1)); self.assertEqual(t[("under 1,024", "writing")], (1, 1))
        self.assertEqual(t[("1,024-2,047", "quiet")], (1, 0)); self.assertEqual(t[("2,048 and up", "quiet")], (1, 0)); self.assertEqual(t[("2,048 and up", "writing")], (1, 1))

    def test_the_writer_cap_is_this_tasks_only_while_it_reads(self):
        import analyze_heavy_writer_llama31 as TH
        self.assertEqual(TH.CAP_GB, 430); S.session("lm_zz_no_such_session"); self.assertEqual(TH.CAP_GB, 430)

    def test_the_registration_is_in_the_docstring_and_the_note(self):
        note = _read("docs", "notes", "t249_mixed_sizes_2026-11-13.md")
        for w in ("M1 ", "M2 ", "M3 ", "CARRIES", "CARRIES AGAINST ONE BASELINE", "DOES NOT CARRY", "RUNNING", "DECISION 2 BEHIND"):
            self.assertIn(w, S.__doc__); self.assertIn(w.strip(), note)
        self.assertIn("What is not blind", note); self.assertIn("Risks named before the run", note); self.assertIn("215 GB", note)


class PinnedCheckAmended(unittest.TestCase):
    """11-15: with mixed sizes the preloads do not fill the 2 GB cap; the arm is read if it pinned something and never above the cap."""

    def test_under_the_cap_is_read(self):
        self.assertIsNone(S.pinned_bad(1862270976, 2147483648))
        self.assertIsNone(S.pinned_bad(2147483648, 2147483648))

    def test_none_zero_or_above_is_not_read(self):
        for peak in (None, 0, 2147483649):
            self.assertIn("pinned", S.pinned_bad(peak, 2147483648))


if __name__ == "__main__":
    unittest.main()
