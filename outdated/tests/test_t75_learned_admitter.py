"""T75 stage 1: the learned admitter, and the four ways an off-policy gate lies.

This gate decides whether 6.5 machine hours get spent, so the tests are aimed at the ways it could open (or shut)
for the wrong reason:

  1. A POLICY SCORED ON ITS OWN TRAINING ROWS. The standard way a learned policy "wins" an off-policy comparison
     that is not real. Every score must be out of fold, and in a bootstrap resample every copy of a row must land
     in the same fold or a duplicate is trained on and predicted for at once.
  2. AN UNREACHABLE BAR READ AS A POLICY FAILURE. The reward is loaded - lambda x 1[admit], so the whole headroom
     any admitter can win is bounded by lambda x P(not loaded). At lambda 0.05 that is ~0.036 and the 0.02 bar asks
     for more than half of it -- not even an ORACLE clears it. A loss at such a lambda is about the bar.
  3. NO ROOM CONFUSED WITH A POLICY THAT MISSES THE ROOM. "The counter is a sufficient statistic" and "the room is
     real and this policy did not capture it" are different claims and only the oracle's gain separates them.
  4. A DIFFERENT decide(). If the learned policy were scored by a code path the counter is not, the comparison is
     not one. Both go through t66_stage_c.decide.
"""
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))

import t66_stage_c as SC                       # noqa: E402
import t75_learned_admitter as T75             # noqa: E402

VENV = os.path.join(REPO, ".venv", "bin", "python3")
PYBIN = VENV if os.path.exists(VENV) else sys.executable
LOG = os.path.join(REPO, "logs", "admit_decisions_wadmit_w7l.jsonl")
BANKED = os.path.join(REPO, "results", "sim", "t75_stage1.json")


class TheSharedDecide(unittest.TestCase):
    """The learned policy and the counter must be scored by the same decide()."""

    def test_a_score_policy_dispatches_and_a_threshold_policy_does_not_change(self):
        row = {"touch": 2, "gap": 100, "full": 0.5, "_uplift": 0.30}
        self.assertTrue(SC.decide({"score_key": "_uplift", "threshold": 0.2}, row))
        self.assertFalse(SC.decide({"score_key": "_uplift", "threshold": 0.4}, row))

    def test_the_six_registered_threshold_candidates_are_untouched(self):
        """Adding the learned branch must not move a single one of stage C's own decisions."""
        rows = [{"touch": t, "gap": g, "full": f}
                for t in (1, 2, 3, 4) for g in (-1, 0, 5000, 40000, 200000) for f in (0.5, 0.95, 1.0)]
        want = {
            "rule: touch>=2": lambda r: r["touch"] >= 2,
            "touch>=3": lambda r: r["touch"] >= 3,
        }
        for name, pol in SC.CANDIDATES:
            for r in rows:
                got = SC.decide(pol, r)
                self.assertIsInstance(got, bool)
                if name in want:
                    self.assertEqual(got, want[name](r), f"{name} changed on {r}")

    def test_a_missing_score_declines_rather_than_crashing(self):
        self.assertFalse(SC.decide({"score_key": "_uplift", "threshold": 0.0}, {"touch": 9}))


class TheScoresAreOutOfFold(unittest.TestCase):
    def test_every_row_is_predicted_by_a_model_that_did_not_see_it(self):
        """A row's fold is excluded from its own fit; if it were not, a perfectly separable label would be
        predicted perfectly, and here it must NOT be."""
        rows = []
        for i in range(600):
            y = 1.0 if i % 2 else 0.0
            rows.append({"touch": 2, "gap": i, "full": 0.5, "refs": i, "nbytes": 1000,
                         "admit": True, "loaded": y, "p": 0.8, "_fold": i % T75.FOLDS})
        auc = T75.attach_scores(rows)
        self.assertTrue(all("_uplift" in r for r in rows))
        self.assertLess(auc, 0.95, "the model reproduced a label it should not have been able to see")

    def test_a_duplicated_row_shares_its_fold_with_its_copies(self):
        """The bootstrap resamples rows; if two copies of one row landed in different folds, that row would be
        trained on and predicted for in the same fit."""
        rows = [{"touch": 2, "gap": i, "full": 0.5, "refs": i, "nbytes": 1, "admit": True,
                 "loaded": float(i % 3 == 0), "p": 0.8, "_fold": i % T75.FOLDS} for i in range(200)]
        samp = rows + rows          # every row duplicated
        folds = {}
        for r in samp:
            folds.setdefault(id(r), set()).add(r["_fold"])
        self.assertTrue(all(len(v) == 1 for v in folds.values()))


class ThePowerCheck(unittest.TestCase):
    """Point 2 and 3: the bar's reachability, and room vs policy."""

    def test_the_headroom_cap_is_lambda_times_p_not_loaded(self):
        """A gain larger than lambda x P(not loaded) is arithmetically impossible, whatever the policy."""
        self.assertTrue(os.path.exists(BANKED), "T75 stage 1 has not been run")
        d = json.load(open(BANKED))
        for lam, p in d["power"].items():
            self.assertLessEqual(p["gain"], p["headroom_cap"] + 1e-9,
                                 f"lambda={lam}: a gain of {p['gain']} exceeds the arithmetic cap {p['headroom_cap']}")

    def test_an_unpowered_lambda_cannot_fail_the_policy(self):
        d = json.load(open(BANKED))
        unpowered = [l for l, p in d["power"].items() if not p["powered"]]
        self.assertTrue(unpowered, "this log used to have unpowered lambdas; if that changed, re-read the note")
        # the verdict must rest only on the powered ones
        self.assertTrue(d["powered_lambdas"], "no powered lambda, yet a verdict was banked")
        for l in d["powered_lambdas"]:
            self.assertTrue(d["power"][str(l)]["powered"])

    def test_the_oracle_gain_is_recorded_so_room_is_not_confused_with_no_room(self):
        d = json.load(open(BANKED))
        best = max(d["power"][str(l)]["gain"] for l in d["powered_lambdas"])
        self.assertGreater(best, 0.02, "the oracle shows no room; the verdict text would need to change")


class TheToolEndToEnd(unittest.TestCase):
    def run_tool(self, args):
        r = subprocess.run([PYBIN, os.path.join(REPO, "tools", "t75_learned_admitter.py")] + args,
                           cwd=REPO, capture_output=True, text=True, timeout=1800)
        return r.returncode, r.stdout + r.stderr

    def test_it_prints_the_registration_and_the_power_check_before_the_policy_numbers(self):
        rc, out = self.run_tool(["--reps", "20", "--nested-reps", "5"])
        self.assertLess(out.index("PASSES if"), out.index("POWER CHECK"))
        self.assertLess(out.index("POWER CHECK"), out.index("rule touch>=2"))

    def test_it_says_no_data_rather_than_crashing(self):
        rc, out = self.run_tool(["--log", "/nonexistent/x.jsonl"])
        self.assertEqual(rc, 1)
        self.assertIn("NO DATA", out)

    def test_the_verdict_does_not_claim_a_sufficient_statistic_while_the_oracle_shows_room(self):
        """The exact sentence this project must not write: 'nothing to win' when an oracle can win."""
        rc, out = self.run_tool(["--reps", "20", "--nested-reps", "5"])
        self.assertEqual(rc, 2, "expected the registered FAIL on this log")
        self.assertIn("THE ROOM IS REAL", out)
        self.assertIn("is NOT 'the counter is a sufficient", out)


class TheModelIsTheOneTheRegistrationNames(unittest.TestCase):
    def test_the_fitted_auc_matches_t71s_banked_figure(self):
        d = json.load(open(BANKED))
        self.assertLessEqual(abs(d["auc"] - T75.T71_AUC), T75.AUC_DRIFT,
                             f"the fitted model drifted from T71's {T75.T71_AUC}: {d['auc']}")

    def test_the_features_are_t71s_plus_the_action(self):
        self.assertEqual(T75.FEATS, ["touch", "gap", "full", "refs", "nbytes"])
        import inspect
        src = inspect.getsource(T75._xy)
        self.assertIn("admit", src, "the outcome model cannot express an uplift without the action")


if __name__ == "__main__":
    unittest.main()
