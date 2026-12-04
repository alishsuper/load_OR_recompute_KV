"""T80 stage 1: the prequential replay opens its gate on a learner-shaped log and closes it on a null one (2026-09-11).

The tool reads a randomised-flip arm (results JSON + decision log) through the lane-4 join and replays the online
learner over it, scoring each decision before learning from it. These tests hand it synthetic pairs whose truth is
known: one where flipping helps in the low-margin quintiles and hurts in the high ones (the gate must open and the
learner must end up inverting exactly the low ones), and one with no effect at all (G1 must fail, gate closed).
"""
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t80_stage1 as S   # noqa: E402

TOOL = os.path.join(REPO, "tools", "t80_stage1.py")
PY = os.path.join(REPO, ".venv", "bin", "python3")


def synthetic(n=1500, effect=2.0, seed=1):
    rng = random.Random(seed)
    d = tempfile.mkdtemp()
    res, dec = os.path.join(d, "arm.json"), os.path.join(d, "dec.jsonl")
    margins = [rng.gauss(0.0, 2.0) for _ in range(n)]
    cuts = sorted(margins)
    q40 = cuts[int(0.6 * n)]           # top two quintiles start here
    rows, results = [], []
    for i, m in enumerate(margins):
        flipped = rng.random() < 0.2
        base = 5.0 + rng.gauss(0.0, 0.3)
        if flipped:
            base += -effect if m < q40 else +effect     # flipping helps below q60, hurts above
        results.append({"index": i, "ttft": base})
        rows.append({"req_id": f"cmpl-rlkv{i:06d}-0-x", "t": float(i), "flipped": flipped,
                     "margin": m, "sticky": True, "tokens": 1000, "defer": False, "rule_defer": False})
    json.dump({"results": results}, open(res, "w"))
    with open(dec, "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    return res, dec


class TheGate(unittest.TestCase):
    def test_it_opens_on_a_learner_shaped_log_and_inverts_the_right_quintiles(self):
        res, dec = synthetic(effect=2.0)
        rows = S.load_rows(res, dec)
        self.assertEqual(len(rows), 1500)
        v = S.judge(rows, null_p95_ms=200.0, flip_frac=0.2, eps=0.2, nmin=10, window=300, warmup=50, forget=0)
        self.assertTrue(v["G1"] and v["G2"] and v["G3"], v)
        self.assertTrue(v["gate_open"])
        self.assertEqual(v["final_inverting"], [0, 1, 2], v["final_inverting"])
        self.assertGreater(v["gain_greedy_ms"], v["gain_mix_ms"], "exploration has a cost")
        self.assertGreater(v["remaining_after_lock_in"], 0.5)

    def test_it_closes_on_a_null_log(self):
        res, dec = synthetic(effect=0.0, seed=2)
        v = S.judge(S.load_rows(res, dec), null_p95_ms=200.0, flip_frac=0.2, eps=0.2, nmin=10, window=300, warmup=50)
        self.assertFalse(v["G1"], v["gain_greedy_ms"])
        self.assertFalse(v["gate_open"])

    def test_forgetting_still_finds_the_shape(self):
        res, dec = synthetic(effect=2.0, seed=3)
        v = S.judge(S.load_rows(res, dec), null_p95_ms=200.0, flip_frac=0.2, eps=0.2, nmin=10, window=300, warmup=50, forget=100)
        self.assertEqual(v["final_inverting"], [0, 1, 2])


class TheTool(unittest.TestCase):
    def test_the_cli_writes_its_json_and_exits_with_the_gate(self):
        res, dec = synthetic(effect=2.0, seed=4)
        out = os.path.join(os.path.dirname(res), "out.json")
        p = subprocess.run([PY, TOOL, "--model", "llama", "--results", res, "--decisions", dec, "--null-p95-ms", "200",
                            "--window", "300", "--warmup", "50", "--out", out], capture_output=True, text=True, timeout=120, cwd=REPO)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("GATE: OPEN", p.stdout)
        j = json.load(open(out))
        self.assertTrue(j["gate_open"]); self.assertEqual(j["final_inverting"], [0, 1, 2])
        self.assertIn("REGISTERED BEFORE RUNNING", open(TOOL).read())

    def test_the_registration_is_printed_before_any_number(self):
        res, dec = synthetic(effect=0.0, seed=5)
        p = subprocess.run([PY, TOOL, "--results", res, "--decisions", dec, "--null-p95-ms", "200", "--window", "300",
                            "--warmup", "50"], capture_output=True, text=True, timeout=120, cwd=REPO)
        self.assertEqual(p.returncode, 1)
        self.assertLess(p.stdout.index("G1"), p.stdout.index("scored prequentially"))
        self.assertIn("GATE: CLOSED", p.stdout)


if __name__ == "__main__":
    unittest.main()
