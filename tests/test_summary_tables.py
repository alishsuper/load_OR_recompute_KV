"""The 'summary' magic word (tools/summary_tables.py). 09-04: table 1 carries a 'passes if / fails if' column and the
summary never says 'falsifier' (the user's word choice)."""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
os.chdir(REPO)
import summary_tables  # noqa: E402
import json  # noqa: E402


class Tables(unittest.TestCase):
    def setUp(self):
        self.text = summary_tables.main(150)

    def test_five_tables(self):
        for h in ("### 1. Key experiments", "### 2. Task queue", "### 3. Claims register", "### 4. Risk register", "### 5. The ten closest works"):
            self.assertIn(h, self.text, h)

    def test_table_one_has_the_pass_fail_column_for_every_banked_task(self):
        t1 = self.text[self.text.index("### 1."):self.text.index("### 2.")]
        self.assertIn("| task | passes if / fails if | result |", t1)
        rows = [l for l in t1.splitlines() if l.startswith("| T")]
        self.assertGreater(len(rows), 5)
        for r in rows:
            self.assertIn("passes if ", r, r[:60]); self.assertIn("/ fails if ", r, r[:60])
            self.assertNotIn("passes if ? ", r, "a banked task without a pass condition: " + r[:40])

    def test_every_live_p1_task_has_pass_and_fail_conditions(self):
        q = json.load(open("data/task_queue.json"))
        for t in q["tasks"]:
            if t.get("priority") == "P1" and t.get("status") != "done":
                self.assertTrue(t.get("passes_if"), t["id"]); self.assertTrue(t.get("fails_if"), t["id"])

    def test_plain_words(self):
        self.assertNotIn("falsifier", self.text.lower())
        self.assertEqual(summary_tables.plain("FALSIFIER TRIPPED for x; the falsifier"), "FAIL CONDITION MET for x; the fail condition")


if __name__ == "__main__":
    unittest.main()
