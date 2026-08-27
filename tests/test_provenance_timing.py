"""The provenance stamp must describe the code that RAN, i.e. be taken when the client starts,
and the file must still record when the arm was banked."""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(REPO, "bench_client.py")).read()


class ProvenanceTimingTest(unittest.TestCase):
    def test_stamp_is_taken_before_the_run_not_at_dump(self):
        start = SRC.index("start_provenance = _prov.stamp()")
        loop = SRC.index("await run_closed_loop(")
        dump = SRC.index("summary.provenance = dict(start_provenance)")
        self.assertLess(start, loop, "stamp must precede the request loop")
        self.assertLess(loop, dump)
        self.assertNotIn("summary.provenance = _prov.stamp()", SRC, "no bank-time stamp remains")

    def test_records_stamped_at_and_bank_epoch(self):
        self.assertIn('start_provenance["stamped_at"] = "start"', SRC)
        self.assertIn('summary.provenance["bank_epoch"] = time.time()', SRC)

    def test_stamp_failure_cannot_lose_an_arm(self):
        self.assertRegex(SRC, r'except Exception as _e:\s*# never lose a banked arm[^\n]*\n\s*start_provenance = \{"error"')


if __name__ == "__main__":
    unittest.main()
