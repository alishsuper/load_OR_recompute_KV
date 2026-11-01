"""T211 (11-01) -- the timing choice at longer waits on Llama-2 (slide 21's Llama-2 rows). The runner is T208's verbatim but the named
lines (Llama-2, the two schedules, five cells, the names, the reading); the reader judges T199's bar (1) per load and reports the plain
preload beside; the launcher waits for T209 and runs two sessions; T210 is queued behind it; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t211_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t211_llama2_load.sh", "scripts/gated_t211_launch.sh", "docs/notes/t211_llama2_load_2026-11-01.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}_s16b4.json" for s in ("v7", "w7") for k in "zpw"] + \
       [f"results/prefetch_ceiling/lm_{s}l{k}_s32b4.json" for s in ("v7", "w7") for k in "zw"]
NAMED = ("PHASE=${1:?llama}", 'case "$PHASE" in', "LOG=logs/t211_", 'mkdir "$LOCK"', "for S in stoch_a_w16 stoch_a_w32; do   # T211", 'say "T211',
         "    nohup systemd-run --user --scope --quiet --unit=rlkv-t211-", 'LIST="${LMP}${P}z_s16b4|4|stoch_a_w16|Z ${LMP}${P}p_s16b4|4|stoch_a_w16|P',
         ".venv/bin/python3 tools/t211_analysis.py", 'echo "=== T211 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class T211(unittest.TestCase):
    def test_the_runner_is_t208s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t208_gain_timing.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        self.assertIn('if [ "$PHASE" = llama3 ]; then P=t; else P=l; fi', t)                               # Llama-2's letter l
        self.assertIn('W_ENV="${O_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"', t)            # T199's env, kept
        self.assertIn('P) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $PREFETCH_ENV"', t)                       # the plain preload's env
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_bar_per_load_and_the_preload_beside(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-01, before any arm ran"))
        self.assertEqual([(s, k) for s, _, k in T.LOADS], [("s16b4", ("z", "p", "w")), ("s32b4", ("z", "w"))]); self.assertEqual((T.LETTER, T.BAND), ("l", 300.0))
        out = []
        self.assertEqual(T.report(("lm_zq", "lm_zr"), out=out.append), {"s16b4": "PENDING", "s32b4": "PENDING"})

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T209 (FINISHED|NOT RUN)" logs/t209_launch.log', t); self.assertIn("RUNNER=scripts/t211_llama2_load.sh", t)
        self.assertIn('for SESSION in "llama v7 forward" "llama w7 reverse"; do', t); self.assertIn("logs/T211_HOLD", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('until grep -qE "=== T212 (FINISHED|NOT RUN)" logs/t212_launch.log', _read("scripts/gated_t210_launch.sh"))   # T210 behind T212 (was T211; 11-01 evening)
        n = _read(NOTE)
        for s in ('"register t211"', "v7 (forward) and w7 (reverse)", "Expectation, stated before the run", "Fails if", "T210"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
