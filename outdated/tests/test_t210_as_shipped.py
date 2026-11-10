"""T210 (11-01) -- LMCache as shipped at up to 16 and up to 32 offered, Llama-3: slide 21's AS SHIPPED cells. The runner is T196's
verbatim but the named lines (the two as-shipped cells, the names, the reading); the reader reports, never judges; the launcher waits
for T209 and runs two sessions; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t210_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t210_as_shipped.sh", "scripts/gated_t210_launch.sh", "docs/notes/t210_as_shipped_2026-11-01.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}ta_{st}.json" for s in ("r7", "u7") for st in ("s16b4", "s32b4")]
NAMED = ('case "$PHASE" in', "LOG=logs/t210_", 'mkdir "$LOCK"', 'say "T210', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t210-",
         'LIST="${LMP}${P}a_s16b4|4|stoch_a_w16|A ${LMP}${P}a_s32b4|4|stoch_a_w32|A"', ".venv/bin/python3 tools/t210_analysis.py", 'echo "=== T210 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class T210(unittest.TestCase):
    def test_the_runner_is_t196s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t196_wait_sweep.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        self.assertIn('A) run_cell "$ARM" "$MB" "$LD" "$CTRL_ENV $TIMERS_ENV $FIX_ENV";;', t)      # the as-shipped env: no rule, the copy fix
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_reader_reports_and_never_judges(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-01, before any arm ran"))
        self.assertEqual((T.PREFIXES, [s for s, _ in T.LOADS]), (("lm_r7", "lm_u7"), ["s16b4", "s32b4"]))
        self.assertEqual(T.SLIDE, {"s16b4": ("11.49", "9.75"), "s32b4": ("25.08", "21.91")})
        out = []
        self.assertEqual(T.report(("lm_zq", "lm_zr"), out=out.append), {})
        self.assertFalse(any("VERDICT" in l for l in out))

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T212 (FINISHED|NOT RUN)" logs/t212_launch.log', t)   # 11-01 evening: behind T212 (was T211); self.assertIn("RUNNER=scripts/t210_as_shipped.sh", t)
        self.assertIn('for SESSION in "llama3 r7 forward" "llama3 u7 reverse"; do', t); self.assertIn("logs/T210_HOLD", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ('"yes, run it"', "r7 (forward) and u7 (reverse)", "No bar", "Expectation, stated before the run"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
