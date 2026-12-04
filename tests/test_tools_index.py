"""tools/README.md indexes every tool (11-10, the user: keep the project tidy -- outdated scripts go to outdated_code/, the rest stays findable).
A new tool must be listed; a tool moved to outdated_code/ must leave the index. 12-04: tools/ is in subfolders (analysis, cotenants,
drive, figures, guards, hooks, run); the index lists every file under them, and no two tools may share a name (tools/_paths.py puts
every subfolder on one sys.path, so a duplicate name would shadow the other tool)."""
import collections
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(REPO, "tools")


def tool_files():
    out = []
    for root, dirs, files in os.walk(TOOLS):
        dirs[:] = [d for d in dirs if not d.startswith(("_", "."))]
        out += [os.path.relpath(os.path.join(root, f), TOOLS) for f in files if f.endswith((".py", ".sh"))]
    return sorted(out)


class TheToolsIndex(unittest.TestCase):
    def setUp(self):
        self.paths = tool_files()
        self.files = sorted(os.path.basename(p) for p in self.paths)
        with open(os.path.join(TOOLS, "README.md")) as fh:
            self.index = fh.read()
        self.listed = set(re.findall(r"`([A-Za-z0-9_.]+\.(?:py|sh))`", self.index))

    def test_every_tool_is_listed(self):
        self.assertEqual([f for f in self.files if f not in self.listed], [], "add the new tool to tools/README.md")

    def test_every_listed_tool_exists(self):
        self.assertEqual(sorted(f for f in self.listed if f not in self.files), [], "a moved or deleted tool must leave tools/README.md")

    def test_tools_live_in_subfolders(self):
        top = [p for p in self.paths if os.sep not in p and p != "_paths.py"]
        self.assertEqual(top, [], "a tool goes in one of tools/<subfolder>/ (12-04)")

    def test_no_two_tools_share_a_name(self):
        dup = [n for n, c in collections.Counter(self.files).items() if c > 1]
        self.assertEqual(dup, [], "tools/_paths.py puts every subfolder on sys.path: a shared name shadows")

    def test_every_subfolder_is_importable_through_paths(self):
        import subprocess
        import sys
        code = ("import sys; sys.path.insert(0, %r); import _paths; "
                "import effect_gate, drive_ident, analyze_changing_load, fig_1on1, cotenant_probe, provenance; print('ok')" % TOOLS)
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=REPO, timeout=120)
        self.assertEqual(r.stdout.strip(), "ok", r.stderr[-800:])


if __name__ == "__main__":
    unittest.main()
