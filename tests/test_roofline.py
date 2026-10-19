"""tools/roofline.py -- roofline floors for the five terms (the professors' suggestion at the 09-30 meeting).

Pinned: the vendor peaks are the ones verified at source (GA102 whitepaper Table 9: 71 TFLOPS FP16/BF16 tensor with FP32
accumulate, dense; A100 datasheet: 312 TFLOPS; Crucial P5 Plus: 6,600 MB/s read); the model arithmetic (KV bytes per token,
linear FLOPs, attention, tensor-parallel all-reduce); and the per-request load cost read from LMCache's own lines is the MAX
over the TP ranks, because a request waits for its slower rank.
"""
import json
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

    def test_llama_3_8b_kv_is_an_eighth_of_a_mebibyte_per_token_and_its_floors(self):
        """10-20 (T176's slide A3): the Llama-3-8B row -- GQA with 8 KV heads of 128 at 32 layers = 131,072 B per token, a quarter of
        Llama-2's; at TP=2 with the 09-30 measured ceilings the floors read rec 112.2 (+ 38.9 all-reduce), cpu 4.87, ssd 21.5 us/token."""
        cfg = R.find_config("models/llama-3-8b-hf/config.json", "meta-llama/Meta-Llama-3-8B")
        if cfg is None:
            raise unittest.SkipTest("no Llama-3 config on this machine")
        sh = R.model_shape(cfg)
        self.assertEqual(sh["kv_bytes_per_token"], 131072); self.assertEqual((sh["layers"], sh["hidden"]), (32, 4096))
        self.assertAlmostEqual(R.tp_comm_bytes_per_token(sh, 2), R.tp_comm_bytes_per_token(self.s, 2))      # the same all-reduce bytes as Llama-2
        ceil_path = os.path.join(R.REPO, "data", "roofline_ceilings.json")
        if not os.path.exists(ceil_path):
            raise unittest.SkipTest("no measured ceilings on this machine")
        c = json.load(open(ceil_path))
        f = R.floors(sh, R.measured_hw("rtx3090", c), 2, 6656, {"seq_read": c["ssd_read_bytes_s"]})
        self.assertAlmostEqual(f["rec_us"], 112.2, delta=0.1); self.assertAlmostEqual(f["comm_us"], 38.9, delta=0.1)
        self.assertAlmostEqual(f["cpu_us"], 4.87, delta=0.01); self.assertAlmostEqual(f["ssd_us"], 21.5, delta=0.1)

    def test_on_idle_hardware_the_ssd_floor_is_below_the_recompute_floor(self):
        """The finding the note is built on: a hardware-derived threshold says 'always load' for Llama-2 on our box."""
        f = R.floors(self.s, R.HW["rtx3090"], 2, 6656, R.SSD["crucial_p5plus_1tb"])
        self.assertTrue(f["ssd_beats_recompute_idle"])
        self.assertLess(f["ssd_us"], f["rec_us"])



class TheRidgePoint(unittest.TestCase):
    """10-01: the professors' roofline in its own terms. I* = peak compute / peak memory bandwidth; prefill sits above it on
    both machines, so the recompute floor is a COMPUTE floor; and the A100's measured 2.6-2.7x is its measured compute ceiling."""

    @classmethod
    def setUpClass(cls):
        cfg = R.find_config("models/qwen2.5-7b", "Qwen/Qwen2.5-7B-Instruct")
        if cfg is None:
            raise unittest.SkipTest("no Qwen config on this machine")
        cls.shape = R.model_shape(cfg)

    def test_the_two_ridge_points(self):
        self.assertAlmostEqual(R.ridge_point(R.HW["rtx3090"]), 75.9, delta=0.1)
        self.assertAlmostEqual(R.ridge_point(R.HW["a100_pcie_40gb"]), 200.6, delta=0.1)       # the survey's footnote: ~201
        pod = dict(R.HW["a100_pcie_40gb"], tensor_flops=R.A100_POD_MEASURED_FLOPS)
        self.assertAlmostEqual(R.ridge_point(pod), 126.0, delta=0.1)

    def test_prefill_is_above_the_ridge_where_we_measure(self):
        """The weight GEMMs run at I ~ n >> I*; the attention kernel at I ~ head_dim = 128, above the 3090's ridge and the
        pod's measured one, below the A100's vendor ridge."""
        hd = self.shape["head_dim"]
        self.assertEqual(hd, 128)
        self.assertGreater(hd, R.ridge_point(R.HW["rtx3090"]))
        self.assertLess(hd, R.ridge_point(R.HW["a100_pcie_40gb"]))
        self.assertGreater(hd, R.ridge_point(dict(R.HW["a100_pcie_40gb"], tensor_flops=R.A100_POD_MEASURED_FLOPS)))

    def test_attention_is_a_small_share_of_a_prefill(self):
        self.assertAlmostEqual(R.attention_share(self.shape, 3328), 0.049, delta=0.002)
        self.assertAlmostEqual(R.attention_share(self.shape, 6800), 0.095, delta=0.002)

    def test_the_speedup_bound_at_vendor_peaks_and_at_the_pods_measured_compute(self):
        a, b = R.HW["rtx3090"], R.HW["a100_pcie_40gb"]
        self.assertAlmostEqual(R.prefill_speedup_bound(self.shape, 3328, a, b), 4.28, delta=0.03)   # below 312 / 71 = 4.39
        pod = dict(b, tensor_flops=R.A100_POD_MEASURED_FLOPS)
        bound = R.prefill_speedup_bound(self.shape, 3328, a, pod)
        self.assertAlmostEqual(bound, 2.76, delta=0.01)
        for measured in (2.64, 2.66, 2.67, 2.68):                # T125's four cells
            self.assertLess(measured, bound); self.assertGreater(measured, 0.95 * bound)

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
