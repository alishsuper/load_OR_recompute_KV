"""recovery_test: the two-sided risk-1 test on the on-demand trigger (power-saver), same session."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(REPO, "scripts", "recovery_test.sh")
B = open(P).read()
DRIFT = open(os.path.join(REPO, "scripts", "drift_ab.sh")).read()


class RecoveryTest(unittest.TestCase):
    def test_same_short_config_as_the_drift_ab_arms(self):
        for k in ("SSD_BYTES=429496729600", "DRAM_BYTES=69793218560", "KV_CACHE_BYTES=17179869184",
                  "RLKV_CHECKPOINT_EVERY=200 RLKV_LIMIT=1000", "CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2"):
            self.assertIn(k, DRIFT, k); self.assertIn(k, B, k)

    def test_three_arms_in_order_reference_trigger_recovery(self):
        order = [B.index(s) for s in ("run_arm rec_a", "powerprofilesctl set power-saver", "run_arm rec_b",
                                      "fstrim -v /", "sleep 600", "run_arm rec_c")]
        self.assertEqual(order, sorted(order))

    def test_trigger_verified_by_effect_and_void_otherwise(self):
        self.assertIn('[ "$(epp)" = "power" ]', B)
        self.assertIn("B VOID", B)
        self.assertIn("VERDICT [VOID]: power-saver did not reproduce", B)

    def test_pre_registered_thresholds_and_falsifier(self):
        self.assertIn("r < 1.4", B)          # reproduce
        self.assertIn("r <= 1.15", B)        # recovered
        self.assertIn("r > 1.3", B)          # falsifier
        self.assertIn("VERDICT [FALSIFIER TRIPPED]", B)
        self.assertIn("VERDICT [RECOVERED]", B)

    def test_profile_restored_on_exit_and_markers(self):
        self.assertRegex(B, r"trap 'restore_profile")
        self.assertIn("powerprofilesctl set performance", B)
        self.assertIn("RECOVERY TEST COMPLETE", B); self.assertIn("RECOVERY TEST FAILED", B)
        self.assertIn("logs/ARM_ALERT", B)
        self.assertRegex(B, r'mkdir "\$LOCK" 2>/dev/null \|\|')

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", P]).returncode, 0)



class RecoveryV2Test(unittest.TestCase):
    V2 = open(os.path.join(REPO, "scripts", "recovery_test_v2.sh")).read()

    def test_holds_both_keepers_and_releases_them_on_exit(self):
        self.assertIn("touch logs/TRIM_HOLD", self.V2)
        self.assertIn("touch logs/PROFILE_HOLD; sleep 2", self.V2)
        self.assertIn("rm -f logs/PROFILE_HOLD logs/TRIM_HOLD; rmdir", self.V2)
        self.assertLess(self.V2.index("touch logs/PROFILE_HOLD"), self.V2.index("powerprofilesctl set power-saver"))

    def test_epp_reverified_right_before_each_engine_starts(self):
        self.assertIn('[ "$(epp)" = "$WANT_EPP" ] || { say "$ARM VOID: EPP reads', self.V2)
        for a in ("run_arm rec2_a performance", "run_arm rec2_b power", "run_arm rec2_c performance"):
            self.assertIn(a, self.V2)

    def test_v2_markers_and_syntax(self):
        self.assertIn("RECOVERY TEST V2 COMPLETE", self.V2); self.assertIn("ARM_FAILED recovery_test_v2", self.V2)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "recovery_test_v2.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
