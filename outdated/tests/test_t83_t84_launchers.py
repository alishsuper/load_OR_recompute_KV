"""T83 (the conditional T80 replication) and T84 (the Qwen anchor) launchers -- no merge, refusals by effect (2026-09-11).

T83 runs T80's pair again as p2 only if p1's own verdict was a PASS or the REGISTERED NULL; on FAIL or no verdict it
writes the NOT RUN marker into the p2 log so the next waiter proceeds. T84 starts the Qwen anchor once the stock-arm
branches are in the tools it calls. Both write markers the chain can wait on, never merge, and never start beside an
engine.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L83 = os.path.join(REPO, "scripts", "t83_launch.sh"); B83 = open(L83, errors="ignore").read()
L84 = os.path.join(REPO, "scripts", "t84_launch.sh"); B84 = open(L84, errors="ignore").read()


class T83(unittest.TestCase):
    def test_syntax_executable_and_no_self_matching_literal(self):
        self.assertEqual(subprocess.run(["bash", "-n", L83]).returncode, 0); self.assertTrue(os.access(L83, os.X_OK))
        self.assertNotRegex(B83, r"vllm serve"); self.assertIn("V='vllm '", B83)

    def test_it_reads_p1s_verdict_and_runs_only_on_pass_or_null(self):
        self.assertIn("logs/t80_online_policy_llama_p1_chain.log", B83)
        self.assertIn('*"PASS"*|*"REGISTERED NULL"*)', B83)
        self.assertIn('*"FAIL CONDITION MET"*)', B83)
        fail = B83[B83.index('*"FAIL CONDITION MET"*)'):]
        self.assertIn("=== T80 NOT RUN: replication skipped -- p1 verdict was FAIL ===", fail)
        self.assertIn("=== T80 NOT RUN: replication skipped -- no p1 verdict ===", B83)

    def test_it_writes_the_p2_log_the_runner_will_write_and_execs_p2(self):
        self.assertIn("MODEL=llama; SUFFIX=p2", B83); self.assertIn("LOG=logs/t80_online_policy${SFX}_chain.log", B83)
        self.assertIn("exec bash scripts/t80_online_policy.sh llama p2", B83)

    def test_it_never_merges_and_checks_the_learner_by_effect(self):
        self.assertNotIn("git merge", B83); self.assertIn("grep -q 'online_policy_state' bounded_fs_tier.py", B83)
        self.assertLess(B83.index("an engine is still alive"), B83.index("exec bash"))


class T84(unittest.TestCase):
    def test_syntax_executable_and_no_self_matching_literal(self):
        self.assertEqual(subprocess.run(["bash", "-n", L84]).returncode, 0); self.assertTrue(os.access(L84, os.X_OK))
        self.assertNotRegex(B84, r"vllm serve"); self.assertIn("V='vllm '", B84)

    def test_it_checks_the_stock_branches_by_effect_and_never_merges(self):
        self.assertNotIn("git merge", B84)
        self.assertIn("grep -q 'STOCK VLLM ARM' tools/effect_gate.py", B84); self.assertIn("grep -q 'STOCK VLLM ARM' tools/arm_verdict.py", B84)
        self.assertIn("=== T84 NOT RUN: stock branches absent ===", B84)

    def test_it_writes_the_log_the_runner_will_write_and_execs_qn1(self):
        self.assertIn("SUFFIX=qn1", B84); self.assertIn("LOG=logs/t84_stock_anchor_qwen${SFX}_chain.log", B84)
        self.assertIn("exec bash scripts/t84_stock_anchor_qwen.sh qn1", B84)
        self.assertLess(B84.index("an engine is still alive"), B84.index("exec bash"))


if __name__ == "__main__":
    unittest.main()
