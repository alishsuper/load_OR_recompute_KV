"""Whether MTDS's Eq. 9 can decide anything on a given model -- and whether our claim about it is checkable.

The user asked why the MTDS comparison is Llama-only. The answer is structural: in

    defer iff  tokens x bytes_per_token / B_w  >=  tokens x c

TOKENS CANCELS, so Eq. 9 is a per-token constant and returns the same answer for every request in a run. It
cannot express a per-request decision; it picks always-fetch or never-fetch depending on which side of
bytes_per_token / B_w >= c the hardware falls.

That is a claim about SOMEONE ELSE'S published rule, which is the kind of claim this project has got wrong by
reasoning rather than measuring (three corrections on 09-10 alone). So the tool validates the closed form against
the three arms that really ran Eq. 9 before it predicts anything, and these tests pin that it refuses to conclude
when the validation fails.
"""
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import mtds_eq9_binding as M  # noqa: E402

VENV = os.path.join(REPO, ".venv", "bin", "python3")
PYBIN = VENV if os.path.exists(VENV) else sys.executable
BANKED = os.path.join(REPO, "results", "sim", "mtds_eq9_binding.json")


class TheClosedForm(unittest.TestCase):
    def test_tokens_cancel_so_the_answer_does_not_depend_on_request_size(self):
        """The whole point: their rule gives one answer for the entire run."""
        for tokens in (1, 100, 6000, 100000):
            load = tokens * 524288.0 / 3.5e9
            saved = tokens * 274e-6
            self.assertEqual(load >= saved, M.verdict(524288.0, 3.5e9, 274.0)[0].startswith("DEFER"),
                             f"the per-request form and the per-token form disagree at {tokens} tokens")

    def test_it_defers_when_reading_a_token_costs_more_than_recomputing_it(self):
        says, load_us, ratio = M.verdict(524288.0, 6.84e8, 274.0)
        self.assertTrue(says.startswith("DEFER"))
        self.assertGreater(ratio, 1.0)

    def test_it_fetches_when_reading_is_cheaper(self):
        says, load_us, ratio = M.verdict(57344.0, 3.5e9, 213.0)
        self.assertTrue(says.startswith("FETCH"))
        self.assertLess(ratio, 1.0)

    def test_the_qwen_margin_is_not_marginal(self):
        """A conclusion that rests on a 1.02x margin would be noise; this one must not."""
        _, _, ratio = M.verdict(57344.0, 1.468e9, 213.0)
        self.assertLess(ratio, 0.5, f"Qwen is closer to the boundary than claimed: {ratio:.2f}x")


class ItValidatesBeforeItPredicts(unittest.TestCase):
    def test_the_prediction_reproduces_every_arm_that_ran_eq9(self):
        self.assertTrue(os.path.exists(BANKED), "the tool has not been run")
        d = json.load(open(BANKED))
        self.assertTrue(d["validation"], "nothing was validated against")
        for v in d["validation"]:
            self.assertTrue(v["agrees"], f"{v['arm']}: predicted {v['predicted']} but observed "
                                         f"{v['observed_defer']} defer / {v['observed_fetch']} fetch")

    def test_the_validation_set_covers_both_bandwidth_modes(self):
        """Agreeing only where the rule fetches everything would prove much less."""
        d = json.load(open(BANKED))
        modes = {v["mode"] for v in d["validation"]}
        self.assertEqual(modes, {"nominal", "measured"}, f"validated only against {modes}")
        says = {v["predicted"].split()[0] for v in d["validation"]}
        self.assertEqual(says, {"FETCH", "DEFER"}, "the validation set never exercises both answers")

    def test_it_refuses_to_conclude_when_the_form_disagrees_with_the_arms(self):
        """Point the geometry at a wrong value and the tool must abort, not carry on predicting."""
        import copy
        real = copy.deepcopy(M.GEOMETRY)
        try:
            M.GEOMETRY["Llama-2"] = 1024.0        # absurd: predicts fetch-everything in both modes
            code = M.main(["--json", os.devnull])
            self.assertEqual(code, 2, "it drew a conclusion from a form that does not match the arms")
        finally:
            M.GEOMETRY.clear(); M.GEOMETRY.update(real)


class TheToolEndToEnd(unittest.TestCase):
    def test_it_runs_and_concludes_qwen_cannot_bind(self):
        r = subprocess.run([PYBIN, os.path.join(REPO, "tools", "mtds_eq9_binding.py")],
                           cwd=REPO, capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("AGREES", r.stdout)
        self.assertIn("Eq. 9 CANNOT decline", r.stdout)
        self.assertLess(r.stdout.index("VALIDATION"), r.stdout.index("CONCLUSION"),
                        "it concludes before it validates")

    def test_the_banked_json_says_qwen_cannot_bind(self):
        d = json.load(open(BANKED))
        self.assertFalse(d["qwen_can_bind"])
        qwen = [r for r in d["table"] if r["model"] == "Qwen2.5"]
        self.assertTrue(qwen)
        self.assertTrue(all(r["says"].startswith("FETCH") for r in qwen))


if __name__ == "__main__":
    unittest.main()
