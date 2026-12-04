"""T267 (2026-11-18): no probe while the drive flag reads busy, and the busy spell's rate held -- lmcache_hook/rlkv_sched_rule.py.

T266 session 1: with the SSD busy decision 1 recomputes, correctly, and still sends a probe about every 20 s (63 in the two both-busy
phases, ~1 s each, the engine held) -- always recompute is 3.35 s faster there. Pinned here: the switch is off by default; a due probe
is withheld only while the switch and DEVQ are on and the flag reads busy; while busy the SSD part is priced no better than the last
fresh sample of this busy spell (so the EMA cannot send a whole load once a minute), a quiet flag drops the hold, and nothing is held
before a busy spell was measured; the caller applies both where registered; the banner and the provenance."""
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
os.environ.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
import rlkv_sched_rule as S  # noqa: E402

MB = 1e6
BPC = 256 * 131072          # Llama-3.1-8B: 128 KiB of KV a token, 256 tokens a chunk
SRC = open(os.path.join(HOOK, "rlkv_sched_rule.py")).read()


class TheSwitch(unittest.TestCase):
    def test_off_by_default(self):
        self.assertFalse(S.DEVQ_NOPROBE)
        self.assertEqual(S.stats["sched_probe_devq_held"], 0); self.assertEqual(S.stats["sched_devq_held"], 0)

    def test_a_due_probe_is_withheld_only_on_a_busy_flag_with_both_switches(self):
        self.assertEqual(S.devq_probe_ok(True, True, True, False), (False, True))     # busy: withheld
        self.assertEqual(S.devq_probe_ok(True, True, True, True), (True, False))      # quiet: as before
        self.assertEqual(S.devq_probe_ok(True, False, True, False), (True, False))    # the switch off
        self.assertEqual(S.devq_probe_ok(True, True, False, False), (True, False))    # no drive flag: the probe stays
        self.assertEqual(S.devq_probe_ok(False, True, True, False), (False, False))   # not due: nothing withheld


class TheHeldRate(unittest.TestCase):
    def test_a_fresh_busy_sample_is_remembered_and_passes(self):
        hold = {}
        r = {"r_s_bps": 59 * MB, "wait_s_s": 0.9, "s_ts": 1000.0}
        self.assertEqual(S.devq_hold(r, hold, False, 1010.0, 60), (r, False))
        self.assertEqual(hold, {"r_s_bps": 59 * MB, "wait_s_s": 0.9})

    def test_a_stale_sample_cannot_price_better_than_the_busy_spells_measure(self):
        """T266: one slow read moves the EMA from 2,198 to ~1,984 MB/s -- four times the break-even -- so after 60 s without a probe
        the rule would load from the busy drive. With the hold the same hit is recomputed."""
        hold = {"r_s_bps": 59 * MB, "wait_s_s": 0.9}
        ema = {"r_s_bps": 1984 * MB, "wait_s_s": 0.05, "s_ts": 1000.0}
        r, held = S.devq_hold(ema, hold, False, 1100.0, 60)
        self.assertTrue(held); self.assertEqual((r["r_s_bps"], r["wait_s_s"]), (59 * MB, 0.9))
        args = (3328, 0, 13, S.CHUNK, BPC, 250)
        self.assertEqual(S.decide(*args, 0, ema["r_s_bps"], ema["wait_s_s"])[1], "all")
        self.assertEqual(S.decide(*args, 0, r["r_s_bps"], r["wait_s_s"])[1], "recompute")

    def test_a_slower_measure_than_the_hold_is_kept(self):
        r, held = S.devq_hold({"r_s_bps": 20 * MB, "wait_s_s": 2.0, "s_ts": 1000.0}, {"r_s_bps": 59 * MB, "wait_s_s": 0.9}, False, 1100.0, 60)
        self.assertFalse(held); self.assertEqual((r["r_s_bps"], r["wait_s_s"]), (20 * MB, 2.0))

    def test_quiet_drops_the_hold_and_nothing_is_held_before_a_measure(self):
        hold = {"r_s_bps": 59 * MB, "wait_s_s": 0.9}
        r = {"r_s_bps": 1984 * MB, "wait_s_s": 0.05, "s_ts": 1000.0}
        self.assertEqual(S.devq_hold(r, hold, True, 1100.0, 60), (r, False)); self.assertEqual(hold, {})
        self.assertEqual(S.devq_hold(r, hold, False, 1100.0, 60), (r, False))          # busy, stale, no hold yet: the rates pass
        self.assertEqual(S.devq_hold({"r_s_bps": None, "wait_s_s": None, "s_ts": None}, {}, False, 1100.0, 60)[1], False)


class TheCaller(unittest.TestCase):
    def test_the_probe_is_gated_after_every_other_rule_and_counted(self):
        blk = SRC[SRC.index("if PROBE_S > 0 and COIN <= 0 and h_s and cls in"):SRC.index("# load the CPU prefix and ONE disk chunk")]
        self.assertIn('due, held_q = devq_probe_ok(due, DEVQ_NOPROBE, DEVQ and bool(DEVQ_DEV), _devq["quiet"])', blk)
        self.assertLess(blk.index('due = probe_due(rates.get("s_ts"), now_p, _probe["last"], iv)'), blk.index("devq_probe_ok("))
        self.assertIn('stats["sched_probe_devq_held"] += 1', blk)

    def test_the_hold_sits_after_the_quiet_pricing_and_only_with_the_switch(self):
        blk = SRC[SRC.index("if DEVQ and DEVQ_DEV:                                      # T260 (B)"):SRC.index('p_us = _p["ema_us"]')]
        self.assertLess(blk.index("rates, moved = devq_rates(rates)"), blk.index("devq_hold(rates, _devq_held, quiet, time.time(), NOW_STALE_S)"))
        self.assertIn("if DEVQ_NOPROBE:", blk); self.assertIn('(" hold=1" if held else "")', blk)

    def test_the_banner_and_the_provenance(self):
        self.assertIn("SCHED NO PROBE ON A BUSY DRIVE ACTIVE dev=%s", SRC); self.assertIn("SCHED NO PROBE ON A BUSY DRIVE NOT ACTIVE", SRC)
        self.assertIn('"RLKV_SCHED_DEVQ_NOPROBE"', open(os.path.join(REPO, "tools", "run", "provenance.py")).read())


if __name__ == "__main__":
    unittest.main()
