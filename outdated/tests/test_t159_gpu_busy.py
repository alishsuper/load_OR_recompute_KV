"""T159 (10-14) -- the GPU-hit term at the busy load, read after the wait: T158's runner verbatim but the listed lines, the
reader's --state, the registration's order, the launcher."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t158_analysis as Z  # noqa: E402
import registration_order as RO  # noqa: E402

R, R158, L = "scripts/t159_gpu_term_busy.sh", "scripts/t158_gpu_term_powered.sh", "scripts/gated_t159_launch.sh"
NOTE = "docs/notes/t159_gpu_hit_busy_after_the_wait_2026-10-14.md"
ARMS = ["results/prefetch_ceiling/lm_a9lg_s8b4.json", "results/prefetch_ceiling/lm_b9lg_s8b4.json",
        "results/prefetch_ceiling/lm_a9qg_s8b4.json", "results/prefetch_ceiling/lm_b9qg_s8b4.json"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return "\n".join(lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:])


class TheRunner(unittest.TestCase):
    BACK = [('echo "T159 runs the gpu term only"', 'echo "T158 runs the gpu term only"'), ("t159_gpu_${SUFFIX}", "t158_gpu_${SUFFIX}"),
            ("another t159 chain", "another t158 chain"), ("rlkv-t159-", "rlkv-t158-"), ("RLKV_T159_CELLS", "RLKV_T158_CELLS"),
            ('--phase "$PHASE" --state s8b4 >> $LOG', '--phase "$PHASE" >> $LOG'), ("=== T159 COMPLETE", "=== T158 COMPLETE")]

    def test_the_machinery_is_t158s_verbatim_but_the_cell_and_the_names(self):
        ours = _body(_read(R), "#   usage: scripts/t159_gpu_term_busy.sh")
        theirs = _body(_read(R158), "#   usage: scripts/t158_gpu_term_powered.sh")
        for a, b in self.BACK:
            self.assertIn(a, ours, a); ours = ours.replace(a, b)
        diff = [(x, y) for x, y in zip(ours.split("\n"), theirs.split("\n")) if x != y]
        self.assertEqual(len(ours.split("\n")), len(theirs.split("\n")))
        self.assertEqual(len(diff), 2, [d[0][:80] for d in diff])
        self.assertTrue(diff[0][0].startswith('say "T159 the GPU-hit term at the busy load'))
        self.assertEqual(diff[1][0], 'LIST="${LMP}${P}${T}_s8b4|4|stoch_a|$PCF|1000|$WA|0.5"')

    def test_both_scripts_parse(self):
        for p in (R, L):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, p)]).returncode, 0, p)


class TheReader(unittest.TestCase):
    def test_the_state_option_names_the_busy_cell_and_keeps_t158s_default(self):
        self.assertEqual(Z.STATE, "s32b4")
        self.assertEqual(Z.STATE_NAMES["s8b4"], "busy")
        lines = []
        Z.session("lm_none", "llama", out=lines.append, state="s8b4")
        self.assertTrue(lines and lines[0].startswith("  busy lm_nonelg_s8b4"), lines)


class TheRegistrationAndTheLauncher(unittest.TestCase):
    def test_the_note_fixes_the_bar_before_any_arm(self):
        n = _read(NOTE)
        for s in ("wholly above 0", "wholly below 0", "150", "admit_ms", "591", "592", "s8b4"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), [])

    def test_the_launcher_runs_four_busy_sessions_with_no_predecessor_and_no_merge(self):
        t = _read(L)
        self.assertNotIn("BRANCH=", t); self.assertNotIn("T155B", t)
        for s in ("llama a9 591 forward", "llama b9 592 reverse", "qwen a9 591 forward", "qwen b9 592 reverse"):
            self.assertIn(s, t)
        self.assertIn('tools/t158_analysis.py lm_a9 lm_b9 --phase "$PHASE" --state s8b4', t)
        self.assertIn("logs/T159_HOLD", t); self.assertIn("=== T159 FINISHED", t)
        self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
