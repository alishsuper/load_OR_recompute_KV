"""T273 (2026-11-26): the abandon fix -- lmcache_hook/rlkv_abandon.py, behind RLKV_ABANDON.

Pinned here:
  * the drive test is decision 1's flag test (rlkv_sched_rule.devq_step) over one window: busy on latency >= LAT_MS with enough
    reads, on utilisation with too few, never on a counter that went backwards or an unknown sample;
  * a load is abandoned only when BOTH hold after T_MIN_S of reading: it runs below the per-worker break-even AND the drive reads
    busy. T262's numbers: a stuck start-of-phase load (39 MB/s a worker, the drive at 24 ms) is abandoned; a CPU-busy load on a
    quiet drive (127-300 MB/s, 0.4 ms) and a quiet-drive load (690 MB/s) are not; a fast load on a busy drive is not;
  * read_pieces fills the buffer exactly when nothing is abandoned, and raises Abandoned (the one exception LMCache's chunk reader
    catches) with bytes left once the load is abandoned -- also for a chunk that starts after another chunk abandoned the load;
  * off by default: install_abandon() wraps nothing without RLKV_ABANDON=1, and refuses without a break-even rate or a device;
  * sitecustomize installs it only behind RLKV_ABANDON=1.
"""
import importlib
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
import rlkv_abandon as A  # noqa: E402

RSTAR = 258.0     # Qwen3-8B a worker: 73,728 B a token (TP=2) / 286 us


def ds(reads, ms, ticks):
    return (reads, ms, ticks)


class DriveTest(unittest.TestCase):
    def test_busy_on_latency(self):
        busy, lat, util = A.drive_busy(ds(100, 50, 0), ds(140, 50 + 40 * 24, 900), 1.0, lat_ms=5, util_at=0.8, min_reads=8)
        self.assertTrue(busy); self.assertAlmostEqual(lat, 24.0)

    def test_quiet_on_low_latency_even_at_full_util(self):
        busy, lat, util = A.drive_busy(ds(0, 0, 0), ds(2000, 800, 970), 1.0, lat_ms=5, util_at=0.8, min_reads=8)
        self.assertFalse(busy); self.assertAlmostEqual(lat, 0.4)     # T262's quiet phases: 0.2-0.6 ms with util up to 0.97

    def test_few_reads_use_util(self):
        self.assertTrue(A.drive_busy(ds(0, 0, 0), ds(3, 10, 950), 1.0, lat_ms=5, util_at=0.8, min_reads=8)[0])
        self.assertFalse(A.drive_busy(ds(0, 0, 0), ds(3, 10, 300), 1.0, lat_ms=5, util_at=0.8, min_reads=8)[0])

    def test_unknown_or_backwards_is_not_busy(self):
        self.assertFalse(A.drive_busy(None, ds(1, 1, 1), 1.0)[0])
        self.assertFalse(A.drive_busy(ds(10, 500, 10), ds(20, 400, 900), 1.0)[0])      # read ms went backwards
        self.assertFalse(A.drive_busy(ds(10, 5, 10), ds(20, 900, 900), 0.0)[0])


class AbandonRule(unittest.TestCase):
    def ctx(self, nbytes, el, ds1, t_min=0.1):
        c = A.new_ctx(0.0, ds(0, 0, 0)); c["t_read0"] = 0.0; c["bytes"] = nbytes
        return A.should_abandon(c, el, ds1, rstar_mbps=RSTAR, t_min_s=t_min)

    def test_stuck_start_of_phase_load_is_abandoned(self):
        ab, rate, lat = self.ctx(39e6 * 0.15, 0.15, ds(60, 60 * 24, 150))          # 39 MB/s a worker, the drive at 24 ms
        self.assertTrue(ab); self.assertLess(rate, RSTAR); self.assertGreaterEqual(lat, 5)

    def test_cpu_busy_load_on_a_quiet_drive_is_kept(self):
        ab, rate, _ = self.ctx(127e6 * 0.5, 0.5, ds(400, 160, 300))                # slow (127 MB/s) but the drive at 0.4 ms
        self.assertFalse(ab); self.assertLess(rate, RSTAR)

    def test_quiet_drive_load_is_kept(self):
        self.assertFalse(self.ctx(690e6 * 0.2, 0.2, ds(900, 360, 190))[0])

    def test_fast_load_on_a_busy_drive_is_kept(self):
        self.assertFalse(self.ctx(400e6 * 0.2, 0.2, ds(60, 60 * 24, 200))[0])        # above break-even: loading still pays

    def test_nothing_before_t_min(self):
        self.assertFalse(self.ctx(1e6, 0.05, ds(60, 60 * 24, 50))[0])

    def test_no_reading_yet(self):
        c = A.new_ctx(0.0, ds(0, 0, 0))
        self.assertEqual(A.should_abandon(c, 5.0, ds(60, 60 * 24, 900), rstar_mbps=RSTAR), (False, None, None))


class ReadPieces(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = os.path.join(self.d, "chunk.bin")
        self.data = os.urandom(5 * 1024 * 1024 + 123)
        with open(self.p, "wb") as fh:
            fh.write(self.data)

    def tearDown(self):
        os.unlink(self.p); os.rmdir(self.d)

    def clock(self, step):
        t = {"now": 0.0}

        def now():
            t["now"] += step
            return t["now"]
        return now

    def test_fills_the_buffer_on_a_quiet_drive(self):
        c = A.new_ctx(0.0, ds(0, 0, 0)); buf = bytearray(len(self.data))
        with open(self.p, "rb", buffering=0) as f:
            n = A.read_pieces(f, buf, c, now_fn=self.clock(0.05), sample=lambda: ds(100, 40, 50), piece=1 << 20)
        self.assertEqual(n, len(self.data)); self.assertEqual(bytes(buf), self.data); self.assertFalse(c["abandoned"])

    def test_abandons_a_slow_load_on_a_busy_drive(self):
        c = A.new_ctx(0.0, ds(0, 0, 0)); buf = bytearray(len(self.data))
        old = A.RSTAR_MBPS
        A.RSTAR_MBPS = RSTAR
        try:
            with open(self.p, "rb", buffering=0) as f, self.assertRaises(A.Abandoned):
                A.read_pieces(f, buf, c, now_fn=self.clock(0.2), sample=lambda: ds(60, 60 * 24, 900), piece=1 << 20)   # ~5 MB/s
        finally:
            A.RSTAR_MBPS = old
        self.assertTrue(c["abandoned"]); self.assertIsNotNone(c["why"])

    def test_a_later_chunk_of_an_abandoned_load_raises_at_once(self):
        c = A.new_ctx(0.0, ds(0, 0, 0)); c["abandoned"] = True; c["t_read0"] = 0.0
        with open(self.p, "rb", buffering=0) as f, self.assertRaises(A.Abandoned):
            A.read_pieces(f, bytearray(len(self.data)), c, piece=1 << 20)

    def test_abandoned_is_an_exception_lmcache_catches(self):
        self.assertTrue(issubclass(A.Abandoned, Exception))
        self.assertFalse(issubclass(A.Abandoned, FileNotFoundError))   # LMCache drops the entry on FileNotFoundError: never that


class OffByDefault(unittest.TestCase):
    def test_inert_without_the_switch(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("RLKV_ABANDON")}
        old = dict(os.environ)
        try:
            os.environ.clear(); os.environ.update(env)
            m = importlib.reload(A)
            self.assertFalse(m.ABANDON); self.assertFalse(m.install_abandon())
        finally:
            os.environ.clear(); os.environ.update(old); importlib.reload(A)

    def test_refuses_without_rate_or_device(self):
        old = dict(os.environ)
        try:
            os.environ["RLKV_ABANDON"] = "1"; os.environ.pop("RLKV_ABANDON_RSTAR_MBPS", None)
            m = importlib.reload(A)
            self.assertFalse(m.install_abandon())
        finally:
            os.environ.clear(); os.environ.update(old); importlib.reload(A)

    def test_sitecustomize_installs_it_only_behind_the_switch(self):
        with open(os.path.join(HOOK, "sitecustomize.py")) as fh:
            src = fh.read()
        self.assertIn('if os.environ.get("RLKV_ABANDON", "0") == "1":', src)
        self.assertIn("rlkv_abandon.install_abandon()", src)


if __name__ == "__main__":
    unittest.main()
