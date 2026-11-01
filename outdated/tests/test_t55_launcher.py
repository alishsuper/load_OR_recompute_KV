"""T55's re-run launcher: it merges a serving-path branch unattended, so every refusal must be real.

The window it runs in opens at T68's completion marker and closes when the next engine starts. Nobody is awake
for it. That means the merge has to check itself, and this file pins the four checks that make it safe to leave
alone -- plus the one that the 09-10 index corruption taught: a merge that LOSES files is never intended here.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = os.path.join(REPO, "scripts", "t55_launch.sh")
BODY = open(L, errors="ignore").read()


class ItRefusesRatherThanGuesses(unittest.TestCase):
    def test_syntax_and_executable(self):
        self.assertEqual(subprocess.run(["bash", "-n", L]).returncode, 0)
        self.assertTrue(os.access(L, os.X_OK))

    def test_it_refuses_to_merge_the_serving_path_under_a_live_engine(self):
        self.assertIn("an engine is still alive", BODY)
        eng = BODY.index("an engine is still alive")
        merge = BODY.index("git merge --no-edit")
        self.assertLess(eng, merge, "it merges before checking whether anything is serving")

    def test_it_dry_runs_the_merge_before_doing_it(self):
        dry = BODY.index("git merge-tree --write-tree")
        real = BODY.index("git merge --no-edit")
        self.assertLess(dry, real, "the real merge happens before the conflict check")
        self.assertIn("not merging unattended", BODY)

    def test_a_merge_that_removes_files_is_rolled_back(self):
        """09-10: a commit on this very branch recorded a tree of 6 files where its parent had 893."""
        self.assertIn("the merge REMOVED files", BODY)
        self.assertIn("git reset --hard", BODY)
        tail = BODY[BODY.index("git merge --no-edit"):]
        self.assertLess(tail.index('AFTER=$('), tail.index("exec bash"),
                        "the file count is not compared before the arms start")

    def test_it_verifies_the_fix_is_in_the_file_the_engine_imports(self):
        """By effect, not by commit id: a merge can succeed and still leave the old price in place."""
        self.assertIn("grep -q '_reuse_estimate' bounded_fs_tier.py", BODY)
        chk = BODY.index("_reuse_estimate' bounded_fs_tier.py")
        self.assertLess(chk, BODY.index("exec bash"), "the arms start before the fix is verified")

    def test_it_reinstalls_the_hook_after_a_merge_that_changes_it(self):
        self.assertIn("tools/hooks/install.sh", BODY)

    def test_it_runs_a_fresh_suffix_so_the_banked_arm_is_not_resumed(self):
        """t55_count_p2q banked under the OLD serving path; resuming it would pair two code versions."""
        self.assertIn("exec bash scripts/t55_priced_admission.sh qwen p3", BODY)
        self.assertNotIn("p2", BODY.split("exec bash")[1])

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve")
        self.assertIn("V='vllm '", BODY)


class TheDerivationIsLiteral(unittest.TestCase):
    """A launcher that reads $1 while its exec passes a constant writes to a log nobody waits on (T54, 09-08)."""

    def test_model_and_suffix_are_constants(self):
        self.assertRegex(BODY, r"(?m)^MODEL=qwen; SUFFIX=p3$")
        self.assertNotRegex(BODY, r"(?m)^MODEL=\$\{1")

    def test_the_log_it_writes_is_the_log_the_runner_writes(self):
        def derive(path, argv):
            lines = []
            for line in open(path, errors="ignore"):
                s = line.strip()
                if re.match(r"^(SUFFIX=|MODEL=|SFX=|LOG=)", s) or s.startswith('[ "$SUFFIX"'):
                    lines.append(s.split(" #")[0].rstrip())
                if s.startswith("LOG="):
                    break
            r = subprocess.run(["bash", "-c", "\n".join(lines) + '\necho "$LOG"', "_"] + list(argv),
                               cwd=REPO, capture_output=True, text=True, timeout=60)
            return r.stdout.strip()
        runner = os.path.join(REPO, "scripts", "t55_priced_admission.sh")
        self.assertEqual(derive(L, ["anything", "else"]), derive(runner, ["qwen", "p3"]))


if __name__ == "__main__":
    unittest.main()
