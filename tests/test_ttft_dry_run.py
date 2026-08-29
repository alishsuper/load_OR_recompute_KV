"""The T20 dry run: the TTFT learner replayed offline on a keep/bypass pair picks the better arm per context."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import ttft_dry_run as dr  # noqa: E402


def synthetic(n=1200, seed=0):
    """Fetch cost grows with the hit's size (prompt_chars, a feature the learner sees); recompute is flat."""
    rng = np.random.default_rng(seed)
    keep, byp, workload = {}, {}, {}
    t = 0.0
    for i in range(n):
        t += rng.exponential(1.0)
        chars = int(rng.integers(0, 10000)); workload[i] = (chars, 3)
        keep[i] = {"index": i, "prefix_key": f"p{i % 50}", "started_at": t, "ttft": 1.0 + chars / 2000.0 + rng.normal(0, 0.2)}
        byp[i] = {"index": i, "prefix_key": f"p{i % 50}", "started_at": t, "ttft": 4.0 + rng.normal(0, 0.2)}
    return keep, byp, workload


class DryRunTest(unittest.TestCase):
    def test_learner_beats_both_constants_once_warm(self):
        keep, byp, wl = synthetic()
        r = dr.run(keep, byp, workload=wl, seeds=2, grid=[(1.0, 0.05, 20)])
        c = r["configs"][0]
        self.assertLess(c["steady_s"], r["steady_best_constant_s"] - 0.2, "steady-state realised TTFT well below the best constant (the steady ceiling is ~0.39 s)")
        self.assertGreater(c["steady_fetch_rate"], 0.2); self.assertLess(c["steady_fetch_rate"], 0.8)
        self.assertIsNotNone(c["warm_at"]); self.assertLess(c["warm_at"], 100)
        self.assertGreater(c["w_fetch"][3], c["w_defer"][3], "the fetch arm learned the size slope")

    def test_contexts_shape_and_keys(self):
        X = np.array([[100000, 5000, 3, 4, 0, 3.0], [10, 8000, 5, 8, 1, 6.0]], float)
        C = dr.contexts(X)
        self.assertEqual(C.shape, (2, 7)); self.assertEqual(C[0, 2], 1.0); self.assertAlmostEqual(C[1, 1], 1.0)


if __name__ == "__main__":
    unittest.main()
