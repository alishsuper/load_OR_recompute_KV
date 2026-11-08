"""T234 (G3, 11-07) -- B's design on Gemma-3-4B: T219's runner but the named lines and the gemma3 phase; the pilot for the estimate's
constants; the launcher after T229, only before the deadline; the reader's two bars; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t234_analysis as T  # noqa: E402
import t219_analysis as T19  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t234_gemma3_b.sh", "scripts/gated_t234_launch.sh", "docs/notes/t234_gemma3_b_2026-11-07.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}m{k}_s8b4.json" for s in ("u8", "v8") for k in "naez"] + ["results/prefetch_ceiling/lm_k8mz_s8b4.json"]
NAMED = ("PHASE=${1:?", 'case "$PHASE" in llama|qwen|llama3|gemma3)', "LOG=logs/t234_gemma3_b_", 'mkdir "$LOCK"', "phase_gemma3()", "PREFILL_US_G=", 'MEASURE_ENV_G=',
         '[ "$PHASE" = gemma3 ] && MEASURE_ENV_L=', '[ "$PHASE" != gemma3 ] ||', 'case "$PHASE" in llama3) OFF_C=', 'say "T234 ', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t234-",
         'case "$PHASE" in llama) P=l;', ".venv/bin/python3 tools/t234_analysis.py", 'echo "=== T234 COMPLETE')
NEW_LINES = 5   # the gemma3 phase, its prefill fallback, its measure env, the env switch, the G3 workload check


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    return [l for l in text.split("\n") if not l.startswith("#")]


class T234(unittest.TestCase):
    def test_the_runner_is_t219s_but_the_named_lines(self):
        diff = list(difflib.ndiff(_body(_read("scripts/t219_shared_all.sh")), _body(_read(R))))
        added = [l[2:] for l in diff if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        self.assertEqual(len([l for l in diff if l.startswith("- ")]), len(added) - NEW_LINES, "every named line replaces one of T219's, plus the gemma3 phase's new lines")
        t = _read(R)
        self.assertIn("phase_gemma3() { MODEL=google/gemma-3-4b-it;    TP=1;", t); self.assertIn("gemma3) P=m; WL=hiloc4800G3;;", t)
        self.assertIn('gemma3) OFF_C="${RLKV_T234_OFF_C:-', t); self.assertIn("COTENANT_PH=250; COTENANT_MAX_GB=1500", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reading(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-07, before any arm ran"))
        self.assertEqual((T.LETTER, T.MODEL, T.STATE, T.PILOT, T.PREFIXES, T.BAND, T.DEADLINE), ("m", "Gemma-3-4B", "s8b4", "lm_k8", ("lm_u8", "lm_v8"), 300, "Mon 11-09 14:00"))
        out = []
        v = T.report(("lm_zq", "lm_zr"), out=out.append)
        self.assertEqual(v, dict(tie="PENDING", beats_other_two="PENDING", t219_bar="PENDING", best=None))
        self.assertEqual(sum("PENDING --" in l for l in out), 2)
        self.assertEqual(T.offc(root="/nonexistent"), "NONE")
        self.assertNotIn(("m", "Gemma-3-4B"), T19.SLIDE_MODELS); self.assertEqual(len(T19.MODELS), 2)   # t219.json keeps its three models (slide 16_2); Gemma has t234.json

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn("PRED=T229; PREDLOG=logs/t229_launch.log", t); self.assertIn('until grep -qE "=== $PRED (FINISHED|NOT RUN)" "$PREDLOG"', t)
        self.assertIn("RUNNER=scripts/t234_gemma3_b.sh", t); self.assertIn("RLKV_T234_SESSIONS:-gemma3 u8 forward|gemma3 v8 reverse", t)
        self.assertIn("DEADLINE='2026-11-09 14:00'", t); self.assertIn("=== T234 NOT RUN: past the deadline", t)
        self.assertIn('RLKV_T155_CELLS="mz_s8b4" bash "$RUNNER" gemma3 k8 forward', t); self.assertIn("tools/t234_analysis.py --offc", t)
        self.assertIn("logs/T234_HOLD", t); self.assertIn("tools/t234_analysis.py lm_u8 lm_v8", t); self.assertIn("=== T234 FINISHED", t)
        self.assertIn("models--google--gemma-3-4b-it", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertNotIn('"scripts/gated_t234_launch.sh|', _read("tools/launcher_watchdog.sh"))   # 11-08 (the user): planned, not queued -- out of the watchdog's list
        n = _read(NOTE)
        for s in ("u8 (forward)", "v8 (reverse)", "k8", "ties", "+300", "-300", "Fails if", "sliding window", "Mon 11-09 14:00"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
