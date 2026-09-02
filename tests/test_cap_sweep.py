"""cap_sweep.sh (T29): four fixed-gate arms in one session, 256 MB as the guarded reference; chain v12."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = open(os.path.join(REPO, "scripts", "cap_sweep.sh")).read()
C = open(os.path.join(REPO, "scripts", "weekend_chain_v12.sh")).read()


class CapSweepTest(unittest.TestCase):
    def test_four_arms_one_variable_reference_first(self):
        self.assertIn("KEEP=cap256_s1", B); self.assertIn('CAPS="128 512 1024"', B)
        self.assertIn('cap_env() { echo "RLKV_FETCH_GATE_BYTES=$(( $1 * 1048576 ))"; }', B)
        self.assertIn('run_guarded "$KEEP" first none "$(cap_env 256)"', B)
        self.assertIn('for C in $CAPS; do run_guarded "cap${C}_s1" second "$KEEP" "$(cap_env $C)"; done', B)
        self.assertNotIn("GATE_ENV", B); self.assertNotIn("RLKV_FETCH_GATE_ADAPTIVE", B)
        self.assertIn("REL_LIMIT=1.4", B); self.assertIn("ABS_LIMIT=${ABS_LIMIT:-12.8}", B)

    def test_pre_registration_analysis_and_markers(self):
        self.assertIn("PRE-REGISTERED 2026-08-30 14:55", B)
        self.assertIn("FAIL CONDITION MET: 256 is the best of the four", B)
        self.assertIn("CAP SWEEP COMPLETE", B); self.assertIn("ARM_FAILED cap_sweep", B)
        self.assertIn("check_pairing.py", B)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "cap_sweep.sh")]).returncode, 0)


class ChainV12Test(unittest.TestCase):
    def test_waits_for_v11_then_runs_the_sweep(self):
        self.assertIn('grep -q "WEEKEND CHAIN V11 COMPLETE" logs/weekend_chain_v11.log', C)
        self.assertIn("bash scripts/cap_sweep.sh", C)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "weekend_chain_v12.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
