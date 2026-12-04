"""T136 (2026-09-30): tools/t136_analysis.py -- the coin sweep's reader.

Pinned, and why:
  * the join is the one the rule writes: RLKV-DEC coin lines (behind the serve log's process prefix) to the client's TTFT feed by
    the rlkvNNNNNN id, the LAST line per id, hits beyond the GPU's own match only;
  * n* is where d = TTFT(load) - TTFT(recompute) turns from + to -, interpolated; "below" / "above" the range otherwise;
  * on a synthetic engine whose break-even is W / (p - c) by construction, the reader recovers the direction of every move, and
    the verdict follows the registration: both sessions moving the predicted ways CONFIRM; one n* interval everywhere REFUTES;
    one session is PENDING;
  * the offline score is unbiased: inverse-propensity recovers each policy's mean on the synthetic engine;
  * an arm without the coin, or with one side missing, is INVALID.
"""
import json
import os
import random
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t136_analysis as A  # noqa: E402

TARGET = {"hiloc4800XS": 1700, "hiloc4800S": 3400, "hiloc4800L": 6800, "hiloc4800L8": 8000, "hiloc4800": 6800,
          "hiloc4800QXS": 1700, "hiloc4800QS": 3400, "hiloc4800Q8": 8000, "hiloc4800Q600": 600, "hiloc4800Q1100": 1100}


def engine(p_ms, w_ms, c_ms=0.25):
    """TTFT in ms of one hit of `n` tokens: recompute costs p per token; load costs a wait W plus c per token."""
    return lambda n, heads: (w_ms + c_ms * n) if heads else p_ms * n


def write_arm(root, arm, workload, ttft, n_req=400, seed=1, coin=True, sides=(True, False)):
    rng = random.Random(seed)
    doc = (TARGET[workload] - 64) // 2
    lines = ["RLKV: TERM TIMERS ACTIVE", "RLKV: LMCACHE MEASURE MODE ACTIVE (x)", "RLKV: SCHED RULE ACTIVE -- x"]
    if coin:
        lines.insert(0, "RLKV: SCHED COIN MODE ACTIVE p_load=0.50 seed=136 -- x")
    feed, heads_n = [], 0
    for i in range(n_req):
        rid = "rlkv%06d" % i
        n = (doc // 256) * 256 * (1 if rng.random() < 0.5 else 2)
        heads = rng.random() < 0.5 if len(sides) == 2 else sides[0]
        heads_n += heads
        t = ttft(n, heads) + rng.gauss(0, 20)
        lines.append(f"(EngineCore pid=7) RLKV-DEC req=cmpl-{rid}-0 L={n + 200} gpu=0 hits={n} hC=0 hS={n // 256} p_us=340 "
                     f"rC_mbps=0 rS_mbps=1200 waitS_ms=100 cut={n} class={'coin_load' if heads else 'coin_rec'} tie=0 "
                     f"t_load_ms=1 t_rec_ms=2 rtt_us=900 rule_us=300 would=all pr_load_ms={int(ttft(n, True))} pr_rec_ms={int(ttft(n, False))}")
        feed.append({"rid": rid, "ttft": t / 1e3})
    lines.append(f"RLKV-SCHED sched_decisions={n_req} sched_split_missing=0 sched_p_us=340 sched_coin_load={heads_n} "
                 f"sched_coin_rec={n_req - heads_n}")
    os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    os.makedirs(os.path.join(root, "results", "prefetch_ceiling"), exist_ok=True)
    with open(os.path.join(root, "logs", f"serve_lmcache_{arm}.log"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    with open(os.path.join(root, "logs", f"ttft_feed_{arm}.jsonl"), "w") as fh:
        fh.write("\n".join(json.dumps(r) for r in feed) + "\n")
    with open(os.path.join(root, "results", "prefetch_ceiling", f"{arm}.json"), "w") as fh:
        json.dump({"summary": {"n_ok": n_req}}, fh)


def make_root():
    root = tempfile.mkdtemp()
    for wl, t in TARGET.items():
        os.makedirs(os.path.join(root, "data", "workload", wl), exist_ok=True)
        with open(os.path.join(root, "data", "workload", wl, "manifest.json"), "w") as fh:
            json.dump({"target_input_tokens": t}, fh)
    return root


def session(root, prefix, p_of_b, w_of_load, seed=1):
    for arm, lab, wl, ld, b in A.cells(prefix, "llama"):
        write_arm(root, arm, wl, engine(p_of_b[b], w_of_load[ld]), seed=seed + sum(map(ord, arm)))


class TheCrossing(unittest.TestCase):
    def test_interpolated_at_the_change_from_plus_to_minus(self):
        kind, n, idx, ch = A.crossing([(1000, 200.0), (2000, 100.0), (3000, -100.0), (4000, -300.0)])
        self.assertEqual((kind, idx, ch), ("at", 2, 1)); self.assertAlmostEqual(n, 2500.0)

    def test_below_and_above_the_range(self):
        self.assertEqual(A.crossing([(1000, -5.0), (2000, -9.0)])[:3], ("below", None, 0))
        self.assertEqual(A.crossing([(1000, 5.0), (2000, 9.0)])[:3], ("above", None, 2))

    def test_non_monotone_uses_the_last_change_and_says_so(self):
        kind, n, idx, ch = A.crossing([(1000, 10.0), (2000, -10.0), (3000, 10.0), (4000, -10.0)])
        self.assertEqual((kind, idx, ch), ("at", 3, 3)); self.assertAlmostEqual(n, 3500.0)


class TheReader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = make_root()
        # break-even W / (p - c), each well inside an interval of the hit-length grid (768 ... 7,680):
        # B4 anchor 2,778; B8 anchor 1,250; B4 deep 10,000 (above the range); B8 deep 4,500; the flat engine 5,556 everywhere
        session(cls.root, "lm_c1", {4: 0.34, 8: 0.45}, {"s8": 250.0, "s32": 900.0}, seed=1)
        session(cls.root, "lm_c2", {4: 0.34, 8: 0.45}, {"s8": 250.0, "s32": 900.0}, seed=2)
        session(cls.root, "lm_f1", {4: 0.34, 8: 0.34}, {"s8": 500.0, "s32": 500.0}, seed=3)
        session(cls.root, "lm_f2", {4: 0.34, 8: 0.34}, {"s8": 500.0, "s32": 500.0}, seed=4)
        cls.out = []
        cls.tables = {p: A.session_table(p, "llama", cls.root, out=cls.out.append) for p in ("lm_c1", "lm_c2", "lm_f1", "lm_f2")}

    def test_the_join_reads_every_coin_line_behind_the_process_prefix(self):
        r = A.read_arm(A.cells("lm_c1", "llama")[0], self.root)
        self.assertEqual(len(r["dec"]), 400); self.assertEqual(len(A.joined(r)), 400)
        self.assertEqual(self.tables["lm_c1"][0], "VALID", "\n".join(self.out))

    def test_the_recovered_crossings_sit_where_the_engine_puts_them(self):
        t = self.tables["lm_c1"][1]
        self.assertEqual(t[(4, "s32")][0], "above")
        for key, true in (((4, "s8"), 2778), ((8, "s8"), 1250), ((8, "s32"), 4500)):
            kind, n, idx, ch = t[key]
            self.assertEqual(kind, "at", key)
            self.assertLess(abs(n - true) / true, 0.10, (key, n, true))

    def test_both_sessions_moving_the_predicted_ways_confirm(self):
        v, why = A.verdict([self.tables["lm_c1"][1], self.tables["lm_c2"][1]])
        self.assertEqual(v, "CONFIRMS proposition 1", why)

    def test_one_break_even_everywhere_refutes(self):
        v, why = A.verdict([self.tables["lm_f1"][1], self.tables["lm_f2"][1]])
        self.assertEqual(v, "REFUTES proposition 1", why)

    def test_no_sign_change_anywhere_is_inconclusive_not_a_refutation(self):
        """10-01, from session c1's first eight cells: recompute faster in every cell is 'the break-even lies outside the range'
        (the registration's INCONCLUSIVE), never 'one hit length separates the paths' (REFUTES)."""
        above = {(b, ld): ("above", None, 8, 0) for b in (4, 8) for ld in ("s8", "s32")}
        below = {(b, ld): ("below", None, 0, 0) for b in (4, 8) for ld in ("s8", "s32")}
        for table in (above, below):
            v, why = A.verdict([table, dict(table)])
            self.assertEqual(v, "INCONCLUSIVE", why)
            self.assertTrue(any("outside it" in w for w in why), why)

    def test_sessions_that_disagree_are_inconclusive(self):
        v, why = A.verdict([self.tables["lm_c1"][1], self.tables["lm_f1"][1]])
        self.assertEqual(v, "INCONCLUSIVE", why)

    def test_the_offline_score_recovers_each_policys_mean(self):
        r = A.read_arm(A.cells("lm_c1", "llama")[8], self.root)       # the 6,800 workload, anchor, B=4
        rows = A.joined(r)
        e = engine(0.34, 250.0)
        for loads in (lambda x: True, lambda x: False, lambda x: x[2] >= 5000):
            truth = sum(e(x[2], loads(x)) for x in rows) / len(rows)
            self.assertLess(abs(A.ipw(rows, loads) - truth) / truth, 0.12)


class TheQwenGrid(unittest.TestCase):
    def test_sixteen_cells_named_as_the_runner_names_them_and_read_end_to_end(self):
        cells = A.cells("lm_d1", "qwengrid")
        self.assertEqual(len(cells), 16)
        self.assertEqual(cells[0], ("lm_d1qxs_s8b4", "xs", "hiloc4800QXS", "s8", 4))
        self.assertEqual(cells[-1], ("lm_d1ql8_s32b8", "l8", "hiloc4800Q8", "s32", 8))
        root = make_root()
        for arm, lab, wl, ld, b in cells:           # loading wins beyond a short break-even that moves with the state
            write_arm(root, arm, wl, engine({4: 0.30, 8: 0.40}[b], {"s8": 500.0, "s32": 1500.0}[ld], c_ms=0.02), seed=sum(map(ord, arm)))
        out = []
        word, table = A.session_table("lm_d1", "qwengrid", root, out=out.append)
        self.assertEqual(word, "VALID", "\n".join(out))
        self.assertEqual(table[(4, "s8")][0], "at"); self.assertLess(table[(8, "s8")][1], table[(4, "s8")][1])
        self.assertGreater(table[(4, "s32")][1], table[(4, "s8")][1])
        self.assertIn("T137", A.REGISTRATION_QWEN)


class TheShortGrid(unittest.TestCase):
    """T140: twelve cells at three loads; the verdict asks the break-even to RISE with the waiting in both sessions."""

    def test_the_cells_and_the_load_names(self):
        cells = A.cells("lm_e1", "qwenshort")
        self.assertEqual(len(cells), 12)
        self.assertEqual(cells[0], ("lm_e1q6_s8b4", "q6", "hiloc4800Q600", "s8", 4))
        self.assertEqual(cells[-1], ("lm_e1q11_s32b8", "q11", "hiloc4800Q1100", "s32", 8))
        self.assertIn("s16", A.LOAD_NAMES); self.assertEqual(A.LOADS_SHORT, ("s8", "s16", "s32"))

    def test_a_break_even_that_rises_with_the_load_confirms(self):
        at = lambda i: ("at", 400.0 * i, i, 1)
        rising = {(b, ld): c for b in (4, 8) for ld, c in (("s8", ("below", None, 0, 0)), ("s16", at(1)), ("s32", at(2)))}
        v, why = A.verdict_short([rising, dict(rising)])
        self.assertTrue(v.startswith("CONFIRMS"), why)

    def test_one_break_even_everywhere_refutes_and_a_fall_is_inconclusive(self):
        at = lambda i: ("at", 400.0 * i, i, 1)
        flat = {(b, ld): at(1) for b in (4, 8) for ld in ("s8", "s16", "s32")}
        self.assertTrue(A.verdict_short([flat, dict(flat)])[0].startswith("REFUTES"))
        falling = {(b, ld): c for b in (4, 8) for ld, c in (("s8", at(2)), ("s16", at(1)), ("s32", at(2)))}
        self.assertEqual(A.verdict_short([falling, dict(falling)])[0], "INCONCLUSIVE")
        rising = {(b, ld): c for b in (4, 8) for ld, c in (("s8", at(0)), ("s16", at(1)), ("s32", at(2)))}
        self.assertEqual(A.verdict_short([rising, flat])[0], "INCONCLUSIVE", "the sessions disagree")

    def test_the_grid_reads_end_to_end_on_a_synthetic_engine(self):
        root = make_root()
        for arm, lab, wl, ld, b in A.cells("lm_e1", "qwenshort"):           # loading wins beyond a break-even that rises with the load
            write_arm(root, arm, wl, engine(0.30, {"s8": 60.0, "s16": 120.0, "s32": 200.0}[ld], c_ms=0.02), seed=sum(map(ord, arm)))
        out = []
        word, table = A.session_table("lm_e1", "qwenshort", root, out=out.append)
        self.assertEqual(word, "VALID", "\n".join(out)[:1500])
        self.assertEqual(set(table), {(b, ld) for b in (4, 8) for ld in ("s8", "s16", "s32")})
        self.assertIn("T140", A.REGISTRATION_SHORT)


class TheValidity(unittest.TestCase):
    def test_an_arm_without_the_coin_or_with_one_side_is_invalid(self):
        root = make_root()
        cells = A.cells("lm_v1", "llama")[:2]
        write_arm(root, cells[0][0], cells[0][2], engine(0.34, 300.0), coin=False)
        write_arm(root, cells[1][0], cells[1][2], engine(0.34, 300.0), sides=(True,))
        word, bad = A.validity([A.read_arm(c, root) for c in cells])
        self.assertEqual(word, "INVALID")
        self.assertTrue(any("rule/coin banner absent" in b for b in bad), bad)
        self.assertTrue(any("did not flip both ways" in b for b in bad), bad)

    def test_the_price_band_is_the_effect_gates(self):
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import effect_gate
        self.assertEqual(A.P_BAND, effect_gate.P_BAND)
        self.assertEqual(A.P_BAND, (100, 1000))       # ceiling 700 until 10-04 (the user's go)

    def test_one_session_is_pending_not_judged(self):
        import contextlib
        import io
        root = make_root()
        session(root, "lm_p1", {4: 0.34, 8: 0.45}, {"s8": 250.0, "s32": 900.0})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            A.main(["lm_p1", "--phase", "llama", "--root", root])
        text = buf.getvalue()
        self.assertIn("VERDICT: PENDING (one session; the verdict needs both)", text)
        self.assertLess(text.index("(T136) THE LENGTH x BATCH SWEEP"), text.index("n* at B="), "the registration prints first")


if __name__ == "__main__":
    unittest.main()
