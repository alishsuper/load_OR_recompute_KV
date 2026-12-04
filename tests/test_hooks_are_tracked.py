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
        for guard in ("running_script_guard.sh", "mid_run_commit_guard.sh", "-m unittest $SEL"):
            self.assertIn(guard, src, f"{guard} is missing from the tracked hook")

    def test_the_installed_hook_matches_the_tracked_one(self):
        if not os.path.exists(INSTALLED):
            self.skipTest("no hook installed in this checkout")
        self.assertTrue(filecmp.cmp(TRACKED, INSTALLED, shallow=False),
                        "the installed hook has drifted from the tracked one -- run tools/hooks/install.sh")

    def test_there_is_an_installer(self):
        inst = os.path.join(REPO, "tools", "hooks", "install.sh")
        self.assertTrue(os.access(inst, os.X_OK))


    def test_the_suite_timeout_outlasts_the_suite(self):
        """10-12 00:36: the full suite (3,551 tests, ~880-900 s on a quiet box) was killed at the hook's 900 s and the kill read as
        "tests red" -- a serving-path commit could no longer pass at all. The hook allows at least what the chain gate allows."""
        import re
        hook = open(TRACKED).read()
        gate = open(os.path.join(REPO, "tools", "guards", "chain_gate.sh")).read()
        h = int(re.search(r"out=\$\(timeout (\d+) \.venv/bin/python3 -m unittest \$SEL", hook).group(1))
        # 10-25: the gate's limit is RLKV_GATE_SUITE_TIMEOUT (default 2400 s) since its 1200 cut T193's suite off (test_chain_gate_suite_timeout)
        g = int(re.search(r"SUITE_TIMEOUT=\$\{RLKV_GATE_SUITE_TIMEOUT:-(\d+)\}", gate).group(1))
        self.assertIn('timeout "$SUITE_TIMEOUT" .venv/bin/python3 -m unittest discover -s tests', gate)
        self.assertGreaterEqual(h, g)


if __name__ == "__main__":
    unittest.main()
