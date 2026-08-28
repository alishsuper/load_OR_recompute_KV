"""gate_learnability: the predictable share of the fetch-or-recompute ceiling, scored out of fold."""
import json
import os
import random
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import gate_learnability as gl  # noqa: E402


def synth(n=1200, seed=1):
    """Keep/bypass arms whose advantage is a KNOWN function of congestion: fetching wins by
    2 s when fewer than 5 requests are in flight and loses by 4 s otherwise."""
    rng = random.Random(seed)
    keep, byp = {}, {}
    t = 0.0
    for i in range(n):
        t += 0.35
        infl_high = (i // 200) % 2 == 1         # alternating congested / calm windows (long enough that the 8-request EMA lag is small)
        base = 5.0 + rng.random()
        adv = -4.0 if infl_high else 2.0
        keep[i] = {"index": i, "prefix_key": str(i % 97), "started_at": t, "ttft": base + (3.0 if infl_high else 0.0), "error": None}
        byp[i] = {"index": i, "prefix_key": str(i % 97), "started_at": t, "ttft": keep[i]["ttft"] + adv, "error": None}
    return keep, byp


class DatasetTest(unittest.TestCase):
    def test_features_are_pre_decision_and_labels_are_advantage(self):
        K, B = synth(300)
        X, y, idx = gl.build_dataset(K, B)
        self.assertEqual(X.shape, (300, len(gl.FEATURES)))
        i = idx[5]
        self.assertAlmostEqual(y[5], B[i]["ttft"] - K[i]["ttft"])
        self.assertEqual(X[0][0], 100000, "first sight of a prefix is a miss sentinel")
        self.assertTrue((X[:, 3] >= 0).all(), "in_flight counts")

    def test_first_since_last_seen_is_distance_in_requests(self):
        K, B = synth(200)
        X, y, idx = gl.build_dataset(K, B)
        j = idx.index(97)
        self.assertEqual(X[j][0], 97)


class PolicyTest(unittest.TestCase):
    def test_learned_policy_captures_a_known_congestion_structure(self):
        K, B = synth(1200)
        r = gl.evaluate(K, B, feats=gl.GROUPS["congestion"])
        self.assertGreaterEqual(r["ceiling_ms"], 900)
        self.assertGreater(r["policy_share"], 0.8, r)

    def test_hit_only_features_cannot_see_congestion(self):
        K, B = synth(1200)
        r = gl.evaluate(K, B, feats=gl.GROUPS["hit"])
        self.assertLess(r["policy_share"], 0.5, r)

    def test_gated_arm_adds_the_fixed_gate_column(self):
        K, B = synth(400)
        G = {i: dict(r, ttft=min(K[i]["ttft"], B[i]["ttft"]) + 0.5) for i, r in K.items()}
        r = gl.evaluate(K, B, gated_rows=G, feats=gl.GROUPS["all"])
        self.assertIn("gate_gain_ms", r)
        self.assertLess(r["gate_share"], 1.0)


class CliTest(unittest.TestCase):
    def test_cli_reads_result_files(self):
        d = tempfile.mkdtemp()
        K, B = synth(300)
        for tag, rows in (("k", K), ("b", B)):
            json.dump({"summary": {}, "results": list(rows.values())}, open(os.path.join(d, f"{tag}.json"), "w"))
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gl.main(["k", "b", "--results", d, "--workload", os.path.join(d, "none.jsonl"), "--features", "congestion"])
        self.assertEqual(rc, 0)
        self.assertIn("ceiling", buf.getvalue()); self.assertIn("learned policy", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
