"""T207 (10-30) -- the gated timing choice on Qwen2.5, the busy load: slide 20's empty gated cell. Registered as three cells and
redesigned the same evening, before any arm ran, when slides 20 and 21 were made consistent (the rule alone, the plain preload, the
gated timing choice). The runner is T193's verbatim but the named lines; the reader reads T193's bars and never extends T193's or
T187's module; the launcher waits for T206 and runs two sessions; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t207_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t207_fill_qwen.sh", "scripts/gated_t207_launch.sh", "docs/notes/t207_fill_2026-10-30.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}q{k}_s8b4.json" for s in ("e7", "f7") for k in "zo"]
NAMED = ("PHASE=${1:?qwen}", 'case "$PHASE" in', "LOG=logs/t207_fill_qwen_", 'mkdir "$LOCK"', 'say "T207',
         "    nohup systemd-run --user --scope --quiet --unit=rlkv-t207-", "P=q   # T207", ".venv/bin/python3 tools/t207_analysis.py", 'echo "=== T207 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class TheRunner(unittest.TestCase):
    def test_it_is_t193s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t193_outcome_gate.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        self.assertIn('LIST="${LMP}${P}z_s8b4|4|stoch_a|Z ${LMP}${P}o_s8b4|4|stoch_a|O"', t)                 # T193's two cells
        self.assertIn('O_ENV="$F_ENV RLKV_PREFETCH_OUTCOME=0.8 RLKV_PREFETCH_OUTCOME_N=20 RLKV_PREFETCH_OUTCOME_EXPLORE=8"', t)
        self.assertIn('if [ "$PHASE" = qwen ]; then RULE_ENV_P="$TIMERS_ENV $MEASURE_ENV_Q $RULE_ENV $FIX_ENV"', t)   # Qwen2.5's prefill constant
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))
        for gone in ("scripts/t207_fill_shared3.sh", "scripts/t207_fill_trace.sh"):                      # the first design's cells, never run
            self.assertFalse(os.path.exists(os.path.join(REPO, gone)), gone)


class TheReaderTheLauncherTheNote(unittest.TestCase):
    def test_the_bars(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-30, before any arm ran"))
        self.assertEqual((T.PREFIXES, T.STATE, T.LETTER, T.BAND), (("lm_e7", "lm_f7"), "s8b4", "q", 300.0))
        self.assertEqual(T.T93.LETTER, "l"); self.assertNotIn("qwen", T.T87.LETTER)                     # T193's and T187's modules untouched
        out = []
        self.assertEqual(T.report(["lm_zq", "lm_zr"], out=out.append), {"1": "PENDING", "2": "PENDING"})

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T206 (FINISHED|NOT RUN)" logs/t206_launch.log', t)
        self.assertLess(t.index("=== T206 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"')); self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "qwen e7 forward" "qwen f7 reverse"; do', t); self.assertIn("RUNNER=scripts/t207_fill_qwen.sh", t)
        self.assertIn("logs/T207_HOLD", t); self.assertIn("logs/T207_RESUME", t); self.assertNotIn("T206_HOLD", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t207_analysis.py lm_e7 lm_f7", t); self.assertIn('echo "=== T207 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ('"run it"', "please redesign the tasks", "e7 (forward) and f7 (reverse)", "Expectation, stated before the run", "only on the user's release"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
