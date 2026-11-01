"""T91's runner and launcher: the budgeted residual (2026-09-13)."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(REPO, "scripts", "t91_budget_policy.sh"); BODY = open(R, errors="ignore").read()
L = os.path.join(REPO, "scripts", "t91_launch.sh"); LB = open(L, errors="ignore").read()
T80 = open(os.path.join(REPO, "scripts", "t80_online_policy.sh"), errors="ignore").read()


class TheRunner(unittest.TestCase):
    def test_syntax_and_executable(self):
        for f in (R, L):
            self.assertEqual(subprocess.run(["bash", "-n", f]).returncode, 0); self.assertTrue(os.access(f, os.X_OK))

    def test_the_learner_env_is_t80s_plus_the_lock_plus_the_budget_and_no_fixed_price(self):
        pol = next(l for l in BODY.split("\n") if l.startswith('POL_ENV="'))
        for k in ("RLKV_WAIT_POLICY_ONLINE=1", "RLKV_WAIT_POLICY_EPS=0.2", "RLKV_WAIT_POLICY_NMIN=10", "RLKV_WAIT_POLICY_WINDOW=500",
                  "RLKV_WAIT_POLICY_WARMUP=100", "RLKV_WAIT_POLICY_FORGET=300", "RLKV_WAIT_POLICY_SEED=80", "RLKV_WAIT_POLICY_EPS_LOCKED=0.05",
                  "RLKV_WAIT_POLICY_EXCESS_BUDGET=0.08", "RLKV_WAIT_POLICY_EXCESS_ETA=0.5", "RLKV_TTFT_FEED="):
            self.assertIn(k, pol, k)
        self.assertNotIn("RLKV_WAIT_POLICY_PRICE_MS", pol, "no fixed price: the self-priced bar is the mechanism under test")
        self.assertNotIn("t89_price.json", BODY)

    def test_the_control_is_the_rule_as_shipped_with_the_feed(self):
        self.assertIn('RULE_ENV="$BASE RLKV_WAIT_DECISION_LOG=$RLOG RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$RULE.jsonl"', BODY)

    def test_verify_requires_the_budget_and_lock_banners_on_the_learner_only_and_reports_the_excess(self):
        blk = BODY.split("verify_policy() {", 1)[1].split("\n}", 1)[0]
        self.assertIn("EXCESS BUDGET ACTIVE", blk); self.assertIn("EXPLORATION LOCKS", blk)
        self.assertIn('[ "${PRB:-0}" -gt 0 ] && [ "${LKB:-0}" -gt 0 ] && [ "${PRC:-0}" = 0 ]', blk)
        self.assertIn("wait_policy_excess_milli", blk); self.assertIn("REPORTED, not banded", blk)

    def test_arms_markers_and_bars(self):
        self.assertIn("RULE=t91_rule_${SUFFIX}${M}; POL=t91_budget_${SUFFIX}${M}", BODY)
        self.assertIn("=== T91 COMPLETE", BODY)
        for s in ("PASS if V > +200 ms at t > 3", "FAIL if V < -100 ms at t < -3"):
            self.assertIn(s, BODY, s); self.assertIn(s, T80, s)
        for s in ("t90_rule_", "t90_priced_", "=== T90", "t80_rule_", "=== T80 COMPLETE"):
            self.assertNotIn(s, BODY, s)

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve"); self.assertNotRegex(LB, r"vllm serve")


class TheLauncher(unittest.TestCase):
    def test_it_merges_t91_or_goes_straight_to_the_arms_when_the_branch_is_pruned(self):
        self.assertIn("git merge-tree --write-tree main t91", LB)
        self.assertIn("grep -q 'wait_policy_excess_budget' bounded_fs_tier.py", LB)
        self.assertIn("going straight to the arms", LB)
        self.assertIn('[ "$AFTER" -lt "$BEFORE" ]', LB)

    def test_it_reruns_the_covering_suites_then_execs_the_runner_with_the_launchers_suffix(self):
        self.assertRegex(LB, r"unittest .*test_t91_budget")
        self.assertIn("exec bash scripts/t91_budget_policy.sh llama p1", LB)
        self.assertIn("MODEL=llama; SUFFIX=p1", LB); self.assertIn("LOG=logs/t91_budget_policy${SFX}_chain.log", LB)
        self.assertNotIn("scripts/t89", LB); self.assertNotIn("main t89", LB)   # it merges t91, runs t91


if __name__ == "__main__":
    unittest.main()
