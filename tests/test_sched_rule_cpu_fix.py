"""T260 (2026-11-16): the CPU fix -- lmcache_hook/rlkv_sched_rule.py, two parts, each behind its own switch.

T256 (another job copying memory on 44 of 48 CPUs, the SSD quiet) found decision 1 0.82 s behind always load. Pinned here:
  * (A) FAST_SPLIT: the worker keeps its last N lookups in insertion order (the old trim, by time stamp, is kept for every earlier
    arm); the scheduler keeps the list of rank files and lists again on a miss, so a rank that appears late is still read; the
    same split comes back with and without the switch;
  * (B) DEVQ: the drive's own read latency decides busy or quiet -- busy at once on one slow window, quiet only after N quiet ones,
    utilisation when too few reads to measure, nothing on the first sample or a counter that went backwards; while quiet the SSD
    part is priced no worse than the quiet drive and never worse than measured; on T256's busy-CPU numbers a hit decision 1
    recomputed is loaded, and on a writer's numbers (the drive busy) nothing changes because the pricing is not touched;
  * both are off by default: the module as every earlier arm imports it has neither.
"""
import importlib
import json
import os
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
os.environ.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
import rlkv_sched_rule as S  # noqa: E402

MB = 1e6
BPC = 256 * 131072          # Llama-3.1-8B: 128 KiB of KV a token, 256 tokens a chunk


def reload_with(**env):
    """The module re-imported with these RLKV_SCHED_* variables (restored afterwards by the caller via reload_with())."""
    keys = ("RLKV_SCHED_FAST_SPLIT", "RLKV_SCHED_FAST_KEEP", "RLKV_SCHED_FAST_LIST_S", "RLKV_SCHED_DEVQ", "RLKV_SCHED_DEVQ_DEV")
    for k in keys:
        os.environ.pop(k, None)
    os.environ.update({k: str(v) for k, v in env.items()})
    return importlib.reload(S)


class OffByDefault(unittest.TestCase):
    def test_neither_part_is_on_without_its_switch(self):
        m = reload_with()
        self.assertFalse(m.FAST_SPLIT)
        self.assertFalse(m.DEVQ)
        self.assertEqual(m.KEEP_LOOKUPS, 512)


class TheWorkersTrim(unittest.TestCase):
    def test_fast_keeps_the_last_n_in_insertion_order(self):
        d = {}
        for i in range(40):
            d["id%d" % i] = [1, 0, 1, 1000.0 - i]          # time stamps deliberately out of order
            S.trim_lookups(d, 32, True)
        self.assertEqual(list(d), ["id%d" % i for i in range(8, 40)])

    def test_a_request_looked_up_again_is_the_newest_and_survives_the_trim(self):
        """The wrapper moves a re-looked-up id to the end before the trim: pinned on its source (the wrapper needs LMCache to run)."""
        with open(os.path.join(HOOK, "rlkv_sched_rule.py")) as fh:
            src = fh.read()
        i = src.index("_lookups[lid] = [int(hits or 0), h_c, h_s, time.time()]")
        before = src[i - 400:i]
        self.assertIn("if FAST_SPLIT:", before); self.assertIn("_lookups.pop(lid, None)", before)
        d = {"id%d" % i: [1, 0, 1, 0.0] for i in range(32)}
        d.pop("id0", None); d["id0"] = [1, 0, 1, 1.0]          # what the wrapper does for a repeat lookup of the oldest
        S.trim_lookups(d, 32, True)
        self.assertIn("id0", d)

    def test_without_the_switch_the_old_trim_by_time_stamp(self):
        d = {"a": [1, 0, 1, 3.0], "b": [1, 0, 1, 1.0], "c": [1, 0, 1, 2.0]}
        S.trim_lookups(d, 2, False)
        self.assertEqual(sorted(d), ["a", "c"])


class TheSchedulersRead(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.environ["RLKV_SCHED_DIR"] = self.dir

    def tearDown(self):
        os.environ["RLKV_SCHED_DIR"] = tempfile.mkdtemp()
        reload_with()

    def _write(self, m, rank, lookups):
        rec = {"ts": time.time(), "rank": rank, "r_c_bps": 9e9, "r_s_bps": 2e9, "bytes_per_chunk": BPC, "wait_s_s": 0.03,
               "s_ts": time.time(), "r_s_last_bps": None, "t0_s_s": 0.0, "lookups": lookups}
        with open(os.path.join(self.dir, "rlkv_sched.%s.rank%d.json" % (m.KEY, rank)), "w") as fh:
            json.dump(rec, fh)

    def test_the_same_split_with_and_without_the_switch(self):
        got = []
        for fast in (0, 1):
            m = reload_with(RLKV_SCHED_FAST_SPLIT=fast)
            self._write(m, 1, {"L1": [3328, 0, 13, time.time()]})
            self._write(m, 2, {"L1": [3072, 0, 12, time.time()]})
            got.append(m.read_split("L1"))
        self.assertEqual(got[0][:3], (3072, 0, 12))
        self.assertEqual(got[0][:3], got[1][:3])
        strip = lambda r: {k: v for k, v in r.items() if k != "s_ts"}  # noqa: E731 -- each write stamps its own time
        self.assertEqual(strip(got[0][3]), strip(got[1][3]))

    def test_a_rank_that_appears_after_the_listing_is_read_on_a_miss(self):
        m = reload_with(RLKV_SCHED_FAST_SPLIT=1, RLKV_SCHED_FAST_LIST_S=3600)
        self._write(m, 1, {"L1": [3328, 0, 13, time.time()]})
        self.assertIsNotNone(m.read_split("L1"))            # lists and keeps the listing (rank 1 only)
        os.remove(os.path.join(self.dir, "rlkv_sched.%s.rank1.json" % m.KEY))
        self._write(m, 7, {"L2": [512, 2, 0, time.time()]})
        self.assertEqual(m.read_split("L2")[:3], (512, 2, 0))
        self.assertGreaterEqual(m.stats["sched_split_relist"], 1)

    def test_a_kept_listing_is_reused_within_its_time(self):
        m = reload_with(RLKV_SCHED_FAST_SPLIT=1, RLKV_SCHED_FAST_LIST_S=3600)
        self._write(m, 1, {"L1": [3328, 0, 13, time.time()], "L3": [256, 1, 0, time.time()]})
        m.read_split("L1")
        first = m._split_names["names"]
        m.read_split("L3")
        self.assertIs(m._split_names["names"], first)


class TheDrivesState(unittest.TestCase):
    def fresh(self):
        return {"prev": None, "quiet": False, "run": 0, "lat_ms": None, "util": None, "started": False, "last_log": 0.0}

    def test_first_sample_and_a_counter_going_back_say_nothing(self):
        st = self.fresh()
        self.assertIsNone(S.devq_step(st, (100, 50, 1000), 10.0, 5, 0.8, 8, 3))
        self.assertIsNone(S.devq_step(st, (90, 50, 1000), 11.0, 5, 0.8, 8, 3))
        self.assertFalse(st["quiet"])

    def test_quiet_only_after_n_quiet_windows_and_busy_at_once(self):
        st = self.fresh(); t = 0.0; s = [0, 0, 0]
        S.devq_step(st, tuple(s), t, 5, 0.8, 8, 3)
        for i in range(2):                                   # 100 reads at 0.4 ms each, 25 % busy
            t += 1; s = [s[0] + 100, s[1] + 40, s[2] + 250]
            S.devq_step(st, tuple(s), t, 5, 0.8, 8, 3)
            self.assertFalse(st["quiet"], "quiet after %d windows" % (i + 1))
        t += 1; s = [s[0] + 100, s[1] + 40, s[2] + 250]
        lat, util = S.devq_step(st, tuple(s), t, 5, 0.8, 8, 3)
        self.assertTrue(st["quiet"]); self.assertAlmostEqual(lat, 0.4); self.assertAlmostEqual(util, 0.25)
        t += 1; s = [s[0] + 50, s[1] + 1250, s[2] + 1000]  # the writer: 25 ms a read
        S.devq_step(st, tuple(s), t, 5, 0.8, 8, 3)
        self.assertFalse(st["quiet"])

    def test_too_few_reads_falls_back_to_utilisation(self):
        st = self.fresh(); t = 0.0; s = [0, 0, 0]
        S.devq_step(st, tuple(s), t, 5, 0.8, 8, 3)
        for _ in range(3):                                   # 2 reads a window (too few), drive 99 % busy: the writer alone
            t += 1; s = [s[0] + 2, s[1] + 200, s[2] + 990]
            lat, util = S.devq_step(st, tuple(s), t, 5, 0.8, 8, 3)
            self.assertIsNone(lat)
        self.assertFalse(st["quiet"])
        for _ in range(3):                                   # 2 reads, 20 % busy
            t += 1; s = [s[0] + 2, s[1] + 1, s[2] + 200]
            S.devq_step(st, tuple(s), t, 5, 0.8, 8, 3)
        self.assertTrue(st["quiet"])

    def test_the_calibration_separates_the_writer_from_the_cpu_job(self):
        """logs/tier_await.csv, 30 s windows, 11-13 to 11-16: read latency 19-30 ms (p10-p90) while the other job wrote, 0.2-0.9 ms
        with the CPU job on -- the default threshold sits between them with room on both sides."""
        writer_p10_ms, cpujob_p90_ms = 19.0, 0.94
        self.assertGreaterEqual(writer_p10_ms / S.DEVQ_LAT_MS, 3.0)
        self.assertGreaterEqual(S.DEVQ_LAT_MS / cpujob_p90_ms, 5.0)


class ThePrice(unittest.TestCase):
    def test_quiet_pricing_is_never_worse_than_measured(self):
        r, moved = S.devq_rates({"r_s_bps": 3000 * MB, "wait_s_s": 0.01}, 2198, 50)
        self.assertEqual((r["r_s_bps"], r["wait_s_s"]), (3000 * MB, 0.01)); self.assertFalse(moved)
        r, moved = S.devq_rates({"r_s_bps": 374 * MB, "wait_s_s": 0.592}, 2198, 50)
        self.assertEqual((r["r_s_bps"], r["wait_s_s"]), (2198 * MB, 0.05)); self.assertTrue(moved)
        r, _ = S.devq_rates({"r_s_bps": None, "wait_s_s": None}, 2198, 50)
        self.assertEqual(r["r_s_bps"], 2198 * MB); self.assertIsNone(r["wait_s_s"])

    def test_t256s_busy_cpu_hit_is_loaded_once_the_drive_is_known_quiet(self):
        """T256 arm s, a busy request: 13 disk chunks, the SSD measured at 374 MB/s with a 592 ms wait, 377 us a token -- recomputed;
        with the quiet drive's terms (the drive WAS quiet) loaded."""
        args = (3328, 0, 13, S.CHUNK, BPC, 377)
        self.assertEqual(S.decide(*args, 0, 374 * MB, 0.592)[1], "recompute")
        r, _ = S.devq_rates({"r_s_bps": 374 * MB, "wait_s_s": 0.592}, 2198, 50)
        self.assertEqual(S.decide(*args, 0, r["r_s_bps"], r["wait_s_s"])[1], "all")

    def test_a_busy_drive_is_not_repriced(self):
        """While the other job writes the flag is busy and the caller does not call devq_rates: the measured terms decide, as before
        (pinned on the caller's code: the repricing sits under `if quiet`)."""
        with open(os.path.join(HOOK, "rlkv_sched_rule.py")) as fh:
            src = fh.read()
        block = src[src.index("if DEVQ and DEVQ_DEV:"):src.index("p_us = _p[\"ema_us\"]")]
        self.assertIn("if quiet:\n                rates, moved = devq_rates(rates)", block)


if __name__ == "__main__":
    unittest.main()
