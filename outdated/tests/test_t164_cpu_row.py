"""T164 (10-15) -- slide 4's CPU-load row on the fixed copy. The runner is T160's verbatim but the named lines (the fix in the arms'
env and its banner checked by effect, the five cells, the end-of-arm gate from 100 requests); the reader refuses a cell without
the fix or faster than the link (the unfixed T149 / T156 arms fail both) and reads the saving per state; the registration
precedes every arm; the launcher runs four sessions."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t164_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R160, L = "scripts/t164_cpu_row_fixed.sh", "scripts/t160_batch8_terms.sh", "scripts/gated_t164_launch.sh"
NOTE = "docs/notes/t164_cpu_row_fixed_copy_2026-10-15.md"
CELLS = ("s0b4", "s1b4", "s8b4", "s32b4", "s32b8")
ARMS = [f"results/prefetch_ceiling/lm_{s}{p}c_{c}.json" for s in ("s7", "t7") for p in ("l", "q") for c in CELLS]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t160s_machinery_but_the_fix_the_cells_and_the_banner_check(self):
        ours = _body(_read(R), "#   usage: scripts/t164_cpu_row_fixed.sh")
        theirs = _body(_read(R160), "#   usage: scripts/t160_batch8_terms.sh")
        d = list(difflib.ndiff(theirs, ours))
        added = [l[2:] for l in d if l.startswith("+ ")]
        removed = [l[2:] for l in d if l.startswith("- ")]
        self.assertEqual(len(removed), 17, removed)
        for l in removed:                                   # what left is T160's names, cell, gpu twin check and reading -- no machinery
            self.assertTrue(any(k in l for k in ("t160", "T160", "s32b8|8", "twin", "TWIN", "-ge 300", "cpu|gpu", "ENV_ARMS", "fi", "t156_analysis", "t158_analysis")), l)
        self.assertTrue(any("RLKV_FUSED_COPY_FIX=1" in l and "ENV_ARMS" in l for l in added))
        self.assertEqual(sum("RLKV FUSED COPY FIX ACTIVE" in l for l in added), 2)       # each milestone, and the finished arm
        lst = [l for l in added if l.startswith('LIST="')]
        self.assertEqual(len(lst), 1)
        for c, sched, n in (("s0b4", "light_p15", "150"), ("s1b4", "light_p8", "150"), ("s8b4", "stoch_a", "500"),
                            ("s32b4", "stoch_a_w32", "500"), ("s32b8", "stoch_a_w32", "500")):
            self.assertIn(f"_{c}|{c[-1]}|{sched}|$PCF|{n}|$WA|0.5", lst[0], c)
        self.assertTrue(any('-ge 100 ]' in l for l in added))
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_floors_are_the_raw_link(self):
        self.assertAlmostEqual(T.floor_us("llama"), 262144 / 15.75e9 * 1e6, places=3)
        self.assertAlmostEqual(T.floor_us("qwen"), 57344 / 15.75e9 * 1e6, places=3)
        self.assertEqual([s for s, _ in T.STATES], list(CELLS))

    def test_the_verdict(self):
        self.assertEqual(T.verdict(["above0", "above0"]), "CONFIRMS")
        self.assertEqual(T.verdict(["below0", "below0"]), "REFUTES")
        self.assertEqual(T.verdict(["above0", "open"]), "INCONCLUSIVE")
        self.assertEqual(T.verdict(["above0"]), "PENDING")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_z1lc_s0b4.log")), "banked logs not on this tree")
    def test_the_unfixed_arms_are_refused_on_both_counts(self):
        for pre, st_ in (("lm_z1", "s0b4"), ("lm_k1", "s8b4")):
            arm, v, bad = T.copy_cell(pre, "llama", st_)
            self.assertTrue(any("banner" in b for b in bad), bad)
            self.assertTrue(any("below the link's raw floor" in b for b in bad), bad)


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_the_note_fixes_the_reading_before_any_arm(self):
        n = _read(NOTE)
        for s in ("mean / P90 / max", "3.64", "16.64", "**CONFIRMS**", "**REFUTES**", "611", "612", "light_p15"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), [])

    def test_the_launcher_runs_four_sessions(self):
        t = _read(L)
        for s in ("llama s7 611 forward", "llama t7 612 reverse", "qwen s7 611 forward", "qwen t7 612 reverse"):
            self.assertIn(s, t)
        self.assertIn('tools/t164_analysis.py lm_s7 lm_t7 --phase "$PHASE"', t)
        self.assertIn("lmcache_hook/rlkv_fused_copy.py", t); self.assertIn("=== T164 FINISHED", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
