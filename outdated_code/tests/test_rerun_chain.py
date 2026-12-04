"""rerun_chain: the post-confound queue in the agreed order, handing to ctx_sweep at the end."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(REPO, "scripts", "rerun_chain.sh")
B = open(P).read()


class RerunChainTest(unittest.TestCase):
    def test_order(self):
        order = [B.index(s) for s in ("step gate_pair_llama_v2.sh", "touch logs/LLAMA3_GO", "step llama3_pair.sh",
                                      "step gate_pair_qwen.sh", "echo \"=== FRIDAY CHAIN COMPLETE", "nohup setsid bash scripts/ctx_sweep.sh")]
        self.assertEqual(order, sorted(order))

    def test_marker_matches_what_ctx_sweep_greps(self):
        cs = open(os.path.join(REPO, "scripts", "ctx_sweep.sh")).read()
        self.assertIn('grep -q "FRIDAY CHAIN COMPLETE" logs/friday_chain.log', cs)
        self.assertIn('>> logs/friday_chain.log', B)

    def test_ctx_sweep_launched_only_after_the_marker(self):
        self.assertLess(B.index(">> logs/friday_chain.log"), B.index("nohup setsid bash scripts/ctx_sweep.sh"))

    def test_every_step_exists_and_parses(self):
        for s in ("gate_pair_llama_v2.sh", "llama3_pair.sh", "gate_pair_qwen.sh", "ctx_sweep.sh"):
            p = os.path.join(REPO, "scripts", s)
            self.assertTrue(os.path.exists(p), s)
            self.assertEqual(subprocess.run(["bash", "-n", p]).returncode, 0, s)

    def test_lock_and_syntax(self):
        self.assertRegex(B, r'mkdir "\$LOCK" 2>/dev/null \|\|')
        self.assertEqual(subprocess.run(["bash", "-n", P]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
