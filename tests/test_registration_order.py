"""tests/registration_order.py (10-13): "registered before any arm ran" is an ORDER. The absence form turned red at T155b's chain gate
once T156 had banked (test_t156_cpu_term, test_t155_t156_launchers); the order form holds before and after the run."""
import os
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
import registration_order as RO  # noqa: E402


class TheOrder(unittest.TestCase):
    def test_a_committed_file_has_a_first_commit_time(self):
        t = RO.first_added("docs/notes/t156_cpu_term_after_the_wait_2026-10-12.md")
        self.assertIsInstance(t, int); self.assertLess(t, time.time())
        self.assertIsNone(RO.first_added("docs/notes/no_such_note_ever.md"))

    def test_arms_banked_after_their_registration_pass(self):
        arms = [f"results/prefetch_ceiling/lm_k{k}lc_s8b4.json" for k in (1, 2)]
        self.assertEqual(RO.banked_before("docs/notes/t156_cpu_term_after_the_wait_2026-10-12.md", arms), [])

    def test_an_arm_older_than_its_registration_is_caught(self):
        # a registration not yet committed counts as now; an existing file is older than now
        with tempfile.NamedTemporaryFile(dir=os.path.join(REPO, "logs"), suffix=".json") as fh:
            rel = os.path.relpath(fh.name, REPO)
            self.assertEqual(RO.banked_before("docs/notes/an_uncommitted_registration.md", [rel]), [rel])

    def test_a_missing_arm_is_no_violation(self):
        self.assertEqual(RO.banked_before("docs/notes/an_uncommitted_registration.md", ["results/prefetch_ceiling/lm_none_s8b4.json"]), [])


if __name__ == "__main__":
    unittest.main()
