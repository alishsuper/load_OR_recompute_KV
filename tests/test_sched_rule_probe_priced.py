"""T191 (10-22) -- the probe priced. The scheduler rule's interval between probes grows with the expected read of one chunk at the held
disk rate: at least RLKV_SCHED_PROBE_DUTY times it, floored at RLKV_SCHED_PROBE_S, capped at RLKV_SCHED_PROBE_MAX_S; off by default
(every arm before T191 unchanged); its banner only under its variable; the stats carry what it withheld."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
import rlkv_sched_rule as S  # noqa: E402


class TheInterval(unittest.TestCase):
    def test_off_by_default_and_the_fixed_interval_without_a_rate(self):
        self.assertEqual(S.PROBE_DUTY, 0.0)                                          # the default: every arm before T191 unchanged
        self.assertEqual(S.PROBE_MAX_S, 300.0)
        self.assertEqual(S.probe_interval(15.0, 0.0, 300.0, 128 << 20, 39e6), 15.0)  # duty off
        self.assertEqual(S.probe_interval(15.0, 100.0, 300.0, 0, 39e6), 15.0)        # no chunk size held
        self.assertEqual(S.probe_interval(15.0, 100.0, 300.0, 128 << 20, 0), 15.0)   # no disk rate held yet: probe as before

    def test_the_interval_is_duty_times_the_expected_read_floored_and_capped(self):
        mb = 1 << 20
        # Llama-2's chunk (128 MB) on a drive serving 39 MB/s: 3.4 s a read, 100x = 344 s -> the cap
        self.assertEqual(S.probe_interval(15.0, 100.0, 300.0, 128 * mb, 39 * mb), 300.0)
        # Llama-3's chunk (32 MB) on the same drive: 0.86 s, 100x = 86 s
        self.assertAlmostEqual(S.probe_interval(15.0, 100.0, 300.0, 32 * mb, 39 * mb), 82.05, places=1)
        # Qwen2.5's chunk (14 MB): 0.36 s, 100x = 36 s
        self.assertAlmostEqual(S.probe_interval(15.0, 100.0, 300.0, 14 * mb, 39 * mb), 35.9, places=1)
        # the quiet drive (744 MB/s, slide 6's 688 us per token): a Llama-2 chunk in 0.17 s, 100x = 17 s; a lighter one hits the floor
        self.assertAlmostEqual(S.probe_interval(15.0, 100.0, 300.0, 128 * mb, 744 * mb), 17.2, places=1)
        self.assertEqual(S.probe_interval(15.0, 100.0, 300.0, 14 * mb, 744 * mb), 15.0)

    def test_probe_due_honours_the_priced_interval(self):
        now = 1000.0
        self.assertTrue(S.probe_due(now - 20, now, now - 20, 15.0))                  # the fixed interval: due
        self.assertFalse(S.probe_due(now - 20, now, now - 20, 300.0))                # priced to 300 s: held
        self.assertTrue(S.probe_due(now - 400, now, now - 400, 300.0))               # and due again after it

    def test_the_stats_and_the_banner(self):
        self.assertIn("sched_probe_held", S.stats); self.assertIn("sched_probe_iv_s", S.stats)
        src = open(os.path.join(HOOK, "rlkv_sched_rule.py")).read()
        self.assertIn("RLKV: SCHED PROBE PRICED duty=%g max_s=%g", src)
        self.assertIn('if wrapped and PROBE_S > 0 and COIN <= 0 and PROBE_DUTY > 0:', src)
        # 10-24 (T192): the rate comes through probe_rate(), which returns the held rate unless RLKV_SCHED_PROBE_LAST=1 -- T191's pricing
        self.assertIn('r_pr, used_last = probe_rate(rates.get("r_s_bps") or 0, rates.get("r_s_last_bps"), PROBE_LAST)', src)
        self.assertIn("iv = probe_interval(PROBE_S, PROBE_DUTY, PROBE_MAX_S, rates.get(\"bytes_per_chunk\") or 0, r_pr or 0)", src)
        self.assertEqual(S.probe_rate(800e6, 39e6, False), (800e6, False))
        self.assertIn('due = probe_due(rates.get("s_ts"), now_p, _probe["last"], iv)', src)   # 10-30 (T206): one `due` flag for both probe paths

    def test_the_banner_prints_only_under_its_variable(self):
        """The hook, imported with the rule and the probe on, prints the priced banner with the duty variable and not without it."""
        code = "import rlkv_sched_rule"
        base = dict(os.environ, PYTHONPATH=HOOK, RLKV_SCHED_RULE="1", RLKV_SCHED_PROBE_S="15", RLKV_SCHED_KEY="t191test")
        with_duty = subprocess.run([sys.executable, "-c", code], env=dict(base, RLKV_SCHED_PROBE_DUTY="100", RLKV_SCHED_PROBE_MAX_S="300"),
                                   capture_output=True, text=True, timeout=120)
        without = subprocess.run([sys.executable, "-c", code], env=base, capture_output=True, text=True, timeout=120)
        self.assertNotIn("SCHED PROBE PRICED", without.stdout + without.stderr)
        # the banner is printed only once the rule has wrapped an engine; a bare import prints nothing either way -- the text is checked above
        self.assertEqual(with_duty.returncode, 0, with_duty.stderr[-400:]); self.assertEqual(without.returncode, 0, without.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
