"""cost_pair.sh (T26): the cost-reward learner under the T24 floor vs the adaptive rule."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(REPO, "scripts", "cost_pair.sh")
B = open(P).read()


class CostPairTest(unittest.TestCase):
    def test_one_variable_floor_and_verification_by_both_costs(self):
        self.assertIn("KEEP=adaptive_$SUFFIX; GATE=cost_$SUFFIX", B)
        self.assertIn("RLKV_FETCH_GATE_MODE=cost RLKV_TTFT_BANDIT_SEED=$SEED RLKV_TTFT_BANDIT_MARGIN_S=$MARGIN RLKV_TTFT_BANDIT_OVERRIDE_CAP=$CAP", B)
        self.assertNotIn("RLKV_TTFT_FEED", B, "no client feed in cost mode")
        self.assertIn("COST-REWARD LEARNER ACTIVE", B); self.assertIn("CONSERVATIVE LEARNER ACTIVE", B)
        self.assertIn("'cost_obs_defer=[0-9]+'", B)
        self.assertIn("both > 0 required", B)
        self.assertIn("PRE-REGISTERED 2026-08-30 10:10", B); self.assertIn("PLANNED, launched only on GO", B)
        self.assertIn("COST PAIR COMPLETE", B); self.assertIn("ARM_FAILED cost_pair", B)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", P]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
