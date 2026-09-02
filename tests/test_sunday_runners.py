"""Sunday runners prepared 08-29 (launched only on GO): robust_pair.sh (step 3, induced slow state),
ttft_bandit_pair.sh (T20), and weekend_chain_v6 (ctx_sweep deferred; Sunday slot behind SUNDAY_GO)."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = open(os.path.join(REPO, "scripts", "robust_pair.sh")).read()
T = open(os.path.join(REPO, "scripts", "ttft_bandit_pair.sh")).read()
C = open(os.path.join(REPO, "scripts", "weekend_chain_v6.sh")).read()


class RobustPairTest(unittest.TestCase):
    def test_induces_and_verifies_the_slow_state_with_the_keeper_held(self):
        self.assertIn("touch logs/PROFILE_HOLD", R)
        self.assertIn("powerprofilesctl set power-saver", R)
        self.assertIn('[ "$(epp)" = "power" ] || { say "$ARM VOID', R, "EPP re-verified right before each engine start")
        self.assertIn("rm -f logs/PROFILE_HOLD", R)
        self.assertIn("powerprofilesctl set performance", R)
        self.assertNotIn('sudo -n powerprofilesctl set "$PROFILE"', R, "the A/B substrate profile must not be re-applied")

    def test_fixed_gate_vs_mode_one_variable_and_lifted_absolute_guard(self):
        self.assertIn("KEEP=gated_ps; GATE=${MODE}_ps", R)
        self.assertIn('FIXED_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=fixed"', R)
        self.assertIn('GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=$MODE $FEED_ENV"', R)
        self.assertIn("ABS_LIMIT=20", R); self.assertIn("REL_LIMIT=1.4", R)
        for m in ("bandit)", "ttft)", "adaptive)"):
            self.assertIn(m, R)

    def test_verify_expands_the_mode_banner(self):
        self.assertIn('GB=$(grep -c "$BANNER"', R, "single quotes grepped the literal $BANNER and voided a good pair on 08-30")
        self.assertNotIn("grep -c '$BANNER'", R)

    def test_pre_registration_against_the_fast_state_reference(self):
        self.assertIn("PRE-REGISTERED 2026-08-29 13:20", R)
        self.assertIn('pair_delta("gated_g11", "adaptive_g11")', R)
        self.assertIn("FALSIFIER TRIPPED: the advantage is not larger in the slow state", R)
        self.assertIn("ROBUST PAIR COMPLETE", R); self.assertIn("ARM_FAILED robust_pair", R)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "robust_pair.sh")]).returncode, 0)


class TTFTBanditPairTest(unittest.TestCase):
    def test_one_variable_plus_the_feed_and_verification_by_effect(self):
        self.assertIn("KEEP=adaptive_$SUFFIX; GATE=ttft_$SUFFIX", T)
        self.assertIn('SUFFIX=${1:-g13}; SEED=${2:-0}', T)
        self.assertIn("RLKV_FETCH_GATE_MODE=ttft RLKV_TTFT_FEED=$PWD/logs/ttft_feed_ttft_${SUFFIX}.jsonl RLKV_TTFT_BANDIT_SEED=$SEED", T)
        self.assertIn('[ "$SUFFIX" = g13 ] || SFX="_$SUFFIX"', T, "the pre-registered pair keeps its log/lock names; other seeds get suffixed ones")
        self.assertIn("TTFT-REWARD BANDIT ACTIVE", T)
        self.assertIn("'ttft_updates=[0-9]+'", T)
        self.assertIn('[ "${FEED:-0}" -gt 0 ] && GD=$UP', T, "no feed lines -> the learner never saw a reward -> VOID")
        self.assertIn('rm -f "logs/ttft_feed_${ARM}.jsonl"', T)

    def test_pre_registration_and_markers(self):
        self.assertIn("PRE-REGISTERED 2026-08-29 13:20", T)
        self.assertIn("FALSIFIER TRIPPED: TTFT-reward bandit not >= +300 ms at t>3", T)
        self.assertIn("TTFT BANDIT PAIR COMPLETE", T); self.assertIn("ARM_FAILED ttft_bandit_pair", T)
        self.assertRegex(T, r'mkdir "\$LOCK" 2>/dev/null \|\|')

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "ttft_bandit_pair.sh")]).returncode, 0)


class WeekendChainV6Test(unittest.TestCase):
    def test_order_ctx_sweep_deferred_and_sunday_behind_go(self):
        self.assertIn('grep -qE "BANDIT PAIR (COMPLETE|FAILED)" logs/bandit_pair_chain.log', C)
        body = C.split("set -u")[1]
        order = [body.index(s) for s in ("step tier_replay_v3.sh", "touch logs/OL375_GO", "step ol375_pair.sh",
                                          "waiting for logs/SUNDAY_GO", "robust_pair.sh)", "ttft_bandit_pair.sh)")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("ctx_sweep", C.split("set -u")[1])
        self.assertNotIn("FRIDAY CHAIN COMPLETE", C.split("set -u")[1])
        self.assertIn("is not an allowed Sunday runner", C)

    def test_own_lock_and_syntax(self):
        self.assertIn("LOCK=logs/.weekend_chain_v6.lock", C)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "weekend_chain_v6.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()


class WeekendChainV7Test(unittest.TestCase):
    V7 = open(os.path.join(REPO, "scripts", "weekend_chain_v7.sh")).read()

    def test_risks_9_and_1_first_then_ol375_last(self):
        body = self.V7.split("set -u")[1]
        self.assertIn('grep -qE "TIER REPLAY V3 (COMPLETE|FAILED)" logs/tier_replay_v3_chain.log', body)
        order = [body.index(s) for s in ("step ttft_bandit_pair.sh", "at t > 3. consistent", "step robust_pair.sh robust_pair_chain.log ttft",
                                          "touch logs/OL375_GO", "step ol375_pair.sh", "waiting for logs/SUNDAY_GO")]
        self.assertEqual(order, sorted(order))
        self.assertIn("robust_pair.sh ttft skipped: T20 did not meet its expected outcome", body)
        self.assertNotIn("ctx_sweep", body)
        # the gate the chain keys on is exactly what the T20 runner prints on a win
        T20 = open(os.path.join(REPO, "scripts", "ttft_bandit_pair.sh")).read()
        self.assertIn('print("  pre-registered >= +300 ms at t > 3.", "consistent" if', T20)

    def test_own_lock_and_syntax(self):
        self.assertIn("LOCK=logs/.weekend_chain_v7.lock", self.V7)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "weekend_chain_v7.sh")]).returncode, 0)


class StockDramV2Test(unittest.TestCase):
    S = open(os.path.join(REPO, "scripts", "stock_dram_v2.sh")).read()

    def test_stock_config_no_fs_tier_and_verification(self):
        env = self.S[self.S.index("env CONCURRENCY=8"):self.S.index("bash run_baseline.sh")]
        self.assertIn("STOCK_TIER=1", env); self.assertNotIn("SSD_BYTES", env)
        self.assertIn("RLKV hooks present (MUST be 0)", self.S)
        # 09-02 (T32): drive-aware resume guard
        self.assertIn("already banked ON THIS DRIVE — skipping (resume)", self.S)
        self.assertIn("tools/arm_banked.sh", self.S)
        self.assertIn("STOCK DRAM COMPLETE", self.S); self.assertIn("ARM_FAILED stock_dram_v2", self.S)
        self.assertIn('vs("stock_dram_replay"', self.S, "T22 v3's contaminated arm reported beside, not instead")
        self.assertNotIn("CONGESTION TEST COMPLETE", self.S, "no waits on dead-chain markers")

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "stock_dram_v2.sh")]).returncode, 0)


class WeekendChainV8Test(unittest.TestCase):
    V8 = open(os.path.join(REPO, "scripts", "weekend_chain_v8.sh")).read()

    def test_two_branches_and_no_idle_gap_before_the_go(self):
        body = self.V8.split("set -u")[1]
        win = body[body.index("win branch"):body.index("else")]
        lose = body[body.index("fallback branch"):body.index("waiting for logs/SUNDAY_GO")]
        for s in ("step robust_pair.sh robust_pair_chain.log ttft", "step ol375_pair.sh", "ttft_bandit_pair.sh ttft_bandit_pair_g14_chain.log g14 1", "step stock_dram_v2.sh"):
            self.assertIn(s, win, s)
        for s in ("step ol375_pair.sh", "step robust_pair.sh robust_pair_chain.log adaptive", "step stock_dram_v2.sh"):
            self.assertIn(s, lose, s)
        self.assertLess(body.index("step ttft_bandit_pair.sh ttft_bandit_pair_chain.log"), body.index("win branch"))
        self.assertNotIn("ctx_sweep", body)

    def test_own_lock_and_syntax(self):
        self.assertIn("LOCK=logs/.weekend_chain_v8.lock", self.V8)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "weekend_chain_v8.sh")]).returncode, 0)


class SafeTTFTPairTest(unittest.TestCase):
    P = open(os.path.join(REPO, "scripts", "safe_ttft_pair.sh")).read()

    def test_rule_is_the_floor_and_the_learner_is_a_capped_override(self):
        self.assertIn('SUFFIX=${1:-s1}; SEED=${2:-0}; MARGIN=${3:-0.3}; CAP=${4:-0.3}', self.P)
        self.assertIn("KEEP=adaptive_$SUFFIX; GATE=safe_$SUFFIX", self.P)
        self.assertIn("RLKV_TTFT_BANDIT_MARGIN_S=$MARGIN RLKV_TTFT_BANDIT_OVERRIDE_CAP=$CAP", self.P)
        self.assertIn("CONSERVATIVE LEARNER ACTIVE", self.P)
        self.assertIn('[ "${OV:-0}" -gt 0 ] && GD=$UP', self.P, "no overrides -> the learner never acted -> VOID")
        self.assertIn("PRE-REGISTERED 2026-08-29 17:05", self.P)
        self.assertIn("FAIL CONDITION MET: the floor failed", self.P)
        self.assertIn("SAFE TTFT PAIR COMPLETE", self.P); self.assertIn("ARM_FAILED safe_ttft_pair", self.P)
        self.assertIn("PLANNED, not queued", self.P)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "safe_ttft_pair.sh")]).returncode, 0)
