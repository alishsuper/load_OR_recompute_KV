"""T89's runner: four arms of the SAME rule at four doses, one session (2026-09-11).

The failure this guards against is the one every treatment runner guards against: an arm that runs as something
else and reports itself as this. Here that is a dosed arm whose dose never fires (a second control under a dose's
name) or a control that doses. The preflight proves each dose reachable and the control's not; the verify checks
the banner and the counter per arm; the analysis is a separate module (tools/t89_price.py) tested on its own.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(REPO, "scripts", "t89_deferral_price.sh")
BODY = open(R, errors="ignore").read()


class TheRunner(unittest.TestCase):
    def test_syntax_and_executable(self):
        self.assertEqual(subprocess.run(["bash", "-n", R]).returncode, 0)
        self.assertTrue(os.access(R, os.X_OK))

    def test_four_arms_of_one_rule_control_first(self):
        self.assertIn("A0=t89_x00_${SUFFIX}${M}; A5=t89_x05_${SUFFIX}${M}; A10=t89_x10_${SUFFIX}${M}; A20=t89_x20_${SUFFIX}${M}", BODY)
        order = [BODY.index(x) for x in ('run_guarded "$A0"  first  none  "$E0"', 'run_guarded "$A5"  second "$A0" "$E5"',
                                         'run_guarded "$A10" second "$A0" "$E10"', 'run_guarded "$A20" second "$A0" "$E20"')]
        self.assertEqual(order, sorted(order))

    def test_the_control_is_the_rule_as_shipped_and_the_doses_are_distinct(self):
        e0 = next(l for l in BODY.split("\n") if l.startswith('E0="'))
        self.assertIn("RLKV_WAIT_DECISION_LOG=$L0", e0)
        self.assertNotIn("RLKV_WAIT_FORCE_DEFER", e0, "the control must carry no dose")
        self.assertNotIn("RLKV_WAIT_POLICY", e0, "the control must carry no learner")
        doses = re.findall(r'E(5|10|20)="\$BASE [^"]*RLKV_WAIT_FORCE_DEFER_FRAC=([0-9.]+) RLKV_WAIT_FORCE_DEFER_SEED=89"', BODY)
        self.assertEqual([d[0] for d in doses], ["5", "10", "20"])
        fr = [float(d[1]) for d in doses]
        self.assertEqual(fr, sorted(fr)); self.assertLess(fr[-1], 0.9, "0.9+ is refused by the tier; 1.0 is the never-fetch constant")

    def test_every_arm_carries_the_ttft_feed_so_the_client_sends_request_ids(self):
        """The client sets X-Request-Id (rlkvNNNNNN) only when the feed is on; without it the decision log cannot be
        joined to requests and the estimand does not exist. Found on 09-12 after an hour of a dosed arm."""
        for v in ("E0", "E5", "E10", "E20"):
            line = next(l for l in BODY.split("\n") if l.startswith(f'{v}="'))
            self.assertIn("RLKV_TTFT_FEED=$PWD/logs/ttft_feed_$A", line, v)

    def test_every_arm_is_the_wait_rule(self):
        self.assertIn('BASE="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=wait"', BODY)
        self.assertNotIn("RLKV_WAIT_POLICY_ONLINE", BODY, "no learner in T89: the dose is the only treatment")
        self.assertNotIn("RLKV_WAIT_POLICY_PRICE_MS", BODY)

    def test_the_preflight_proves_each_dose_fires_and_the_control_does_not(self):
        for v in ("E5", "E10", "E20"):
            self.assertIn(f'--env "${v}" \\\n  --expect wait_forced_defer --expect wait_defer --expect wait_fetch', BODY, v)
        self.assertIn('--expect wait_forced_defer --name "t89 control (must NOT dose)" >> $LOG 2>&1 && PRE_OK=0', BODY)
        self.assertLess(BODY.index('--name "t89 control (must NOT dose)"'), BODY.index('run_guarded "$A0"'))

    def test_verify_keys_on_the_dose_banner_and_the_counter_per_arm(self):
        blk = BODY.split("verify_doses() {", 1)[1].split("\n}", 1)[0]
        self.assertIn("FORCED DEFERRAL DOSE ACTIVE", blk)
        self.assertIn('the dose banner appears in the control', blk)
        self.assertIn("never forced a deferral", blk)
        self.assertIn("wait_forced_defer", blk)

    def test_the_analysis_is_the_tested_module_and_runs_only_on_a_valid_set(self):
        self.assertIn('.venv/bin/python3 tools/t89_price.py "$A0" "$A5" "$A10" "$A20"', BODY)
        self.assertLess(BODY.index('[ "$ALL" = 1 ] && [ "$WOK" = 1 ] && [ "$VERD" = 1 ]'), BODY.index("tools/t89_price.py"))
        self.assertTrue(os.path.exists(os.path.join(REPO, "tools", "t89_price.py")))

    def test_the_registration_and_prediction_are_in_the_header(self):
        for s in ("PRE-REGISTERED", "LINEAR if PRICE(+5) is within +/- 40% of PRICE(+20)", "CONVEX if PRICE(+5) < 60% of PRICE(+20)",
                  "T90 GATE: OPEN iff PRICE(+5) < 3.0 s", "I expect LINEAR and the gate CLOSED"):
            self.assertIn(s, BODY, s)

    def test_markers(self):
        for m in ("=== T89 NOT RUN: the doses are not distinct ===", "=== T89 COMPLETE ($ARMS) ===", "=== T89 FAILED:"):
            self.assertIn(m, BODY, m)
        self.assertNotIn("=== T80", BODY)

    def test_no_self_matching_engine_literal(self):
        self.assertNotRegex(BODY, r"vllm serve")

    def test_no_t80_names_survive(self):
        for s in ("$RLOG", "$PLOG", "RULE_ENV", "POL_ENV", "verify_policy", "t80_rule", "t80_online"):
            self.assertNotIn(s, BODY, s)


if __name__ == "__main__":
    unittest.main()
