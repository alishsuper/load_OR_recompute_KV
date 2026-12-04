"""validation/ttft_under_changing_load/rebuild_table.py: every one of slide 56's 105 cells is rebuilt from the banked result files
and equals the slide's own table (published_table.csv, read from the slide's .pptx). A changed or missing result file turns this red."""
import contextlib
import io
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "validation", "ttft_under_changing_load"))
import rebuild_table as RT  # noqa: E402


class RebuildTable(unittest.TestCase):
    def test_all_105_cells_match_the_slide(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = RT.main()
        self.assertIn("105 of 105 cells match the published table", buf.getvalue())
        self.assertEqual(rc, 0)

    def test_the_five_failed_requests_are_listed_not_hidden(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            RT.main()
        self.assertIn("failed requests left out (no TTFT): 5", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
