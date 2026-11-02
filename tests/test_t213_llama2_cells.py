"""T213 (11-02) -- slide 21's five Llama-2 cells (LMCache as shipped at 16 and 32, the plain preload at 32). The runner is T211's
verbatim but the named lines (three cells, the names, the reading); the reader fills cells with no bar; the launcher waits for T214 and
takes its sessions from an environment variable; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t213_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t213_llama2_cells.sh", "scripts/gated_t213_launch.sh", "docs/notes/t213_llama2_cells_2026-11-02.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l{k}.json" for s in ("z7", "d8") for k in ("a_s16b4", "a_s32b4", "p_s32b4")]
NAMED = ("LOG=logs/t213_", 'mkdir "$LOCK"', 'say "T213 slide 21', "    nohup systemd-run --user --scope --quiet --unit=rlkv-t213-",
         'LIST="${LMP}${P}a_s16b4|4|stoch_a_w16|A ${LMP}${P}a_s32b4|4|stoch_a_w32|A ${LMP}${P}p_s32b4', ".venv/bin/python3 tools/t213_analysis.py",
         'echo "=== T213 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class T213(unittest.TestCase):
    def test_the_runner_is_t211s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t211_llama2_load.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        self.assertIn('LIST="${LMP}${P}a_s16b4|4|stoch_a_w16|A ${LMP}${P}a_s32b4|4|stoch_a_w32|A ${LMP}${P}p_s32b4|4|stoch_a_w32|P"', t)
        self.assertIn('    A) run_cell "$ARM" "$MB" "$LD" "$CTRL_ENV $TIMERS_ENV $FIX_ENV";;', t)                         # as shipped: no rule
        self.assertIn('    P) run_cell "$ARM" "$MB" "$LD" "$RULE_ENV_P $PREFETCH_ENV"', t)                                # the plain preload's env
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))

    def test_the_cells_and_no_bar(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-11-02, before any arm ran"))
        self.assertEqual([c[:2] for c in T.CELLS], [("s16b4", "a"), ("s32b4", "a"), ("s32b4", "p")]); self.assertEqual(T.LETTER, "l")
        self.assertEqual(T.SLIDE_RULE, {"s16b4": "19.33", "s32b4": "42.48"})
        out = []
        self.assertEqual(T.report(("lm_zq", "lm_zr"), out=out.append), {})
        self.assertEqual(sum("PENDING" in l for l in out), 3)

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T214 (FINISHED|NOT RUN)" logs/t214_launch.log', t); self.assertIn("RUNNER=scripts/t213_llama2_cells.sh", t)
        self.assertIn("RLKV_T213_SESSIONS:-llama z7 forward|llama d8 reverse", t); self.assertIn("logs/T213_HOLD", t); self.assertNotIn("git merge", t)
        self.assertIn("for S in stoch_a_w16 stoch_a_w32; do", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ('"run it"', "z7 (forward", "d8 (reverse", "No bar", "T214", "one run"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
