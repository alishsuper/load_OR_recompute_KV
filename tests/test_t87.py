"""T87: the load rung on Qwen inside LMCache (cpu-only / disk / +both at 32:8), and its launcher (2026-09-11).

T84's machinery (Qwen constants) with T86's level knobs. Pins: the level, the flags it drives, the three arms in order,
the controls proved free of both mechanisms, the registration's three outcomes with T53's reference read from its
banked arms, the markers, every guard T84 has, and the launcher.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(REPO, "scripts", "t87_qwen_load.sh"); B = open(R, errors="ignore").read()
SIB = open(os.path.join(REPO, "scripts", "t84_stock_anchor_qwen.sh"), errors="ignore").read()
L = os.path.join(REPO, "scripts", "t87_launch.sh"); BL = open(L, errors="ignore").read()
GUARDS = ["tools/cool_down.sh auto 1200", "hw_etiquette.py", "tools/reap_shm.sh", "tools/device_reads.sh begin", "tools/effect_gate.py",
          "tools/arm_verdict.py", "--lmcache", "tools/arm_banked.sh", "hard_teardown", "Application startup complete", "PYTHONHASHSEED=0",
          "tier_ident.sh", 'LMV" = "0.5.4"', "MemorySwapMax=0", "check_mem_budget.py"]


class T87(unittest.TestCase):
    def test_hygiene(self):
        self.assertEqual(subprocess.run(["bash", "-n", R]).returncode, 0); self.assertTrue(os.access(R, os.X_OK))
        self.assertNotRegex(B, r"vllm serve"); self.assertNotRegex(B, r"bench_client\.py"); self.assertIn("V='vllm '", B)
        self.assertIn("logs/t87_qwen_load${SFX}_chain.log", B); self.assertIn("--unit=rlkv-t87-", B)
        code = "\n".join(l for l in B.split("\n") if not l.lstrip().startswith("#"))
        self.assertNotIn("t84_stock_anchor", code); self.assertNotIn("rlkv-t84-", code)

    def test_qwens_constants_and_the_heavy_level(self):
        for k in ("MODEL=Qwen/Qwen2.5-7B-Instruct", "TP=1", "KV_BYTES=3758096384", "PREFILL_US=240", "LM_DISK_GB=400", "hiloc4800/requests.jsonl", 'LEVELS="32:8"'):
            self.assertIn(k, B, k)
        self.assertEqual(B.count("--max-num-seqs ${LV_SEQS:-4}"), 2); self.assertIn("--concurrency ${LV_CONC:-8}", B)

    def test_three_arms_in_order_and_the_controls_are_controls(self):
        loop = B[B.index("for LV in $LEVELS; do"):]
        self.assertIn("LV_CONC=${LV%%:*}; LV_SEQS=${LV##*:}", loop)
        i1, i2, i3 = (loop.index(s) for s in ('lm_run ${LMP}c${LV_CONC}_cpuonly   0 "$CTRL_ENV"', 'lm_run ${LMP}c${LV_CONC}_disk      1 "$CTRL_ENV"', 'lm_run ${LMP}c${LV_CONC}_both      1 "$BOTH_ENV"'))
        self.assertLess(i1, i2); self.assertLess(i2, i3)
        self.assertNotIn("lm_run ${LMP}_stock", B)
        pre = B[B.index("PRE_OK=1"):B.index('if [ "$PRE_OK" != 1 ]')]
        self.assertIn('--env "$BOTH_ENV"', pre); self.assertEqual(pre.count("&& PRE_OK=0"), 2)
        ver = B[B.index("verify_qload() {"):B.index("verify_qload\n")]
        self.assertIn("which must be a control", ver); self.assertIn("it is not a policy", ver)

    def test_registration_three_outcomes_with_t53_read_from_its_arms(self):
        a = B[B.index("<<'PY2'"):]
        for s in ("t4 < -200 and z4 < -3", "abs(t4) <= 300", "t4 > 500", 'rows("lm_q1_cpuonly"), rows("lm_q1_disk"), rows("lm_q1_both")'):
            self.assertIn(s, a, s)
        self.assertLess(a.index("registered:"), a.index("for lv in LEVELS"))

    def test_markers_and_guards(self):
        for m in ("=== T87 COMPLETE ($ARMS) ===", "=== T87 FAILED:", "=== T87 NOT RUN:", "ARM_FAILED t87_qwen_load"):
            self.assertIn(m, B, m)
        self.assertNotIn("=== T84", B)
        self.assertEqual([g for g in GUARDS if g in SIB and g not in B], [])


class Launcher(unittest.TestCase):
    def test_launcher(self):
        self.assertEqual(subprocess.run(["bash", "-n", L]).returncode, 0); self.assertTrue(os.access(L, os.X_OK))
        self.assertNotRegex(BL, r"vllm serve"); self.assertIn("V='vllm '", BL); self.assertNotIn("git merge", BL)
        self.assertIn("SUFFIX=qL", BL); self.assertIn("LOG=logs/t87_qwen_load${SFX}_chain.log", BL)
        self.assertIn("exec bash scripts/t87_qwen_load.sh qL", BL); self.assertIn("=== T87 NOT RUN", BL)
        self.assertLess(BL.index("an engine is still alive"), BL.index("exec bash"))


if __name__ == "__main__":
    unittest.main()
