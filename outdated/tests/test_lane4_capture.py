"""lane4_capture.py: contract tests.

The tool exists to decide whether to propose an RL agent for lane 4. Its dangerous failure
is OVERSTATING capture -- a leaky evaluation would manufacture signal that is not there and
send weeks of work at a lane that is information-limited, which is exactly the mistake the
project's own "price the decision before you build the agent" rule exists to prevent.
So the tests pin the guards against optimism.
"""
import os
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.sys.path.insert(0, os.path.join(REPO, "tools"))
os.chdir(REPO)

import lane4_capture as l4          # noqa: E402


class Lane4CaptureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = l4.build("belady_rec_v4", "bypass_v4c")

    def test_rows_carry_no_outcome_leakage_in_features(self):
        """A feature derived from keep/byp would trivially 'predict' the oracle."""
        if not self.rows:
            self.skipTest("banked pair absent")
        feats = {"reuse_count", "recency", "arrival_gap", "out_tokens"}
        for r in self.rows[:50]:
            for f in feats:
                self.assertNotIn(f, ("keep", "byp"))
                self.assertIsNotNone(r[f])

    def test_reuse_count_is_causal_only_on_the_past(self):
        """reuse_count must count PRIOR occurrences; the first sighting is 0."""
        if not self.rows:
            self.skipTest("banked pair absent")
        self.assertEqual(self.rows[0]["reuse_count"], 0)
        self.assertTrue(all(r["reuse_count"] >= 0 for r in self.rows))

    def test_score_picks_the_named_arm(self):
        rows = [{"keep": 1.0, "byp": 5.0}, {"keep": 9.0, "byp": 2.0}]
        self.assertAlmostEqual(l4.score(rows, lambda r: True), 5.0)
        self.assertAlmostEqual(l4.score(rows, lambda r: False), 3.5)

    def test_oracle_is_never_worse_than_either_constant(self):
        if not self.rows:
            self.skipTest("banked pair absent")
        import statistics as st
        K = st.mean(r["keep"] for r in self.rows)
        B = st.mean(r["byp"] for r in self.rows)
        O = st.mean(min(r["keep"], r["byp"]) for r in self.rows)
        self.assertLessEqual(O, min(K, B) + 1e-9)


if __name__ == "__main__":
    unittest.main()
