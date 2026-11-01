"""T90's runner: T80's pair with the measured price and locked exploration on the learner's side (2026-09-11)."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(REPO, "scripts", "t90_priced_policy.sh")
BODY = open(R, errors="ignore").read()
T80 = open(os.path.join(REPO, "scripts", "t80_online_policy.sh"), errors="ignore").read()


class TheRunner(unittest.TestCase):
    def test_syntax_and_executable(self):
        self.assertEqual(subprocess.run(["bash", "-n", R]).returncode, 0)
        self.assertTrue(os.access(R, os.X_OK))

    def test_the_price_is_read_from_t89s_banked_analysis_never_typed(self):
        self.assertIn("json.load(open('results/sim/t89_price.json'))", BODY)
        self.assertIn("d['arms'][1]['price_s']", BODY, "the +10 arm: the excess a priced learner is expected to sit at")
        self.assertIn("if d.get('valid') else 0", BODY)
        self.assertIn('=== T90 NOT RUN: no measured price ===', BODY)
        self.assertNotRegex(BODY, r"RLKV_WAIT_POLICY_PRICE_MS=\d", "a literal price would be a chosen price")
        self.assertIn("RLKV_WAIT_POLICY_PRICE_MS=$PRICE_MS", BODY)

    def test_exploration_locks_at_five_percent_and_everything_else_is_t80s(self):
        self.assertIn("RLKV_WAIT_POLICY_EPS_LOCKED=0.05", BODY)
        for k in ("RLKV_WAIT_POLICY_ONLINE=1", "RLKV_WAIT_POLICY_EPS=0.2", "RLKV_WAIT_POLICY_NMIN=10", "RLKV_WAIT_POLICY_WINDOW=500",
                  "RLKV_WAIT_POLICY_WARMUP=100", "RLKV_WAIT_POLICY_FORGET=300", "RLKV_WAIT_POLICY_SEED=80"):
            self.assertIn(k, BODY, k)

    def test_the_control_is_the_rule_as_shipped(self):
        self.assertIn('RULE_ENV="$BASE RLKV_WAIT_DECISION_LOG=$RLOG RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$RULE.jsonl"', BODY)

    def test_verify_requires_both_new_banners_on_the_learner_and_none_on_the_control(self):
        blk = BODY.split("verify_policy() {", 1)[1].split("\n}", 1)[0]
        self.assertIn("CONGESTION PRICE ACTIVE", blk); self.assertIn("EXPLORATION LOCKS", blk)
        self.assertIn('[ "${PRB:-0}" -gt 0 ] && [ "${LKB:-0}" -gt 0 ] && [ "${PRC:-0}" = 0 ]', blk)

    def test_the_arms_and_markers_are_t90s(self):
        self.assertIn("RULE=t90_rule_${SUFFIX}${M}; POL=t90_priced_${SUFFIX}${M}", BODY)
        self.assertIn("=== T90 COMPLETE", BODY)
        for s in ("t80_rule_", "t80_online_", "=== T80"):
            self.assertNotIn(s, BODY, s)

    def test_the_same_registered_bars_as_t80(self):
        for s in ("PASS if V > +200 ms at t > 3", "FAIL if V < -100 ms at t < -3"):
            self.assertIn(s, BODY, s); self.assertIn(s, T80, s)

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve")


if __name__ == "__main__":
    unittest.main()
