"""T199 (10-26) -- the gated timing choice with the plain preload's CPU room, Llama-3 at up to 32 offered. The runner is T196's
verbatim but the named lines (one schedule, the wide-pin env, the cells, the names, the reading); the launcher waits for T198; the
registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t199_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R196, L = "scripts/t199_pin_half.sh", "scripts/t196_wait_sweep.sh", "scripts/gated_t199_launch.sh"
NOTE = "docs/notes/t199_pin_half_2026-10-26.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_s32b4.json" for s in ("q5", "r5") for k in "zpw"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t196s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t199_pin_half.sh")
        theirs = _body(_read(R196), "#   usage: scripts/t196_wait_sweep.sh")
        added = [l[2:] for l in difflib.ndiff(theirs, ours) if l.startswith("+ ")]
        named = ("PHASE=${1:?llama3}; SUFFIX=${2:?suffix, e.g. q5}", 'case "$PHASE" in llama3)', "LOG=logs/t199_pin_half_", 'mkdir "$LOCK"', "for S in stoch_a_w32; do",
                 'W_ENV="${O_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"', 'case "$W_ENV" in', 'say "T199 the timing choice',
                 "    nohup systemd-run --user --scope --quiet --unit=rlkv-t199-", 'LIST="${LMP}${P}z_s32b4|4|stoch_a_w32|Z ${LMP}${P}p_s32b4', '    W) run_cell',
                 '    *w_*) say', ".venv/bin/python3 tools/t199_analysis.py", 'echo "=== T199 COMPLETE')
        hit = [next((i for i, n in enumerate(named) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None]); self.assertEqual(sorted(set(hit)), list(range(len(named))), added)
        r = subprocess.run(["bash", "-c", next(l for l in ours if l.startswith('O_ENV="')).replace("$F_ENV", "RLKV_PREFETCH_PIN_FRAC=0.25 X=1") + "\n"
                            + next(l for l in ours if l.startswith('W_ENV="')) + '\necho "$W_ENV"'], capture_output=True, text=True)
        self.assertIn("RLKV_PREFETCH_PIN_FRAC=0.5", r.stdout); self.assertNotIn("PIN_FRAC=0.25", r.stdout)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))


class TheReaderTheLauncherTheNote(unittest.TestCase):
    def test_the_bars_the_launcher_and_the_registration(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-26, before any arm ran"))
        out = []
        self.assertEqual(T.report(["lm_zx", "lm_zy"], out=out.append), ([None, None], [None, None]))
        t = _read(L)
        self.assertIn('until grep -qE "=== T198 (FINISHED|NOT RUN)" logs/t198_launch.log', t)
        self.assertLess(t.index("T.answer_check()"), t.index('tools/chain_gate.sh "$RUNNER"')); self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "llama3 q5 forward" "llama3 r5 reverse"; do', t); self.assertIn("RUNNER=scripts/t199_pin_half.sh", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t199_analysis.py lm_q5 lm_r5", t); self.assertIn('echo "=== T199 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("(w - z) < -300 ms in both sessions", "(w - p) <= +300 ms in both sessions", "q5 (cells forward) and r5 (reverse)", "after T198's",
                  "Expectation, stated before the run", "Add all three", "RLKV_PREFETCH_PIN_FRAC=0.25"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
