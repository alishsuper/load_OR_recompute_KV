"""tools/wait_time_reading.py: the waiting-queue time read from vLLM's histogram (Prof. Du's 10-09 point)."""
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import wait_time_reading as W  # noqa: E402

LBL = 'engine="0",model_name="/m"'
def prom(name, buckets, total, s):
    lines = [f'vllm:{name}_bucket{{{LBL},le="{le}"}} {c}' for le, c in buckets] + [f'vllm:{name}_bucket{{{LBL},le="+Inf"}} {total}',
             f"vllm:{name}_count{{{LBL}}} {total}", f"vllm:{name}_sum{{{LBL}}} {s}"]
    return "\n".join(lines) + "\n"

QUEUE = [("0.3", 200), ("0.5", 200), ("1.0", 250), ("2.0", 250), ("5.0", 300), ("10.0", 1000), ("15.0", 1000)]


class Histogram(unittest.TestCase):
    def test_parse_mean_quantiles_and_shares(self):
        h = W.parse_histogram(prom("request_queue_time_seconds", QUEUE, 1000, 5110.0), "request_queue_time_seconds")
        edges, cum, total, s = h
        self.assertEqual(total, 1000); self.assertAlmostEqual(s / total, 5.11, places=2)
        self.assertEqual(edges[:3], [0.3, 0.5, 1.0])
        # 200 of 1000 below 0.3 s, 700 between 5 and 10 s: the median sits inside the 5-10 bucket
        self.assertAlmostEqual(W.cdf(h, 0.3), 0.2); self.assertAlmostEqual(W.cdf(h, 5.0), 0.3); self.assertAlmostEqual(W.cdf(h, 10.0), 1.0)
        self.assertGreater(W.quantile(h, 0.5), 5.0); self.assertLess(W.quantile(h, 0.5), 10.0)
        self.assertAlmostEqual(1 - W.cdf(h, 4.36), 0.7 + 0.05 * (5.0 - 4.36) / 3.0, places=3, msg="share above the SSD load, interpolated")
        self.assertIsNone(W.cdf(h, 0.047), "below the first edge the histogram resolves nothing: no invented share")
        self.assertIsNone(W.quantile(h, 0.1), "a quantile inside the first bucket is unresolved")
        idle = W.parse_histogram(prom("request_queue_time_seconds", [("0.3", 400), ("0.5", 400), ("1.0", 400)], 400, 0.4), "request_queue_time_seconds")
        self.assertIsNone(W.quantile(idle, 0.5)); self.assertIsNone(W.cdf(idle, 0.047)); self.assertAlmostEqual(1 - W.cdf(idle, 1.46), 0.0)
        self.assertIn("<0.3", W.row({"arm": "idle", "queue": idle, "ttft": None}, 1.46, 0.047))
        self.assertIn("> 0.3 s (the first edge", W.row({"arm": "idle", "queue": idle, "ttft": None}, 1.46, 0.047))

    def test_missing_histogram_is_none_and_the_row_says_so(self):
        self.assertIsNone(W.parse_histogram("nothing here\n", "request_queue_time_seconds"))
        self.assertIn("no queue-time histogram", W.row({"arm": "x", "queue": None, "ttft": None}, 4.36, 0.047))

    def test_read_arm_from_a_metrics_file_and_the_row_carries_the_ttft_share(self):
        with tempfile.TemporaryDirectory() as d:
            text = prom("request_queue_time_seconds", QUEUE, 1000, 5110.0) + prom("time_to_first_token_seconds", [("1.0", 100), ("10.0", 900), ("20.0", 1000)], 1000, 7817.0)
            open(os.path.join(d, "metrics_lm_x_s8b4.prom"), "w").write(text)
            r = W.read_arm("lm_x_s8b4", d)
            line = W.row(r, 4.36, 0.047)
            self.assertIn("wait mean    5.11 s", line); self.assertIn("TTFT mean    7.82 s", line); self.assertIn("65.4 % of it", line)
            self.assertIsNone(W.read_arm("lm_absent", d))

    def test_the_real_snapshots_parse_when_present(self):
        p = os.path.join(REPO, "logs", "metrics_lm_w4lz_s8b4.prom")
        if not os.path.exists(p):
            self.skipTest("no banked snapshot on this tree")
        r = W.read_arm("lm_w4lz_s8b4")
        self.assertEqual(r["queue"][2], 1000.0)


if __name__ == "__main__":
    unittest.main()
