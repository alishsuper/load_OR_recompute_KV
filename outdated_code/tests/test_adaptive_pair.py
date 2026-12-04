"""adaptive_pair: learned-controller step 1 — fixed 256 MB gate vs the adaptive rule, same session, guarded."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(REPO, "scripts", "adaptive_pair.sh")
B = open(P).read()
V2 = open(os.path.join(REPO, "scripts", "gate_pair_llama_v2.sh")).read()


class AdaptivePairTest(unittest.TestCase):
    def test_config_verbatim_from_the_guarded_gate_pair(self):
        for k in ("SSD_BYTES=429496729600", "DRAM_BYTES=69793218560", "KV_CACHE_BYTES=17179869184",
                  "CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2", "hiloc4800L/requests.jsonl",
                  "REF_WAIT=8.0", "ABS_LIMIT=${ABS_LIMIT:-12.8}", "REL_LIMIT=1.4", 'elif [ "$M" -ge 1200 ]; then'):
            self.assertIn(k, V2, k); self.assertIn(k, B, k)

    def test_exactly_one_variable_differs_between_the_arms(self):
        self.assertIn('FIXED_ENV="RLKV_FETCH_GATE_BYTES=268435456"', B)
        self.assertIn('GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_ADAPTIVE=1"', B)
        self.assertIn('run_guarded "$KEEP" first none "$FIXED_ENV"', B)
        self.assertIn('run_guarded "$GATE" second "$KEEP" "$GATE_ENV"', B)
        self.assertIn("KEEP=gated_g11; GATE=adaptive_g11", B)

    def test_verify_by_effect_needs_both_banners_and_a_moving_cap(self):
        self.assertIn("grep -c 'CONGESTION-GATED FETCH ACTIVE' \"logs/serve_standard_lru_$KEEP.log\"", B)
        self.assertIn("grep -c 'ADAPTIVE FETCH GATE ACTIVE'", B)
        self.assertIn('[ "$MX" -le "$MN" ] && GD=0', B)
        self.assertIn('[ "${FB:-0}" -gt 0 ] || GB=0', B)

    def test_pre_registration_band_and_falsifier(self):
        self.assertIn("200 <= m*1000 <= 600", B)
        self.assertIn("FALSIFIER TRIPPED: adaptive does not beat fixed (t>2)", B)
        self.assertIn("ADAPTIVE GATE VALUE (fixed 256 MB minus adaptive", B)

    def test_markers_lock_alert(self):
        self.assertIn("ADAPTIVE PAIR COMPLETE", B); self.assertIn("ADAPTIVE PAIR FAILED", B)
        self.assertIn("ARM_FAILED adaptive_pair", B)
        self.assertIn("LOCK=logs/.adaptive_pair.lock", B); self.assertIn("LOG=logs/adaptive_pair_chain.log", B)
        self.assertNotIn("gate_pair_llama_v2.lock", B)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", P]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
