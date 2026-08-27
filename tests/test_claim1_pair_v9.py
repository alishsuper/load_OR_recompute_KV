"""claim1_pair_v9: the verdict->substrate mapping and the runner's invariants.

The mapping is the pre-registration made executable: it was fixed before the A/B ran, so
the pair's substrate is chosen by rule, not by whoever is awake at 01:00."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import claim1_substrate as cs  # noqa: E402


class SubstrateDecisionTest(unittest.TestCase):
    def test_drive_named_moves_the_tier(self):
        d = cs.decide("x\nVERDICT [NAMED]: drive ELIMINATED; DRIVE NAMED: the other drive lowers the wait to 0.60x\n")
        self.assertEqual(d["TIER_DIR"], "/mnt/tier/ssd_tier")
        self.assertEqual(d["TRIM"], "0"); self.assertEqual(d["PROFILE"], "")

    def test_drive_state_named_trims(self):
        d = cs.decide("VERDICT [NAMED]: DRIVE STATE NAMED: fstrim lowers the wait to 0.7x\n")
        self.assertEqual(d["TRIM"], "1"); self.assertEqual(d["TIER_DIR"], "")

    def test_cpu_power_named_pins_performance(self):
        d = cs.decide("VERDICT [NAMED]: CPU POWER NAMED: power-saver raises the wait 1.6x\n")
        self.assertEqual(d["PROFILE"], "performance")

    def test_drive_state_does_not_also_trigger_drive(self):
        """'DRIVE STATE NAMED' contains the substring 'DRIVE' but must not move the tier."""
        d = cs.decide("VERDICT [NAMED]: DRIVE STATE NAMED: fstrim lowers the wait to 0.7x\n")
        self.assertEqual(d["TIER_DIR"], "")

    def test_open_or_missing_verdict_is_defaults(self):
        for text in ("", "VERDICT [OPEN]: cpu power ELIMINATED; drive state ELIMINATED\n", "no verdict here"):
            d = cs.decide(text)
            self.assertEqual((d["TIER_DIR"], d["TRIM"], d["PROFILE"]), ("", "0", ""), text)

    def test_last_verdict_line_wins(self):
        d = cs.decide("VERDICT [NAMED]: CPU POWER NAMED\nVERDICT [OPEN]: nothing\n")
        self.assertEqual(d["PROFILE"], "")

    def test_cli_prints_shell_assignments(self):
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "claim1_substrate.py"),
                            "/nonexistent/log"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertIn("TIER_DIR=\n", p.stdout); self.assertIn("TRIM=0\n", p.stdout)


class RunnerInvariantsTest(unittest.TestCase):
    body = open(os.path.join(REPO, "scripts", "claim1_pair_v9.sh")).read()
    stock = open(os.path.join(REPO, "scripts", "stock_tier_control.sh")).read()

    def test_bypass_arm_differs_by_exactly_one_variable(self):
        self.assertIn('run_arm bypass_v9 "RLKV_TIER_READ_BYPASS=1"', self.body)
        self.assertIn("run_arm belady_rec_v9\n", self.body)
        self.assertEqual(self.body.count("RLKV_TIER_READ_BYPASS"), 2, "flag must appear only for the bypass arm (+ its comment)")

    def test_bypass_is_verified_by_effect(self):
        self.assertIn("MUST be loads=0", self.body)

    def test_config_is_belady_rec_v4_verbatim(self):
        ref = open(os.path.join(REPO, "scripts", "belady_v4_pair.sh")).read()
        for k in ("SSD_BYTES=429496729600", "DRAM_BYTES=69793218560", "KV_CACHE_BYTES=17179869184",
                  "RLKV_SCHED_POLICY=priority", "CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2"):
            self.assertIn(k, ref); self.assertIn(k, self.body)
        self.assertNotIn("RLKV_LIMIT", self.body, "the pair is the full 4,800; power_check says Llama flips sign at n=600")

    def test_never_writes_complete_when_an_arm_did_not_bank(self):
        self.assertIn("CLAIM1 PAIR FAILED", self.body)
        self.assertIn("logs/ARM_ALERT", self.body)

    def test_profile_restored_on_any_exit(self):
        self.assertRegex(self.body, r"trap 'restore_profile")

    def test_stock_arm_yields_to_both_queued_runners(self):
        self.assertIn('drift_ab:"DRIFT AB COMPLETE"', self.stock)
        self.assertIn('claim1_pair:"CLAIM1 PAIR (COMPLETE|FAILED)"', self.stock)
        self.assertIn('[ -d "logs/.${NAME}.lock" ]', self.stock, "waits only if the runner is actually queued")

    def test_syntax(self):
        for s in ("scripts/claim1_pair_v9.sh", "scripts/stock_tier_control.sh"):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, s)]).returncode, 0, s)


if __name__ == "__main__":
    unittest.main()
