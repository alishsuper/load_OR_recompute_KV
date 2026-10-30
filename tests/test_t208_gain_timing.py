"""T208 (10-30) -- the gated timing choice with the plain preload's pin at up to 8 and up to 16 offered (slide 21's empty cells). The
runner is T199's verbatim but the named lines (two schedules, four cells -- redesigned before any arm ran, the plain preload's arms
dropped -- the names, the reading); the reader reads T199's bar (1) per load; the launcher waits for T207 and runs two sessions; the registration precedes every arm."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t208_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, L, NOTE = "scripts/t208_gain_timing.sh", "scripts/gated_t208_launch.sh", "docs/notes/t208_gain_timing_2026-10-30.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}t{k}_{st}.json" for s in ("n7", "o7") for st in ("s8b4", "s16b4") for k in "zw"]
NAMED = ('case "$PHASE" in', "LOG=logs/t208_", 'mkdir "$LOCK"', "for S in stoch_a stoch_a_w16; do   # T208", 'say "T208',
         "    nohup systemd-run --user --scope --quiet --unit=rlkv-t208-", 'LIST="${LMP}${P}z_s8b4|4|stoch_a|Z', ".venv/bin/python3 tools/t208_analysis.py",
         'echo "=== T208 COMPLETE')


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith("#   usage: scripts/")) + 1:]


class TheRunner(unittest.TestCase):
    def test_it_is_t199s_but_the_named_lines(self):
        added = [l[2:] for l in difflib.ndiff(_body(_read("scripts/t199_pin_half.sh")), _body(_read(R))) if l.startswith("+ ")]
        hit = [next((i for i, n in enumerate(NAMED) if l.startswith(n)), None) for l in added]
        self.assertNotIn(None, hit, [l for l, h in zip(added, hit) if h is None])
        self.assertEqual(sorted(set(hit)), list(range(len(NAMED))))
        t = _read(R)
        lst = next(l for l in t.split("\n") if l.startswith('LIST="'))
        for st, sched in (("s8b4", "stoch_a"), ("s16b4", "stoch_a_w16")):
            for k, kind in (("z", "Z"), ("w", "W")):
                self.assertIn("${LMP}${P}%s_%s|4|%s|%s" % (k, st, sched, kind), lst)
        self.assertNotIn("p_s", lst)                                                                  # 10-30: the plain preload's arms dropped (its cells exist)
        self.assertIn('W_ENV="${O_ENV/RLKV_PREFETCH_PIN_FRAC=0.25/RLKV_PREFETCH_PIN_FRAC=0.5}"', t)            # T199's env, kept
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)
        self.assertTrue(os.access(os.path.join(REPO, R), os.X_OK))


class TheReaderTheLauncherTheNote(unittest.TestCase):
    def test_the_bars_per_load(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-30, before any arm ran"))
        self.assertEqual(T.LOADS, (("s8b4", "up to 8 offered"), ("s16b4", "up to 16 offered"))); self.assertEqual(T.BAND, 300.0)
        out = []
        v = T.report(["lm_zq", "lm_zr"], out=out.append)
        self.assertEqual(v, {"s8b4": "PENDING", "s16b4": "PENDING"})

    def test_the_launcher_and_the_registration(self):
        t = _read(L)
        self.assertIn('until grep -qE "=== T207 (FINISHED|NOT RUN)" logs/t207_launch.log', t)
        self.assertLess(t.index("=== T207 (FINISHED|NOT RUN)"), t.index('tools/chain_gate.sh "$RUNNER"')); self.assertNotIn("git merge", t)
        self.assertIn('for SESSION in "llama3 n7 forward" "llama3 o7 reverse"; do', t); self.assertIn("RUNNER=scripts/t208_gain_timing.sh", t)
        self.assertIn("logs/T208_HOLD", t); self.assertIn("logs/T208_RESUME", t); self.assertNotIn("T207_HOLD", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn("tools/t208_analysis.py lm_n7 lm_o7", t); self.assertIn('echo "=== T208 FINISHED', t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        n = _read(NOTE)
        for s in ("can we\nfill them before the meeting?", "please redesign the tasks", "n7 (forward) and o7 (reverse)", "Expectation, stated before the run", "filled only on the\nuser's release"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
