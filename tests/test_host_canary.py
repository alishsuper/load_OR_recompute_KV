"""host_canary.sh: the reboot detector -- drive throughput under a GPU<->CPU copy load, one csv line per run."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = open(os.path.join(REPO, "tools", "host_canary.sh")).read()


class HostCanaryTest(unittest.TestCase):
    def test_refuses_when_an_engine_or_gpu_tenant_runs(self):
        # 09-09: this asserted the BARE literal, pinning the defect as a requirement. A bare 'vllm serve' matches
        # any command that merely names an engine -- every health check on this box -- so the canary refused to run
        # whenever someone was looking at the machine. What must be pinned is that it refuses on a REAL engine.
        self.assertIn('pgrep -f "vll[m] serv[e]"', B)
        self.assertNotIn('pgrep -f "vllm serve"', B, "a bare literal self-matches; bracket one character")
        self.assertIn("GPU busy — refusing", B)

    def test_measures_under_copies_and_appends_one_csv_line(self):
        self.assertIn("pin_memory=True", B)
        self.assertIn("tools/tier_replay.py --dir data/host_canary", B)
        self.assertIn('echo "$(date +%s),$MIX,$CP,${T:-0},$UP" >> logs/host_canary.csv', B)
        self.assertIn("sleep 10   # let the copies reach steady state", B)
        self.assertIn("copy_GBps=[0-9.]+' \"$COPY_LOG\" | tail -1", B, "the kill can beat the FINAL print; take the last periodic rate")
        self.assertIn("host_canary VOID: the copy load never reported a rate", B)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "tools", "host_canary.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
