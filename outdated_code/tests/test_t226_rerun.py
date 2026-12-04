"""T226 (11-05) -- the re-run of T221's gated arm under the shared-host ceiling: the launcher waits for Q (T225), keeps the failed run's
logs, runs T221's runner on the one cell, re-reads T221 and T220; the registration precedes the arm."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
import registration_order as RO  # noqa: E402

L, NOTE = "scripts/gated_t226_launch.sh", "docs/notes/t226_gated_rerun_2026-11-05.md"
ARMS = ["results/prefetch_ceiling/lm_t8tg_s16b4.json"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


class T226(unittest.TestCase):
    def test_the_launcher(self):
        t = _read(L)
        self.assertIn("PRED=T225; PREDLOG=logs/t225_launch.log", t); self.assertIn("RUNNER=scripts/t221_shared_room.sh", t)
        self.assertIn('RLKV_T155_CELLS="tg_s16b4" bash "$RUNNER" llama3 t8 reverse', t)
        self.assertIn('grep -q "P_BAND_SHARED = (100, 2000)" tools/effect_gate.py', t)
        self.assertIn('[ -f "$f" ] && [ ! -f "$f.failed1" ] && cp -p "$f" "$f.failed1"', t)
        self.assertIn("tools/analyze_both_decisions_shared_host.py lm_s8 lm_t8", t); self.assertIn("=== T226 FINISHED", t); self.assertIn("logs/T226_HOLD", t)
        self.assertNotIn("git merge", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t226_launch.sh|logs/t226_launch.log|=== T226 FINISHED"', _read("tools/launcher_watchdog.sh"))

    def test_the_registration(self):
        n = _read(NOTE)
        for s in ("1,047", "2,000", "tg_s16b4", "T221's env verbatim", "a day later", "Fails if"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
