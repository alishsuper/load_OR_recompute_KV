"""nogate_adaptive_pair.sh MODEL (the three tonight runs) and chain v10."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = open(os.path.join(REPO, "scripts", "nogate_adaptive_pair.sh")).read()
C = open(os.path.join(REPO, "scripts", "weekend_chain_v10.sh")).read()


class NogateAdaptivePairTest(unittest.TestCase):
    def test_one_variable_gate_off_vs_adaptive(self):
        self.assertIn('FIXED_ENV="RLKV_FETCH_GATE_BYTES=0 RLKV_FETCH_GATE_MODE=adaptive"', B)
        self.assertIn('GATE_ENV="RLKV_FETCH_GATE_BYTES=268435456 RLKV_FETCH_GATE_MODE=adaptive"', B)
        self.assertIn("KEEP=${M}_nogate_n1; GATE=${M}_adaptive_n1", B)
        self.assertIn("keep arm must show NO gate banner", B)

    def test_per_model_config_verbatim(self):
        self.assertIn("MODEL_PATH=$PWD/models/llama-2-7b-hf; TP=2; WORKLOAD=hiloc4800L", B)
        # 09-02 (T32): the per-model case must NOT clobber the derived limit. Hardcoding 12.8 here is
        # the exact defect that would have made T27 judge Crucial arms by the Kingston's guard.
        self.assertIn("SSD_BYTES=429496729600; DRAM_BYTES=69793218560; KV_CACHE_BYTES=17179869184; ABS_LIMIT=${ABS_LIMIT:-12.8}", B)
        self.assertIn('eval "$(.venv/bin/python tools/tier_geometry.py "$MODEL_PATH" 2)"; ABS_LIMIT=6.0', B)
        self.assertIn("MODEL_PATH=Qwen/Qwen2.5-7B-Instruct; TP=1; WORKLOAD=hiloc4800; BLOCK=917504", B)
        self.assertIn("SSD_BYTES=$((51200*BLOCK)); DRAM_BYTES=$((8320*BLOCK)); KV_CACHE_BYTES=$((4096*BLOCK))", B)
        self.assertIn('"$PWD/data/workload/$WORKLOAD/requests.jsonl"', B)
        self.assertIn("TENSOR_PARALLEL=$TP", B)

    def test_pre_registration_per_model_and_markers(self):
        self.assertIn("PRE-REGISTERED 2026-08-30 10:20", B)
        self.assertIn("FAIL CONDITION MET: < +600", B)
        self.assertIn("FAIL CONDITION MET: the rule harms GQA", B)
        self.assertIn("=== NOGATE ADAPTIVE PAIR $M COMPLETE", B); self.assertIn("ARM_FAILED nogate_adaptive_$M", B)
        self.assertIn("REL_LIMIT=1.4", B)

    def test_analysis_block_binds_the_model_name_before_using_it(self):
        # 08-30 23:32: `{M}` in the f-string raised NameError and the T25 value was not printed
        body = B[B.index("K, G, M_ = sys.argv[1], sys.argv[2], sys.argv[3]"):]
        self.assertNotIn("{M}", body); self.assertIn("({M_}, conc 8", body)
        import ast
        py = B[B.index("<<'PY'") + 6:B.index("\nPY\n")]
        ast.parse(py)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "nogate_adaptive_pair.sh")]).returncode, 0)


class ChainV10Test(unittest.TestCase):
    def test_waits_for_t26_and_go_then_three_models_in_order(self):
        self.assertIn('grep -qE "COST PAIR (COMPLETE|FAILED)" logs/cost_pair_chain.log', C)
        self.assertIn("[ -f logs/TONIGHT_GO ]", C)
        order = [C.index(s) for s in ("nogate_adaptive_llama2_chain.log llama2", "nogate_adaptive_llama3_chain.log llama3", "nogate_adaptive_qwen_chain.log qwen")]
        self.assertEqual(order, sorted(order))

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "weekend_chain_v10.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()


class ChainV11Test(unittest.TestCase):
    V11 = open(os.path.join(REPO, "scripts", "weekend_chain_v11.sh")).read()

    def test_gqa_pairs_in_the_hot_afternoon_then_llama2_pairs_at_night(self):
        body = self.V11.split("set -u")[1]
        order = [body.index(s) for s in ("nogate_adaptive_llama3_chain.log llama3", "nogate_adaptive_qwen_chain.log qwen",
                                          "step cost_pair.sh", "nogate_adaptive_llama2_chain.log llama2")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("TONIGHT_GO", body)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "weekend_chain_v11.sh")]).returncode, 0)
