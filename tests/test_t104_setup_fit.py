"""T104 -- the setup-cost fit: is there a per-load fixed cost large enough that a LENGTH threshold exists?

The professors asked for a token-size rule. Our answer ("tokens cancel") survives only if the one term that can bring
the hit length back -- a per-load fixed setup cost -- is negligible:

    t_load = t_setup + bytes / B            L* = t_setup / (c1 - bytes_per_token / B),  defined only when c1 > bpt/B

Three things can make this conclusion wrong without anyone noticing, and these tests pin each of them:

  1. THE FIT. An intercept is only as good as the estimator. It is pinned on synthetic series with a KNOWN intercept
     and slope, with and without noise, row-bootstrap and arm-cluster-bootstrap, and it must REFUSE a series with one
     load size (where intercept and slope are not separately identified) instead of returning a number.
  2. THE FORMULA. L* must come back UNDEFINED (None) when a load loses per token -- on Llama at the measured 684 MB/s --
     not as a negative or infinite length someone might tabulate. Checked at the boundary and against the constants.
  3. THE SOURCE. A regression on a model's own prediction recovers the model, not the device. The decision-log check
     must call a log that satisfies wait_s == (inflight + tokens*bpt)/rate PREDICTION ONLY, and must NOT say so of a log
     that carries realised times. And on TP2 one request is ONE load: bytes summed over ranks, time = the slower rank.

Plus the diagnostic the note's argument rests on: a FIXED cost shows at every quantile of the two-level line, while a
size-independent WAIT shows only in the upper tail. Pinned on synthetic data with each property built in.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t104_setup_fit as T  # noqa: E402

TOOL = os.path.join(REPO, "tools", "t104_setup_fit.py")
BANKED = os.path.join(REPO, "results", "sim", "t104_setup_cost.json")


def _retrieved_line(proc, pid, sec, rid, tokens, gib, cost_ms):
    """One line exactly as LMCache 0.5.4 prints it into our serve logs, ANSI colour codes included."""
    return ("(%s pid=%d) \x1b[32;20m[2026-09-11 02:%02d:%02d,%03d] LMCache INFO:\x1b[0m [req_id=%s] Retrieved %d out of %d "
            "required tokens (from %d total tokens). size: %.4f gb, cost %.4f ms, throughput: 1.0000 GB/s; "
            "\x1b[3m(cache_engine.py:958:lmcache.v1.cache_engine)\x1b[0m\n"
            % (proc, pid, (sec // 60) % 60, sec % 60, 0, rid, tokens, tokens, tokens, gib, cost_ms))


def _reqid_line(rid, hit, need):
    return ("(EngineCore pid=1) \x1b[32;20m[2026-09-11 02:00:00,000] LMCache INFO:\x1b[0m Reqid: %s, Total tokens 6772, "
            "Inference Engine computed tokens: 0, LMCache hit tokens: %d, need to load: %d "
            "\x1b[3m(vllm_v1_adapter.py:1473:lmcache.integration.vllm.vllm_v1_adapter)\x1b[0m\n" % (rid, hit, need))


def _write_arm(repo, arm, model, tp, n, setup_s, rate_bps, seed, disk=True, noise_s=0.0):
    """A synthetic banked arm whose loads obey t = setup + bytes/rate (+ noise), sizes 3328 and 6656 tokens."""
    rng = np.random.default_rng(seed)
    bpt = T.MODELS[model]["bytes_per_token"]
    path = os.path.join(repo, "logs", "serve_lmcache_%s.log" % arm)
    with open(path, "w") as fh:
        fh.write("(APIServer pid=1) INFO non-default args: {'model': '%s', 'tensor_parallel_size': %d}\n"
                 % ("/m/llama-2-7b-hf" if model == "llama" else "Qwen/Qwen2.5-7B-Instruct", tp))
        fh.write("(EngineCore pid=1) LMCache INFO: Creating LMCacheEngine with config: {'chunk_size': 256, 'local_disk': %s, 'x': 1}\n"
                 % ("'/mnt/x/'" if disk else "None"))
        for i in range(n):
            tokens = 3328 if i % 4 else 6656
            total = tokens * bpt
            t = setup_s + total / rate_bps + (abs(rng.normal(0, noise_s)) if noise_s else 0.0)
            rid = "cmpl-%s-%06d" % (arm, i)
            fh.write(_reqid_line(rid, tokens, tokens))
            procs = ["Worker_TP0", "Worker_TP1"] if tp == 2 else ["EngineCore"]
            for p in procs:
                fh.write(_retrieved_line(p, 7, i, rid, tokens, total / len(procs) / T.GIB, t * 1e3))
    return path


class TestOLS(unittest.TestCase):
    def test_recovers_a_known_intercept_and_slope_exactly(self):
        x = np.array([1e8, 2e8, 4e8, 8e8, 1.6e9])
        a, b, r2, n = T.ols(x, 0.050 + 2.0e-9 * x)
        self.assertAlmostEqual(a, 0.050, places=9)
        self.assertAlmostEqual(b, 2.0e-9, places=15)
        self.assertAlmostEqual(r2, 1.0, places=9)
        self.assertEqual(n, 5)

    def test_zero_intercept_series_gives_zero_not_a_small_positive_number(self):
        x = np.linspace(1e8, 2e9, 50)
        a, b, _, _ = T.ols(x, x / 684e6)
        self.assertAlmostEqual(a, 0.0, places=9)
        self.assertAlmostEqual(1.0 / b, 684e6, delta=1.0)

    def test_refuses_one_load_size(self):
        """All loads the same size: intercept and slope are not separately identified. A number here would be noise
        with a name on it -- this is the our-tier case (every hit ~6,770 tokens)."""
        with self.assertRaises(ValueError):
            T.ols([5.0, 5.0, 5.0, 5.0], [1.0, 1.1, 0.9, 1.0])

    def test_noisy_series_recovers_within_tolerance(self):
        rng = np.random.default_rng(1)
        x = rng.choice([3328 * 524288.0, 6656 * 524288.0], size=4000)
        y = 0.120 + x / 1.5e9 + rng.normal(0, 0.05, size=x.size)
        a, b, _, _ = T.ols(x, y)
        self.assertAlmostEqual(a, 0.120, delta=0.010)
        self.assertAlmostEqual(1.0 / b, 1.5e9, delta=0.05e9)


class TestBootstrap(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(7)
        self.x = rng.choice([1.0e9, 2.0e9, 3.0e9], size=3000)
        self.noise = rng.normal(0, 0.08, size=self.x.size)

    def test_ci_covers_a_known_intercept_and_excludes_zero(self):
        ci = T.bootstrap_ols(self.x, 0.200 + self.x / 1.0e9 + self.noise, None, n_boot=400, seed=3)
        self.assertLess(ci["a"][0], 0.200)
        self.assertGreater(ci["a"][1], 0.200)
        self.assertGreater(ci["a"][0], 0.0, "a 200 ms setup cost under 80 ms noise must be detected")
        self.assertLess(ci["b"][0], 1.0e-9)
        self.assertGreater(ci["b"][1], 1.0e-9)

    def test_ci_includes_zero_when_there_is_no_setup_cost(self):
        ci = T.bootstrap_ols(self.x, self.x / 1.0e9 + self.noise, None, n_boot=400, seed=3)
        self.assertLessEqual(ci["a"][0], 0.0)
        self.assertGreaterEqual(ci["a"][1], 0.0)

    def test_same_seed_same_interval(self):
        y = 0.1 + self.x / 1.0e9 + self.noise
        self.assertEqual(T.bootstrap_ols(self.x, y, None, 200, 11), T.bootstrap_ols(self.x, y, None, 200, 11))

    def test_arm_cluster_ci_is_wider_when_arms_differ(self):
        """Sessions share a congestion regime. When arms sit at different levels, resampling ROWS understates the
        uncertainty; resampling ARMS does not. The tool reports the union, so this ordering is what protects it."""
        rng = np.random.default_rng(5)
        xs, ys, gs = [], [], []
        for g, level in enumerate([0.0, 0.3, 0.6, 0.9, 1.2, 1.5]):
            x = rng.choice([1.0e9, 2.0e9], size=500)
            xs.append(x); ys.append(level + x / 1.0e9 + rng.normal(0, 0.05, size=500)); gs.append(np.full(500, g))
        x, y, g = np.concatenate(xs), np.concatenate(ys), np.concatenate(gs)
        row = T.bootstrap_ols(x, y, None, 400, 2)["a"]
        clu = T.bootstrap_ols(x, y, g, 400, 2)["a"]
        self.assertGreater(clu[1] - clu[0], 3 * (row[1] - row[0]))
        blk = {"ci_row": {"a": row}, "ci_arm_cluster": {"a": clu}}
        self.assertEqual(T.conservative_ci(blk), [min(row[0], clu[0]), max(row[1], clu[1])])


class TestLStar(unittest.TestCase):
    def test_formula(self):
        # t_setup + L*bpt/B = c1*L  ->  L = t_setup / (c1 - bpt/B);  50 ms, c1 200 us, load 100 us/token -> 500 tokens
        self.assertAlmostEqual(T.l_star(0.050, 200e-6, 100.0, 1e6), 500.0, places=6)

    def test_undefined_when_a_load_loses_per_token(self):
        """Llama-2 at the measured 684 MB/s: 767 us/token to load against 274 to recompute. No length wins, so there is
        no threshold -- None, never a negative or infinite 'length'."""
        m = T.MODELS["llama"]
        self.assertGreater(m["bytes_per_token"] / m["B_measured"], m["c1_s"])
        self.assertIsNone(T.l_star(0.010, m["c1_s"], m["bytes_per_token"], m["B_measured"]))
        self.assertIsNone(T.l_star(0.0, m["c1_s"], m["bytes_per_token"], m["B_measured"]))

    def test_undefined_at_the_exact_boundary_and_without_a_rate(self):
        self.assertIsNone(T.l_star(0.010, 100e-6, 100.0, 1e6))       # c1 == bpt/B
        self.assertIsNone(T.l_star(0.010, 100e-6, 100.0, 0))
        self.assertIsNone(T.l_star(0.010, 100e-6, 100.0, None))

    def test_breakeven_rate_is_where_l_star_appears(self):
        m = T.MODELS["llama"]
        be = T.breakeven_rate(m["c1_s"], m["bytes_per_token"])
        self.assertAlmostEqual(be / 1e9, 1.913, places=2)
        self.assertIsNone(T.l_star(0.010, m["c1_s"], m["bytes_per_token"], be * 0.999))
        self.assertIsNotNone(T.l_star(0.010, m["c1_s"], m["bytes_per_token"], be * 1.001))
        q = T.MODELS["qwen"]
        self.assertLess(T.breakeven_rate(q["c1_s"], q["bytes_per_token"]), q["B_measured"], "Qwen: L* is defined at the measured rate")

    def test_defined_cases_against_the_constants(self):
        m, q = T.MODELS["llama"], T.MODELS["qwen"]
        margin_nom = m["c1_s"] - m["bytes_per_token"] / m["B_nominal"]           # 274 - 149.8 us/token
        self.assertAlmostEqual(margin_nom * 1e6, 124.2, places=1)
        self.assertAlmostEqual(T.l_star(256 * margin_nom, m["c1_s"], m["bytes_per_token"], m["B_nominal"]), 256.0, places=6)
        margin_q = q["c1_s"] - q["bytes_per_token"] / q["B_measured"]            # 213 - 39.1 us/token
        self.assertAlmostEqual(T.l_star(0.001, q["c1_s"], q["bytes_per_token"], q["B_measured"]), 0.001 / margin_q, places=9)
        self.assertLess(T.l_star(0.001, q["c1_s"], q["bytes_per_token"], q["B_measured"]), 6.0)

    def test_a_negative_intercept_is_not_a_negative_length(self):
        q = T.MODELS["qwen"]
        self.assertEqual(T.l_star(-0.0076, q["c1_s"], q["bytes_per_token"], q["B_measured"]), 0.0)

    def test_share_below(self):
        self.assertEqual(T.share_below([256, 3328, 3328, 6656], 3000), 0.25)
        self.assertEqual(T.share_below([256, 3328], 256), 0.0, "strictly below: a 256-token hit is not below a 256-token L*")
        self.assertIsNone(T.share_below([256, 3328], None), "an undefined L* has no share")


class TestGrouping(unittest.TestCase):
    def _row(self, proc, rid, tokens, nbytes, cost):
        return {"proc": proc, "rid": rid, "end": 1.0, "tokens": tokens, "required": tokens, "bytes": nbytes, "cost_s": cost}

    def test_tp2_one_request_is_one_load(self):
        rows = [self._row("Worker_TP0", "a", 3328, 100.0, 0.20), self._row("Worker_TP1", "a", 3328, 100.0, 0.25),
                self._row("Worker_TP0", "b", 6656, 200.0, 0.50), self._row("Worker_TP1", "b", 6656, 200.0, 0.40)]
        loads, failed, unpaired = T.group_loads(rows)
        self.assertEqual(len(loads), 2)
        by = {l["rid"]: l for l in loads}
        self.assertEqual(by["a"]["bytes"], 200.0, "bytes are SUMMED over ranks: both halves cross the same drive")
        self.assertEqual(by["a"]["t_s"], 0.25, "time is the SLOWER rank: the request waits for both")
        self.assertEqual(by["b"]["t_s"], 0.50)
        self.assertEqual((failed, unpaired), ([], 0))

    def test_failed_retrieve_is_not_a_completed_load(self):
        rows = [self._row("Worker_TP0", "a", 0, 0.0, 0.004), self._row("Worker_TP1", "a", 0, 0.0, 0.005),
                self._row("Worker_TP0", "b", 3328, 100.0, 0.2), self._row("Worker_TP1", "b", 3328, 100.0, 0.2)]
        loads, failed, _ = T.group_loads(rows)
        self.assertEqual([l["rid"] for l in loads], ["b"])
        self.assertEqual(failed, [0.005])

    def test_unpaired_rank_line_is_dropped_and_counted(self):
        rows = [self._row("Worker_TP0", "a", 3328, 100.0, 0.2), self._row("Worker_TP1", "a", 3328, 100.0, 0.2),
                self._row("Worker_TP0", "b", 3328, 100.0, 0.2)]
        loads, _, unpaired = T.group_loads(rows)
        self.assertEqual(len(loads), 1)
        self.assertEqual(unpaired, 1)

    def test_tp1_passes_through(self):
        loads, _, _ = T.group_loads([self._row("EngineCore", "a", 3328, 50.0, 0.008)])
        self.assertEqual((loads[0]["bytes"], loads[0]["t_s"], loads[0]["n_ranks"]), (50.0, 0.008, 1))

    def test_overlap_check_sees_a_retrieve_that_starts_before_the_previous_one_ended(self):
        mk = lambda proc, end, cost: {"proc": proc, "end": end, "cost_s": cost}
        serial = [mk("Worker_TP0", 10.0, 1.0), mk("Worker_TP0", 11.5, 1.0), mk("Worker_TP1", 10.0, 1.0), mk("Worker_TP1", 11.5, 1.0)]
        self.assertEqual(T.overlap_check(serial), (2, 0))
        self.assertEqual(T.overlap_check(serial + [mk("Worker_TP0", 11.8, 1.0)]), (3, 1))      # starts 10.8 < 11.5
        # the two RANKS of one request run at the same time by design; that is not an overlap
        self.assertEqual(T.overlap_check([mk("Worker_TP0", 10.0, 1.0), mk("Worker_TP1", 10.0, 1.0)]), (0, 0))

    def test_rank_disagreement_is_recorded(self):
        rows = [self._row("Worker_TP0", "a", 3328, 100.0, 0.20), self._row("Worker_TP1", "a", 3328, 100.0, 0.25)]
        self.assertAlmostEqual(T.group_loads(rows)[0][0]["rank_rel_diff"], 0.2, places=9)
        self.assertIsNone(T.group_loads([self._row("EngineCore", "a", 3328, 50.0, 0.008)])[0][0]["rank_rel_diff"])

    def test_arm_classes(self):
        self.assertEqual(T.arm_class("lm_s1_cpuonly"), "cpuonly")
        self.assertEqual(T.arm_class("lm_s1_disk"), "disk")
        self.assertEqual(T.arm_class("lm_m1_disk_mtdsn"), "disk", "nominal MTDS never declines: it is the tier as shipped")
        self.assertEqual(T.arm_class("lm_s1_disk_wait"), "rule")
        self.assertEqual(T.arm_class("lm_m1_disk_mtdsm"), "rule")
        self.assertEqual(T.arm_class("lm_s1_rule"), "rule")
        self.assertEqual(T.arm_class("lm_s1_rule_admit"), "admit")
        self.assertEqual(T.arm_class("lm_n2_both"), "admit")


class TestParsing(unittest.TestCase):
    def test_parses_the_line_lmcache_really_prints(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            p = _write_arm(d, "lm_x_cpuonly", "qwen", 1, 5, 0.001, 20e9, seed=1, disk=False)
            out = T.parse_lmcache_log(p)
        self.assertEqual(out["model"], "qwen")
        self.assertIs(out["has_disk"], False)
        self.assertEqual(len(out["rows"]), 5)
        self.assertEqual(len(out["reqids"]), 5)
        r = out["rows"][1]
        self.assertEqual((r["proc"], r["tokens"]), ("EngineCore", 3328))
        self.assertAlmostEqual(r["bytes"], 3328 * 57344, delta=3328 * 57344 * 1e-3)      # the log keeps 4 decimals of a GiB
        self.assertAlmostEqual(r["cost_s"], 0.001 + 3328 * 57344 / 20e9, places=6)

    def test_a_stored_line_is_not_a_load(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.log")
            with open(p, "w") as fh:
                fh.write("(Worker_TP0 pid=1) [2026-09-11 02:17:23,024] LMCache INFO: [req_id=cmpl-a] Stored 2048 out of total 2048 "
                         "tokens. size: 0.5000 GB, cost 49.8876 ms, throughput: 10.0225 GB/s; offload_time: 48.6 ms\n")
            self.assertEqual(T.parse_lmcache_log(p)["rows"], [])


class TestQuantileDiagnostic(unittest.TestCase):
    """The note's argument: a fixed cost is paid by the fastest loads too, a wait is not."""

    def setUp(self):
        self.bpt = T.MODELS["llama"]["bytes_per_token"]
        self.rng = np.random.default_rng(9)

    def _loads(self, extra):
        out = []
        for tokens, n in ((3328, 4000), (6656, 4000)):
            base = tokens * self.bpt / 2.0e9
            for e in extra(n):
                out.append({"tokens": tokens, "bytes": tokens * self.bpt, "t_s": base + e})
        return out

    def test_two_level_line_is_exact(self):
        a, b = T.two_level_line(1.0, np.array([3.0, 3.0]), 2.0, np.array([5.0, 5.0]))
        self.assertEqual((a, b), (1.0, 2.0))

    def test_a_fixed_cost_shows_at_every_quantile(self):
        prof = T.quantile_profile(self._loads(lambda n: 0.050 + self.rng.uniform(0, 0.002, n)), self.bpt, 50, 1)
        self.assertEqual(len(prof), len(T.QUANTILES) + 1)
        for q in prof:
            self.assertAlmostEqual(q["t_setup_s"], 0.050, delta=0.004, msg=q["stat"])

    def test_a_wait_shows_only_in_the_tail(self):
        def wait(n):                                   # 30% of loads wait 2 s behind other traffic; size-independent
            return np.where(self.rng.random(n) < 0.30, 2.0, 0.0) + self.rng.uniform(0, 0.002, n)
        prof = {q["stat"]: q["t_setup_s"] for q in T.quantile_profile(self._loads(wait), self.bpt, 50, 1)}
        self.assertAlmostEqual(prof["q10"], 0.0, delta=0.004)
        self.assertAlmostEqual(prof["q50"], 0.0, delta=0.004)
        self.assertGreater(prof["q90"], 1.9)
        self.assertGreater(prof["mean"], 0.5, "the MEAN intercept carries the wait -- which is why it is not read as setup")


class TestWinShare(unittest.TestCase):
    def test_counts_loads_that_beat_recompute_by_length(self):
        c1 = 274e-6
        loads = [{"tokens": 256, "t_s": 0.003}, {"tokens": 3328, "t_s": 0.5}, {"tokens": 3328, "t_s": 1.5},
                 {"tokens": 6656, "t_s": 1.0}, {"tokens": 6656, "t_s": 1.0}]
        rows = {r["hit_length_tokens"]: r for r in T.win_share_by_length(loads, c1)}
        self.assertEqual(rows["< 3328 (short)"]["share_beat_recompute"], 1.0)
        self.assertEqual(rows["3328 (one document)"]["share_beat_recompute"], 0.5)      # 0.912 s to recompute
        self.assertEqual(rows["6656 (two documents)"]["n_beat_recompute"], 2)           # 1.824 s to recompute

    def test_wilson(self):
        lo, hi = T.wilson(50, 100)
        self.assertAlmostEqual(lo, 0.404, places=3)
        self.assertAlmostEqual(hi, 0.596, places=3)
        self.assertEqual(T.wilson(0, 0), None)
        self.assertAlmostEqual(T.wilson(10, 10)[1], 1.0, places=12)


class TestDecisionLogIsPredictionOnly(unittest.TestCase):
    def _write(self, path, realised_noise):
        rng = np.random.default_rng(4)
        bpt = T.MODELS["llama"]["bytes_per_token"]
        with open(path, "w") as fh:
            fh.write(json.dumps({"t": 1.0, "req_id": "cmpl-rlkv000034-0-x", "tokens": 6775, "inflight": 0, "rate": 0,
                                 "wait_s": 0.0, "rec_s": 0.0, "defer": False}) + "\n")
            for i in range(200):
                tokens, inflight, rate = int(rng.integers(6759, 6800)), int(rng.integers(0, 8e9)), int(rng.integers(5e8, 1e9))
                w = (inflight + tokens * bpt) / rate + (rng.normal(0.4, 0.2) if realised_noise else 0.0)
                fh.write(json.dumps({"t": 2.0 + i, "req_id": "cmpl-rlkv%06d-0-x" % i, "tokens": tokens, "inflight": inflight,
                                     "rate": rate, "wait_s": round(w, 4), "rec_s": 1.8, "defer": bool(i % 2)}) + "\n")

    def test_a_log_of_the_models_own_prediction_is_called_that(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "wait_decisions_x.jsonl")
            self._write(p, realised_noise=False)
            r = T.check_decision_log(p)
        self.assertTrue(r["is_prediction_only"])
        self.assertEqual(r["model_by_identity"], "llama")
        self.assertLessEqual(r["identity_max_abs_residual_s"], 5.1e-5)          # 4-decimal rounding and nothing else
        self.assertEqual((r["n_rows"], r["n_priced"], r["n_fetched"]), (201, 200, 101))
        self.assertTrue(r["ids_joinable_rlkv"])

    def test_a_log_with_realised_times_is_not(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "wait_decisions_x.jsonl")
            self._write(p, realised_noise=True)
            self.assertFalse(T.check_decision_log(p)["is_prediction_only"])


class TestEndToEnd(unittest.TestCase):
    """A synthetic repo with a KNOWN setup cost and rate per model. The arm names are real banked names, so the tool's
    own registry decides what is fitted; nothing here reaches into its internals."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = cls.tmp.name
        os.makedirs(os.path.join(d, "logs"))
        # Llama TP2: 40 ms setup at 1.2 GB/s, two banked disk arms of 600 loads -> 1,200 loads
        _write_arm(d, "lm_s1_disk", "llama", 2, 600, 0.040, 1.2e9, seed=1, noise_s=0.004)
        _write_arm(d, "lm_l7_disk", "llama", 2, 600, 0.040, 1.2e9, seed=2, noise_s=0.004)
        # Qwen TP1: 0.5 ms setup at 20 GB/s, one cpu-only arm of 1,100 loads
        _write_arm(d, "lm_q1_cpuonly", "qwen", 1, 1100, 0.0005, 20e9, seed=3, disk=False, noise_s=0.0001)
        # an arm that is NOT banked must never reach a headline fit
        _write_arm(d, "lm_zz_disk", "llama", 2, 500, 5.0, 1.2e9, seed=4)
        cls.out = T.run(d, n_boot=200, seed=104)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_recovers_the_setup_cost_and_rate(self):
        A = self.out["lmcache"]["llama"]["fits"]["A_all_banked"]
        self.assertEqual(A["n"], 1200)
        self.assertAlmostEqual(A["fit"]["t_setup_s"], 0.040 + 0.0032, delta=0.003)      # + E|N(0, 4 ms)| = 3.2 ms
        self.assertAlmostEqual(A["fit"]["implied_rate_Bps"], 1.2e9, delta=0.03e9)
        self.assertTrue(A["ci_excludes_zero_positive"])
        B = self.out["lmcache"]["qwen"]["fits"]["B_cpuonly_banked"]
        self.assertEqual(B["n"], 1100)
        self.assertAlmostEqual(B["fit"]["t_setup_s"], 0.0005 + 0.00008, delta=0.0002)
        self.assertAlmostEqual(B["fit"]["implied_rate_Bps"], 20e9, delta=1e9)

    def test_an_unbanked_arm_is_kept_out_of_every_headline(self):
        r = self.out["lmcache"]["llama"]
        self.assertNotIn("lm_zz_disk", r["fits"]["A_all_banked"]["arms"])
        self.assertIn("lm_zz_disk", r["fits"]["S_every_arm_with_a_retrieved_line"]["arms"])
        self.assertFalse(r["per_arm"]["lm_zz_disk"]["banked"])
        self.assertEqual(r["n_completed_loads_banked"], 1200)

    def test_l_star_is_undefined_below_the_breakeven_rate_and_defined_above(self):
        L = self.out["lmcache"]["llama"]["fits"]["A_all_banked"]["L_star"]
        self.assertFalse(L["measured"]["defined"])                   # 684 MB/s < 1.91 GB/s
        self.assertFalse(L["fitted"]["defined"])                     # 1.2 GB/s  < 1.91 GB/s
        self.assertIsNone(L["measured"]["share_of_completed_loads_below"])
        self.assertIn("EVERY length", L["measured"]["meaning_when_undefined"])
        self.assertTrue(L["nominal"]["defined"])
        m = T.MODELS["llama"]
        want = (0.040 + 0.0032) / (m["c1_s"] - m["bytes_per_token"] / m["B_nominal"])     # ~348 tokens
        self.assertAlmostEqual(L["nominal"]["L_star_tokens"], want, delta=30)
        self.assertEqual(L["nominal"]["share_of_completed_loads_below"], 0.0, "every synthetic load is 3328 or 6656 tokens")

    def test_the_registered_condition_needs_a_thousand_loads_on_both_models(self):
        self.assertEqual(self.out["verdict"]["registered_condition_met"], "PASSES")
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            _write_arm(d, "lm_s1_disk", "llama", 2, 1200, 0.040, 1.2e9, seed=1)
            _write_arm(d, "lm_q1_cpuonly", "qwen", 1, 300, 0.0005, 20e9, seed=3, disk=False)      # 300 < 1,000
            self.assertEqual(T.run(d, n_boot=50)["verdict"]["registered_condition_met"], "FAILS")

    def test_our_tier_is_never_called_recoverable(self):
        self.assertFalse(self.out["verdict"]["our_tier_per_load_timings_recoverable"])

    def test_cli_writes_the_json_where_it_is_told(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "sub", "t104.json")
            r = subprocess.run([sys.executable, "-B", TOOL, "--repo", self.tmp.name, "--out", out, "--boot", "50"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            self.assertIn("REGISTERED CONDITION: PASSES", r.stdout)
            with open(out) as fh:
                self.assertEqual(json.load(fh)["task"], "T104")


@unittest.skipUnless(os.path.exists(BANKED), "results/sim/t104_setup_cost.json not banked yet")
class TestBankedResult(unittest.TestCase):
    """The note quotes these. If a re-run moves one, the note must move with it."""

    @classmethod
    def setUpClass(cls):
        with open(BANKED) as fh:
            cls.j = json.load(fh)

    def test_registered_condition_and_counts(self):
        v = self.j["verdict"]
        self.assertEqual(v["registered_condition_met"], "PASSES")
        for m in ("llama", "qwen"):
            self.assertGreaterEqual(self.j["lmcache"][m]["n_completed_loads_banked"], 1000)
        self.assertFalse(v["our_tier_per_load_timings_recoverable"])
        self.assertTrue(v["our_tier_decision_logs_are_prediction_only"])

    def test_llama_has_no_threshold_at_the_measured_rate(self):
        pm = self.j["verdict"]["per_model"]["llama"]
        self.assertFalse(pm["L_star_at_measured_rate_defined"])
        self.assertIsNone(pm["L_star_at_measured_rate_tokens"])

    def test_the_clean_path_setup_cost_cannot_reach_a_served_hit(self):
        for m in ("llama", "qwen"):
            pm = self.j["verdict"]["per_model"][m]
            self.assertLess(pm["t_setup_clean_ci"][1], 0.005, "%s: clean-path setup cost above 5 ms -- re-read the note" % m)
            self.assertLess(pm["clean_largest_L_star_tokens_any_defined_rate_ci_upper"], T.CHUNK_TOKENS)
            self.assertFalse(pm["length_threshold_from_a_fixed_setup_cost_reaches_a_served_hit"])

    def test_no_banked_fit_uses_an_unbanked_or_void_arm(self):
        for m in ("llama", "qwen"):
            for name, blk in self.j["lmcache"][m]["fits"].items():
                if name.startswith("S_"):
                    continue
                for arm in blk["arms"]:
                    self.assertIn(arm, T.BANKED_ARMS, "%s in %s" % (arm, name))
                    self.assertFalse(arm.startswith("lm_w8_") or arm in ("lm_c9_disk", "lm_c10_disk"))


if __name__ == "__main__":
    unittest.main()
