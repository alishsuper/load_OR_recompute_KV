"""T167 (10-15) -- the rule against never-load and LMCache as shipped, on the fixed copy. The runner is T146's verbatim but the named
lines (three arms at the busy load, the fix in every arm and its banner checked by effect); the reader's verdict words and its replay
of T146's session w1 (+6 ms, flagged for the missing fix); the registration precedes every arm; the launcher waits for T166."""
import difflib
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import analyze_rule_on_fixed_copy as T  # noqa: E402
import registration_order as RO  # noqa: E402

R, R146, L = "scripts/t167_rule_fixed.sh", "scripts/t146_never_load.sh", "scripts/gated_t167_launch.sh"
NOTE = "docs/notes/t167_rule_fixed_copy_2026-10-15.md"
ARMS = [f"results/prefetch_ceiling/lm_{s}{p}{k}_s8b4.json" for s in ("e6", "f6") for p in ("l", "q") for k in ("n", "z", "a")]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:]


class TheRunner(unittest.TestCase):
    def test_t146s_machinery_but_the_named_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t167_rule_fixed.sh")
        theirs = _body(_read(R146), "#   usage: scripts/t146_never_load.sh")
        d = list(difflib.ndiff(theirs, ours))
        added = [l[2:] for l in d if l.startswith("+ ")]
        self.assertIn('LIST="${LMP}${P}n_s8b4|4|stoch_a|N ${LMP}${P}z_s8b4|4|stoch_a|Z ${LMP}${P}a_s8b4|4|stoch_a|A"', added)
        self.assertIn('    N) run_cell "$ARM" "$MB" "$LD" "$TIMERS_ENV $MINRET_ENV $FIX_ENV";;', added)
        self.assertIn('    A) run_cell "$ARM" "$MB" "$LD" "$CTRL_ENV $TIMERS_ENV $FIX_ENV";;', added)
        self.assertTrue(any("$RULE_ENV $FIX_ENV" in l for l in added))
        self.assertEqual(sum("RLKV FUSED COPY FIX ACTIVE" in l for l in added), 3)     # milestone, finished arm, the shipped arm's report
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, R)]).returncode, 0)


class TheReader(unittest.TestCase):
    def test_the_verdict_words(self):
        self.assertEqual(T.never_word_llama(300), "tie"); self.assertEqual(T.never_word_llama(301), "slower")
        self.assertEqual(T.never_word_qwen(-301), "faster"); self.assertEqual(T.never_word_qwen(-300), "not")
        self.assertEqual([T.shipped_word(x) for x in (-301, 0, 301)], ["beats", "ties", "loses"])
        self.assertEqual(T.verdict(["tie", "tie"], "tie", "slower"), "CONFIRMS")
        self.assertEqual(T.shipped_verdict(["beats", "beats"]), "BEATS"); self.assertEqual(T.shipped_verdict(["beats", "ties"]), "INCONCLUSIVE")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "results", "prefetch_ceiling", "lm_w1ln_s8b4.json")), "T146's arms not on this tree")
    def test_the_replay_of_t146_w1(self):
        n, z = T.arm("lm_w1", "llama", "n"), T.arm("lm_w1", "llama", "z")
        self.assertEqual(round(T.diff(z, n)[0]), 6)                                  # T146's note: +6 ms at the anchor load
        self.assertIn("the fused-copy fix's banner is not in the serve log", n["bad"])


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_the_note_before_any_arm_and_the_launcher_after_t166(self):
        n = _read(NOTE)
        for s in ("d_never <= +300", "d_never < -300", "BEATS", "TIES", "LOSES", "e6", "f6", "RLKV_FUSED_COPY_FIX=1"):
            self.assertIn(s, n, s)
        t = _read(L)
        self.assertIn('until grep -qE "=== T166 (FINISHED|NOT RUN)" logs/t166_launch.log', t)
        self.assertLess(t.index("=== T166 (FINISHED|NOT RUN)"), t.index("chain_gate.sh"))
        for s in ("llama e6 forward", "llama f6 reverse", "qwen e6 forward", "qwen f6 reverse"):
            self.assertIn(s, t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
