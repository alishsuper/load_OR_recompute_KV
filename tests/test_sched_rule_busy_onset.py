"""T273 (2026-11-26): decision 1's busy-onset rule -- lmcache_hook/rlkv_sched_rule.py, behind RLKV_SCHED_DEVQ_ONSET.

Why: T262 / T265's busy phases each began with one load decided as the writer started, before the drive flag flipped or just after it
at a rate measured on the quiet drive seconds before (fresh by NOW_STALE_S); smoke smk3 (11-26 22:25) showed the second case exactly:
the flag read busy (util 0.89) and request 201 was still loaded at a held 1,720 MB/s. Pinned here:
  * devq_step marks a busy spell's start (busy_since) on a quiet -> busy change only -- not at the engine's start-up, not while busy;
  * devq_onset prices the SSD part out while the flag reads busy and the rate was measured before the spell began (or never); a rate
    measured inside the spell, a quiet flag, or no spell seen yet pass the rates unchanged;
  * with the SSD priced out, decision 1's cheapest cut on a T262-like hit is no longer "all" (the load that blocked the engine);
  * off by default; the install banner names it; the T260 / T267 behaviour is unchanged without the switch.
"""
import importlib
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
os.environ.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
import rlkv_sched_rule as S  # noqa: E402


def st():
    return {"prev": None, "quiet": False, "run": 0, "lat_ms": None, "util": None, "busy_since": None}


QUIET_W = (100, 40, 300)       # +100 reads, +40 ms reading (0.4 ms a read), +300 ms io_ticks a window
BUSY_W = (60, 60 * 24, 950)    # 24 ms a read


def feed(state, t0, windows):
    """Feed cumulative samples one second apart; returns the time of the last."""
    acc = [1000, 1000, 1000]
    S.devq_step(state, tuple(acc), t0, lat_ms=5, util_at=0.8, min_reads=8, n_quiet=3)
    t = t0
    for w in windows:
        acc = [a + d for a, d in zip(acc, w)]; t += 1.0
        S.devq_step(state, tuple(acc), t, lat_ms=5, util_at=0.8, min_reads=8, n_quiet=3)
    return t


class SpellStart(unittest.TestCase):
    def test_start_up_is_not_a_spell(self):
        s = st(); feed(s, 100.0, [BUSY_W, BUSY_W])          # busy from the start: no quiet -> busy change
        self.assertFalse(s["quiet"]); self.assertIsNone(s["busy_since"])

    def test_quiet_to_busy_marks_the_spell(self):
        s = st(); t = feed(s, 100.0, [QUIET_W] * 3)
        self.assertTrue(s["quiet"])
        t = feed(s, t, [BUSY_W])
        self.assertFalse(s["quiet"]); self.assertEqual(s["busy_since"], t)

    def test_staying_busy_keeps_the_start(self):
        s = st(); t = feed(s, 100.0, [QUIET_W] * 3 + [BUSY_W]); first = s["busy_since"]
        feed(s, t, [BUSY_W, BUSY_W])
        self.assertEqual(s["busy_since"], first)

    def test_a_new_spell_after_quiet(self):
        s = st(); t = feed(s, 100.0, [QUIET_W] * 3 + [BUSY_W]); first = s["busy_since"]
        t = feed(s, t, [QUIET_W] * 3 + [BUSY_W])
        self.assertGreater(s["busy_since"], first)


class Onset(unittest.TestCase):
    R = {"r_s_bps": 1720e6, "wait_s_s": 0.105, "s_ts": 1000.0, "r_c_bps": 13e9}

    def test_busy_with_a_rate_from_before_the_spell_is_priced_out(self):
        r, on = S.devq_onset(dict(self.R), busy_since=1002.0, quiet=False)
        self.assertTrue(on); self.assertEqual(r["r_s_bps"], S.DEVQ_ONSET_RS_BPS); self.assertEqual(r["r_c_bps"], 13e9)

    def test_busy_with_no_rate_is_priced_out(self):
        r, on = S.devq_onset({"r_s_bps": None, "s_ts": None}, busy_since=1002.0, quiet=False)
        self.assertTrue(on)

    def test_a_rate_measured_inside_the_spell_passes(self):
        r, on = S.devq_onset(dict(self.R, s_ts=1003.0, r_s_bps=60e6), busy_since=1002.0, quiet=False)
        self.assertFalse(on); self.assertEqual(r["r_s_bps"], 60e6)

    def test_quiet_or_no_spell_passes(self):
        self.assertFalse(S.devq_onset(dict(self.R), busy_since=1002.0, quiet=True)[1])
        self.assertFalse(S.devq_onset(dict(self.R), busy_since=None, quiet=False)[1])


class TheDecision(unittest.TestCase):
    # smk3's request 201: 3,328 hit tokens beyond the GPU's 656 -> 2,672, 13 chunks on the SSD, none in CPU memory, p 304 us,
    # 147,456 B a token / 2 workers -> 18.9 MB a chunk a worker; the held rate 1,720 MB/s with a 105 ms wait
    ARGS = dict(hits_beyond=2672, h_c=0, h_s=13, chunk=256, bytes_per_chunk=256 * 73728, p_us=304, r_c_bps=13e9, wait_s_s=0.105)

    def test_the_held_quiet_rate_loads_it(self):
        self.assertEqual(S.decide(r_s_bps=1720e6, **self.ARGS)[1], "all")

    def test_priced_out_it_is_recomputed(self):
        r, on = S.devq_onset({"r_s_bps": 1720e6, "s_ts": 1000.0}, busy_since=1002.0, quiet=False)
        self.assertTrue(on)
        self.assertNotEqual(S.decide(r_s_bps=r["r_s_bps"], **self.ARGS)[1], "all")


class OffByDefault(unittest.TestCase):
    def test_off_unless_set(self):
        old = dict(os.environ)
        try:
            os.environ.pop("RLKV_SCHED_DEVQ_ONSET", None)
            m = importlib.reload(S)
            self.assertFalse(m.DEVQ_ONSET)
        finally:
            os.environ.clear(); os.environ.update(old); importlib.reload(S)

    def test_banner_and_decision_line(self):
        with open(os.path.join(HOOK, "rlkv_sched_rule.py")) as fh:
            src = fh.read()
        self.assertIn("RLKV: SCHED DEVICE BUSY ONSET ACTIVE dev=%s period_s=%.2f", src)
        self.assertIn('(" onset=1" if onset else "")', src)
        self.assertIn('if DEVQ_ONSET:', src)
        self.assertLess(src.index("rates, held = devq_hold(rates, _devq_held, quiet, time.time(), NOW_STALE_S)"),
                        src.index("rates, onset = devq_onset(rates, _devq.get(\"busy_since\"), quiet)"))   # after T267's hold


if __name__ == "__main__":
    unittest.main()
