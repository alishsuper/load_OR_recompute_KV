"""Llama-3-8B pair: the tier-geometry rule and the runner's invariants.

The geometry rule is what makes a cross-model comparison one experiment: every model sees the
same number of blocks per tier, and only bytes per block change. The tests pin it to the two
banked configurations so a future model cannot be sized by hand differently."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import tier_geometry as tg  # noqa: E402

LLAMA2 = {"num_hidden_layers": 32, "num_attention_heads": 32, "num_key_value_heads": 32, "hidden_size": 4096}
QWEN = {"num_hidden_layers": 28, "num_attention_heads": 28, "num_key_value_heads": 4, "hidden_size": 3584}
LLAMA3 = {"num_hidden_layers": 32, "num_attention_heads": 32, "num_key_value_heads": 8, "hidden_size": 4096}


class GeometryTest(unittest.TestCase):
    def test_reproduces_llama2_tp2_banked_sizes(self):
        g = tg.geometry(LLAMA2, tp=2)
        self.assertEqual(g["KV_CACHE_BYTES"], 17179869184)
        self.assertEqual(g["DRAM_BYTES"], 69793218560)
        self.assertEqual(g["SSD_BYTES"], 429496729600)

    def test_reproduces_qwen_tp1_banked_sizes(self):
        g = tg.geometry(QWEN, tp=1)
        self.assertEqual(g["KV_CACHE_BYTES"], 3758096384)
        self.assertEqual(g["DRAM_BYTES"], 8320 * 917504)
        self.assertEqual(g["SSD_BYTES"], 51200 * 917504)

    def test_llama3_is_a_quarter_of_llama2(self):
        g2, g3 = tg.geometry(LLAMA2, tp=2), tg.geometry(LLAMA3, tp=2)
        for k in ("BLOCK_BYTES", "KV_CACHE_BYTES", "DRAM_BYTES", "SSD_BYTES"):
            self.assertEqual(g2[k], 4 * g3[k], k)
        self.assertEqual(g3["BLOCK_BYTES"], 2 * 1024 * 1024)

    def test_real_llama3_config_if_downloaded(self):
        p = os.path.join(REPO, "models", "llama-3-8b-hf", "config.json")
        if not os.path.exists(p):
            self.skipTest("llama-3-8b-hf not downloaded")
        g = tg.geometry(tg.load_cfg(p), tp=2)
        self.assertEqual(g["KV_CACHE_BYTES"], 4294967296)

    def test_cli_prints_assignments(self):
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "tier_geometry.py"),
                            os.path.join(REPO, "models", "llama-2-7b-hf"), "2"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertIn("KV_CACHE_BYTES=17179869184", p.stdout)


class RunnerInvariantsTest(unittest.TestCase):
    body = open(os.path.join(REPO, "scripts", "llama3_pair.sh")).read()

    def test_sizes_come_from_the_rule_not_literals(self):
        self.assertIn('eval "$(.venv/bin/python tools/tier_geometry.py "$MODEL" 2)"', self.body)
        self.assertIn("SSD_BYTES=$SSD_BYTES DRAM_BYTES=$DRAM_BYTES KV_CACHE_BYTES=$KV_CACHE_BYTES", self.body)
        self.assertNotIn("17179869184", self.body)

    def test_smoke_gates_the_pair_by_effect(self):
        self.assertIn('run_arm l3_smoke "RLKV_LIMIT=200"', self.body)
        self.assertIn("SMOKE NOT SANE", self.body)
        self.assertIn("MUST be loads=0", self.body)

    def test_manual_go_and_quiet_box(self):
        self.assertIn("logs/LLAMA3_GO", self.body)
        self.assertIn("Q -lt 30", self.body)

    def test_same_config_as_llama2_pair_except_model_and_sizes(self):
        for k in ("CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2", "RLKV_SCHED_POLICY=priority",
                  "data/sched/stoch_a.json", "hiloc4800L/requests.jsonl", "RLKV_CHECKPOINT_EVERY=200"):
            self.assertIn(k, self.body, k)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "llama3_pair.sh")]).returncode, 0)




class SmokeSanityTest(unittest.TestCase):
    """The smoke's traceback count must stop at the runner's own shutdown: 08-28 17:19 a healthy smoke
    was refused because EngineDeadError is raised in the API server while SIGTERM tears the engine down."""
    FIX = os.path.join(REPO, "tests", "fixtures", "l3_smoke_shutdown_traceback.log")

    def test_script_bounds_the_count_at_the_shutdown_line(self):
        b = open(os.path.join(REPO, "scripts", "llama3_pair.sh")).read()
        self.assertIn("sed '/\\[shutdown\\] API server: shutdown triggered/,$d' logs/serve_standard_lru_l3_smoke.log", b)

    def test_fixture_replay(self):
        raw = subprocess.run(["grep", "-c", "Traceback", self.FIX], capture_output=True, text=True).stdout.strip()
        bounded = subprocess.run("sed '/\\[shutdown\\] API server: shutdown triggered/,$d' " + self.FIX + " | grep -c Traceback",
                                 shell=True, capture_output=True, text=True).stdout.strip()
        self.assertEqual(raw, "1"); self.assertEqual(bounded, "0")


if __name__ == "__main__":
    unittest.main()
