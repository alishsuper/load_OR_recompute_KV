"""run_baseline.sh's PYTHONPATH line: contract test.

The line is extracted FROM THE FILE and executed, so this test tracks whatever the
script actually does rather than a copy that can drift out of sync.

Why it matters: the CPU->GPU transfer path runs inside vLLM's TP worker processes.
An instrument that patches anything else is inert -- it produces a control arm that
looks fine and measures nothing, which is trap #7 and has already voided three arms
in this project. The hook reaches the workers only through PYTHONPATH, and this line
used to overwrite it unconditionally.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "run_baseline.sh")


class PythonPathPrependTest(unittest.TestCase):
    def setUp(self):
        with open(SCRIPT) as f:
            body = f.read()
        m = re.search(r'^export PYTHONPATH=.*$', body, re.M)
        self.assertIsNotNone(m, "run_baseline.sh no longer exports PYTHONPATH")
        self.line = m.group(0)

    def _run(self, prepend):
        env = 'PROJ=/repo; '
        if prepend is not None:
            env += f'RLKV_PYTHONPATH_PREPEND={prepend}; '
        r = subprocess.run(["bash", "-c", f'{env}{self.line}; echo "$PYTHONPATH"'],
                           capture_output=True, text=True)
        return r.stdout.strip()

    def test_unset_prepend_keeps_the_old_behaviour(self):
        self.assertEqual(self._run(None), "/repo")

    def test_prepend_comes_first_so_the_hook_wins(self):
        """sitecustomize is imported from the FIRST match on the path; if the repo
        came first, a repo-level sitecustomize would shadow the hook."""
        self.assertEqual(self._run("/repo/pcie_hook"), "/repo/pcie_hook:/repo")

    def test_repo_is_never_dropped(self):
        """The engine imports project modules from PROJ; losing it breaks the run."""
        self.assertIn("/repo", self._run("/repo/pcie_hook").split(":"))

    def test_empty_prepend_does_not_leave_a_stray_separator(self):
        """A leading ':' puts the CWD on sys.path, which can shadow real modules."""
        out = self._run("")
        self.assertFalse(out.startswith(":"), f"stray separator in {out!r}")
        self.assertEqual(out, "/repo")


if __name__ == "__main__":
    unittest.main()
