"""T77: the write-side reward credits an admit with six times what admitting buys.

Found by refusing to believe the tool's own output. The best cell-based policy scored 135% of the oracle's room,
which is impossible -- the oracle sees the outcome and bounds every policy over the same reward. Cross-fitting
moved it to 133%, so it was not selection noise: the bound was not a bound, because `loaded` means "this key was
served later by whatever copy" and is credited to every decision on that key regardless of action.

These tests pin the three things that must not quietly revert: the tool refuses rather than reporting an
impossible verdict, the confound is still measurable on the log, and the causally identified effect is computed
WITHIN strata of the rule's own decision -- the naive flipped-vs-unflipped contrast has the wrong sign, so
getting that wrong is easy and would look like a result.
"""
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t66_stage_c as SC  # noqa: E402

VENV = os.path.join(REPO, ".venv", "bin", "python3")
PYBIN = VENV if os.path.exists(VENV) else sys.executable
LOG = os.path.join(REPO, "logs", "admit_decisions_wadmit_w7l.jsonl")
HAVE = os.path.exists(LOG)


@unittest.skipUnless(HAVE, "the stage B decision log is not on this machine")
class TheConfoundIsReal(unittest.TestCase):
    rows = SC.load_log(LOG) if HAVE else []

    def test_a_declined_block_is_recorded_as_loaded_far_too_often(self):
        d = [r for r in self.rows if not r["admit"]]
        p = sum(r["loaded"] for r in d) / len(d)
        self.assertGreater(p, 0.10, "declining no longer earns free credit; re-read the note before trusting it")

    def test_the_reward_prefers_declining_everything_which_the_live_arms_contradict(self):
        for r in self.rows:
            r["_one"] = 1.0
        never = {"score_key": "_one", "threshold": 2.0}
        v_never, _ = SC.snips(self.rows, never, 0.2)
        v_rule, _ = SC.snips(self.rows, SC.CANDIDATES[0][1], 0.2)
        self.assertGreater(v_never, v_rule,
                           "if this no longer holds the confound is gone and the note's retraction can be revisited")


@unittest.skipUnless(HAVE, "the stage B decision log is not on this machine")
class TheCausalEffectIsIdentifiedWithinStrata(unittest.TestCase):
    rows = SC.load_log(LOG) if HAVE else []

    def _effect(self, stratum):
        a = [r for r in stratum if r["admit"]]
        d = [r for r in stratum if not r["admit"]]
        return sum(r["loaded"] for r in a) / len(a) - sum(r["loaded"] for r in d) / len(d)

    def test_storing_helps_in_both_strata(self):
        for want in (True, False):
            st = [r for r in self.rows if bool(r.get("rule_admit")) == want]
            self.assertGreater(self._effect(st), 0, f"storing did not help where rule_admit={want}")

    def test_the_naive_contrast_has_the_wrong_sign_so_strata_are_not_optional(self):
        """flipped-admit and flipped-decline are different populations; comparing them directly inverts it."""
        fl = [r for r in self.rows if r.get("flipped")]
        self.assertLess(self._effect(fl), 0,
                        "the naive flipped contrast is no longer negative -- the trap this test documents is gone")

    def test_the_weighted_effect_is_far_below_what_the_reward_credits(self):
        tot_n = tot = 0.0
        for want in (True, False):
            st = [r for r in self.rows if bool(r.get("rule_admit")) == want]
            tot_n += len(st); tot += len(st) * self._effect(st)
        eff = tot / tot_n
        a = [r for r in self.rows if r["admit"]]
        credited = sum(r["loaded"] for r in a) / len(a)
        self.assertLess(eff, 0.15, f"causal effect {eff:.1%}")
        self.assertGreater(credited / eff, 3.0,
                           "the reward no longer over-credits an admit by several times; re-read the note")


class TheToolRefusesTheImpossible(unittest.TestCase):
    @unittest.skipUnless(HAVE, "the stage B decision log is not on this machine")
    def test_it_refuses_instead_of_reporting_a_verdict_built_on_a_broken_bound(self):
        r = subprocess.run([PYBIN, os.path.join(REPO, "tools", "t77_oracle_decomposition.py")],
                           cwd=REPO, capture_output=True, text=True, timeout=1800)
        self.assertEqual(r.returncode, 2)
        self.assertIn("REFUSING A VERDICT", r.stdout)
        self.assertNotIn("VERDICT: TARGETABLE", r.stdout)
        self.assertIn("+6.6", r.stdout, "the refusal does not point at the number that IS identified")

    def test_the_banked_json_records_the_refusal(self):
        p = os.path.join(REPO, "results", "sim", "t77_oracle_decomposition.json")
        if not os.path.exists(p):
            self.skipTest("T77 has not been run")
        self.assertIn("REFUSED", json.load(open(p))["verdict"])


if __name__ == "__main__":
    unittest.main()
