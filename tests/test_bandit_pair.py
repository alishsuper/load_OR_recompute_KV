"""bandit_pair: learned-controller step 2 — adaptive rule vs contextual bandit, same session, guarded."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(REPO, "scripts", "bandit_pair.sh")
B = open(P).read()
A = open(os.path.join(REPO, "scripts", "adaptive_pair.sh")).read()


class BanditPairTest(unittest.TestCase):
    def test_config_verbatim_from_the_adaptive_pair(self):
        for k in ("SSD_BYTES=429496729600", "DRAM_BYTES=69793218560", "KV_CACHE_BYTES=17179869184",
                  "CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2", "REF_WAIT=8.0", "ABS_LIMIT=${ABS_LIMIT:-12.8}", "REL_LIMIT=1.4"):
            self.assertIn(k, A, k); self.assertIn(k, B, k)

    def test_exactly_one_variable_differs_the_gate_mode(self):
        self.assertIn('FIXED_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=adaptive"', B)
        self.assertIn('GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=bandit"', B)
        self.assertIn("KEEP=adaptive_g12; GATE=bandit_g12", B)

    def test_verify_by_effect_requires_updates_and_both_actions(self):
        self.assertIn("grep -c 'BANDIT FETCH GATE ACTIVE'", B)
        self.assertIn("grep -c 'ADAPTIVE FETCH GATE ACTIVE' \"logs/serve_standard_lru_$KEEP.log\"", B)
        self.assertIn('[ "${UP:-0}" -gt 0 ] && [ "${F:-0}" -gt 0 ] && [ "${DF:-0}" -gt 0 ] && GD=$UP', B)

    def test_pre_registration_and_falsifier(self):
        self.assertIn("300 <= m*1000 <= 900", B)
        self.assertIn("FALSIFIER TRIPPED: bandit not >= +300 ms at t>3", B)
        self.assertIn("BANDIT VALUE (adaptive rule minus bandit", B)

    def test_markers_lock_alert_syntax(self):
        self.assertIn("BANDIT PAIR COMPLETE", B); self.assertIn("BANDIT PAIR FAILED", B)
        self.assertIn("ARM_FAILED bandit_pair", B); self.assertIn("LOCK=logs/.bandit_pair.lock", B)
        self.assertEqual(subprocess.run(["bash", "-n", P]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
