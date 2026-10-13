"""T158 (10-13) -- the GPU-hit term under overload, read after the wait: the runner (T149's machinery verbatim but the listed
changes), the reader, the registration and its order, the launcher."""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t158_analysis as Z  # noqa: E402
import registration_order as RO  # noqa: E402

R, R149, L = "scripts/t158_gpu_term_powered.sh", "scripts/t149_terms.sh", "scripts/gated_t158_launch.sh"
NOTE = "docs/notes/t158_gpu_hit_after_the_wait_2026-10-13.md"


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


def _body(text, usage):
    lines = text.split("\n")
    return "\n".join(lines[next(i for i, l in enumerate(lines) if l.startswith(usage)) + 1:])


class TheRunner(unittest.TestCase):
    BACK = [
        ('case "$TERM" in gpu) ;; *) echo "T158 runs the gpu term only"; exit 2;; esac', 'case "$TERM" in gpu|cpu) ;; *) echo "term must be gpu or cpu"; exit 2;; esac'),
        ("t158_gpu_${SUFFIX}", "t149_terms_${SUFFIX}"), ("another t158 chain", "another t149 chain"),
        ("rlkv-t158-", "rlkv-t149-"), ("RLKV_T158_CELLS", "RLKV_T149_CELLS"),
        ('ENV_ARMS="$TIMERS_ENV $MINRET_ENV RLKV_ADMIT_LOG=1"', 'ENV_ARMS="$TIMERS_ENV $MINRET_ENV"'),
        ('tools/t158_analysis.py "$LMP" --phase "$PHASE"', 'tools/t149_analysis.py "$LMP" --phase "$PHASE" --term "$TERM"'),
        ("tools/t158_analysis.py is written", "tools/t149_analysis.py is written"), ("=== T158 COMPLETE", "=== T149 COMPLETE"),
    ]

    def test_the_machinery_is_t149s_verbatim_but_the_listed_lines(self):
        ours = _body(_read(R), "#   usage: scripts/t158_gpu_term_powered.sh")
        theirs = _body(_read(R149), "#   usage: scripts/t149_terms.sh")
        for a, b in self.BACK:
            self.assertIn(a, ours, a); ours = ours.replace(a, b)
        diff = [(x, y) for x, y in zip(ours.split("\n"), theirs.split("\n")) if x != y]
        self.assertEqual(len(ours.split("\n")), len(theirs.split("\n")))
        self.assertEqual(len(diff), 2, [d[0][:80] for d in diff])
        self.assertTrue(diff[0][0].startswith('say "T158 the GPU-hit term under overload'))
        self.assertEqual(diff[1][0], 'LIST="${LMP}${P}${T}_s32b4|4|stoch_a_w32|$PCF|1000|$WA|0.5"')

    def test_it_parses(self):
        for p in (R, L):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, p)]).returncode, 0, p)


class TheReader(unittest.TestCase):
    def test_the_last_admit_line_gives_the_wait(self):
        t = ("RLKV-ADMIT req=cmpl-rlkv000004-0-a admit_ms=10\nRLKV-ADMIT req=cmpl-rlkv000004-0-a admit_ms=41000\n"
             "RLKV-ADMIT req=cmpl-rlkv000005-0-b admit_ms=-1\n")
        self.assertEqual(Z.admits(t), {"rlkv000004": 41000, "rlkv000005": -1})

    def test_sides_after_subtract_the_wait_and_count_unknowns(self):
        feed = {"rlkv000001": 41.0, "rlkv000002": 42.5, "rlkv000003": 9.0}
        twins = {"rlkv000001": (3000, True), "rlkv000002": (3000, False), "rlkv000003": (3000, True)}
        hit, miss, shared, unknown = Z.sides_after(feed, twins, {"rlkv000001": 40000, "rlkv000002": 40000})
        self.assertEqual((hit, miss, shared, unknown), ([1000.0], [2500.0], 3000, 1))

    def test_the_verdict_needs_two_sessions(self):
        self.assertEqual(Z.verdict(["above0", "above0"], "above0", "below0"), "CONFIRMS")
        self.assertEqual(Z.verdict(["above0", "open"], "above0", "below0"), "INCONCLUSIVE")
        self.assertTrue(Z.verdict(["above0", None], "above0", "below0").startswith("PENDING"))

    def test_the_workload_is_the_half_hit_twins(self):
        self.assertEqual((Z.workload("llama"), Z.workload("qwen")), ("hiloc4800LGh50", "hiloc4800QGh50"))
        self.assertEqual(Z.X.arm_name("lm_a7", "qwen", "gpu", "s32b4"), "lm_a7qg_s32b4")


class TheRegistrationAndTheLauncher(unittest.TestCase):
    ARMS = [f"results/prefetch_ceiling/lm_a{k}{m}g_s32b4.json" for k in (7, 8) for m in "lq"]

    def test_the_note_fixes_the_bar_before_any_arm(self):
        n = _read(NOTE)
        for s in ("wholly above 0", "wholly below 0", "150", "admit_ms", "571", "572", "0.5"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, self.ARMS), [])

    def test_the_launcher_waits_on_t155b_merges_t158_and_runs_four_sessions(self):
        t = _read(L)
        self.assertIn('grep -qE "=== T155B (FINISHED|NOT RUN)" logs/t155b_launch.log', t)
        self.assertIn("BRANCH=t158\n", t); self.assertIn("logs/T158_HOLD", t)
        for s in ("llama a7 571 forward", "llama a8 572 reverse", "qwen a7 571 forward", "qwen a8 572 reverse"):
            self.assertIn(s, t)
        self.assertIn('bash "$RUNNER" "$PHASE" gpu "$SFX" "$SEED" "$ORDER"', t)
        self.assertEqual(RO.banked_before(L, self.ARMS), [])


if __name__ == "__main__":
    unittest.main()
