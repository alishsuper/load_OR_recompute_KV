"""T108 (2026-09-21): a wait arm is read for FROZEN / SPLIT / MEASURING before its TTFT is read.

Six banked Llama sessions froze just under the break-even rate (831-871 MB/s against 873) and were read as the adaptive rule
working; they were never-load arms. tools/wait_arm_trace.py names that state from the serve log. Synthetic logs only."""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import wait_arm_trace as w  # noqa: E402


def stats(rank, reads, priced, declined, mbps, c_us=300, mode="wait"):
    return (f"(Worker_{rank} pid=1) [2026-09-20 22:55:13,755] LMCache WARNING: RLKV-LMCACHE gate stats: gate_deferred={declined} "
            f"gate_served=1 reads={reads} read_bytes=1 gate_mode={mode} gate_cap_bytes=1 wait_decisions={priced} wait_defer={declined} "
            f"wait_fetch={priced - declined} wait_cold_fetch=1 wait_svc_mbps={mbps} admit_min_touch=0 wait_last_wait_ms=330 wait_c_us={c_us} mtds_decisions=0")


def load(tokens, gib, ms):
    return (f"(Worker_TP0 pid=1) LMCache INFO: [req_id=x] Retrieved {tokens} out of {tokens} required tokens (from {tokens} total tokens). "
            f"size: {gib:.4f} gb, cost {ms:.4f} ms, throughput: 1.0 GB/s;")


ONE_DOC = [load(3328, 0.8125, 1000.0)]


class RateTrace(unittest.TestCase):
    def test_keeps_the_lowest_and_the_final_rate_per_rank_and_the_last_counters(self):
        text = "\n".join([stats("TP0", 0, 0, 0, 0), stats("TP0", 100, 10, 0, 4600), stats("TP0", 500, 40, 2, 1032), stats("TP0", 8241, 569, 8, 2416),
                          stats("TP1", 8241, 569, 8, 2422)])
        t = w.rate_trace(text)
        self.assertEqual(t["Worker_TP0"], {"priced": 569, "declined": 8, "reads": 8241, "min_mbps": 1032, "last_mbps": 2416, "c_us": 300})
        self.assertEqual(t["Worker_TP1"]["last_mbps"], 2422)

    def test_a_zero_rate_is_no_sample_not_a_rate(self):
        t = w.rate_trace(stats("TP0", 0, 0, 0, 0))
        self.assertIsNone(t["Worker_TP0"]["min_mbps"])
        self.assertIsNone(t["Worker_TP0"]["last_mbps"])

    def test_the_api_server_and_other_gate_modes_are_not_ranks(self):
        api = stats("TP0", 0, 0, 0, 0).replace("(Worker_TP0 pid=1)", "(APIServer pid=1)")
        self.assertEqual(w.rate_trace(api + "\n" + stats("TP0", 9, 9, 9, 800, mode="cap")), {})

    def test_at_tp1_the_rank_is_the_engine_core_process(self):                  # Qwen: no Worker_TPn process exists
        line = stats("TP0", 700, 627, 0, 5200, c_us=240).replace("(Worker_TP0 pid=1)", "(EngineCore pid=7)")
        self.assertEqual(w.rate_trace(line)["EngineCore"]["priced"], 627)

    def test_the_prefill_cost_is_read_from_the_line(self):
        self.assertEqual(w.rate_trace(stats("TP0", 9, 9, 0, 900, c_us=250))["Worker_TP0"]["c_us"], 250)


class Loads(unittest.TestCase):
    def test_lmcache_prints_gib_and_the_break_even_is_873_mb_per_s_on_llama_tp2(self):
        loads = w.load_times("\n".join(ONE_DOC))
        self.assertEqual(loads[3328]["bytes"], 0.8125 * 1024 ** 3)            # 256 KiB per token per rank
        self.assertAlmostEqual(w.breakeven_mbps(loads, 300), 873.8, places=1)  # ONE load line is enough
        self.assertIsNone(w.breakeven_mbps({}, 300))

    def test_a_load_of_zero_tokens_is_not_a_load(self):                         # T110: a declined hit logs "Retrieved 0 out of N"; it crashed the tool
        loads = w.load_times("\n".join(ONE_DOC + [load(0, 0.0, 0.4)]))
        self.assertEqual(sorted(loads), [3328])
        self.assertAlmostEqual(w.breakeven_mbps(loads, 300), 873.8, places=1)

    def test_the_fit_recovers_a_planted_wait_and_rate(self):
        rate, wait = 1.0e9, 1.2                                                # bytes/s, s
        lines = []
        for tok, gib in ((3328, 0.8125), (6656, 1.625)):
            ms = (wait + gib * 1024 ** 3 / rate) * 1e3
            lines += [load(tok, gib, ms)] * w.MIN_LOADS
        r, q = w.fit_wait(w.load_times("\n".join(lines)))
        self.assertAlmostEqual(r, 1000.0, places=3)
        self.assertAlmostEqual(q, 1.2, places=6)
        self.assertIsNone(w.fit_wait(w.load_times("\n".join(lines[: w.MIN_LOADS]))))   # one length: nothing to fit

    def test_an_idle_tier_fits_no_wait_and_a_threshold_of_zero(self):           # Qwen, T108: 0.02 s loads fitted -0.01 s and h* = -20
        lines = [load(3328, 0.19, 20.0)] * w.MIN_LOADS + [load(6656, 0.38, 46.0)] * w.MIN_LOADS   # raw fit: 20 - 26 = -6 ms
        rate, wait = w.fit_wait(w.load_times("\n".join(lines)))
        self.assertEqual(wait, 0.0)
        self.assertEqual(w.implied_threshold(rate, wait, 61300.0, 240), 0.0)

    def test_the_implied_threshold_is_the_proposals_formula_and_none_when_no_length_wins(self):
        k = 262144.0
        self.assertAlmostEqual(w.implied_threshold(1000.0, 1.2, k, 300), 1.2 * 1e9 / (1e9 * 300e-6 - k), places=6)
        self.assertIsNone(w.implied_threshold(800.0, 1.2, k, 300))            # 800 MB/s x 0.3 ms = 240 KB < k


class Quantiles(unittest.TestCase):
    """T112 (2026-09-22): the professors asked whether the load time is the worst or the average one, so the per-length row
    carries P50 / P90 / P95 / P99. The estimator must keep the numbers already banked from this tool (T108 / T110 / T122)."""

    def test_the_estimator_is_the_one_the_banked_numbers_were_printed_with(self):
        v = list(range(1, 173))                                            # n = 172, as lm_f2l_minret's 6,656-token loads
        self.assertEqual(w.quantiles(v), (87, 155, 164, 171))              # int(q x n), 0-indexed: the UPPER middle sample at P50
        self.assertEqual(w.quantiles(v)[0], sorted(v)[len(v) // 2])        # exactly what the pre-T112 median line printed
        self.assertEqual(w.quantiles(v)[1], sorted(v)[int(len(v) * 0.9)])  # ... and its p90

    def test_it_sorts_its_input_and_survives_the_edges(self):
        self.assertEqual(w.quantiles([3, 1, 2]), (2, 3, 3, 3))             # unsorted in
        self.assertEqual(w.quantiles([]), ())                             # no loads: no quantiles, not a crash
        self.assertEqual(w.quantiles([7.0]), (7.0, 7.0, 7.0, 7.0))        # one load is every quantile of itself
        self.assertEqual(w.quantiles(list(range(10)), (0.0, 1.0)), (0, 9))  # q = 1 never runs off the end

    def test_every_quantile_returned_is_a_load_that_really_happened(self):
        v = [1.0, 2.0, 100.0, 200.0]                                       # no interpolation: a tail claim names a real load
        self.assertTrue(set(w.quantiles(v)) <= set(v))

    def test_the_row_prints_p95_and_p99_beside_the_recompute_time(self):
        text = "\n".join([load(3328, 0.8125, float(x)) for x in range(1000, 1000 + w.MIN_LOADS)] + [stats("TP0", 9, 9, 0, 2000)])
        out = io.StringIO()
        w.report("lm_x", text, out)
        line = next(x for x in out.getvalue().splitlines() if "loads of" in x)
        for col in ("P50", "P90", "P95", "P99", "recompute 1.00 s"):
            self.assertIn(col, line)


class RecomputeConstant(unittest.TestCase):
    """--c-us: a plain LMCache control arm installs no hook, so there is no wait_c_us in its log and the 300 default would
    price a Qwen control at Llama's constant (lm_f1q_disk printed a break-even 'at 300 us/token' before T112)."""

    def test_an_arm_with_no_stats_line_takes_the_given_constant(self):
        out = io.StringIO()
        w.report("lm_f2q_disk", "\n".join([load(3328, 0.1777, 8.2)] * w.MIN_LOADS), out, c_us=240)
        self.assertIn("240 us/token", out.getvalue())
        self.assertIn("recompute 0.80 s", out.getvalue())

    def test_the_default_is_still_the_arms_own_value(self):
        out = io.StringIO()
        w.report("lm_x", "\n".join(ONE_DOC + [stats("TP0", 9, 9, 0, 2000, c_us=250)]), out)
        self.assertIn("250 us/token", out.getvalue())

    def test_the_override_wins_over_the_arms_own_value(self):
        out = io.StringIO()
        w.report("lm_x", "\n".join(ONE_DOC + [stats("TP0", 9, 9, 0, 2000, c_us=250)]), out, c_us=300)
        self.assertIn("300 us/token", out.getvalue())


class State(unittest.TestCase):
    BE = 873.8

    def t(self, *ranks):
        return {f"Worker_TP{i}": {"priced": p, "declined": d, "reads": 1, "min_mbps": m, "last_mbps": m, "c_us": 300} for i, (p, d, m) in enumerate(ranks)}

    def test_the_four_states(self):
        self.assertEqual(w.arm_state(self.t((251, 211, 858), (250, 210, 860)), self.BE), "FROZEN")       # lm_s1_disk_wait
        self.assertEqual(w.arm_state(self.t((258, 1, 881), (257, 217, 871)), self.BE), "SPLIT")          # lm_c9_disk_wait
        self.assertEqual(w.arm_state(self.t((569, 8, 2416), (569, 8, 2422)), self.BE), "MEASURING")      # lm_k1l_wait
        self.assertEqual(w.arm_state(self.t((0, 0, None)), self.BE), "NO RULE")                          # an as-shipped arm

    def test_a_low_final_rate_with_few_declines_is_not_frozen(self):
        self.assertEqual(w.arm_state(self.t((100, 3, 850)), self.BE), "MEASURING")

    def test_the_report_says_never_load_for_a_frozen_arm_and_not_for_a_measuring_one(self):
        frozen = "\n".join(ONE_DOC + [stats("TP0", 559, 251, 211, 858), stats("TP1", 559, 250, 210, 860)])
        out = io.StringIO()
        self.assertEqual(w.report("lm_x", frozen, out), "FROZEN")
        self.assertIn("NEVER-LOAD arm", out.getvalue())
        self.assertIn("874 MB/s", out.getvalue())
        live = "\n".join(ONE_DOC + [stats("TP0", 8241, 569, 8, 2416)])
        out = io.StringIO()
        self.assertEqual(w.report("lm_y", live, out), "MEASURING")
        self.assertNotIn("NEVER-LOAD", out.getvalue())

    def test_one_sample_then_blind_is_frozen_too(self):                       # T107: 201 MB/s after 13 reads, 215 of 216 declined
        text = "\n".join(ONE_DOC + [stats("TP0", 13, 216, 215, 201), stats("TP1", 13, 216, 215, 200)])
        self.assertEqual(w.report("lm_g2l_gated", text, io.StringIO()), "FROZEN")


if __name__ == "__main__":
    unittest.main()
