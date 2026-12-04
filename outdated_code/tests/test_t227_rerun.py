"""T227 (11-05) -- finish H: another user's GPU process voided H's two decision-2 arms of x3 (16:18, 17:45) and the second alert stopped
H's launcher before y3. The launcher keeps the voided runs' logs, re-runs the two x3 cells at 8 GB, runs the futility check, then y3 if it
says CONTINUE, re-reads H and releases Q's hold."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
import registration_order as RO  # noqa: E402

L, NOTE = "scripts/gated_t227_launch.sh", "docs/notes/t227_x3tg_rerun_2026-11-05.md"
ARMS = ["results/prefetch_ceiling/lm_x3tg_s32b4.json", "results/prefetch_ceiling/lm_x3td_s32b4.json"] + [f"results/prefetch_ceiling/lm_y3t{k}_s32b4.json" for k in "naezpgcd"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


class T227(unittest.TestCase):
    def test_the_launcher(self):
        t = _read(L)
        self.assertIn("PRED=T222; PREDLOG=logs/t222_launch.log", t); self.assertIn("RUNNER=scripts/t222_shared_up32.sh", t)
        self.assertIn('RLKV_T222_CPU_GB=8 RLKV_T155_CELLS="tg_s32b4 td_s32b4" bash "$RUNNER" llama3 x3 forward', t)
        self.assertIn('FUT=$(.venv/bin/python3 tools/t222_analysis.py --futility lm_x3', t); self.assertIn('RLKV_T222_CPU_GB=8 bash "$RUNNER" llama3 y3 reverse', t)
        self.assertIn("STOP) say", t)
        self.assertIn('[ -f "$f" ] && [ ! -f "$f.void1" ] && cp -p "$f" "$f.void1"', t); self.assertIn("logs/t222_shared_up32_x3llama3_chain.log", t)
        self.assertIn("rm -f logs/T225_HOLD", t); self.assertIn("=== T227 FINISHED", t); self.assertIn("logs/T227_HOLD", t); self.assertNotIn("git merge", t)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t227_launch.sh|logs/t227_launch.log|=== T227 FINISHED"', _read("tools/launcher_watchdog.sh"))

    def test_the_registration(self):
        n = _read(NOTE)
        for s in ("16:18", "17:45", "VOID BY SUBSTRATE", "tg_s32b4", "td_s32b4", "8 GB", "futility", "y3", "T225_HOLD", "Fails if"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
