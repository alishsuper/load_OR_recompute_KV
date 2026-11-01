"""T80's launcher: it merges a serving-path branch unattended at T70's marker, so every refusal must be real.

Pins the same checks T55's launcher taught (nothing serving, dry-run before merge, a merge that loses files rolls
back, the hook reinstalled, the mechanism verified by effect in the file the engine imports) plus one new: the
runner's own tests run on the MERGED tree before anything starts.
"""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = os.path.join(REPO, "scripts", "t80_launch.sh")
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

    def test_it_merges_branch_t80_and_nothing_else(self):
        self.assertIn("git merge --no-edit -q t80", BODY)
        self.assertNotIn("t55b", BODY); self.assertNotIn("t79", BODY.replace("t79_", ""))

    def test_a_merge_that_removes_files_is_rolled_back(self):
        self.assertIn("the merge REMOVED files", BODY)
        self.assertIn("git reset --hard", BODY)
        tail = BODY[BODY.index("git merge --no-edit"):]
        self.assertLess(tail.index('AFTER=$('), tail.index("exec bash"))

    def test_it_verifies_the_learner_is_in_the_file_the_engine_imports(self):
        self.assertIn("grep -q 'online_policy_state' bounded_fs_tier.py", BODY)
        self.assertLess(BODY.index("online_policy_state' bounded_fs_tier.py"), BODY.index("exec bash"))

    def test_it_runs_the_t80_tests_on_the_merged_tree_before_starting(self):
        self.assertIn("tests.test_t80_online_policy tests.test_t80_runner tests.test_t80_launcher", BODY)
        self.assertLess(BODY.index("tests.test_t80_online_policy"), BODY.index("exec bash"))
        self.assertIn("starting nothing", BODY)

    def test_it_reinstalls_the_hook_after_a_merge_that_changes_it(self):
        self.assertIn("tools/hooks/install.sh", BODY)

    def test_it_starts_the_llama_pair_under_suffix_p1(self):
        self.assertIn("exec bash scripts/t80_online_policy.sh llama p1", BODY)
        self.assertIn("MODEL=llama; SUFFIX=p1", BODY)
        self.assertIn("LOG=logs/t80_online_policy${SFX}_chain.log", BODY)

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve")
        self.assertIn("V='vllm '", BODY)


if __name__ == "__main__":
    unittest.main()
