"""T236 (Q14*, 11-08) -- Qwen3-14B's second session: T232's launcher with the pilot skipped (T232's constants exported), q6 only, after T229;
its own markers; the watchdog entry; the registration precedes the session."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
import registration_order as RO  # noqa: E402

L, NOTE = "scripts/gated_t236_launch.sh", "docs/notes/t236_qwen314_q6_2026-11-08.md"
ARMS = [f"results/prefetch_ceiling/lm_q6y{k}_s16b4.json" for k in "naezpgcdf"]


def _read(p):
    with open(os.path.join(REPO, p)) as fh:
        return fh.read()


class T236(unittest.TestCase):
    def test_the_launcher(self):
        t = _read(L)
        self.assertIn("PRED=T229; PREDLOG=logs/t229_launch.log", t); self.assertIn("RUNNER=scripts/t232_qwen314_at16.sh", t)
        self.assertIn('export RLKV_T232_OFF_C="RLKV_SCHED_OFFLINE_P_US=404 RLKV_SCHED_OFFLINE_RS_MBPS=805"', t)   # the pilot is T232's: skipped here
        self.assertIn("RLKV_T236_SESSIONS:-qwen314 q6 reverse", t); self.assertNotIn("RLKV_T232_SESSIONS", t)
        self.assertIn("logs/T236_HOLD", t); self.assertIn("=== T236 FINISHED", t); self.assertIn("=== T236 NOT RUN", t); self.assertIn("logs/t236_launch.log", t)
        self.assertIn("tools/t232_analysis.py lm_p6 lm_q6", t); self.assertNotIn("git merge", t)
        for a in ARMS:
            self.assertIn(os.path.basename(a)[:-5], t)
        self.assertNotIn("lm_p6yn_s16b4", t.split("for A in")[1].split("\n")[0])                     # p6's names are banked: not re-checked
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)
        self.assertIn('"scripts/gated_t236_launch.sh|logs/t236_launch.log|=== T236 FINISHED"', _read("tools/launcher_watchdog.sh"))
        self.assertNotIn('"scripts/gated_t234_launch.sh|', _read("tools/launcher_watchdog.sh"))         # the Gemma task left the chain (the user, 11-08)

    def test_the_registration(self):
        n = _read(NOTE)
        for s in ("q6 reverse", "404", "805", "best of all", "Fails if", "T229", "both sessions"):
            self.assertIn(s, n, s)
        self.assertEqual(RO.banked_before(NOTE, ARMS), []); self.assertEqual(RO.banked_before(L, ARMS), [])


if __name__ == "__main__":
    unittest.main()
