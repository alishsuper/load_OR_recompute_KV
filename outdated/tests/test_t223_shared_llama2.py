"""T223 (11-04) -- B on Llama-2 with T219's runner unchanged: the launcher waits for H (T222), runs llama u8 / v8; the reader's two bars (a
tie with the best baseline, a beat of the other two); the registration precedes every arm."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t223_analysis as T  # noqa: E402
import t219_analysis as T19  # noqa: E402
import registration_order as RO  # noqa: E402

L, NOTE = "scripts/gated_t223_launch.sh", "docs/notes/t223_shared_llama2_2026-11-04.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}_s8b4.json" for s in ("u8", "v8") for k in "naez"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


class T223(unittest.TestCase):
    def test_the_runner_is_t219s_and_runs_llama2(self):
        t = _read("scripts/t219_shared_all.sh")
        self.assertIn("phase_llama() { MODEL=$PWD/models/llama-2-7b-hf; TP=2;", t); self.assertIn("llama) P=l; WL=hiloc4800L;;", t)
        self.assertIn('llama) OFF_C="RLKV_SCHED_OFFLINE_P_US=288', t)

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-04, before any arm ran"))
        self.assertEqual((T.LETTER, T.MODEL, T.PREFIXES, T.BAND), ("l", "Llama-2-7B", ("lm_u8", "lm_v8"), 300))
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(v, dict(tie="PENDING", beats_other_two="PENDING", t219_bar="PENDING", best=None))
        self.assertEqual(sum("PENDING --" in l for l in out), 2)
        self.assertEqual(T19.SLIDE_MODELS[-1], ("l", "Llama-2-7B")); self.assertEqual(len(T19.MODELS), 2)   # T219's registered bar stays on its two models

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T222; PREDLOG=logs/t222_launch.log", t); self.assertIn('until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG"', t)
        self.assertIn("RUNNER=scripts/t219_shared_all.sh", t); self.assertIn("RLKV_T223_SESSIONS:-llama u8 forward|llama v8 reverse", t)
        self.assertIn("logs/T223_HOLD", t); self.assertIn("tools/t223_analysis.py lm_u8 lm_v8", t); self.assertIn("=== T223 FINISHED", t)
        self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t223_launch.sh|logs/t223_launch.log|=== T223 FINISHED"', _read("tools/launcher_watchdog.sh"))
        n = _read(NOTE)
        for s in ("u8 (forward)", "v8 (reverse)", "ties", "+300", "-300", "Fails if", "replace slide 16"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
