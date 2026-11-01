"""T37 (2026-09-05): the within-run lane-4 bound -- registration printed first, OLS calibration, permutation-corrected headroom."""
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
import contextlib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import lane4_bound  # noqa: E402


def synth(n=300, noise=0.3, seed=1):
    rng = random.Random(seed); d = tempfile.mkdtemp(); log = os.path.join(d, "w.jsonl"); res = os.path.join(d, "r.json")
    rows = []; results = []
    for i in range(n):
        wait = rng.uniform(0.5, 6.0); backlog = rng.uniform(0.0, 4.0); tokens = 6800; c_us = 300
        fetch = max(wait, backlog); rec = backlog + tokens * c_us / 1e6
        defer = max(wait - backlog, 0) > tokens * c_us / 1e6
        chosen = rec if defer else fetch
        real = 1.0 + 1.0 * chosen + rng.gauss(0, noise)
        rows.append({"t": i, "req_id": f"cmpl-rlkv{i:06d}-0-{i:08x}", "tokens": tokens, "inflight": 1, "rate": 10**9, "backlog": 100, "wait_s": wait, "backlog_s": backlog, "rec_s": tokens * c_us / 1e6, "c_us": c_us, "defer": defer, "sticky": True})
        results.append({"index": i, "ttft": max(real, 0.05), "error": None})
    open(log, "w").write("\n".join(json.dumps(r) for r in rows) + "\n"); json.dump({"results": results}, open(res, "w"))
    return log, res


class Bound(unittest.TestCase):
    def test_registration_precedes_numbers_and_the_fit_is_valid_on_a_faithful_model(self):
        log, res = synth()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = lane4_bound.main(["x", log, res])
        text = out.getvalue()
        self.assertEqual(rc, 0); self.assertLess(text.index("REGISTRATION"), text.index("(T37) LANE-4"))
        self.assertIn("VERDICT: VALID", text); self.assertIn("HEADROOM beyond noise", text)

    def test_headroom_is_near_zero_when_the_rule_is_the_model_argmin(self):
        log, res = synth(noise=0.3)
        out = lane4_bound.bound(lane4_bound.load(log, res))
        self.assertTrue(out["valid"]); self.assertLess(abs(out["headroom_ms"]), 150, out)   # only noise; the correction removes most of it

    def test_invalid_when_the_model_does_not_explain_the_realised_branch(self):
        log, res = synth(noise=25.0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = lane4_bound.main(["x", log, res])
        self.assertEqual(rc, 1); self.assertIn("INVALID", out.getvalue())

    def test_too_few_decisions_is_invalid(self):
        log, res = synth(n=50)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = lane4_bound.main(["x", log, res])
        self.assertEqual(rc, 1)


class Runner(unittest.TestCase):
    def test_runner_markers_and_default_arm(self):
        B = open(os.path.join(REPO, "scripts", "t37_lane4_bound.sh")).read()
        for k in ("ARM=${1:-wait_h7}", "LOG=logs/t37_lane4_bound_chain.log", "tools/lane4_bound.py", "=== T37 COMPLETE (lane-4 bound on $ARM: VALID) ===", "=== T37 FAILED"):
            self.assertIn(k, B, k)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t37_lane4_bound.sh")]).returncode, 0)
        self.assertNotIn("run_baseline", B, "T37 needs no engine")


if __name__ == "__main__":
    unittest.main()


class ClientIdJoin(unittest.TestCase):
    def test_vllm_wrapped_request_ids_join(self):
        self.assertEqual(lane4_bound._client_id("cmpl-rlkv000034-0-bccdcd1b"), "rlkv000034")
        self.assertEqual(lane4_bound._client_id("rlkv000001"), "rlkv000001")
        self.assertIsNone(lane4_bound._client_id("cmpl-abc-0"))

