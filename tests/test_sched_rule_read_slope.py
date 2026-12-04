"""T205 (10-29) -- the held disk rate from the fit's slope. The probe check (results/notes/probe_check_2026-10-29.md): on the Llama-2 trace
the probe's one-chunk reads (~210 ms, mostly fixed cost) sat beside the whole loads in T195's window, the fit settled on t0 = 189-199 ms,
and every read's rate taken net of it pushed the held rate to 7.5-9.3 GB/s a rank -- twice the loads, paid by the requests behind
them. With RLKV_SCHED_READ_SLOPE=1 the published rate is 1 / slope of the fitted line while the fit holds and each read's own rate while it
is rejected; RLKV_SCHED_READ_AFFINE_N sets the window; every read is logged as RLKV-READ. Off by default (every arm before T205 unchanged)."""
import contextlib
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
import rlkv_sched_rule as S  # noqa: E402

MB = 1e6


def trace_reads(n_loads=30, seed=1, t0=0.06, rate=2.0e9):
    """T201's Llama-2 trace, one rank, as the probe check read it: whole loads of 2-8 chunks (64 MB a rank) on the drive's line, t0 +
    bytes / rate; a one-chunk probe (64 MB) after every other load at 195-215 ms -- mostly overhead that is not on that line."""
    rnd = random.Random(seed)
    out = []
    for i in range(n_loads):
        b = rnd.choice((2, 3, 4, 6, 8)) * 64 * MB
        out.append(("all", b, t0 + b / rate + rnd.gauss(0, 0.01)))
        if i % 2 == 1:
            out.append(("probe", 64 * MB, rnd.uniform(0.195, 0.215)))
    return out


class WorkerState(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (S.READ_AFFINE, S.READ_SLOPE, S.DIR, S.KEY, dict(S._rates), dict(S._rates_ts), dict(S._rates_last), dict(S._t0),
                      dict(S._slope), list(S._s_reads), dict(S._lookups), dict(S.stats))
        self._reset()

    def _reset(self):
        """The worker's read state at an arm's start (the saved state is restored by tearDown, whatever a test did in between)."""
        S.READ_AFFINE, S.READ_SLOPE, S.DIR, S.KEY = True, True, self.tmp.name, "t205test"
        S._rates.update({"C": None, "S": None, "bytes_per_chunk": None}); S._t0["S"] = 0.0; S._slope["S"] = None; S._s_reads.clear()
        S.stats.update({"sched_read_slope_held": 0, "sched_read_slope_mbps": 0, "sched_read_slope_drops": 0, "sched_read_fits": 0, "sched_read_fit_rejects": 0})

    def tearDown(self):
        S.READ_AFFINE, S.READ_SLOPE, S.DIR, S.KEY, rates, ts, last, t0, slope, reads, look, stats = self.saved
        S._rates.clear(); S._rates.update(rates); S._rates_ts.clear(); S._rates_ts.update(ts); S._rates_last.clear(); S._rates_last.update(last)
        S._t0.clear(); S._t0.update(t0); S._slope.clear(); S._slope.update(slope); S._s_reads.clear(); S._s_reads.extend(reads)
        S._lookups.clear(); S._lookups.update(look); S.stats.clear(); S.stats.update(stats)
        self.tmp.cleanup()

    def _feed(self, reads):
        with contextlib.redirect_stdout(io.StringIO()):
            for _, b, dt in reads:
                S._note_rate("S", b, dt, int(b // (64 * MB)))


class TheSlope(WorkerState):
    def test_off_by_default(self):
        self.assertFalse(self.saved[1]); self.assertEqual(S.AFFINE_N, 64)

    def test_the_probes_inflate_t195s_rate_but_not_the_slope(self):
        """T201's mechanism in miniature. T195's fit through the probes lands t0 near their own time and every whole load's rate net of
        it runs to several GB/s (the held rate 2x the drive's). The slope fitted over whole loads alone stays at the drive's rate, and
        that is what the worker publishes."""
        S.READ_SLOPE = False
        self._feed(trace_reads())
        self.assertGreater(S._t0["S"], 0.12); self.assertGreater(S.held_rate("S"), 1.8 * 2.0e9)      # T195: t0 ~140 ms, the rate ~4 GB/s
        self._reset()                                                                                # (not setUp(): that would re-save the state)
        self._feed(trace_reads())
        self.assertIsNotNone(S._slope["S"]); self.assertGreater(S.stats["sched_read_fits"], 0)
        self.assertAlmostEqual(S._t0["S"], 0.06, delta=0.02)                                         # the whole loads' own fixed cost
        self.assertAlmostEqual(S.held_rate("S") / 2.0e9, 1.0, delta=0.1)                            # the published rate: the drive's
        self.assertEqual(len([b for b, _ in S._s_reads if b < 2 * 64 * MB]), 0)                      # no probe in the window
        self.assertGreater(S.stats["sched_read_slope_held"], 0); self.assertEqual(S.stats["sched_read_slope_mbps"], int(S._slope["S"] / 1e6))
        self.assertEqual(S.stats["sched_r_s_mbps"], int(S.held_rate("S") / 1e6)); self.assertEqual(S.stats["sched_read_slope_drops"], 0)

    def test_slope_off_leaves_t195s_rate(self):
        S.READ_SLOPE = False
        self._feed(trace_reads())
        self.assertIsNone(S._slope["S"]); self.assertEqual(S.held_rate("S"), S._rates["S"])
        self.assertEqual(S.stats["sched_read_slope_held"], 0)

    def test_another_job_writing_drops_the_slope_at_its_first_slow_read(self):
        """T195's shared drive: the writer starts and the rule, recomputing, adds no whole load -- the window would keep the quiet
        drive's line. The first read far over that line's prediction (a probe at 1.7 s) drops the slope and empties the window; the per-read
        average governs, and says the drive is slow. Quiet again, the slope returns only after AFFINE_MIN_N fresh whole loads fit."""
        self._feed(trace_reads())
        held = S.held_rate("S"); self.assertIsNotNone(S._slope["S"])
        self._feed([("probe", 64 * MB, 1.7)])
        self.assertIsNone(S._slope["S"]); self.assertEqual(len(S._s_reads), 0); self.assertEqual(S.stats["sched_read_slope_drops"], 1)
        self.assertEqual(S.held_rate("S"), S._rates["S"]); self.assertLess(S.held_rate("S"), 0.9 * held)
        self._feed([("probe", 64 * MB, 1.7)] * 10)
        self.assertLess(S.held_rate("S"), 0.5e9); self.assertIsNone(S._slope["S"])                  # slow (the average decays 0.9x a read), and no line to hold
        self._feed([x for x in trace_reads(n_loads=S.AFFINE_MIN_N - 1, seed=2) if x[0] == "all"])   # eleven quiet whole loads: not yet
        self.assertIsNone(S._slope["S"])
        self._feed([x for x in trace_reads(n_loads=6, seed=3) if x[0] == "all"])
        self.assertIsNotNone(S._slope["S"]); self.assertAlmostEqual(S.held_rate("S") / 2.0e9, 1.0, delta=0.15)

    def test_a_rejected_fit_hands_the_rate_back_to_each_read(self):
        """A window that is no line (T195's test: the saturated drive's reads, 128 MB at 1.7 s and 203 MB at 4.7 s, fit a negative t0) is
        rejected -- the slope goes (the first slow read already dropped it) and the published rate is the per-read average."""
        self._feed(trace_reads())
        self.assertIsNotNone(S._slope["S"])
        self._feed([("all", 128 * MB, 1.70)] * 12 + [("all", 203 * MB, 4.71)] * 12)
        self.assertIsNone(S._slope["S"]); self.assertEqual(S.held_rate("S"), S._rates["S"]); self.assertLess(S.held_rate("S"), 0.2e9)

    def test_the_published_rate_is_the_held_one(self):
        self._feed(trace_reads())
        S._lookups.clear(); S._lookups["req-1"] = [6656, 0, 26, 0.0]
        S.publish("0")
        rec = json.load(open(S._path("0")))
        self.assertAlmostEqual(rec["r_s_bps"], S.held_rate("S")); self.assertNotAlmostEqual(rec["r_s_bps"], S._rates["S"])
        self.assertAlmostEqual(S.read_split("req-1")[3]["r_s_bps"], S._slope["S"])

    def test_every_read_is_logged(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            S._note_rate("S", 128 * MB, 0.210, 2); S._note_rate("C", 64 * MB, 0.005, 1)
        lines = [l for l in buf.getvalue().splitlines() if l.startswith("RLKV-READ ")]
        self.assertEqual(len(lines), 2)
        self.assertRegex(lines[0], r"^RLKV-READ tier=S bytes=128000000 ms=210 keys=2 r_mbps=\d+ t0_ms=\d+ held_mbps=\d+$")
        self.assertRegex(lines[1], r"^RLKV-READ tier=C bytes=64000000 ms=5 keys=1 r_mbps=12800 t0_ms=0 held_mbps=12800$")


class TheWiring(unittest.TestCase):
    def test_the_variables_the_banner_the_stats_and_the_stamp(self):
        src = open(os.path.join(HOOK, "rlkv_sched_rule.py")).read()
        self.assertIn('READ_SLOPE = os.environ.get("RLKV_SCHED_READ_SLOPE", "0") == "1"', src)
        self.assertIn('AFFINE_N = int(os.environ.get("RLKV_SCHED_READ_AFFINE_N", "64"))', src)
        self.assertIn("RLKV: SCHED READ RATE FROM THE FIT'S SLOPE n=%d", src); self.assertIn("if wrapped and READ_AFFINE and READ_SLOPE:", src)
        self.assertEqual((S.SLOPE_MIN_KEYS, S.SLOPE_DROP), (2, 3.0))
        self.assertIn('"r_s_bps": held_rate("S")', src)
        for k in ("sched_read_slope_held", "sched_read_slope_mbps", "sched_read_slope_drops"):
            self.assertIn(k, S.stats)
        prov = open(os.path.join(REPO, "tools", "run", "provenance.py")).read()
        self.assertIn('"RLKV_SCHED_READ_SLOPE"', prov); self.assertIn('"RLKV_SCHED_READ_AFFINE_N"', prov)

    def test_the_variables_are_read_and_the_banner_needs_both(self):
        code = "import rlkv_sched_rule as S; print('SLOPE', S.READ_SLOPE, S.AFFINE_N)"
        base = dict(os.environ, PYTHONPATH=HOOK, RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t205test")
        on = subprocess.run([sys.executable, "-c", code], env=dict(base, RLKV_SCHED_READ_SLOPE="1", RLKV_SCHED_READ_AFFINE_N="24"),
                            capture_output=True, text=True, timeout=120)
        off = subprocess.run([sys.executable, "-c", code], env=base, capture_output=True, text=True, timeout=120)
        self.assertEqual(on.returncode, 0, on.stderr[-400:]); self.assertEqual(off.returncode, 0, off.stderr[-400:])
        self.assertIn("SLOPE True 24", on.stdout); self.assertIn("SLOPE False 64", off.stdout)
        py = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
        if not os.path.exists(py):
            self.skipTest("no .venv_lmcache on this tree")
        env = dict(os.environ, PYTHONPATH=HOOK, RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t205test", RLKV_SCHED_READ_AFFINE="1")
        both = subprocess.run([py, "-c", "pass"], env=dict(env, RLKV_SCHED_READ_SLOPE="1", RLKV_SCHED_READ_AFFINE_N="24"), capture_output=True, text=True, timeout=120)
        affine_only = subprocess.run([py, "-c", "pass"], env=env, capture_output=True, text=True, timeout=120)
        slope_only = subprocess.run([py, "-c", "pass"], env=dict(env, RLKV_SCHED_READ_AFFINE="0", RLKV_SCHED_READ_SLOPE="1"), capture_output=True, text=True, timeout=120)
        self.assertIn("SCHED READ RATE FROM THE FIT'S SLOPE n=24", both.stdout + both.stderr)
        self.assertNotIn("FIT'S SLOPE", affine_only.stdout + affine_only.stderr); self.assertNotIn("FIT'S SLOPE", slope_only.stdout + slope_only.stderr)


if __name__ == "__main__":
    unittest.main()
