"""T192 (10-24) -- the probe priced from the LAST disk read. T191 priced the interval between probes from the held disk rate, an EMA
that one slow probe moves by a tenth; with RLKV_SCHED_PROBE_LAST=1 the scheduler prices it from the rate of the worker's last disk
read alone, which the worker records beside the EMA and publishes. Off by default (every arm before T192 unchanged); the decision's
load price is untouched; the banner only under its variable; the stats carry how often the last read priced the interval."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
import rlkv_sched_rule as S  # noqa: E402

MB = 1 << 20


class ThePricingRate(unittest.TestCase):
    def test_off_by_default(self):
        self.assertFalse(S.PROBE_LAST)                                                   # every arm before T192 unchanged
        self.assertEqual(S.probe_rate(800e6, 39e6, False), (800e6, False))              # T191's pricing: the held rate

    def test_the_last_read_prices_the_interval_when_on_and_held(self):
        self.assertEqual(S.probe_rate(800e6, 39e6, True), (39e6, True))
        self.assertEqual(S.probe_rate(800e6, None, True), (800e6, False))               # no last read yet: the held rate
        self.assertEqual(S.probe_rate(800e6, 0, True), (800e6, False))
        self.assertEqual(S.probe_rate(0, None, True), (0, False))                       # nothing held: the fixed interval follows

    def test_t191s_trap_and_its_fix_in_numbers(self):
        """T191 w0: the held rate stayed near 800 MB/s while probes read at 39 MB/s, so a 128 MB Llama-2 chunk priced at 17 s, not
        the cap; priced from the last read the next probe is 300 s away, and one fast read brings the floor back."""
        held, slow, fast = 800e6, 39 * MB, 744 * MB
        self.assertAlmostEqual(S.probe_interval(15.0, 100.0, 300.0, 128 * MB, S.probe_rate(held, slow, False)[0]), 16.78, places=1)
        self.assertEqual(S.probe_interval(15.0, 100.0, 300.0, 128 * MB, S.probe_rate(held, slow, True)[0]), 300.0)
        self.assertAlmostEqual(S.probe_interval(15.0, 100.0, 300.0, 128 * MB, S.probe_rate(held, fast, True)[0]), 17.2, places=1)
        # Qwen2.5's 14 MB chunk at 39 MB/s: 36 s -- the cap is reached only where a chunk is expensive
        self.assertAlmostEqual(S.probe_interval(15.0, 100.0, 300.0, 14 * MB, S.probe_rate(held, slow, True)[0]), 35.9, places=1)


class TheWorkerSide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (S.DIR, S.KEY, S.STALE_S, dict(S._rates), dict(S._rates_ts), dict(S._rates_last), dict(S._lookups))
        S.DIR, S.KEY, S.STALE_S = self.tmp.name, "t192test", 60.0
        S._rates.update({"C": None, "S": None, "bytes_per_chunk": None}); S._rates_last.update({"S": None})

    def tearDown(self):
        S.DIR, S.KEY, S.STALE_S, rates, ts, last, look = self.saved
        S._rates.clear(); S._rates.update(rates); S._rates_ts.clear(); S._rates_ts.update(ts)
        S._rates_last.clear(); S._rates_last.update(last); S._lookups.clear(); S._lookups.update(look)
        self.tmp.cleanup()

    def test_the_last_disk_read_is_kept_beside_the_average(self):
        S._note_rate("S", 800 * MB, 1.0, 8)                                             # a fast read: both start there
        self.assertAlmostEqual(S._rates_last["S"], 800 * MB); self.assertAlmostEqual(S._rates["S"], 800 * MB)
        S._note_rate("S", 39 * MB, 1.0, 1)                                              # one slow probe
        self.assertAlmostEqual(S._rates_last["S"], 39 * MB)                             # the last read: the drive now
        self.assertAlmostEqual(S._rates["S"], 0.9 * 800 * MB + 0.1 * 39 * MB)          # the average barely moved (T191's trap)
        S._note_rate("C", 5000 * MB, 1.0, 4)                                            # a CPU read never touches the disk's last read
        self.assertAlmostEqual(S._rates_last["S"], 39 * MB); self.assertNotIn("C", S._rates_last)

    def test_published_and_read_back_with_the_split(self):
        S._note_rate("S", 39 * MB, 1.0, 1)
        S._lookups.clear(); S._lookups["req-1"] = [6656, 0, 26, 0.0]
        S.publish("0")
        rec = json.load(open(S._path("0")))
        self.assertAlmostEqual(rec["r_s_last_bps"], 39 * MB)
        got = S.read_split("req-1")
        self.assertIsNotNone(got)
        self.assertAlmostEqual(got[3]["r_s_last_bps"], 39 * MB)
        self.assertIn("r_s_bps", got[3]); self.assertIn("s_ts", got[3])                 # T191's fields stay


class TheDecisionPathAndTheBanner(unittest.TestCase):
    def test_the_stats_and_the_wiring(self):
        self.assertIn("sched_probe_last", S.stats); self.assertIn("sched_probe_last_mbps", S.stats)
        src = open(os.path.join(HOOK, "rlkv_sched_rule.py")).read()
        self.assertIn('PROBE_LAST = os.environ.get("RLKV_SCHED_PROBE_LAST", "0") == "1"', src)
        self.assertIn('r_pr, used_last = probe_rate(rates.get("r_s_bps") or 0, rates.get("r_s_last_bps"), PROBE_LAST)', src)
        self.assertIn('iv = probe_interval(PROBE_S, PROBE_DUTY, PROBE_MAX_S, rates.get("bytes_per_chunk") or 0, r_pr or 0)', src)
        # the decision still prices loads at the held rate: only the probe's spacing changes
        # 10-25 (T195): the call passes the read's fixed cost too (0 unless RLKV_SCHED_READ_AFFINE); the rate is still the held one
        self.assertIn('cut, cls, tie, t_load, t_rec = decide(hits_beyond, h_c, h_s, CHUNK, rates.get("bytes_per_chunk") or 0,\n'
                      '                                              p_us, rates.get("r_c_bps") or 0, rates.get("r_s_bps") or 0, wait_s, t0_s=t0_s)', src)
        self.assertIn("RLKV: SCHED PROBE PRICED FROM THE LAST READ", src)
        self.assertIn("if wrapped and PROBE_S > 0 and COIN <= 0 and PROBE_DUTY > 0 and PROBE_LAST:", src)

    def test_the_variable_is_read_and_a_bare_import_is_quiet(self):
        code = "import rlkv_sched_rule as S; print('LAST', S.PROBE_LAST)"
        base = dict(os.environ, PYTHONPATH=HOOK, RLKV_SCHED_RULE="1", RLKV_SCHED_PROBE_S="15", RLKV_SCHED_PROBE_DUTY="100",
                    RLKV_SCHED_KEY="t192test")
        on = subprocess.run([sys.executable, "-c", code], env=dict(base, RLKV_SCHED_PROBE_LAST="1"), capture_output=True, text=True, timeout=120)
        off = subprocess.run([sys.executable, "-c", code], env=base, capture_output=True, text=True, timeout=120)
        self.assertEqual(on.returncode, 0, on.stderr[-400:]); self.assertEqual(off.returncode, 0, off.stderr[-400:])
        self.assertIn("LAST True", on.stdout); self.assertIn("LAST False", off.stdout)
        self.assertNotIn("PRICED FROM THE LAST READ", off.stdout + off.stderr)


if __name__ == "__main__":
    unittest.main()
