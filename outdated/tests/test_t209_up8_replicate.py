"""T209 (10-31) -- a replicate of T208's up-to-8 pair: T208's runner unchanged on its two up-to-8 cells (session p7); the reader judges
T199's bar (1) on p7 and pools the slide's cells over the clean pairs, its stall check flagging o7's rule arm; the registration precedes
every arm."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t209_analysis as T  # noqa: E402
import registration_order as RO  # noqa: E402

L, NOTE = "scripts/gated_t209_launch.sh", "docs/notes/t209_up8_replicate_2026-10-31.md"
ARMS = ["results/prefetch_ceiling/lm_p7tz_s8b4.json", "results/prefetch_ceiling/lm_p7tw_s8b4.json"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


class T209(unittest.TestCase):
    def test_the_launcher_runs_t208s_runner_on_the_up_to_8_cells(self):
        t = _read(L)
        self.assertIn("RUNNER=scripts/t208_gain_timing.sh", t); self.assertIn('RLKV_T167_CELLS="tz_s8b4 tw_s8b4" bash "$RUNNER"', t)
        self.assertIn('for SESSION in "llama3 p7 forward"; do', t); self.assertIn('until grep -qE "=== T208 (FINISHED|NOT RUN)" logs/t208_launch.log', t)
        self.assertIn("logs/T209_HOLD", t); self.assertIn('echo "=== T209 FINISHED', t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertIn('*" ${1#$LMP} "*', _read("scripts/t208_gain_timing.sh"))                     # the runner's own cell filter
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)

    def test_the_bar_and_the_pooling(self):
        self.assertTrue(T.REGISTRATION.startswith("2026-10-31, before any arm ran"))
        self.assertEqual((T.CLEAN, T.BESIDE, T.NEW, T.STATE, T.BAND), (("lm_n7",), ("lm_o7",), "lm_p7", "s8b4", 300.0))
        self.assertEqual((T.single(None), T.single(-534), T.single(-299)), ("PENDING", "CONFIRMS", "REFUTES"))
        self.assertIsNone(T.stalled("lm_zq"))

    def test_the_registration_precedes_every_arm(self):
        n = _read(NOTE)
        for s in ('"go for it"', "p7 (forward", "Stated before the run, for the slide", "Expectation, stated before the run"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
