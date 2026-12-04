"""T195 (10-25) -- a disk read priced as a fixed cost plus its bytes. In T178 (Llama-3, another job writing to the SSD) a 16 MB one-chunk
probe took 72 ms where a whole hit's 203 MB took 139 ms: every read pays ~60 ms before its bytes move, so bytes / time made a probe read
~8x slower than the drive. After the writer stopped only probes measured the drive, the held rate stayed at 250-305 MB/s, and the rule
recomputed the whole quiet phase (7.1-8.0 s a request) while LMCache as shipped loaded at 4.1-4.3 s. With RLKV_SCHED_READ_AFFINE=1 the
worker fits time = t0 + bytes / R over its recent disk reads, takes each read's rate net of t0 and publishes t0; the scheduler adds t0 to
an SSD load's price. Off by default (every arm before T195 unchanged)."""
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


def quiet_whole_loads(n=42, seed=0, t0=0.060, rate=3.0e9, noise=0.012):
    """T178's quiet-phase whole loads, one rank: 203-406 MB at t0 + bytes / rate, with noise."""
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        b = rnd.uniform(203, 406) * MB
        out.append((b, t0 + b / rate + rnd.gauss(0, noise)))
    return out


class TheFit(unittest.TestCase):
    def test_off_by_default(self):
        self.assertFalse(S.READ_AFFINE); self.assertEqual(S.READ_T0_MAX, 0.2)

    def test_t178s_quiet_whole_loads_give_its_fixed_cost(self):
        t0, r = S.affine_fit(quiet_whole_loads())
        self.assertAlmostEqual(t0, 0.060, delta=0.025)                  # the offline fit read 59 / 63 ms on the two sessions
        self.assertGreater(r, 1.5e9)

    def test_a_probe_is_read_at_the_drives_rate_once_the_fixed_cost_is_off(self):
        raw = S.read_rate(16 * MB, 0.072, 0.0)                            # T178's quiet-phase probe as every arm before T195 read it
        fixed = S.read_rate(16 * MB, 0.072, 0.060)
        self.assertLess(raw, 0.25e9); self.assertGreater(fixed, 1.0e9)    # 0.22 GB/s -> 1.3 GB/s
        self.assertAlmostEqual(S.read_rate(16 * MB, 1.7, 0.060), 16 * MB / 1.64)   # under the writer the fixed cost barely matters
        self.assertAlmostEqual(S.read_rate(16 * MB, 0.010, 0.060) / (16 * MB / 0.001), 1.0, places=6)  # the fixed cost capped at 90 % of the read

    def test_windows_that_cannot_be_fitted_are_rejected(self):
        self.assertIsNone(S.affine_fit(quiet_whole_loads(n=8)))                                    # too few
        self.assertIsNone(S.affine_fit([(16 * MB, 1.7 + 0.01 * i) for i in range(20)]))            # one size: the writer's probes
        mixed = [(16 * MB, 1.70)] * 10 + [(203 * MB, 4.71)] * 10                                    # a saturated drive: t0 1.44 s
        self.assertIsNone(S.affine_fit(mixed))
        self.assertIsNotNone(S.affine_fit(mixed, t0_max=2.0))                                       # ... rejected by the bound only
        falling = [(16 * MB, 1.7)] * 10 + [(203 * MB, 0.14)] * 10                                   # writer probes, then quiet loads
        self.assertIsNone(S.affine_fit(falling))                                                    # a falling slope


class TheWorkerSide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (S.READ_AFFINE, S.DIR, S.KEY, dict(S._rates), dict(S._rates_ts), dict(S._rates_last), dict(S._t0), list(S._s_reads), dict(S._lookups))
        S.READ_AFFINE, S.DIR, S.KEY = True, self.tmp.name, "t195test"
        S._rates.update({"C": None, "S": None, "bytes_per_chunk": None}); S._t0["S"] = 0.0; S._s_reads.clear()

    def tearDown(self):
        S.READ_AFFINE, S.DIR, S.KEY, rates, ts, last, t0, reads, look = self.saved
        S._rates.clear(); S._rates.update(rates); S._rates_ts.clear(); S._rates_ts.update(ts); S._rates_last.clear(); S._rates_last.update(last)
        S._t0.clear(); S._t0.update(t0); S._s_reads.clear(); S._s_reads.extend(reads); S._lookups.clear(); S._lookups.update(look)
        self.tmp.cleanup()

    def test_t178s_quiet_phase_after_the_writer_recovers(self):
        """The quiet phase's whole loads fit t0; the writer's probes leave it held (rejected fits); the next quiet probe reads fast."""
        for b, dt in quiet_whole_loads():
            S._note_rate("S", b, dt, 13)
        t0 = S._t0["S"]
        self.assertAlmostEqual(t0, 0.060, delta=0.025)
        for _ in range(20):
            S._note_rate("S", 16 * MB, 1.7, 1)                           # the writer: slow one-chunk probes
        self.assertAlmostEqual(S._t0["S"], t0, delta=0.03)               # held, not refitted to the saturated drive
        self.assertLess(S._rates["S"], 0.5e9)                            # the drive is slow and the rate says so
        for _ in range(10):
            S._note_rate("S", 16 * MB, 0.072, 1)                         # the writer stopped: quiet probes
        raw = 16 * MB / 0.072                                            # 0.22 GB/s: what every arm before T195 read from such a probe
        self.assertGreater(S._rates_last["S"], 2 * raw)                  # each probe now reads well above the raw rate ...
        self.assertGreater(S._rates["S"], 1.2 * raw)                     # ... and the held rate climbs past what raw probes could reach

    def test_off_reads_bytes_over_time(self):
        S.READ_AFFINE = False
        S._note_rate("S", 16 * MB, 0.072, 1)
        self.assertAlmostEqual(S._rates["S"], 16 * MB / 0.072); self.assertEqual(len(S._s_reads), 0)

    def test_t0_is_published_and_read_back(self):
        for b, dt in quiet_whole_loads():
            S._note_rate("S", b, dt, 13)
        S._lookups.clear(); S._lookups["req-1"] = [6656, 0, 26, 0.0]
        S.publish("0")
        rec = json.load(open(S._path("0")))
        self.assertAlmostEqual(rec["t0_s_s"], S._t0["S"])
        self.assertAlmostEqual(S.read_split("req-1")[3]["t0_s_s"], S._t0["S"])


class ThePrice(unittest.TestCase):
    def test_the_fixed_cost_is_added_to_an_ssd_load_only(self):
        a = S._cands(6656, 0, 26, 256, 32 * MB, 262, 0, 1.5e9, 0.0, None, 0.0)
        b = S._cands(6656, 0, 26, 256, 32 * MB, 262, 0, 1.5e9, 0.0, None, 0.060)
        self.assertAlmostEqual(b[2][2] - a[2][2], 0.060)                 # the whole-hit load: + t0
        self.assertEqual(b[0], a[0])                                     # recompute unchanged
        c = S._cands(6656, 26, 0, 256, 32 * MB, 262, 0, 1.5e9, 0.0, None, 0.060)
        self.assertEqual(c[1][2], S._cands(6656, 26, 0, 256, 32 * MB, 262, 0, 1.5e9, 0.0, None, 0.0)[1][2])   # a CPU part: no disk read

    def test_after_the_writer_the_rule_loads_again(self):
        """Llama-3 at T178's quiet phase after the writer: 3,328 hit tokens on the disk, p 262 us. Priced from the raw probe rate (290
        MB/s) the load loses to recompute; from the fixed-cost rate it wins by most of a second."""
        hits, bpc, p = 3328, 32 * MB, 262
        raw = S.decide(hits, 0, 13, 256, bpc, p, 0, 290e6, 0.0)
        fixed = S.decide(hits, 0, 13, 256, bpc, p, 0, S.read_rate(16 * MB, 0.072, 0.060), 0.0, t0_s=0.060)
        self.assertEqual(raw[1], "recompute"); self.assertEqual(fixed[1], "all")


class TheWiring(unittest.TestCase):
    def test_the_banner_the_stats_and_the_stamp(self):
        src = open(os.path.join(HOOK, "rlkv_sched_rule.py")).read()
        self.assertIn('READ_AFFINE = os.environ.get("RLKV_SCHED_READ_AFFINE", "0") == "1"', src)
        self.assertIn("RLKV: SCHED READ PRICED AS A FIXED COST PLUS BYTES", src); self.assertIn("if wrapped and READ_AFFINE:", src)
        self.assertIn('t0_s = (rates.get("t0_s_s") or 0.0) if READ_AFFINE else 0.0', src)
        self.assertIn('bg += " t0S_ms=%d" % (t0_s * 1e3)', src)
        for k in ("sched_read_fits", "sched_read_fit_rejects", "sched_read_t0_us"):
            self.assertIn(k, S.stats)
        prov = open(os.path.join(REPO, "tools", "run", "provenance.py")).read()
        self.assertIn('"RLKV_SCHED_READ_AFFINE"', prov); self.assertIn('"RLKV_SCHED_READ_T0_MAX"', prov)

    def test_the_variable_is_read_and_a_bare_import_is_quiet(self):
        code = "import rlkv_sched_rule as S; print('AFFINE', S.READ_AFFINE)"
        base = dict(os.environ, PYTHONPATH=HOOK, RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t195test")
        on = subprocess.run([sys.executable, "-c", code], env=dict(base, RLKV_SCHED_READ_AFFINE="1"), capture_output=True, text=True, timeout=120)
        off = subprocess.run([sys.executable, "-c", code], env=base, capture_output=True, text=True, timeout=120)
        self.assertEqual(on.returncode, 0, on.stderr[-400:]); self.assertEqual(off.returncode, 0, off.stderr[-400:])
        self.assertIn("AFFINE True", on.stdout); self.assertIn("AFFINE False", off.stdout)
        self.assertNotIn("FIXED COST PLUS BYTES", off.stdout + off.stderr)


if __name__ == "__main__":
    unittest.main()
