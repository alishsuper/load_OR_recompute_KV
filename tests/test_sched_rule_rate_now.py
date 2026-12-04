"""T239 (11-10) -- decision 1 priced at the drive's CURRENT rate (RLKV_SCHED_RATE_NOW), and the probe that grows with it
(RLKV_SCHED_PROBE_BUDGET_MS).

Why (~/rlkv_ops/d2rate/diagnosis.md; Qwen3-8B, the phase after another job's writes): the rule's disk rate stayed at ~250-300 MB/s while
the drive delivered 500-650 -- an EMA (0.9 / 0.1) fed only by the rule's own reads, and while it recomputes its only reads are the probe's
one chunk, whose fixed cost reads as a slow drive. Decision 1 alone recomputed the first ~80 requests after the writer in both sessions;
under E2 in session j5 it loaded 0 of 126 disk hits (the phase 4.3 s slower than in f5, where a full load came early).
Pinned: off by default; the rate is bytes over seconds of ALL the worker's drive reads in the window, the preloads' included; the
published wait follows the window too; the probe reads one chunk while the drive is slow and more as soon as a read says otherwise; the
numbers of the stuck phase un-stick; the variables are stamped; the banner only under its variable."""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK); sys.path.insert(0, os.path.join(REPO, "tests"))
import rlkv_sched_rule as S  # noqa: E402
import rlkv_lmcache_gate as G  # noqa: E402
import rlkv_prefetch as P  # noqa: E402
import test_sched_rule as TS  # noqa: E402

MB = 1 << 20
CHUNK_B = 18.875 * MB                    # Qwen3-8B: 245,366,784 B over 13 chunks


class Defaults(unittest.TestCase):
    def test_off_by_default(self):
        self.assertFalse(S.RATE_NOW); self.assertEqual(S.PROBE_BUDGET_MS, 0.0)
        self.assertEqual(S.probe_chunks(0, 600 * MB, CHUNK_B, 13), 1)             # the probe is one chunk, as in every arm before
        for k in ("sched_rate_now", "sched_now_reads", "sched_probe_chunks"):
            self.assertIn(k, S.stats)

    def test_every_variable_is_stamped(self):
        prov = open(os.path.join(REPO, "tools", "run", "provenance.py")).read()
        for v in ("RLKV_SCHED_RATE_NOW", "RLKV_SCHED_NOW_WINDOW_S", "RLKV_SCHED_NOW_STALE_S", "RLKV_SCHED_NOW_MIN", "RLKV_SCHED_PROBE_BUDGET_MS"):
            self.assertIn(v, prov, v)


class TheRate(unittest.TestCase):
    def test_bytes_over_seconds_in_the_window_then_the_last_read_then_nothing(self):
        reads = [(100.0, 245 * MB, 0.4), (110.0, int(CHUNK_B), 0.07)]             # a full load at 612 MB/s, a one-chunk probe at 270
        self.assertAlmostEqual(S.now_rate(now=111.0, reads=reads, window=20, stale=60, min_reads=2) / MB, (245 + 18.875) / 0.47, places=0)
        self.assertAlmostEqual(S.now_rate(now=140.0, reads=reads, window=20, stale=60, min_reads=2) / MB, 18.875 / 0.07, places=0)
        self.assertIsNone(S.now_rate(now=200.0, reads=reads, window=20, stale=60, min_reads=2))

    def test_held_rate_is_the_current_rate_only_when_on_and_known(self):
        saved = (S.RATE_NOW, dict(S._rates), list(S._now_reads))
        try:
            S._rates["S"] = 280 * MB; S._now_reads.clear()
            S.RATE_NOW = False; S.note_drive_read(245 * MB, 0.4)
            self.assertEqual(S.held_rate("S"), 280 * MB, "off: the EMA, whatever was read")
            S.RATE_NOW = True
            self.assertAlmostEqual(S.held_rate("S") / MB, 612.5, places=0)
            S._now_reads.clear()
            self.assertEqual(S.held_rate("S"), 280 * MB, "on, nothing recent: the EMA stands in")
        finally:
            S.RATE_NOW = saved[0]; S._rates.update(saved[1]); S._now_reads.clear(); S._now_reads.extend(saved[2])

    def test_a_preloads_read_reaches_the_rule_and_resets_the_probes_clock(self):
        saved = (S.RATE_NOW, list(S._now_reads), dict(S._rates_ts))
        try:
            S._now_reads.clear(); S._rates_ts["S"] = None
            S.RATE_NOW = False; P._note_rule(245 * MB, 0.45)
            self.assertEqual(len(S._now_reads), 0, "off: the rule hears nothing new")
            S.RATE_NOW = True; P._note_rule(245 * MB, 0.45)
            self.assertEqual(len(S._now_reads), 1); self.assertIsNotNone(S._rates_ts["S"], "no probe is owed while preloads read the drive")
            n = len(S._now_reads); P._rule_read(245 * MB, 0.45)                   # the rule's own read, relayed to decision 2: not counted twice
            self.assertEqual(len(S._now_reads), n)
        finally:
            S.RATE_NOW = saved[0]; S._now_reads.clear(); S._now_reads.extend(saved[1]); S._rates_ts.update(saved[2])
            with P._lock:
                P._rr_reads.clear()

    def test_the_wait_follows_the_window(self):
        samples = [(100.0, 1.4), (150.0, 0.2), (155.0, 0.1)]
        self.assertAlmostEqual(G.fin_wait_now(20, 60, now=160.0, samples=samples), 0.15)
        self.assertAlmostEqual(G.fin_wait_now(20, 60, now=200.0, samples=samples), 0.1)    # none in the window: the last, while fresh
        self.assertIsNone(G.fin_wait_now(20, 60, now=400.0, samples=samples)); self.assertIsNone(G.fin_wait_now(20, 60, now=1.0, samples=[]))


class TheProbe(unittest.TestCase):
    def test_one_chunk_while_slow_more_when_a_read_says_faster_never_past_the_hit(self):
        self.assertEqual(S.probe_chunks(150, 37 * MB, CHUNK_B, 13), 1)            # the other job writing: 0.3 of a chunk -> one, as today
        self.assertEqual(S.probe_chunks(150, 270 * MB, CHUNK_B, 13), 2)           # what a one-chunk probe reads on a recovered drive
        self.assertEqual(S.probe_chunks(150, 600 * MB, CHUNK_B, 13), 4)
        self.assertEqual(S.probe_chunks(150, 2500 * MB, CHUNK_B, 13), 13)         # a quiet drive: the hit, no more
        self.assertEqual(S.probe_chunks(150, 600 * MB, CHUNK_B, 2), 2)
        self.assertEqual(S.probe_chunks(150, 0, CHUNK_B, 13), 1); self.assertEqual(S.probe_chunks(150, 600 * MB, 0, 13), 1)


class TheStuckPhaseUnsticks(unittest.TestCase):
    """j5's E2 arm after the writer, in the decision's own numbers: 3,328 hit tokens on disk (13 chunks), p = 284 us a token, the wait
    0.2 s. A read of n chunks takes 40 ms of fixed cost plus its bytes at the drive's 640 MB/s."""
    def _read_s(self, n):
        return 0.040 + n * CHUNK_B / (640 * MB)

    def _decide(self, r_s):
        return S.decide(3328, 0, 13, 256, CHUNK_B, 284, 0, r_s, 0.2)[1]

    def test_the_one_chunk_probe_never_shows_the_drive(self):
        r = CHUNK_B / self._read_s(1)
        self.assertLess(r / MB, 300); self.assertEqual(self._decide(r), "recompute", "what the logs show: rS 236-299 MB/s, 126 recomputes")

    def test_the_growing_probe_reaches_a_load_within_three_probes(self):
        r = CHUNK_B / self._read_s(1); seen = []
        for _ in range(3):
            n = S.probe_chunks(150, r, CHUNK_B, 13)
            r = n * CHUNK_B / self._read_s(n)                                     # the window holds this probe alone
            seen.append((n, round(r / MB), self._decide(r)))
        self.assertEqual(seen[-1][2], "all", seen)
        self.assertGreater(seen[-1][0], 1)

    def test_one_preload_read_un_sticks_it_at_once(self):
        reads = [(100.0, int(CHUNK_B), self._read_s(1)), (105.0, 13 * int(CHUNK_B), self._read_s(13))]   # a probe, then a preload's read
        r = S.now_rate(now=106.0, reads=reads, window=20, stale=60, min_reads=2)
        self.assertGreater(r / MB, 500); self.assertEqual(self._decide(r), "all")


class OnTheRealClasses(unittest.TestCase):
    @unittest.skipUnless(TS.HAVE_LM, "the serving environment is not on this box")
    def test_the_banner_only_under_its_variable(self):
        import tempfile
        base = {"RLKV_SCHED_RULE": "1", "RLKV_SCHED_DIR": tempfile.mkdtemp(), "RLKV_SCHED_KEY": "t239now", "RLKV_SCHED_PROBE_S": "15"}
        out = lambda env: (lambda r: (r.stdout + r.stderr) if hasattr(r, "stdout") else str(r))(TS._run_lm("pass", env))  # noqa: E731
        on = out(dict(base, RLKV_SCHED_RATE_NOW="1", RLKV_SCHED_PROBE_BUDGET_MS="150"))
        self.assertIn("SCHED CURRENT RATE ACTIVE window_s=20 stale_s=60 min_reads=2 probe_budget_ms=150", on)
        self.assertIn("SCHED PROBE ACTIVE probe_s=15", on)
        self.assertNotIn("CURRENT RATE", out(base))


if __name__ == "__main__":
    unittest.main()
