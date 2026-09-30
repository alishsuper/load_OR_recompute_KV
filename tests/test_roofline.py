"""tools/roofline.py -- roofline floors for the five terms (the professors' suggestion at the 09-30 meeting).

Pinned: the vendor peaks are the ones verified at source (GA102 whitepaper Table 9: 71 TFLOPS FP16/BF16 tensor with FP32
accumulate, dense; A100 datasheet: 312 TFLOPS; Crucial P5 Plus: 6,600 MB/s read); the model arithmetic (KV bytes per token,
linear FLOPs, attention, tensor-parallel all-reduce); and the per-request load cost read from LMCache's own lines is the MAX
over the TP ranks, because a request waits for its slower rank.
"""
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import roofline as R  # noqa: E402

LLAMA = os.path.join(REPO, "models", "llama-2-7b-hf", "config.json")


class TheVendorPeaks(unittest.TestCase):
    def test_they_are_the_values_verified_at_source(self):
        self.assertEqual(R.HW["rtx3090"]["tensor_flops"], 71e12)
        self.assertEqual(R.HW["a100_pcie_40gb"]["tensor_flops"], 312e12)
        self.assertEqual(R.SSD["crucial_p5plus_1tb"]["seq_read"], 6.6e9)

    def test_our_link_is_gen4_x8(self):
        self.assertAlmostEqual(R.HW["rtx3090"]["pcie"] / 1e9, 15.75, places=2)
        self.assertAlmostEqual(R.HW["a100_pcie_40gb"]["pcie"] / 1e9, 31.51, places=2)


@unittest.skipUnless(os.path.exists(LLAMA), "needs models/llama-2-7b-hf")
class TheModelArithmetic(unittest.TestCase):
    def setUp(self):
        self.s = R.model_shape(LLAMA)

    def test_llama_2_7b_kv_is_half_a_mebibyte_per_token(self):
        self.assertEqual(self.s["kv_bytes_per_token"], 2 * 32 * 4096 * 2)          # K and V, 32 layers, MHA, fp16

    def test_linear_flops_are_two_per_weight_without_embeddings_or_head(self):
        per_layer = 4 * 4096 * 4096 + 3 * 4096 * 11008
        self.assertEqual(self.s["linear_params"], 32 * per_layer)
        self.assertEqual(R.flops_per_token(self.s, 0), 2 * 32 * per_layer)

    def test_attention_grows_with_the_prompt(self):
        self.assertEqual(R.flops_per_token(self.s, 1000) - R.flops_per_token(self.s, 0), 2 * 32 * 4096 * 1000)

    def test_tensor_parallel_all_reduce_bytes(self):
        self.assertEqual(R.tp_comm_bytes_per_token(self.s, 1), 0.0)
        self.assertEqual(R.tp_comm_bytes_per_token(self.s, 2), 2 * 32 * 4096 * 2 * 2 * 0.5)

    def test_on_idle_hardware_the_ssd_floor_is_below_the_recompute_floor(self):
        """The finding the note is built on: a hardware-derived threshold says 'always load' for Llama-2 on our box."""
        f = R.floors(self.s, R.HW["rtx3090"], 2, 6656, R.SSD["crucial_p5plus_1tb"])
        self.assertTrue(f["ssd_beats_recompute_idle"])
        self.assertLess(f["ssd_us"], f["rec_us"])


class TheMeasuredLoads(unittest.TestCase):
    LINES = [
        "(Worker_TP1 pid=1) LMCache INFO: [req_id=cmpl-A-0-x] Retrieved 6656 out of 6656 required tokens (from 6656 total tokens). "
        "size: 1.6250 gb, cost 733.0 ms, throughput: 2.2 GB/s;",
        "(Worker_TP0 pid=2) LMCache INFO: [req_id=cmpl-A-0-x] Retrieved 6656 out of 6656 required tokens (from 6656 total tokens). "
        "size: 1.6250 gb, cost 900.0 ms, throughput: 1.8 GB/s;",
        "(Worker_TP0 pid=2) LMCache INFO: [req_id=cmpl-B-0-y] Retrieved 4096 out of 4096 required tokens (from 4096 total tokens). "
        "size: 1.0000 gb, cost 409.6 ms, throughput: 2.4 GB/s;",
        "(Worker_TP0 pid=2) LMCache INFO: [req_id=cmpl-C-0-z] Stored 2048 out of total 2048 tokens. size: 0.5 GB, cost 48.8 ms",
    ]

    def test_a_request_waits_for_its_slower_rank_and_stores_are_ignored(self):
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as fh:
            fh.write("\n".join(self.LINES) + "\n")
        try:
            got = sorted(R.load_costs(fh.name))
        finally:
            os.remove(fh.name)
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0], (4096, 409.6, 100.0))
        self.assertEqual(got[1][:2], (6656, 900.0))
        self.assertAlmostEqual(got[1][2], 900.0 * 1000 / 6656)

    def test_quantile(self):
        self.assertEqual(R.quantile([5, 1, 3], 0.5), 3)
        self.assertIsNone(R.quantile([], 0.5))


if __name__ == "__main__":
    unittest.main()
