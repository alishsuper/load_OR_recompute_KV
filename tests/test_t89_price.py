"""tools/t89_price.py on synthetic banked arms: the three registered readings and the gate (2026-09-11).

Four arms are fabricated under a temp root -- banked TTFTs, serve-log counter lines and decision logs -- so the
module's arithmetic is checked end to end: the paired deltas, the undecided split, PRICE = DELTA_und x n_und /
forced, the monotone/2-point validity rule, LINEAR/CONVEX/NEITHER, and the gate at 3.0 s.
"""
import importlib.util
import json
import os
import random
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("t89_price", os.path.join(REPO, "tools", "t89_price.py"))
M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)

N = 2000


def make_root(prices, shares=(0.53, 0.58, 0.63, 0.73), base_ms=5600.0):
    """prices: the externality per forced deferral (s) in each dosed arm. The undecided half of the requests pays it;
    the priced half is unchanged. Returns the root and the four arm names."""
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "results", "prefetch_ceiling")); os.makedirs(os.path.join(root, "logs")); os.makedirs(os.path.join(root, "results", "sim"))
    rng = random.Random(1)
    base = [base_ms / 1000 + rng.gauss(0, 0.05) for _ in range(N)]
    priced = set(range(0, N, 2))                                   # even indices carry a priced decision
    arms = ["t89_x00_d1l", "t89_x05_d1l", "t89_x10_d1l", "t89_x20_d1l"]
    decisions = 1000
    for k, a in enumerate(arms):
        share = shares[k]; d = int(decisions * share); f = decisions - d
        forced = 0 if k == 0 else int(decisions * (share - shares[0]))
        price = 0.0 if k == 0 else prices[k - 1]
        n_und = N - len(priced)
        per_und = price * forced / n_und                            # so that DELTA_und x n_und / forced == price
        rows = [{"index": i, "ttft": base[i] + (0.0 if i in priced else per_und), "error": None} for i in range(N)]
        json.dump({"results": rows}, open(os.path.join(root, "results", "prefetch_ceiling", f"{a}.json"), "w"))
        with open(os.path.join(root, "logs", f"serve_standard_lru_{a}.log"), "w") as fh:
            fh.write(f"RLKV-SSD tier= wait_decisions={decisions} wait_defer={d} wait_fetch={f} wait_forced_defer={forced}\n")
        with open(os.path.join(root, "logs", f"wait_decisions_{a}.jsonl"), "w") as fh:
            for i in sorted(priced):
                fh.write(json.dumps({"req_id": f"rlkv{i:06d}", "margin": -0.5, "sticky": True, "defer": False}) + "\n")
    return root, arms


class ThePrice(unittest.TestCase):
    def test_linear_prices_read_linear_and_close_the_gate(self):
        root, arms = make_root(prices=(4.4, 4.4, 4.4))
        out, lines = M.analyse(arms, os.path.join(root, "results", "sim", "t89_price.json"), root=root)
        self.assertTrue(out["valid"]); self.assertEqual(out["shape"], "LINEAR"); self.assertFalse(out["t90_gate_open"])
        for a in out["arms"]:
            self.assertAlmostEqual(a["price_s"], 4.4, places=1)
        self.assertTrue(any("VERDICT: LINEAR" in l for l in lines))
        self.assertTrue(os.path.exists(os.path.join(root, "results", "sim", "t89_price.json")))

    def test_convex_prices_read_convex_and_open_the_gate(self):
        root, arms = make_root(prices=(1.5, 2.8, 4.4))
        out, lines = M.analyse(arms, root=root)
        self.assertEqual(out["shape"], "CONVEX"); self.assertTrue(out["t90_gate_open"])
        self.assertAlmostEqual(out["price_low_s"], 1.5, places=1)

    def test_a_low_but_flat_price_opens_the_gate_and_reads_linear(self):
        root, arms = make_root(prices=(2.0, 2.0, 2.0))
        out, _ = M.analyse(arms, root=root)
        self.assertEqual(out["shape"], "LINEAR"); self.assertTrue(out["t90_gate_open"])

    def test_doses_that_did_not_separate_are_invalid(self):
        root, arms = make_root(prices=(4.4, 4.4, 4.4), shares=(0.53, 0.54, 0.63, 0.73))
        out, lines = M.analyse(arms, root=root)
        self.assertFalse(out["valid"]); self.assertFalse(out["t90_gate_open"])
        self.assertTrue(any("VERDICT: INVALID" in l for l in lines))

    def test_an_unjoinable_decision_log_makes_the_set_invalid_not_all_undecided(self):
        root, arms = make_root(prices=(4.4, 4.4, 4.4))
        os.remove(os.path.join(root, "logs", f"wait_decisions_{arms[1]}.jsonl"))          # the +5 arm loses its ids
        out, lines = M.analyse(arms, root=root)
        self.assertFalse(out["valid"]); self.assertFalse(out["t90_gate_open"])
        self.assertTrue(out["arms"][0].get("unjoinable"))
        self.assertIsNone(out["arms"][0]["price_s"])
        self.assertTrue(any("no joinable rlkv request ids" in l for l in lines), lines)

    def test_the_registration_prints_before_any_number(self):
        root, arms = make_root(prices=(4.4, 4.4, 4.4))
        _, lines = M.analyse(arms, root=root)
        first_number = next(i for i, l in enumerate(lines) if "(control) mean" in l)
        self.assertTrue(all("registered" in l or "PRICE" in l or "PREDICTION" in l or "Banked" in l or "(T89)" in l for l in lines[:first_number]))


if __name__ == "__main__":
    unittest.main()
