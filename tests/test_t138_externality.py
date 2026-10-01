"""T138 (2026-10-01): tools/t138_externality.py -- what one load costs the other requests, read from the coin arms.

Pinned, and why (the estimator is tested on a synthetic engine BEFORE any banked arm is read -- the registration says so):
  * neighbours come from the SCHEDULE's in-flight level per index, never from measured times (arrival and finish times depend
    on the coin, so a neighbourhood built from them would be chosen by the outcome);
  * on an engine where each loading neighbour adds a known delay, the within-stratum slope recovers it -- even when TTFT also
    depends on the request's own side and on how MANY neighbours had a hit (both are in the strata);
  * with no spillover the estimate is indistinguishable from the re-randomisation null, and the interval covers zero; the
    interval is the null's width because a moving-block bootstrap undercovered here (86 %), so that one is secondary;
  * an arm with no neighbours, or one whose neighbours all loaded, is INVALID, not a number;
  * the registered reading needs the interval clear of zero with one sign in BOTH sessions.
"""
import contextlib
import io
import os
import random
import sys
import unittest

os.environ.setdefault("OMP_NUM_THREADS", "4"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")   # a shared box
import numpy as np  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tests"))
import t138_externality as X  # noqa: E402


def synth(n=1500, c=8, gamma=60.0, seed=1, own_effect=300.0, m_effect=200.0, p_heads=0.5):
    rng = random.Random(seed)
    hit = [rng.random() < 0.6 for _ in range(n)]
    own = [("load" if rng.random() < p_heads else "rec") if h else None for h in hit]
    group = [("1doc" if rng.random() < 0.7 else "2doc") if h else None for h in hit]
    workers = [c] * n
    y = []
    for i in range(n):
        nb = [j for j in range(max(0, i - (c - 1)), min(n - 1, i + (c - 1)) + 1) if j != i and hit[j]]
        x = sum(own[j] == "load" for j in nb)
        y.append(1000.0 + (own_effect if own[i] == "load" else 0.0) + m_effect * len(nb) + gamma * x + rng.gauss(0, 100))
    return n, y, own, group, workers


class TheNeighbourhood(unittest.TestCase):
    def test_it_is_the_schedules_window_and_only_hits_count(self):
        n, y, own, group, w = synth(n=300, c=8)
        idx, yy, nb = X.build_units(n, y, own, group, w)
        i = 150
        hits = [j for j in range(i - 7, i + 8) if j != i and own[j] is not None]
        self.assertEqual(sorted(np.nonzero(nb[i])[0].tolist()), hits)
        _, _, ahead = X.build_units(n, y, own, group, w, ahead_only=True)
        self.assertEqual(sorted(np.nonzero(ahead[i])[0].tolist()), [j for j in hits if j < i])
        _, _, half = X.build_units(n, y, own, group, w, half=True)
        self.assertEqual(sorted(np.nonzero(half[i])[0].tolist()), [j for j in hits if abs(j - i) <= 4])

    def test_a_request_served_alone_has_no_neighbours(self):
        n, y, own, group, _ = synth(n=300)
        _, _, nb = X.build_units(n, y, own, group, [1] * n)
        self.assertEqual(nb.sum(), 0)

    def test_the_real_schedules_levels(self):
        a, b = X.sched_workers("stoch_a", 200), X.sched_workers("stoch_a_w32", 200)
        self.assertEqual((a[0], a[19], a[20], a[111], a[112]), (1, 1, 8, 8, 4))
        self.assertEqual((b[0], b[20], b[112]), (4, 32, 16))


class TheEstimator(unittest.TestCase):
    def test_it_recovers_a_known_spillover_despite_own_side_and_neighbour_count_effects(self):
        e = X.estimate(*synth(gamma=60.0, seed=1))
        self.assertAlmostEqual(e["beta"], 60.0, delta=8.0)
        self.assertLess(e["p"], 0.01)
        self.assertGreater(e["lo"], 0); self.assertLess(e["lo"], 60.0); self.assertGreater(e["hi"], 60.0)
        self.assertEqual(X.valid(e), [])

    def test_a_negative_spillover_is_recovered_with_its_sign(self):
        e = X.estimate(*synth(gamma=-45.0, seed=2))
        self.assertAlmostEqual(e["beta"], -45.0, delta=8.0)
        self.assertLess(e["hi"], 0)

    def test_no_spillover_looks_like_the_null(self):
        e = X.estimate(*synth(gamma=0.0, seed=3))
        self.assertLess(abs(e["beta"]), 3 * e["null_sd"])
        self.assertGreater(e["p"], 0.05)
        self.assertLess(e["lo"], 0); self.assertGreater(e["hi"], 0)

    def test_the_registered_interval_has_the_right_size_when_nothing_spills(self):
        """Over 24 no-spillover engines the registered interval may exclude zero in a few (nominal 5 %), not in many."""
        wrong = 0
        for s in range(200, 224):
            e = X.estimate(*synth(gamma=0.0, seed=s, n=600))
            wrong += not (e["lo"] <= 0 <= e["hi"])
            self.assertAlmostEqual(e["hi"] - e["beta"], 1.96 * e["null_sd"], places=6)
        self.assertLessEqual(wrong, 4)

    def test_the_null_sd_is_the_scale_of_the_estimates_own_error(self):
        betas = [X.estimate(*synth(gamma=0.0, seed=s, n=800))["beta"] for s in range(10, 22)]
        sd = X.estimate(*synth(gamma=0.0, seed=10, n=800))["null_sd"]
        self.assertLess(np.std(betas), 2.5 * sd); self.assertGreater(np.std(betas), 0.4 * sd)

    def test_no_neighbours_or_one_sided_neighbours_are_invalid(self):
        n, y, own, group, _ = synth(n=600)
        e = X.estimate(n, y, own, group, [1] * n)
        self.assertTrue(any("neighbour with a hit" in b for b in X.valid(e)), X.valid(e))
        e = X.estimate(*synth(n=600, p_heads=1.0))
        self.assertTrue(any("load share is 1.00" in b for b in X.valid(e)), X.valid(e))


class TheReading(unittest.TestCase):
    def test_measurable_needs_both_sessions_clear_of_zero_with_one_sign(self):
        cell = lambda lo, hi: {"beta": (lo + hi) / 2, "lo": lo, "hi": hi, "p": 0.01, "null_sd": 1.0, "arms": 4}
        k = (4, "s8")
        self.assertEqual(X.measurable([{k: cell(10, 50)}, {k: cell(5, 40)}]), [(k, 1)])
        self.assertEqual(X.measurable([{k: cell(10, 50)}, {k: cell(-5, 40)}]), [])
        self.assertEqual(X.measurable([{k: cell(10, 50)}, {k: cell(-40, -5)}]), [])
        self.assertEqual(X.measurable([{k: cell(-50, -10)}, {k: cell(-40, -5)}]), [(k, -1)])
        self.assertEqual(X.measurable([{k: cell(10, 50)}]), [(k, 1)], "one table: the caller says PENDING")

    def test_it_reads_coin_arms_end_to_end_and_one_session_is_pending(self):
        import test_t136_analysis as T
        root = T.make_root()
        T.session(root, "lm_e1", {4: 0.34, 8: 0.45}, {"s8": 250.0, "s32": 900.0})      # an engine with NO spillover
        out = []
        table = X.report("lm_e1", "llama", root, out=out.append)
        self.assertEqual(set(table), {(4, "s8"), (8, "s8"), (4, "s32"), (8, "s32")}, "\n".join(out)[:1500])
        for c in table.values():
            self.assertLess(abs(c["beta"]), 4 * c["null_sd"] + 1e-9)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            X.main(["lm_e1", "--phase", "llama", "--root", root])
        text = buf.getvalue()
        self.assertIn("READING: PENDING", text)
        self.assertLess(text.index("(T138) WHAT ONE LOAD COSTS THE OTHERS"), text.index("STATE B="), "the registration prints first")


if __name__ == "__main__":
    unittest.main()
