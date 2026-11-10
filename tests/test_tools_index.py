"""tools/README.md indexes every tool (11-10, the user: keep the project tidy -- outdated scripts go to outdated/, the rest stays findable).
A new tool must be listed; a tool moved to outdated/ must leave the index."""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TheToolsIndex(unittest.TestCase):
    def setUp(self):
        self.files = sorted(f for f in os.listdir(os.path.join(REPO, "tools")) if f.endswith((".py", ".sh")))
        self.index = open(os.path.join(REPO, "tools", "README.md")).read()
        self.listed = set(re.findall(r"`([A-Za-z0-9_.]+\.(?:py|sh))`", self.index))

    def test_every_tool_is_listed(self):
        self.assertEqual([f for f in self.files if f not in self.listed], [], "add the new tool to tools/README.md")

    def test_every_listed_tool_exists(self):
        self.assertEqual(sorted(f for f in self.listed if f not in self.files), [], "a moved or deleted tool must leave tools/README.md")


if __name__ == "__main__":
    unittest.main()
