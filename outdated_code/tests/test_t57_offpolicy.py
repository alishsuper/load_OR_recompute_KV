"""T57 stage 1: the off-policy evaluator that decides whether the live RL arm is worth 5 machine hours (2026-09-08).

Four learner arms have already lost to the wait rule, every one against a rule T37b then showed was miscalibrated. This
tool answers the question without an engine, from T37b's randomised log. That makes its arithmetic load-bearing: an
overfitted policy, a wrong propensity or a silently retuned constant would send us to run -- or not run -- an experiment
on a number that is not real. The null test below is the important one: on data where the action cannot matter, the
cross-fitted learner must NOT find a win.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, REPO)
os.chdir(REPO)
import t57_offpolicy as op  # noqa: E402
from lane4_counterfactual import bucket_of  # noqa: E402


def make_rows(n, rng, gain_ms=0.0, flip=0.20):
    """A synthetic log. gain_ms > 0 means deferring is genuinely worth that much; 0 means the action cannot matter."""
    rows = []
    for i in range(n):
        wait = float(rng.uniform(1.0, 12.0))
        backlog = float(rng.uniform(0.0, 10.0))
        rec = float(rng.uniform(1.0, 3.0))
        rule = max(wait - backlog, 0.0) > rec
        flipped = bool(rng.random() < flip)
        act = (not rule) if flipped else rule
        y = 5.0 + float(rng.normal(0, 0.5)) - (gain_ms / 1000.0 if act else 0.0)
        rows.append({"rid": f"rlkv{i:06d}", "flipped": flipped, "rule_defer": rule, "defer": act,
                     "margin": wait - backlog - rec, "tokens": 6800, "real": y,
                     "wait_s": wait, "backlog_s": backlog, "rec_s": rec, "rate": 9e8, "c_us": 280.0,
                     "t": 1000.0 + 2.7 * i, "inflight": float(rng.uniform(0, 2e9))})
    return bucket_of(rows)


def evaluate(rows, names=("always_fetch", "always_defer", "linear", "tabular"), rich=False):
    f = op.frame(rows)
    _, A = op.linear_actions(f)
    Z = op.zmat(f, rich=rich)
    nb = int(f["bucket"].max()) + 1
    return op.crossfit(f, np.arange(len(f["y"])), A, Z, list(names), nb)


class NullTest(unittest.TestCase):
    """The failure this tool must not have: finding a policy where none exists."""

    def test_a_learner_finds_no_win_when_the_action_cannot_matter(self):
        rng = np.random.default_rng(7)
        r = evaluate(make_rows(4000, rng, gain_ms=0.0))
        best_const = min(r["always_fetch"]["snips_s"], r["always_defer"]["snips_s"])
        for nm in ("linear", "tabular"):
            gain = (best_const - r[nm]["snips_s"]) * 1000
            self.assertLess(gain, 120.0, f"{nm} claims {gain:.0f} ms out of pure noise; cross-fitting is not working")

    def test_the_same_data_fitted_and_scored_in_sample_DOES_overfit(self):
        """The control for the test above: without cross-fitting the tabular policy invents a win, which is why the
        tool never scores a policy on a row that trained it."""
        rows = make_rows(4000, np.random.default_rng(7), gain_ms=0.0)
        f = op.frame(rows)
        idx = np.arange(len(f["y"]))
        table = op.fit_tabular(f, idx)                      # fitted on everything
        act = np.array([table[b] for b in f["bucket"]], dtype=bool)
        in_sample, _ = op._snips(f, idx, act)
        const = min(op._snips(f, idx, np.zeros(len(idx), bool))[0], op._snips(f, idx, np.ones(len(idx), bool))[0])
        self.assertLess(in_sample, const, "in-sample fitting should look better than any constant; that is the trap")


class RecoversATruth(unittest.TestCase):
    def test_a_real_advantage_is_recovered_at_roughly_its_size(self):
        rng = np.random.default_rng(11)
        r = evaluate(make_rows(6000, rng, gain_ms=800.0))
        gain = (r["always_fetch"]["snips_s"] - r["always_defer"]["snips_s"]) * 1000
        self.assertAlmostEqual(gain, 800.0, delta=150.0, msg=f"planted 800 ms, measured {gain:.0f}")

    def test_the_learned_class_matches_the_better_constant_when_the_truth_is_a_constant(self):
        rng = np.random.default_rng(13)
        r = evaluate(make_rows(6000, rng, gain_ms=800.0))
        self.assertAlmostEqual(r["linear"]["snips_s"] * 1000, r["always_defer"]["snips_s"] * 1000, delta=120.0)


class Arithmetic(unittest.TestCase):
    def test_snips_is_the_propensity_weighted_mean_over_matching_rows(self):
        f = {"a": np.array([True, True, False, False]), "y": np.array([1.0, 3.0, 5.0, 7.0]),
             "prop": np.array([0.8, 0.2, 0.8, 0.2])}
        idx = np.arange(4)
        v, ess = op._snips(f, idx, np.array([True, True, True, True]))
        self.assertAlmostEqual(v, (1.25 * 1.0 + 5.0 * 3.0) / (1.25 + 5.0), places=9)
        self.assertGreater(ess, 0)

    def test_the_registered_clip_never_binds_at_these_propensities(self):
        self.assertGreater(op.CLIP, 1.0 / op.FLIP_FRAC, "a clip at or under 1/0.20 would silently bias every estimate")

    def test_the_registered_constants_are_what_the_docstring_promises(self):
        self.assertEqual(op.FLIP_FRAC, 0.20)
        self.assertEqual(op.GATE_MS, 200.0)
        self.assertEqual(op.FOLDS, 5)
        self.assertEqual(op.MIN_ESS, 200.0)
        for k in ("0.20", "200 ms", "5 folds", "self-normalised IPS", "doubly-robust"):
            self.assertIn(k, op.__doc__, k)

    def test_every_row_is_evaluated_by_a_model_that_did_not_see_it(self):
        rows = make_rows(500, np.random.default_rng(3))
        f = op.frame(rows)
        for k in range(op.FOLDS):
            self.assertTrue((f["fold"] == k).any(), f"fold {k} is empty; cross-fitting would silently skip it")
        self.assertEqual(set(np.unique(f["fold"])), set(range(op.FOLDS)))


class Propensities(unittest.TestCase):
    def test_the_propensity_follows_the_action_not_the_rule(self):
        rows = make_rows(300, np.random.default_rng(5))
        f = op.frame(rows)
        followed = f["a"] == f["rule"]
        self.assertTrue(np.allclose(f["prop"][followed], 0.8))
        self.assertTrue(np.allclose(f["prop"][~followed], 0.2))

    def test_the_rule_is_recomputable_from_the_features(self):
        rows = make_rows(300, np.random.default_rng(6))
        f = op.frame(rows)
        self.assertTrue((op.alpha_action(f, 1.0) == f["rule"]).all(),
                        "if alpha 1.0 does not reproduce the logged branch, no swept alpha can be evaluated")


class Cli(unittest.TestCase):
    """CHECK 1 and CHECK 2 must stop the tool, not warn."""

    def write(self, d, flip, break_rule=False):
        rng = np.random.default_rng(2)
        rows, res = [], []
        for i in range(400):
            wait, backlog, rec = float(rng.uniform(1, 12)), float(rng.uniform(0, 10)), float(rng.uniform(1, 3))
            rule = max(wait - backlog, 0.0) > rec
            if break_rule:
                rule = not rule                                  # the log's branch no longer matches its own features
            flipped = bool(rng.random() < flip)
            rows.append({"req_id": f"cmpl-rlkv{i:06d}-0-x", "tokens": 6800, "rate": 9e8, "wait_s": wait,
                         "backlog_s": backlog, "rec_s": rec, "c_us": 280, "defer": (not rule) if flipped else rule,
                         "sticky": True, "rule_defer": rule, "flipped": flipped, "margin": wait - backlog - rec})
            res.append({"index": i, "ttft": 5.0 + float(rng.normal(0, 0.3))})
        log = os.path.join(d, "log.jsonl"); out = os.path.join(d, "res.json")
        with open(log, "w") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")
        json.dump({"results": res}, open(out, "w"))
        return log, out

    def run_cli(self, log, out):
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "t57_offpolicy.py"), "--log", log,
                            "--results", out, "--reps", "3", "--reps-logistic", "2"],
                           cwd=REPO, capture_output=True, text=True, timeout=600)
        return r.returncode, r.stdout

    def test_a_wrong_flip_rate_refuses_to_report(self):
        d = tempfile.mkdtemp()
        rc, out = self.run_cli(*self.write(d, flip=0.50))
        self.assertEqual(rc, 2, out[-600:])
        self.assertIn("does not match the registered propensity", out)
        self.assertNotIn("THE GATE", out, "no estimate may be printed after CHECK 1 fails")

    def test_a_rule_that_does_not_match_its_features_refuses_to_report(self):
        d = tempfile.mkdtemp()
        rc, out = self.run_cli(*self.write(d, flip=0.20, break_rule=True))
        self.assertEqual(rc, 2, out[-600:])
        self.assertIn("CHECK 2", out)
        self.assertNotIn("THE GATE", out)

    def test_a_clean_log_runs_through_both_gates(self):
        d = tempfile.mkdtemp()
        rc, out = self.run_cli(*self.write(d, flip=0.20))
        self.assertEqual(rc, 0, out[-600:])
        for k in ("CHECK 1", "CHECK 2", "THE GATE", "GATE 2", "VERDICT"):
            self.assertIn(k, out, k)


class BankedResult(unittest.TestCase):
    """The banked stage-1 numbers, so a later edit that moves them fails here instead of in the report."""

    PATH = "results/offpolicy/t57_stage1_w8l.json"

    def setUp(self):
        if not os.path.exists(self.PATH):
            self.skipTest("stage 1 not run in this checkout")
        self.d = json.load(open(self.PATH))

    def test_the_join_matches_the_banked_bound(self):
        self.assertEqual(self.d["n"], 2699, "T37b's banked bound was computed on 2,699 joined decisions")

    def test_gate_one_clears_and_gate_two_fails(self):
        self.assertTrue(self.d["gates"]["linear_vs_alpha_1.00"]["clears"])
        self.assertFalse(self.d["gates"]["linear_vs_always_defer"]["clears"])
        self.assertIn("constant", self.d["verdict"])

    def test_the_learned_policy_collapsed_to_never_fetching(self):
        self.assertGreater(self.d["point"]["linear"]["defer_share"], 0.99)
        for c in self.d["chosen_linear"]:
            self.assertEqual(c["alpha"], 0.0, "every fold dropped the GPU-backlog term entirely")


class RichStateNull(unittest.TestCase):
    """T64's registered gate: richer state may not buy a win by overfitting.

    Stage 1 used six static per-request features and found a constant. T64 adds inflight and seven derived temporal
    columns, which is exactly the situation where a cross-fitting bug would show up as a spurious learned policy. The
    null test is therefore re-run on the NEW matrix before any value is read from it."""

    def test_rich_features_find_no_win_when_the_action_cannot_matter(self):
        rng = np.random.default_rng(17)
        r = evaluate(make_rows(4000, rng, gain_ms=0.0), names=("always_fetch", "always_defer", "linear", "tabular"), rich=True)
        best_const = min(r["always_fetch"]["snips_s"], r["always_defer"]["snips_s"])
        for nm in ("linear", "tabular"):
            gain = (best_const - r[nm]["snips_s"]) * 1000
            self.assertLess(gain, 120.0, f"{nm} claims {gain:.0f} ms out of noise with the rich matrix")

    def test_the_rich_matrix_is_actually_wider(self):
        rows = make_rows(300, np.random.default_rng(5))
        f = op.frame(rows)
        self.assertGreater(op.zmat(f, rich=True).shape[1], op.zmat(f).shape[1] + 5,
                           "the rich state should add inflight plus the temporal columns, not one or two")

    def test_every_rich_column_is_finite_and_none_leaks_the_outcome(self):
        rows = make_rows(500, np.random.default_rng(9), gain_ms=800.0)
        f = op.frame(rows)
        cols = op.rich_columns(f)
        for k, v in cols.items():
            self.assertTrue(np.all(np.isfinite(v)), f"{k} has non-finite values")
            corr = abs(np.corrcoef(v, f["y"])[0, 1]) if v.std() > 0 else 0.0
            self.assertLess(corr, 0.95, f"{k} is almost the outcome itself -- that would be leakage, not a feature")

    def test_the_rolling_share_does_not_include_the_current_action(self):
        """A feature that contains its own label is leakage. The share is shifted by construction; this pins it."""
        rows = make_rows(200, np.random.default_rng(3))
        f = op.frame(rows)
        share = op.rich_columns(f)["defer_share_50"]
        order = np.argsort(f["t"], kind="stable")
        self.assertEqual(share[order][0], 0.0, "the first decision has no history, so its share must be 0")


if __name__ == "__main__":
    unittest.main()
