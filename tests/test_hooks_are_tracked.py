"""The commit guards must survive a clone (2026-09-09).

Every guard we have -- the full-suite gate, the running-script guard, the mid-run serving-path guard -- lived only in
.git/hooks/pre-commit, which git does not track. One clone or one lost .git and all of them disappear with no error
and no sign that anything is missing. These tests keep the tracked copy authoritative and identical to what is
actually installed, because a guard that has silently drifted is worse than one that is absent.
"""
import filecmp
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACKED = os.path.join(REPO, "tools", "hooks", "pre-commit")
INSTALLED = os.path.join(REPO, ".git", "hooks", "pre-commit")


class TheHookIsInTheRepo(unittest.TestCase):
    def test_the_tracked_copy_exists_and_is_executable(self):
        self.assertTrue(os.path.exists(TRACKED))
        self.assertTrue(os.access(TRACKED, os.X_OK), "an unexecutable hook installs as a no-op")

    def test_git_actually_tracks_it(self):
        out = subprocess.run(["git", "ls-files", "tools/hooks/pre-commit"],
                             cwd=REPO, capture_output=True, text=True).stdout
        self.assertIn("tools/hooks/pre-commit", out, "the whole point is that it survives a clone")

    def test_it_still_carries_every_guard(self):
        src = open(TRACKED).read()
        for guard in ("running_script_guard.sh", "mid_run_commit_guard.sh", "unittest discover"):
            self.assertIn(guard, src, f"{guard} is missing from the tracked hook")

    def test_the_installed_hook_matches_the_tracked_one(self):
        if not os.path.exists(INSTALLED):
            self.skipTest("no hook installed in this checkout")
        self.assertTrue(filecmp.cmp(TRACKED, INSTALLED, shallow=False),
                        "the installed hook has drifted from the tracked one -- run tools/hooks/install.sh")

    def test_there_is_an_installer(self):
        inst = os.path.join(REPO, "tools", "hooks", "install.sh")
        self.assertTrue(os.access(inst, os.X_OK))


if __name__ == "__main__":
    unittest.main()
