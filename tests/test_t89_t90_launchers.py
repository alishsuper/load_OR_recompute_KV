"""The T89 (merge-then-launch) and T90 (conditional on T89's measured gate) launchers (2026-09-11)."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L89 = open(os.path.join(REPO, "scripts", "t89_launch.sh"), errors="ignore").read()
L90 = open(os.path.join(REPO, "scripts", "t90_launch.sh"), errors="ignore").read()


class T89Launcher(unittest.TestCase):
    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t89_launch.sh")]).returncode, 0)

    def test_it_merges_t89_only_with_no_engine_and_refuses_conflicts_and_a_shrinking_tree(self):
        self.assertIn("git merge-base --is-ancestor t89 HEAD", L89)
        self.assertIn("git merge-tree --write-tree main t89", L89)
        self.assertIn('[ "$AFTER" -lt "$BEFORE" ]', L89)
        self.assertLess(L89.index('pgrep -f "${V}serve"'), L89.index("git merge --no-edit -q t89"))

    def test_a_deleted_branch_with_the_merge_in_head_is_not_an_abort(self):
        """09-12 21:22: the worktree and branch are pruned after the merge; a relaunch must not abort on the missing branch."""
        blk = L89.split("if ! git rev-parse --verify -q t89 >/dev/null; then", 1)[1][:600]
        self.assertIn("grep -q 'wait_force_defer_frac' bounded_fs_tier.py", blk)
        self.assertIn("going straight to the arms", blk)
        self.assertIn("nothing to merge and nothing to run", blk)

    def test_it_verifies_the_dose_is_in_the_serving_path_after_the_merge(self):
        self.assertIn("grep -q 'wait_force_defer_frac' bounded_fs_tier.py", L89)
        self.assertIn("every dosed arm would be the control under a dose's name", L89)

    def test_it_runs_the_covering_suites_on_the_merged_tree_then_execs_t89(self):
        self.assertRegex(L89, r"unittest .*test_t89")
        self.assertIn("exec bash scripts/t89_deferral_price.sh llama d1", L89)
        self.assertIn("LOG=logs/t89_deferral_price${SFX}_chain.log", L89)
        self.assertIn("SUFFIX=d1", L89)

    def test_no_t80_names_and_no_engine_literal(self):
        self.assertNotIn("t80", L89); self.assertNotRegex(L89, r"vllm serve")


class T90Launcher(unittest.TestCase):
    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t90_launch.sh")]).returncode, 0)

    def test_it_requires_t89s_marker_and_reads_the_gate_from_the_banked_analysis(self):
        self.assertIn('grep -q "=== T89 COMPLETE" "$T89LOG"', L90)
        self.assertIn("results/sim/t89_price.json", L90)
        self.assertIn("d.get('valid') and d.get('t90_gate_open')", L90)

    def test_every_path_writes_a_terminal_marker_to_the_runners_chain_log(self):
        self.assertIn("LOG=logs/t90_priced_policy${SFX}_chain.log", L90)
        markers = re.findall(r'echo "=== T90 NOT RUN[^"]*"', L90)
        self.assertGreaterEqual(len(markers), 4, markers)
        self.assertIn("gate closed", L90)

    def test_it_execs_the_runner_only_on_an_open_gate(self):
        self.assertLess(L90.index('case "$GATE" in'), L90.index("exec bash scripts/t90_priced_policy.sh llama p1"))
        self.assertIn("OPEN) say", L90)

    def test_no_engine_literal(self):
        self.assertNotRegex(L90, r"vllm serve")


if __name__ == "__main__":
    unittest.main()
