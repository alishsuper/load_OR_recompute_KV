"""weekend_chain: the Monday-first order, waiting on the running Qwen pair, bandit only when READY."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(REPO, "scripts", "weekend_chain.sh")
B = open(P).read()


class WeekendChainTest(unittest.TestCase):
    def test_waits_for_the_qwen_marker_the_qwen_runner_writes(self):
        q = open(os.path.join(REPO, "scripts", "gate_pair_qwen.sh")).read()
        self.assertIn("GATE PAIR QWEN COMPLETE", q); self.assertIn("GATE PAIR QWEN FAILED", q)
        self.assertIn('grep -qE "GATE PAIR QWEN (COMPLETE|FAILED)" logs/gate_pair_qwen_chain.log', B)

    def test_order(self):
        order = [B.index(s) for s in ("step recovery_test.sh", "touch logs/LLAMA3_GO", "step llama3_pair.sh",
                                      "step adaptive_pair.sh", "step bandit_pair.sh", "touch logs/OL375_GO",
                                      "step ol375_pair.sh", 'echo "=== FRIDAY CHAIN COMPLETE', "step ctx_sweep.sh")]
        self.assertEqual(order, sorted(order))

    def test_bandit_runs_only_with_script_and_ready_marker(self):
        self.assertIn('[ -f scripts/bandit_pair.sh ] && [ -f logs/BANDIT_READY ]', B)

    def test_missing_step_is_skipped_not_fatal(self):
        self.assertIn('[ -f "scripts/$1" ] || { say "=== $1 MISSING — skipped ==="; return 0; }', B)

    def test_marker_for_ctx_sweep_written_before_it_runs(self):
        cs = open(os.path.join(REPO, "scripts", "ctx_sweep.sh")).read()
        self.assertIn('grep -q "FRIDAY CHAIN COMPLETE" logs/friday_chain.log', cs)
        self.assertLess(B.index(">> logs/friday_chain.log"), B.index("step ctx_sweep.sh"))

    def test_lock_and_syntax(self):
        self.assertRegex(B, r'mkdir "\$LOCK" 2>/dev/null \|\|')
        self.assertEqual(subprocess.run(["bash", "-n", P]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
