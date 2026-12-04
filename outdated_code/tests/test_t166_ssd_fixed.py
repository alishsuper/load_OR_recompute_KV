"""T166 (10-15) -- slide 4's SSD cells on the fixed copy. The runner is T160's SSD runner verbatim but the named lines (three cells,
the fix in the arms' env and its banner checked by effect); the reader refuses an arm without the fix (T160's unfixed arm); the
registration precedes every arm; the launcher waits for T165."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t166_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R160, L = "scripts/t166_ssd_fixed.sh", "scripts/t160_ssd_batch8.sh", "scripts/gated_t166_launch.sh"
NOTE = "docs/notes/t166_ssd_cells_fixed_copy_2026-10-15.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}l_{c}.json" for s in ("c5", "d5") for c in ("s8b4", "s32b4", "s32b8")]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t160s_ssd_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t166_ssd_fixed.sh")
        theirs = _body(_read(R160), "#   usage: scripts/t160_ssd_batch8.sh")
        d = list(difflib.ndiff(theirs, ours))
        added = [l[2:] for l in d if l.startswith("+ ")]
        self.assertIn('LIST="${LMP}l_s8b4|4|stoch_a|hiloc4800L|1000 ${LMP}l_s32b4|4|stoch_a_w32|hiloc4800L|1000 ${LMP}l_s32b8|8|stoch_a_w32|hiloc4800L|1000"', added)
        self.assertIn('ENV_ARMS="$TIMERS_ENV $MEASURE_ENV_L $RULE_ENV $COIN_ENV $FIX_ENV"', added)
        self.assertEqual(sum("RLKV FUSED COPY FIX ACTIVE" in l for l in added), 2)
        body = "\n".join(ours)
        self.assertNotIn("RLKV_T160_SSD_CONTROL", body)
        for keep in ("pagecache_evictor.py", "EVICTOR NOT EVICTING", "RLKV_SCHED_COIN=0.5"):
            self.assertIn(keep, body, keep)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_cells_and_their_earlier_values(self):
        self.assertEqual([c[0] for c in T.CELLS], ["s8b4", "s32b4", "s32b8"])
        self.assertEqual([c[2] for c in T.CELLS], [655, 667, 691])

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_n8l_s32b8.log")), "banked logs not on this tree")
    def test_an_unfixed_arm_is_refused(self):
        arm, v, share, bad = T.arm_cell("lm_n8", "s32b8")
        self.assertIn("the fused-copy fix's banner is not in the serve log", bad)


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_the_note_before_any_arm_and_the_launcher_after_t165(self):
        n = _read(NOTE)
        for s in ("mean / P90 / max", "c5 (seed 621", "d5 (seed 622", "655", "667", "691", "RLKV_FUSED_COPY_FIX=1"):
            self.assertIn(s, n, s)
        t = _read(L)
        self.assertIn('until grep -qE "=== T165 (FINISHED|NOT RUN)" logs/t165_launch.log', t)
        self.assertLess(t.index("=== T165 (FINISHED|NOT RUN)"), t.index("chain_gate.sh"))
        self.assertIn('"c5 621 forward" "d5 622 reverse"', t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
