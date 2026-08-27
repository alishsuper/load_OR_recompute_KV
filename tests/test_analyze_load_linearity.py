"""analyze_load_linearity.py: contract tests.

The tool exists to decide whether load time knees in transfer size, and its answer
becomes a mechanism elimination in the ledger. Its dangerous failure modes are both
directions of a false verdict:

  * calling LINEAR when the arms cannot support any verdict (too few, or too narrow a
    mean-size range) -- that manufactures a fifth elimination out of nothing;
  * including a DOSED arm, whose byte counters tally only real descriptors while the
    real transfer volume is 8x larger. Its ms/MB is inflated by construction and would
    manufacture a knee that is not there. This is the exact instrument error that made
    the disk sweep read as a falsification of claim 1 for a day (ledger 08-26).

So the tests pin the refusals and the exclusions, not the happy path.
"""
import io
import os
import unittest
from contextlib import redirect_stdout

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.sys.path.insert(0, os.path.join(REPO, "tools"))

import analyze_load_linearity as all_  # noqa: E402

MODEL = 'model_name="/x/llama-2-7b-hf"'


def _kv(load_bytes, load_time, count):
    return {
        f"vllm:kv_offload_load_bytes_total{{engine=\"0\",{MODEL}}}": load_bytes,
        f"vllm:kv_offload_load_time_total{{engine=\"0\",{MODEL}}}": load_time,
        f"vllm:kv_offload_load_size_count{{engine=\"0\",{MODEL}}}": count,
        f"vllm:kv_offload_load_size_bucket{{engine=\"0\",le=\"1e+06\",{MODEL}}}": 0.0,
        f"vllm:kv_offload_load_size_bucket{{engine=\"0\",le=\"+Inf\",{MODEL}}}": count,
    }


def _arm(name, mean_mb, ms_per_mb, count=1000.0, dosed=False):  # count >= MIN_TRANSFERS
    """Synthesise an arm with an exact mean size and exact ms/MB."""
    total_bytes = mean_mb * all_.MB * count
    total_time = (total_bytes / all_.MB) * ms_per_mb / 1e3
    return {
        "arm": name, "label": name, "model": "Llama", "path": f"{name}.json",
        "n_requests": 4800, "transfers": count, "bytes": total_bytes,
        "time_s": total_time, "mean_size_mb": mean_mb,
        "mean_time_ms": total_time / count * 1e3, "ms_per_mb": ms_per_mb,
        "dosed": dosed, "buckets": {},
    }


class MetricParsing(unittest.TestCase):
    def test_sums_a_family_across_label_sets(self):
        kv = {'m{a="1"}': 2.0, 'm{a="2"}': 3.0, 'other{a="1"}': 99.0}
        self.assertEqual(all_._metric(kv, "m"), 5.0)

    def test_label_filter_selects_one_series(self):
        kv = {'m{transfer_type="CPU_to_GPU"}': 7.0,
              'm{transfer_type="GPU_to_CPU"}': 11.0}
        self.assertEqual(all_._metric(kv, "m", transfer_type="CPU_to_GPU"), 7.0)

    def test_missing_family_is_none_not_zero(self):
        # Zero would silently become a divide-by-zero or a fake 0 ms/MB.
        self.assertIsNone(all_._metric({'x{a="1"}': 1.0}, "m"))

    def test_prefix_collision_is_not_matched(self):
        # "vllm:kv_offload_load_time_total" must not absorb "..._time_total_extra".
        kv = {'m_extra{a="1"}': 5.0}
        self.assertIsNone(all_._metric(kv, "m"))

    def test_buckets_are_keyed_by_le(self):
        kv = {'b{le="1e+06"}': 4.0, 'b{le="+Inf"}': 9.0}
        self.assertEqual(all_._buckets(kv, "b"), {1e6: 4.0, float("inf"): 9.0})


class ReadArm(unittest.TestCase):
    def _write(self, tmp, name, kv):
        import json
        p = os.path.join(tmp, f"{name}.json")
        with open(p, "w") as f:
            json.dump({"summary": {"label": name, "n_requests": 4800,
                                   "kv_offload": kv}, "results": []}, f)
        return p

    def test_reads_the_load_family(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write(tmp, "a", _kv(1000 * all_.MB, 1.0, 100.0))
            a = all_.read_arm(p)
        self.assertAlmostEqual(a["mean_size_mb"], 10.0)
        self.assertAlmostEqual(a["ms_per_mb"], 1.0)

    def test_falls_back_to_transfer_type_family(self):
        import tempfile
        kv = {
            f'vllm:kv_offload_total_bytes_total{{transfer_type="CPU_to_GPU",{MODEL}}}': 1000 * all_.MB,
            f'vllm:kv_offload_total_time_total{{transfer_type="CPU_to_GPU",{MODEL}}}': 1.0,
            f'vllm:kv_offload_size_count{{transfer_type="CPU_to_GPU",{MODEL}}}': 100.0,
            f'vllm:kv_offload_total_bytes_total{{transfer_type="GPU_to_CPU",{MODEL}}}': 9e12,
        }
        with tempfile.TemporaryDirectory() as tmp:
            a = all_.read_arm(self._write(tmp, "old", kv))
        self.assertIsNotNone(a)
        # The GPU_to_CPU store leg must NOT be folded into the load figure.
        self.assertAlmostEqual(a["mean_size_mb"], 10.0)

    def test_arm_without_counters_is_skipped_not_crashed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(all_.read_arm(self._write(tmp, "empty", {})))

    def test_unreadable_file_is_skipped(self):
        self.assertIsNone(all_.read_arm("/nonexistent/nope.json"))

    def test_bare_list_document_is_skipped(self):
        """Some banked arms are a top-level list, not {summary, results}."""
        import tempfile, json
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "legacy.json")
            with open(p, "w") as f:
                json.dump([{"index": 0, "ttft": 1.0}], f)
            self.assertIsNone(all_.read_arm(p))

    def test_model_is_detected_from_metric_labels(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write(tmp, "a", _kv(1000 * all_.MB, 1.0, 100.0))
            self.assertEqual(all_.read_arm(p)["model"], "Llama")

    def test_dose_arms_are_flagged(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write(tmp, "q_pcie8", _kv(1000 * all_.MB, 1.0, 100.0))
            self.assertTrue(all_.read_arm(p)["dosed"])


class Verdict(unittest.TestCase):
    """The decision rule. These are the tests that matter."""

    def test_one_arm_is_inconclusive(self):
        v = all_.verdict([_arm("solo", 10.0, 0.09)])
        self.assertEqual(v["verdict"], "INCONCLUSIVE")

    def test_narrow_size_range_is_inconclusive_even_if_ms_per_mb_is_flat(self):
        # The dangerous case: flat ms/MB over a 1.1x lever proves nothing, but
        # would read as a clean elimination if the range guard were missing.
        v = all_.verdict([_arm("a", 10.0, 0.090), _arm("b", 11.0, 0.090)])
        self.assertEqual(v["verdict"], "INCONCLUSIVE")
        self.assertIn("range", v["why"])

    def test_flat_ms_per_mb_over_a_wide_range_falsifies_the_knee(self):
        v = all_.verdict([_arm("small", 10.0, 0.0900), _arm("big", 40.0, 0.0905)])
        self.assertIn("ELIMINATED", v["verdict"])
        self.assertGreaterEqual(v["size_range"], 2.0)

    def test_rising_ms_per_mb_supports_the_knee(self):
        v = all_.verdict([_arm("small", 10.0, 0.09), _arm("big", 40.0, 0.18)])
        self.assertEqual(v["verdict"], "KNEE SUPPORTED")
        self.assertAlmostEqual(v["ms_per_mb_ratio"], 2.0)

    def test_the_gap_between_thresholds_is_reported_as_ambiguous(self):
        # 1.3x is neither a falsification nor support. It must not round to either.
        v = all_.verdict([_arm("small", 10.0, 0.10), _arm("big", 40.0, 0.13)])
        self.assertIn("AMBIGUOUS", v["verdict"])

    def test_dosed_arms_are_excluded_from_the_verdict(self):
        # A dosed arm's ms/MB is inflated by construction (counters tally real
        # descriptors only). Including it would manufacture a knee.
        arms = [_arm("clean_small", 10.0, 0.09),
                _arm("clean_big", 40.0, 0.09),
                _arm("q_pcie8", 40.0, 0.72, dosed=True)]
        v = all_.verdict(arms)
        self.assertIn("ELIMINATED", v["verdict"])

    def test_a_tiny_arm_cannot_anchor_the_verdict(self):
        """Regression: q_tp2_byp (28 transfers) read 0.87 ms/MB against a population
        of ~0.087 -- a 10x artefact from fixed per-transfer overhead at low n. Before
        the MIN_TRANSFERS guard it was picked as an endpoint and made every run
        AMBIGUOUS."""
        arms = [_arm("tiny", 38.0, 0.87, count=28.0),
                _arm("real_small", 100.0, 0.0900),
                _arm("real_big", 400.0, 0.0905)]
        v = all_.verdict(arms)
        self.assertIn("ELIMINATED", v["verdict"])
        self.assertEqual(v["dropped"], 1)
        self.assertEqual(v["lo"], "real_small")

    def test_all_arms_tiny_is_inconclusive_not_a_verdict(self):
        v = all_.verdict([_arm("a", 40.0, 0.87, count=28.0),
                          _arm("b", 400.0, 0.09, count=30.0)])
        self.assertEqual(v["verdict"], "INCONCLUSIVE")
        self.assertIn(str(all_.MIN_TRANSFERS), v["why"])

    def test_dosed_arms_alone_cannot_produce_a_verdict(self):
        v = all_.verdict([_arm("d1", 10.0, 0.09, dosed=True),
                          _arm("d2", 40.0, 0.72, dosed=True)])
        self.assertEqual(v["verdict"], "INCONCLUSIVE")


class Fit(unittest.TestCase):
    def test_recovers_a_known_line(self):
        # time = 5 ms + 0.09 ms/MB * size
        arms = [_arm(f"a{i}", mb, (5.0 + 0.09 * mb) / mb) for i, mb in
                enumerate((100.0, 200.0, 400.0, 800.0))]
        f = all_.fit(arms)
        self.assertAlmostEqual(f["intercept_ms"], 5.0, places=6)
        self.assertAlmostEqual(f["slope_ms_per_mb"], 0.09, places=6)
        self.assertAlmostEqual(f["r2"], 1.0, places=9)

    def test_needs_three_points(self):
        self.assertIsNone(all_.fit([_arm("a", 100.0, 0.09), _arm("b", 200.0, 0.09)]))

    def test_a_knee_fits_a_line_badly(self):
        """Slow-then-fast: the single-line fit must not report R^2 near 1."""
        arms = [_arm("a", 100.0, 0.05), _arm("b", 200.0, 0.05),
                _arm("c", 400.0, 0.20), _arm("d", 800.0, 0.40)]
        self.assertLess(all_.fit(arms)["r2"], 0.99)


class Cli(unittest.TestCase):
    def test_exits_nonzero_when_nothing_is_usable(self):
        self.assertEqual(all_.main(["/nonexistent/a.json"]), 1)

    def test_scope_caveat_is_always_printed(self):
        """A verdict without its leg named is how a null gets over-read."""
        import tempfile, json
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "a.json")
            with open(p, "w") as f:
                json.dump({"summary": {"label": "a", "n_requests": 10,
                                       "kv_offload": _kv(1000 * all_.MB, 1.0, 100.0)}}, f)
            buf = io.StringIO()
            with redirect_stdout(buf):
                all_.main([p])
        out = buf.getvalue()
        self.assertIn("load-EXECUTION leg", out)
        self.assertIn("says nothing about queueing", out)


if __name__ == "__main__":
    unittest.main()
