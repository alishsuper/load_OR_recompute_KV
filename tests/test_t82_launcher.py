"""T82's launcher: it merges a serving-path branch unattended at T82's marker, so every refusal must be real.

Pins the same checks T55's launcher taught (nothing serving, dry-run before merge, a merge that loses files rolls
back, the hook reinstalled, the mechanism verified by effect in the file the engine imports) plus one new: the
runner's own tests run on the MERGED tree before anything starts.
"""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = os.path.join(REPO, "scripts", "t82_launch.sh")
BODY = open(L, errors="ignore").read()


class ItRefusesRatherThanGuesses(unittest.TestCase):
    def test_syntax_and_executable(self):
        self.assertEqual(subprocess.run(["bash", "-n", L]).returncode, 0)
        self.assertTrue(os.access(L, os.X_OK))

    def test_it_refuses_to_merge_the_serving_path_under_a_live_engine(self):
        self.assertLess(BODY.index("an engine is still alive"), BODY.index("git merge --no-edit"))

    def test_it_dry_runs_the_merge_before_doing_it(self):
        self.assertLess(BODY.index("git merge-tree --write-tree"), BODY.index("git merge --no-edit"))
        self.assertIn("not merging unattended", BODY)

    def test_it_merges_branch_t82_and_nothing_else(self):
        self.assertIn("git merge --no-edit -q t82", BODY)
        self.assertNotIn("t55b", BODY); self.assertNotIn("merge --no-edit -q t81", BODY)

    def test_a_merge_that_removes_files_is_rolled_back(self):
        self.assertIn("the merge REMOVED files", BODY)
        self.assertIn("git reset --hard", BODY)
        tail = BODY[BODY.index("git merge --no-edit"):]
        self.assertLess(tail.index('AFTER=$('), tail.index("exec bash"))

    def test_it_verifies_the_mode_is_in_the_hook_the_gate_and_the_verdict(self):
        for f in ("lmcache_hook/rlkv_lmcache_gate.py", "tools/effect_gate.py", "tools/arm_verdict.py"):
            self.assertIn(f"grep -q 'LMCACHE MTDS RULE ACTIVE' {f}", BODY)
        self.assertLess(BODY.index("MTDS RULE ACTIVE' lmcache_hook"), BODY.index("exec bash"))

    def test_it_runs_the_t82_tests_on_the_merged_tree_before_starting(self):
        self.assertIn("tests.test_t82_lmcache_mtds tests.test_t82_mtds_hook tests.test_t82_launcher", BODY)
        self.assertLess(BODY.index("tests.test_t82_lmcache_mtds"), BODY.index("exec bash"))
        self.assertIn("starting nothing", BODY)

    def test_it_reinstalls_the_hook_after_a_merge_that_changes_it(self):
        self.assertIn("tools/hooks/install.sh", BODY)

    def test_it_starts_the_ladder_under_suffix_m1(self):
        self.assertIn("exec bash scripts/t82_lmcache_mtds.sh m1", BODY)
        self.assertIn("SUFFIX=m1", BODY)
        self.assertIn("LOG=logs/t82_lmcache_mtds${SFX}_chain.log", BODY)

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve")
        self.assertIn("V='vllm '", BODY)


if __name__ == "__main__":
    unittest.main()
