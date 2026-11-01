"""crossover_model.py: contract tests.

The model's only job is to make a prediction that CAN BE WRONG about arms nobody has
run. Two things would silently destroy that: a sign error (which flips the whole
curve and did occur once during development, caught only because the 1x point stopped
reproducing the banked measurement), and a fit that quietly stops matching the data it
was fitted to. Both are pinned here.

These run against the banked Era-8 arms, so they skip cleanly on a checkout without
results rather than failing.
"""
import os
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.sys.path.insert(0, os.path.join(REPO, "tools"))
os.chdir(REPO)

import crossover_model as cm            # noqa: E402


class CrossoverModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = cm.analyse()
        cls.ok = [r for r in cls.rows if not r.get("error")]

    def _need_both(self):
        if len(self.ok) != 2:
            self.skipTest("banked Era-8 pairs not present")

    # -- the self-consistency check that caught the sign error ---------------
    def test_fit_reproduces_the_banked_1x_point(self):
        """The dose curve is anchored at 1x by a measured arm. If the model cannot
        reproduce that point it is not describing this system, and every extrapolated
        dose is noise."""
        self._need_both()
        d = cm.dose_prediction(self.rows)
        self.assertIsNotNone(d)
        qwen = next(r for r in self.ok if r["model"] == "qwen")
        pred_1x = next(t for N, _, t in d["preds"] if N == 1)
        self.assertAlmostEqual(pred_1x, qwen["meas_tier_value_ms"], delta=60,
                               msg=f"1x predicts {pred_1x:.0f}, measured "
                                   f"{qwen['meas_tier_value_ms']:.0f} -- likely a sign error")

    def test_more_bytes_must_hurt(self):
        """k is ms per marginal MB and must be NEGATIVE: dosing bytes cannot make the
        tier more valuable. A positive k is the signature of the flipped subtraction."""
        self._need_both()
        d = cm.dose_prediction(self.rows)
        self.assertLess(d["k_ms_per_MB"], 0,
                        "dosing bytes was modelled as IMPROVING the tier")

    def test_predicted_curve_is_monotonically_decreasing(self):
        self._need_both()
        vals = [t for _, _, t in cm.dose_prediction(self.rows)["preds"]]
        for a, b in zip(vals, vals[1:]):
            self.assertLess(b, a, f"curve not monotone: {vals}")

    # -- the first-order rule itself ----------------------------------------
    def test_kappa_is_fetch_over_recompute(self):
        self._need_both()
        for r in self.ok:
            self.assertAlmostEqual(r["kappa"],
                                   r["t_fetch_us"] / r["t_recompute_us"], places=6)

    def test_mha_carries_about_nine_times_the_bytes_of_gqa(self):
        """The geometry constants are the model's only un-measured input; a typo there
        would silently move every prediction."""
        ratio = (cm.GEOMETRY["llama"]["bytes_per_token"]
                 / cm.GEOMETRY["qwen"]["bytes_per_token"])
        self.assertAlmostEqual(ratio, 9.14, delta=0.05)

    def test_sign_convention_positive_means_the_tier_pays(self):
        """Qwen's tier is measured to PAY and Llama's to COST. If these come back with
        the same sign, the paired delta is inverted somewhere."""
        self._need_both()
        q = next(r for r in self.ok if r["model"] == "qwen")
        l = next(r for r in self.ok if r["model"] == "llama")
        self.assertGreater(q["meas_tier_value_ms"], 0, "Qwen's tier should pay")
        self.assertLess(l["meas_tier_value_ms"], 0, "Llama's tier should cost")

    def test_missing_arms_degrade_instead_of_crashing(self):
        saved = cm.PAIRS[:]
        try:
            cm.PAIRS.append(("qwen", "no_such_arm", "no_such_arm_b"))
            rows = cm.analyse()
            self.assertTrue(any(r.get("error") for r in rows))
        finally:
            cm.PAIRS[:] = saved


if __name__ == "__main__":
    unittest.main()
