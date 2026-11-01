"""power_check.py: contract tests.

The tool exists to say when an arm may be shortened. Its dangerous failure mode is
saying yes when the answer is no — a short arm that looks significant and points the
wrong way is worse than no arm, because it is publishable. So the tests pin the
refusal, not the permission.

Anchored to the real 2026-08-26 finding: Llama's tier value reads +956 ms with t=6.3
at n=600 (tier PAYS) and -4,238 ms with t=-21.2 at n=4,800 (tier COSTS). Any version
of this tool that green-lights shortening that comparison is broken.
"""
import io
import os
import unittest
from contextlib import redirect_stdout

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.sys.path.insert(0, os.path.join(REPO, "tools"))
os.chdir(REPO)

import power_check as pc            # noqa: E402


def _banked(*arms):
    return all(os.path.exists(f"results/prefetch_ceiling/{a}.json") for a in arms)


class PowerCheckTest(unittest.TestCase):
    def _report(self, pairs):
        buf = io.StringIO()
        with redirect_stdout(buf):
            pc.main(pairs)
        return buf.getvalue()

    def test_refuses_to_shorten_the_arm_whose_sign_flips(self):
        """The load-bearing test. Llama's tier fills over the first few hundred
        requests, so an early read says the tier PAYS -- significantly, and
        backwards."""
        if not _banked("belady_rec_v4", "bypass_v4c"):
            self.skipTest("Llama arms not banked")
        out = self._report([("belady_rec_v4", "bypass_v4c", "Llama tier value")])
        self.assertIn("DO NOT SHORTEN", out)

    def test_allows_shortening_the_arm_that_is_stable_from_the_start(self):
        if not _banked("q_none", "q_bypass"):
            self.skipTest("Qwen arms not banked")
        out = self._report([("q_none", "q_bypass", "Qwen tier value")])
        self.assertIn("may shorten", out)
        self.assertNotIn("DO NOT SHORTEN", out)

    def test_truncation_actually_truncates(self):
        if not _banked("q_none", "q_bypass"):
            self.skipTest("Qwen arms not banked")
        small = pc.delta("q_none", "q_bypass", upto=600)
        full = pc.delta("q_none", "q_bypass")
        self.assertLess(small[2], 700)
        self.assertGreater(full[2], 4000)

    def test_significance_alone_is_not_sufficient(self):
        """A truncation must keep the SIGN too. Llama at n=600 has |t|=6.3 -- far
        past any significance bar -- and is still the wrong answer."""
        if not _banked("belady_rec_v4", "bypass_v4c"):
            self.skipTest("Llama arms not banked")
        small = pc.delta("belady_rec_v4", "bypass_v4c", upto=600)
        full = pc.delta("belady_rec_v4", "bypass_v4c")
        self.assertGreater(abs(small[1]), 3, "precondition: n=600 is 'significant'")
        self.assertNotEqual(small[0] > 0, full[0] > 0, "precondition: the sign flips")

    def test_missing_arms_do_not_crash(self):
        out = self._report([("no_such_arm", "no_such_other", "phantom")])
        self.assertIn("not banked", out)


if __name__ == "__main__":
    unittest.main()
