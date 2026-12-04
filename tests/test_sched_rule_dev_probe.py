"""T206 (10-30) -- the probe keyed on the drive's own counters. After another job stops writing, the probe priced from its last read
(T192) stays withheld for minutes, the finished-load wait stays frozen, and the rule recomputes the quiet quarter (the recovery replay,
results/notes/t205_recovery_replay_2026-10-30.md). With RLKV_SCHED_DEVICE set, /proc/diskstats' io_ticks over a one-second window gives
the device's utilization for free (98-102 % while the job writes, 13-50 % otherwise); the rule holds a busy flag with hysteresis, sends
no probe while busy, one at once when the device goes quiet after its last disk sample, and the flat cadence otherwise. Unset = every arm
before T206 unchanged."""
import contextlib
import io
import os
import subprocess
import sys
import unittest
import unittest.mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
import rlkv_sched_rule as S  # noqa: E402

DISKSTATS = ("   7       0 loop0 1 0 2 0 0 0 0 0 0 0 0 0 0 0 0 0 0\n"
             " 259       0 nvme0n1 10 0 80 5 20 0 160 9 0 123456 14 0 0 0 0 0 0\n"
             " 259       3 nvme1n1 885600785 7804 226261827570 4038314446 6062981245 83976503 1544458802432 909344137 0 518573531 2867448652 18307871 0 2184092395048 2149001610 9234174 65755754\n")


def fresh():
    return {"busy": False, "quiet_since": None, "last_util": None, "prev": None, "quiet_run": 0}


class TheCounters(unittest.TestCase):
    def test_off_by_default(self):
        self.assertEqual(S.DEVICE, ""); self.assertEqual((S.DEV_BUSY, S.DEV_QUIET, S.DEV_PERIOD_S), (0.80, 0.60, 1.0))

    def test_io_ticks_is_read_for_the_named_device_only(self):
        self.assertEqual(S.diskstats_io_ticks(DISKSTATS, "nvme1n1"), 518573531)
        self.assertEqual(S.diskstats_io_ticks(DISKSTATS, "nvme0n1"), 123456)
        self.assertIsNone(S.diskstats_io_ticks(DISKSTATS, "sda"))

    def test_t205_x6s_cycle_in_miniature(self):
        """logs/tier_await.csv around the writer's phases: utilization 13 % quiet, 98-102 % busy, 46 % then 12 % after the stop."""
        st = fresh()
        self.assertIsNone(S.dev_step(st, 1000, 0.0))                                     # the first sample sets the baseline
        for k, util in enumerate((0.13, 0.13, 0.52, 0.98, 1.00, 0.98), 1):               # our own stores, then the writer
            S.dev_step(st, 1000 + int(sum((0.13, 0.13, 0.52, 0.98, 1.00, 0.98)[:k]) * 1000), float(k))
        self.assertTrue(st["busy"]); self.assertIsNone(st["quiet_since"])
        t = 1000 + int(sum((0.13, 0.13, 0.52, 0.98, 1.00, 0.98)) * 1000)
        S.dev_step(st, t + 460, 7.0); self.assertTrue(st["busy"])                       # 46 %: one quiet sample is not enough
        S.dev_step(st, t + 460 + 120, 8.0); self.assertFalse(st["busy"]); self.assertEqual(st["quiet_since"], 8.0)   # 12 %: quiet, the transition timed
        S.dev_step(st, t + 580 + 250, 9.0); self.assertFalse(st["busy"])                 # 25 %: our own loads, still quiet
        self.assertAlmostEqual(st["last_util"], 0.25)

    def test_a_counter_wrap_or_a_clock_step_is_skipped(self):
        st = fresh(); S.dev_step(st, 5000, 10.0)
        self.assertIsNone(S.dev_step(st, 100, 11.0))                                     # wrapped: no util, the baseline moves on
        self.assertIsNone(S.dev_step(st, 100, 11.0))                                     # the same instant: no window
        self.assertAlmostEqual(S.dev_step(st, 1100, 12.0), 1.0)                          # saturated (capped at 1)


class TheProbe(unittest.TestCase):
    def test_no_probe_while_busy_one_at_once_when_quiet_then_the_flat_cadence(self):
        st = fresh(); S.dev_step(st, 0, 0.0); S.dev_step(st, 1000, 1.0)                  # busy
        self.assertEqual(S.dev_probe_due(st, None, 2.0, 0.0, 15), (False, "busy"))     # never while busy, however stale the sample
        S.dev_step(st, 1100, 2.0); S.dev_step(st, 1200, 3.0)                            # two quiet samples: quiet since 3.0
        self.assertEqual(S.dev_probe_due(st, 1.5, 3.5, 0.0, 15), (True, "quiet"))       # the last disk sample predates the transition
        self.assertEqual(S.dev_probe_due(st, 1.5, 3.5, 3.2, 15), (False, ""))           # ... but a probe already went out since it
        self.assertEqual(S.dev_probe_due(st, 3.4, 3.5, 0.0, 15), (False, ""))           # a sample after the transition: nothing to refresh
        self.assertEqual(S.dev_probe_due(st, 3.4, 30.0, 0.0, 15), (True, "stale"))      # the flat 15 s cadence
        self.assertEqual(S.dev_probe_due(st, 3.4, 30.0, 20.0, 15), (False, ""))         # ... not twice within it

    def test_the_sampler_logs_transitions_and_counts(self):
        saved = (S.DEVICE, dict(S._dev), dict(S.stats))
        try:
            S.DEVICE = "testdev"; S._dev.update(fresh()); S._dev.update({"started": False, "last_log": 0.0})
            S.stats.update({"sched_dev_samples": 0, "sched_dev_busy_samples": 0, "sched_dev_transitions": 0, "sched_dev_util_pct": 0})
            text = {"v": "259 9 testdev 0 0 0 0 0 0 0 0 0 1000 0 0 0 0 0 0 0\n"}
            real_open = open

            def fake_open(path, *a, **k):
                return io.StringIO(text["v"]) if path == "/proc/diskstats" else real_open(path, *a, **k)
            buf = io.StringIO()
            with unittest.mock.patch("builtins.open", fake_open), contextlib.redirect_stdout(buf):
                S._dev_sample_once(100.0)                                                # the baseline
                text["v"] = text["v"].replace(" 1000 ", " 1950 "); S._dev_sample_once(101.0)   # 95 %: busy
                text["v"] = text["v"].replace(" 1950 ", " 2000 "); S._dev_sample_once(102.0)   # 5 %
                text["v"] = text["v"].replace(" 2000 ", " 2050 "); S._dev_sample_once(103.0)   # 5 %: quiet
            lines = [l for l in buf.getvalue().splitlines() if l.startswith("RLKV-DEV ")]
            self.assertEqual(lines, ["RLKV-DEV dev=testdev util=0.95 busy=1", "RLKV-DEV dev=testdev util=0.05 busy=0"])
            self.assertEqual((S.stats["sched_dev_samples"], S.stats["sched_dev_busy_samples"], S.stats["sched_dev_transitions"]), (3, 2, 2))
        finally:
            S.DEVICE = saved[0]; S._dev.clear(); S._dev.update(saved[1]); S.stats.clear(); S.stats.update(saved[2])


class TheWiring(unittest.TestCase):
    def test_the_variables_the_banner_the_stats_and_the_stamp(self):
        src = open(os.path.join(HOOK, "rlkv_sched_rule.py")).read()
        self.assertIn('DEVICE = os.environ.get("RLKV_SCHED_DEVICE", "")', src)
        self.assertIn("RLKV: SCHED PROBE KEYED ON THE DEVICE dev=%s", src); self.assertIn("if wrapped and PROBE_S > 0 and COIN <= 0 and DEVICE:", src)
        self.assertIn("if DEVICE:                                               # T206", src); self.assertIn("            else:\n                if PROBE_DUTY > 0:", src)
        for k in ("sched_dev_samples", "sched_dev_busy_samples", "sched_dev_transitions", "sched_dev_util_pct", "sched_probe_dev_held", "sched_probe_dev_trig"):
            self.assertIn(k, S.stats)
        prov = open(os.path.join(REPO, "tools", "run", "provenance.py")).read()
        for k in ("RLKV_SCHED_DEVICE", "RLKV_SCHED_DEV_BUSY", "RLKV_SCHED_DEV_QUIET", "RLKV_SCHED_DEV_PERIOD_S"):
            self.assertIn('"%s"' % k, prov)

    def test_the_variables_are_read_and_the_banner_needs_the_probe(self):
        code = "import rlkv_sched_rule as S; print('DEV', repr(S.DEVICE), S.DEV_BUSY, S.DEV_QUIET)"
        base = dict(os.environ, PYTHONPATH=HOOK, RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t206test")
        on = subprocess.run([sys.executable, "-c", code], env=dict(base, RLKV_SCHED_DEVICE="nvme1n1", RLKV_SCHED_DEV_BUSY="0.9"), capture_output=True, text=True, timeout=120)
        off = subprocess.run([sys.executable, "-c", code], env=base, capture_output=True, text=True, timeout=120)
        self.assertEqual(on.returncode, 0, on.stderr[-400:]); self.assertIn("DEV 'nvme1n1' 0.9 0.6", on.stdout); self.assertIn("DEV '' 0.8 0.6", off.stdout)
        py = os.path.join(REPO, ".venv_lmcache", "bin", "python3")
        if not os.path.exists(py):
            self.skipTest("no .venv_lmcache on this tree")
        env = dict(os.environ, PYTHONPATH=HOOK, RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t206test", RLKV_SCHED_PROBE_S="15")
        both = subprocess.run([py, "-c", "pass"], env=dict(env, RLKV_SCHED_DEVICE="nvme1n1"), capture_output=True, text=True, timeout=120)
        no_probe = subprocess.run([py, "-c", "pass"], env=dict(env, RLKV_SCHED_DEVICE="nvme1n1", RLKV_SCHED_PROBE_S="0"), capture_output=True, text=True, timeout=120)
        no_dev = subprocess.run([py, "-c", "pass"], env=env, capture_output=True, text=True, timeout=120)
        self.assertIn("SCHED PROBE KEYED ON THE DEVICE dev=nvme1n1 busy>=0.80 quiet<=0.60 period=1s", both.stdout + both.stderr)
        self.assertNotIn("KEYED ON THE DEVICE", no_probe.stdout + no_probe.stderr); self.assertNotIn("KEYED ON THE DEVICE", no_dev.stdout + no_dev.stderr)


if __name__ == "__main__":
    unittest.main()
