"""keepers_up.sh: the cold-boot bring-up. Anchored detection (never a self-matching substring) and a
verify-by-effect report (a live pid that is not writing its file is the failure that matters)."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = open(os.path.join(REPO, "scripts", "keepers_up.sh")).read()


class KeepersUpTest(unittest.TestCase):
    def test_every_pattern_is_anchored(self):
        # 08-31: `pgrep -f tools/profile_keeper` matched the backgrounded subshell running the check itself
        for name in ("guards/profile_keeper", "guards/trim_keeper", "run/host_state_sampler", "drive/nvme_temp_sampler", "run/gpu_mem_trace",
                     "guards/write_budget_keeper", "guards/gpu_keeper"):   # 12-04: tools/ in subfolders
            self.assertIn(f"'^bash tools/{name}\\.sh'", B, name)
        code = "\n".join(l for l in B.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("pgrep -f tools/", code, "unanchored pattern would self-match")

    def test_starts_all_five_and_pins_the_profile(self):
        for cmd in ("bash tools/guards/profile_keeper.sh performance 30",
                    "bash tools/guards/trim_keeper.sh 1800 / logs/trim_keeper.log",
                    "bash tools/run/host_state_sampler.sh 10 logs/host_state.csv",
                    "bash tools/drive/nvme_temp_sampler.sh 5 logs/nvme_temp.csv",
                    "bash tools/run/gpu_mem_trace.sh logs/gpu_mem.csv 1",
                    "bash tools/guards/write_budget_keeper.sh 300 logs/write_budget.csv",
                    # 09-19: the in-arm GPU guard. The launch gate refuses while it is down, so an unarmed
                    # keeper stops the chain rather than silently passing every arm (T60).
                    "bash tools/guards/gpu_keeper.sh 30"):
            self.assertIn(cmd, B, cmd)
        self.assertIn("powerprofilesctl set performance", B)

    def test_reports_by_effect_and_fails_on_a_stale_file(self):
        self.assertIn('AGE=$(( NOW - $(stat -c %Y "$f" 2>/dev/null || echo 0) ))', B)
        self.assertIn("STALE:", B); self.assertIn("RC=1", B); self.assertIn("exit $RC", B)
        for f in ("logs/host_state.csv", "logs/nvme_temp.csv", "logs/gpu_mem.csv", "logs/write_budget.csv"):
            self.assertIn(f, B)

    def test_gpu_trace_is_a_real_script_not_an_inline_loop(self):
        p = os.path.join(REPO, "tools", "run", "gpu_mem_trace.sh")
        self.assertTrue(os.access(p, os.X_OK))
        t = open(p).read()
        self.assertIn("nvidia-smi --query-gpu=index,memory.used,utilization.gpu", t)
        self.assertEqual(subprocess.run(["bash", "-n", p]).returncode, 0)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "keepers_up.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
