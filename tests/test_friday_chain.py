"""Friday chain: the four runners it sequences, their pre-registrations, and the invariants
that kept earlier chains from wedging the box (locks, quiet box, no false COMPLETE)."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def body(rel):
    return open(os.path.join(REPO, rel)).read()


class DriverTest(unittest.TestCase):
    drv = body("scripts/friday_chain.sh")

    def test_order_is_the_agreed_priority_order(self):
        order = [self.drv.index(s) for s in ("step lmcache_set.sh", "step gate_pair_llama.sh",
                                             "touch logs/LLAMA3_GO", "step llama3_pair.sh", "step gate_pair_qwen.sh")]
        self.assertEqual(order, sorted(order))

    def test_waits_for_stock_or_its_absence(self):
        self.assertIn("STOCK TIER CONTROL COMPLETE", self.drv)
        self.assertIn("CLAIM1 PAIR (COMPLETE|FAILED)", self.drv)
        self.assertIn("stock_tier_[c]ontrol", self.drv, "pgrep must not match the driver itself")

    def test_every_runner_exists_and_parses(self):
        for s in ("scripts/friday_chain.sh", "scripts/lmcache_set.sh", "scripts/gate_pair_llama.sh",
                  "scripts/llama3_pair.sh", "scripts/gate_pair_qwen.sh"):
            p = os.path.join(REPO, s)
            self.assertTrue(os.path.exists(p), s)
            self.assertEqual(subprocess.run(["bash", "-n", p]).returncode, 0, s)


class RunnerInvariantsTest(unittest.TestCase):
    def _common(self, rel, marker):
        b = body(rel)
        self.assertRegex(b, r'mkdir "\$LOCK" 2>/dev/null \|\|', rel + ": lockfile")
        self.assertIn(f"{marker} COMPLETE", b, rel)
        self.assertIn(f"{marker} FAILED", b, rel)
        self.assertIn("logs/ARM_ALERT", b, rel + ": failure must raise the alert flag")
        return b

    def test_lmcache_set(self):
        b = self._common("scripts/lmcache_set.sh", "LMCACHE SET")
        ref = body("scripts/lmcache_probe.sh")
        for k in ("LMCACHE_MAX_LOCAL_CPU_SIZE=$LM_CPU_GB", "LMCACHE_MAX_LOCAL_DISK_SIZE=800", "--port 8056",
                  "--kv-cache-memory-bytes 17179869184", "RLKV_LMCACHE_GATE_BYTES=268435456", '--limit $LM_REQS'):
            self.assertIn(k, ref, k); self.assertIn(k, b, k)
        self.assertIn("LM_REQS=1000", b)
        for arm in ("lm2_cpuonly    0", "lm2_disk       1", "lm2_disk_gated 1"):
            self.assertIn(f"run {arm}", b)
        self.assertIn("rm -rf data/lmcache_disk; say", b, "the set must reclaim its 700 GB disk tier when done")

    def test_gate_pair_llama(self):
        b = self._common("scripts/gate_pair_llama.sh", "GATE PAIR LLAMA")
        self.assertIn('run_arm gated_g9 "RLKV_FETCH_GATE_BYTES=268435456"', b)
        self.assertIn("run_arm belady_rec_g9\n", b)
        self.assertIn("CONGESTION-GATED FETCH ACTIVE", b, "gate verified by effect")
        self.assertIn("gate_deferred", b)
        self.assertIn("tools/claim1_substrate.py", b, "substrate follows the A/B verdict")
        self.assertRegex(b, r"trap 'restore_profile")

    def test_gate_pair_qwen(self):
        b = self._common("scripts/gate_pair_qwen.sh", "GATE PAIR QWEN")
        self.assertIn('run_arm q_gated_v2 "RLKV_FETCH_GATE_BYTES=268435456"', b)
        self.assertIn("run_arm q_none_v2\n", b)
        self.assertIn("TENSOR_PARALLEL=1", b)
        self.assertIn("BLOCK=917504", b)
        self.assertIn("CONGESTION-GATED FETCH ACTIVE", b)


if __name__ == "__main__":
    unittest.main()
