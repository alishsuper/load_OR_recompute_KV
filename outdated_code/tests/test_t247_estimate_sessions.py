"""T247 (11-13): two more estimate sessions a model. The launcher is T245's on four unused sessions behind a NEW T246 marker; the
runner is T245's, unchanged; the reader pools three sessions a model with the registered bars."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t247_analysis as S  # noqa: E402

LAUNCH = open(os.path.join(REPO, "scripts", "gated_t247_launch.sh")).read()
SESS = "llama31 c4 reverse|llama31 e4 forward|qwen3 d4 reverse|qwen3 e5 forward"


def sess(n, e, x, bad=()):
    by = lambda v: {i: v + 0.2 * ((i // 25) % 2) for i in range(1000)}  # noqa: E731
    return {k: {"by": by(v), "whole": v + 0.1, "bad": list(bad) if k == "e" else []} for k, v in (("n", n), ("e", e), ("x", x))}


class TheLauncher(unittest.TestCase):
    def test_it_runs_t245s_runner_behind_a_new_t242_marker_and_holds_itself(self):
        self.assertIn("PRED=T242; PREDLOG=logs/t242_launch.log; N0=$(grep -cE", LAUNCH)        # 11-13: last in the chain; self.assertIn('-gt "${N0:-0}" ]; do sleep 60; done', LAUNCH)
        self.assertIn("[ -f logs/T247_GO ] || touch logs/T247_HOLD", LAUNCH); self.assertIn("while [ -f logs/T247_HOLD ]; do", LAUNCH)
        self.assertEqual(LAUNCH.count("RUNNER=scripts/t245_estimate_addon.sh"), 2); self.assertIn("=== T247 FINISHED", LAUNCH)
        self.assertNotIn("T245_HOLD", LAUNCH); self.assertNotIn("t245_launch", LAUNCH); self.assertIn("tools/t247_analysis.py >>", LAUNCH)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "gated_t247_launch.sh")]).returncode, 0)
        self.assertNotIn("gated_t247_launch.sh", open(os.path.join(REPO, "tools", "launcher_watchdog.sh")).read())

    def test_four_unused_sessions_and_three_a_model_in_the_reader(self):
        self.assertEqual(LAUNCH.count("${RLKV_T247_SESSIONS:-" + SESS + "}"), 2)
        self.assertIn("echo lm_c4v${K}_s16b4 lm_e4v${K}_s16b4 lm_d4w${K}_s16b4 lm_e5w${K}_s16b4", LAUNCH)
        self.assertEqual([(p, l) for _, p, l, _ in S.SESSIONS], [(("lm_c3", "lm_c4", "lm_e4"), "v"), (("lm_d3", "lm_d4", "lm_e5"), "w")])
        for other in os.listdir(os.path.join(REPO, "scripts")):
            if other.startswith("gated_") and other != "gated_t247_launch.sh":
                self.assertNotRegex(open(os.path.join(REPO, "scripts", other)).read(), r"lm_c4v|lm_e4v|lm_d4w|lm_e5w|llama31 c4 |llama31 e4 |qwen3 d4 |qwen3 e5 ", f"{other} reserves a session name")
        if not os.path.exists(os.path.join(REPO, "logs", "t247_launch.log")):
            for arm in ("lm_c4vn", "lm_e4ve", "lm_d4wx", "lm_e5wn"):
                self.assertFalse(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", f"{arm}_s16b4.json")), "the session name is taken")

    def test_the_runner_and_its_constants_are_t245s(self):
        run = open(os.path.join(REPO, "scripts", "t245_estimate_addon.sh")).read()
        self.assertIn('llama31) OFF_C="RLKV_SCHED_OFFLINE_P_US=243 RLKV_SCHED_OFFLINE_RS_MBPS=2198";;', run)
        self.assertIn('qwen3) OFF_C="RLKV_SCHED_OFFLINE_P_US=267 RLKV_SCHED_OFFLINE_RS_MBPS=1376";;', run); self.assertNotIn("T247", run)


class TheReading(unittest.TestCase):
    def test_three_sessions_pooled_beat_the_estimate(self):
        r = S.reading({"a": sess(20.0, 24.0, 17.1), "b": sess(20.1, 23.0, 17.2), "c": sess(19.9, 25.0, 17.0)}, -2.88)
        self.assertEqual((r["E1"], r["E2"], r["outcome"]), ("HOLDS", "HOLDS", "BEATS THE ESTIMATE"))
        self.assertAlmostEqual(r["xe"][0], -(6.9 + 5.8 + 8.0) / 3, places=6); self.assertEqual(r["xe"][2:], (3, 3))

    def test_pool_is_one_weight_a_session(self):
        self.assertEqual(S.pool([(-6.0, 3.0), (-4.0, 4.0)]), (-5.0, 2.5, 2, 2)); self.assertIsNone(S.pool([]))

    def test_each_other_outcome(self):
        self.assertEqual(S.reading({"a": sess(20.0, 24.0, 17.1), "b": sess(20.0, 24.0, 17.1)}, -2.88)["outcome"], "RUNNING")
        self.assertEqual(S.reading({"a": sess(20.0, 24.0, 17.1), "b": sess(20.0, 24.0, 17.1), "c": sess(20.0, 24.0, 17.1, bad=["x"])}, -2.88)["outcome"], "RUNNING")
        r = S.reading({"a": sess(20.0, 24.0, 17.1), "b": sess(20.0, 24.0, 17.1), "c": sess(20.0, 17.0, 17.1)}, -2.88)
        self.assertEqual((r["E1"], r["outcome"]), ("FAILS", "TIES THE ESTIMATE"))            # one session above zero: the per-session clause
        self.assertEqual(S.reading({k: sess(20.0, 15.0, 17.1) for k in "abc"}, -2.88)["outcome"], "BEHIND THE ESTIMATE")
        r = S.reading({"a": sess(20.0, 24.0, 17.1), "b": sess(20.0, 24.0, 17.1), "c": sess(20.0, 24.0, 19.5)}, -2.88)
        self.assertEqual((r["E2"], r["outcome"], r["off"]), ("FAILS", "NOT THE SETTING", ["c"]))

    def test_the_registration_is_in_the_docstring_and_the_note(self):
        note = open(os.path.join(REPO, "docs", "notes", "t247_estimate_sessions_2026-11-13.md")).read()
        for w in ("E1 ", "E2 ", "BEATS THE ESTIMATE", "TIES THE ESTIMATE", "BEHIND THE ESTIMATE", "NOT THE SETTING", "RUNNING"):
            self.assertIn(w, S.__doc__); self.assertIn(w.strip(), note)
        self.assertEqual(S.E2_S, 1.0); self.assertIn("What is not blind", note)


if __name__ == "__main__":
    unittest.main()
