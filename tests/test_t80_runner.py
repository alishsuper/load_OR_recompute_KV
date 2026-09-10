"""T80's runner: the treatment env it carries, the preflight it runs, the verify it applies, and its markers (2026-09-11).

The runner is T79's machinery verbatim; what must not drift is the treatment env (six knobs, none fitted), the
preflight's expectations, the verify that keys on the T80 banner and the counters only this learner writes, and
the fact that the inverted share is REPORTED, not banded -- the band that killed T68's arm at 3,300 would fail a
learner for finding a constant, which is a legitimate thing for it to find.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(REPO, "scripts", "t80_online_policy.sh")
BODY = open(R, errors="ignore").read()


def line_with(prefix):
    return next(l for l in BODY.split("\n") if l.startswith(prefix))


class TheTreatmentEnv(unittest.TestCase):
    def test_syntax_and_executable(self):
        self.assertEqual(subprocess.run(["bash", "-n", R]).returncode, 0)
        self.assertTrue(os.access(R, os.X_OK))

    def test_the_policy_env_carries_every_knob_and_the_feed(self):
        pol = line_with("POL_ENV=")
        for k in ("RLKV_WAIT_POLICY_ONLINE=1", "RLKV_WAIT_POLICY_EPS=0.2", "RLKV_WAIT_POLICY_NMIN=10",
                  "RLKV_WAIT_POLICY_WINDOW=500", "RLKV_WAIT_POLICY_WARMUP=100", "RLKV_WAIT_POLICY_FORGET=300",
                  "RLKV_WAIT_POLICY_SEED=80", "RLKV_TTFT_FEED="):
            self.assertIn(k, pol, k)
        self.assertNotIn("RLKV_WAIT_POLICY_LIVE", pol); self.assertNotIn("RLKV_WAIT_POLICY=", pol)
        self.assertNotIn("RLKV_WAIT_FLIP_FRAC", pol, "the coin is the learner's own; T37b's flip must stay off")

    def test_the_control_is_the_rule_as_shipped(self):
        rule = line_with("RULE_ENV=")
        self.assertNotIn("RLKV_WAIT_POLICY", rule)
        self.assertIn("RLKV_FETCH_GATE_MODE=wait", BODY)

    def test_the_control_runs_first(self):
        self.assertLess(BODY.index('run_guarded "$RULE" first'), BODY.index('run_guarded "$POL"  second'))


class ThePreflight(unittest.TestCase):
    def test_it_expects_the_counters_the_branch_writes_and_inverts_the_control(self):
        pre = BODY[BODY.index("PRE_OK=1"):BODY.index('if [ "$PRE_OK" != 1 ]')]
        self.assertIn('--env "$POL_ENV"', pre)
        self.assertIn("--expect wait_policy_decisions --expect wait_policy_warmup", pre)
        self.assertIn('--env "$RULE_ENV"', pre)
        self.assertIn("&& PRE_OK=0", pre, "the control moving the policy's counter must FAIL the preflight")


class TheVerify(unittest.TestCase):
    VER = BODY[BODY.index("verify_policy() {"):BODY.index("verify_policy\n", BODY.index("verify_policy() {"))]

    def test_it_keys_on_this_arms_banner_and_forbids_it_on_the_control(self):
        self.assertIn("grep -c 'T80 ONLINE' \"$SP\"", self.VER)
        self.assertIn("grep -c 'RESTRICTED WAIT POLICY ACTIVE' \"$SR\"", self.VER)
        self.assertIn('[ "${RB:-0}" = 0 ]', self.VER)

    def test_it_requires_rewards_exploration_and_estimates(self):
        self.assertIn("wstat wait_policy_rewards", self.VER)
        self.assertIn('[ "${RW:-0}" -gt 0 ]', self.VER)
        self.assertIn("s >= 5.0 && s <= 40.0", self.VER)
        self.assertIn('[ "${STRATA:-0}" -ge 3 ]', self.VER)

    def test_the_inverted_share_is_reported_not_banded(self):
        self.assertIn("REPORTED, not banded", self.VER)
        self.assertNotIn("20.0 && s <= 90.0", BODY)

    def test_the_awk_shares_are_parenthesised(self):
        """T55 and T79 both shipped a verify whose awk read `> 0` as a redirection and failed a healthy arm."""
        for m in re.finditer(r"awk .*?'BEGIN\{printf [^']*\}'", self.VER):
            self.assertRegex(m.group(0), r"\(.*\?.*:.*\)", m.group(0))


class TheAnalysisAndMarkers(unittest.TestCase):
    def test_the_registered_bars_are_the_same_as_t68_and_t79(self):
        self.assertIn("V*1000 > 200 and t > 3", BODY)
        self.assertIn("V*1000 < -100 and t < -3", BODY)
        self.assertIn("attributed >= 0.60", BODY)

    def test_it_prints_the_learners_own_estimates(self):
        self.assertIn("wait_policy_online_q{q}_est_milli", BODY)
        self.assertIn("wait_policy_online_q{q}_n_invert", BODY)

    def test_markers(self):
        for m in ("=== T80 COMPLETE (online policy", "=== T80 FAILED (", "=== T80 NOT RUN:", "ARM_FAILED t80_online_policy_"):
            self.assertIn(m, BODY, m)
        self.assertNotIn("=== T79", BODY)

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve")
        self.assertIn("V='vllm '", BODY)

    def test_the_log_path_matches_what_the_launcher_waits_on(self):
        self.assertIn("LOG=logs/t80_online_policy${SFX}_chain.log", BODY)
        self.assertIn('SFX="_${MODEL}_${SUFFIX}"', BODY)


if __name__ == "__main__":
    unittest.main()
