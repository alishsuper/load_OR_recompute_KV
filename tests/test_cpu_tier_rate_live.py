"""T276 (2026-11-30, step 21): the CPU tier's rate measured -- lmcache_hook/rlkv_fused_copy.py (the timer) and rlkv_sched_rule.py
(the listener and the price).

slide 56's logs: loads served whole from CPU memory ran 9.3-9.8 GB/s a GPU with the CPU quiet but 0.7-0.8 with the CPU job on,
while the rule priced every one at the link's 13.47 GB/s (r_c_bps never set). Pinned here: both switches are off by default and
then nothing changes; the timer splits a load into its queueing and its stream wait, counts the bytes of the memory objects, prints
one line, tells the listener, and never raises; the listener turns a load into a tier-C rate sample that cpu_rate uses (no faster
than the link); with the switch on the SSD part is charged its CPU-to-GPU stage too, and the CPU-only cut is priced at the measured
rate; the banner and the provenance."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
os.environ.setdefault("RLKV_SCHED_DIR", tempfile.mkdtemp())
import rlkv_fused_copy as FC  # noqa: E402
import rlkv_sched_rule as S  # noqa: E402

BPC = 256 * 65536            # Llama-3.1-8B at TP 2: 64 KiB of KV a token a GPU, 256 tokens a chunk
SRC_S = open(os.path.join(HOOK, "rlkv_sched_rule.py")).read()
SRC_F = open(os.path.join(HOOK, "rlkv_fused_copy.py")).read()


class _T:                     # a stand-in memory object's tensor
    def __init__(self, n, es=2):
        self._n, self._es = n, es

    def numel(self):
        return self._n

    def element_size(self):
        return self._es


class _Obj:
    def __init__(self, nbytes):
        self.tensor = _T(nbytes // 2)


class TheSwitches(unittest.TestCase):
    def test_off_by_default(self):
        self.assertFalse(FC.CPU_LIVE)
        self.assertFalse(S.CPU_LIVE)
        self.assertIsNone(FC.h2d_listener)

    def test_off_the_ssd_part_is_priced_as_before(self):
        c = S._cands(26 * 256, 13, 13, 256, BPC, 285, 0.8e9, 2.198e9, 0.05)
        self.assertAlmostEqual(c[2][2] - c[1][2], 0.05 + 13 * BPC / 2.198e9, places=9)    # no CPU-to-GPU stage for the SSD part


class TheTimer(unittest.TestCase):
    def test_bytes_of_the_memory_objects(self):
        self.assertEqual(FC.obj_bytes([_Obj(BPC), _Obj(BPC)]), 2 * BPC)
        self.assertEqual(FC.obj_bytes([object(), None]), 0)
        self.assertEqual(FC.obj_bytes(None), 0)

    def test_a_load_is_counted_printed_and_heard(self):
        heard = []
        FC.h2d_listener = lambda *a: heard.append(a)
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                FC.note_h2d(13 * BPC, 0.004, 0.019, 13)
            self.assertIn("RLKV-H2D bytes=%d chunks=13 launch_ms=4.00 sync_ms=19.00" % (13 * BPC), buf.getvalue())
            self.assertEqual(heard, [(13 * BPC, 0.004, 0.019, 13)])
            self.assertGreaterEqual(FC.stats["h2d_loads"], 1)
        finally:
            FC.h2d_listener = None

    def test_never_raises(self):
        def boom(*a):
            raise RuntimeError("listener")
        FC.h2d_listener = boom
        try:
            with redirect_stdout(io.StringIO()):
                FC.note_h2d(BPC, 0.001, 0.001, 1)                 # must not raise
        finally:
            FC.h2d_listener = None

    def test_the_wrapper_times_queueing_and_the_wait_apart(self):
        calls = []

        class _Stream:
            def synchronize(self):
                calls.append("sync")

        class _Torch:
            class cuda:
                @staticmethod
                def stream(_s):
                    class _Ctx:
                        def __enter__(self):
                            return self

                        def __exit__(self, *a):
                            return False
                    return _Ctx()

        class _Conn:
            load_stream = _Stream()

            def to_gpu(self, m, s, e, **kw):
                calls.append(("to_gpu", s, e))
        heard = []
        FC.h2d_listener = lambda *a: heard.append(a)
        try:
            with redirect_stdout(io.StringIO()):
                FC.timed_batched_to_gpu(_Conn(), [_Obj(BPC), _Obj(BPC)], [0, 256], [256, 512], _Torch)
        finally:
            FC.h2d_listener = None
        self.assertEqual(calls, [("to_gpu", 0, 256), ("to_gpu", 256, 512), "sync"])   # queue every chunk, then wait once
        self.assertEqual(heard[0][0], 2 * BPC); self.assertEqual(heard[0][3], 2)


class TheRate(unittest.TestCase):
    def test_a_load_becomes_a_tier_c_sample(self):
        saved = dict(S._rates)
        try:
            S._rates["C"] = None
            with redirect_stdout(io.StringIO()):
                S.note_h2d_load(13 * BPC, 0.05, 0.22, 13)
            self.assertAlmostEqual(S._rates["C"], 13 * BPC / 0.27, delta=1.0)
            self.assertAlmostEqual(S.cpu_rate(S._rates["C"]), 13 * BPC / 0.27, delta=1.0)    # below the link: used as measured
            self.assertEqual(S.cpu_rate(50e9), S.H2D_BPS)                                       # never faster than the link
        finally:
            S._rates.clear(); S._rates.update(saved)

    def test_on_the_ssd_part_carries_its_cpu_to_gpu_stage(self):
        old = S.CPU_LIVE
        try:
            S.CPU_LIVE = True
            c = S._cands(26 * 256, 13, 13, 256, BPC, 285, 0.8e9, 2.198e9, 0.05)
            self.assertAlmostEqual(c[2][2] - c[1][2], 0.05 + 13 * BPC / 2.198e9 + 13 * BPC / 0.8e9, places=9)
            self.assertAlmostEqual(c[1][2], 13 * BPC / 0.8e9, places=9)                         # the CPU cut at the measured rate
            c0 = S._cands(13 * 256, 13, 0, 256, BPC, 285, 0.8e9, 2.198e9, 0.05)                 # no SSD part: nothing added
            self.assertEqual(c0[2][2], c0[1][2])
        finally:
            S.CPU_LIVE = old


class TheRateOfTheLastLoads(unittest.TestCase):
    """12-16, step 21b: with RLKV_SCHED_CPU_LIVE_NOW the CPU tier's rate is the bytes over the seconds of the last window's loads."""
    def setUp(self):
        self.saved = (dict(S._rates), S.CPU_LIVE_NOW, list(S._c_loads)); S._c_loads.clear(); S._rates["C"] = None

    def tearDown(self):
        S._rates.clear(); S._rates.update(self.saved[0]); S.CPU_LIVE_NOW = self.saved[1]; S._c_loads.clear(); S._c_loads.extend(self.saved[2])

    @staticmethod
    def load(seconds, n=1):
        with redirect_stdout(io.StringIO()):
            for _ in range(n):
                S.note_h2d_load(13 * BPC, seconds, 0.0, 13)

    def test_off_by_default_and_only_with_the_live_price(self):
        self.assertFalse(S.CPU_LIVE_NOW)
        self.load(0.02, 3)
        self.assertEqual(len(S._c_loads), 0); self.assertEqual(S.held_rate("C"), S._rates["C"])
        import subprocess
        for live, want in (("0", "False"), ("1", "True")):
            r = subprocess.run([sys.executable, "-c", "import rlkv_sched_rule as S; print(S.CPU_LIVE_NOW)"], capture_output=True, text=True,
                               env={**os.environ, "PYTHONPATH": HOOK, "RLKV_SCHED_CPU_LIVE": live, "RLKV_SCHED_CPU_LIVE_NOW": "1"})
            self.assertEqual(r.stdout.split()[-1], want, r.stderr)

    def test_a_cpu_that_turns_busy_is_priced_within_the_window(self):
        """Ten quiet loads (9 GB/s), 25 s later two busy ones (0.8 GB/s): the average still says several GB/s, the window says 0.8."""
        S.CPU_LIVE_NOW = True
        fast, slow = 13 * BPC / 9e9, 13 * BPC / 0.8e9
        self.load(fast, 10)
        S._c_loads = type(S._c_loads)(((t - 25, b, s) for t, b, s in S._c_loads), maxlen=1024)
        self.load(slow, 2)
        self.assertGreater(S._rates["C"], 7e9)
        self.assertAlmostEqual(S.held_rate("C") / 0.8e9, 1.0, places=3)

    def test_the_window_weighs_seconds_not_rates(self):
        S.CPU_LIVE_NOW = True
        self.load(0.02); self.load(0.28)
        self.assertAlmostEqual(S.held_rate("C"), 2 * 13 * BPC / 0.30, delta=1.0)

    def test_with_one_old_load_it_is_that_load_whatever_its_age(self):
        S.CPU_LIVE_NOW = True
        self.load(0.02, 5); self.load(0.28)
        S._c_loads = type(S._c_loads)(((t - 500, b, s) for t, b, s in S._c_loads), maxlen=1024)
        self.assertAlmostEqual(S.held_rate("C"), 13 * BPC / 0.28, delta=1.0)

    def test_the_published_record_carries_it(self):
        S.CPU_LIVE_NOW = True
        self.load(0.02, 5); self.load(0.28, 2)
        import json
        S.publish(7)
        rec = json.load(open(S._path(7)))
        self.assertAlmostEqual(rec["r_c_bps"] / S.held_rate("C"), 1.0, places=3)
        self.assertGreater(abs(rec["r_c_bps"] - S._rates["C"]), 1e8)

    def test_the_banner(self):
        self.assertIn("RLKV: SCHED CPU LIVE NOW ACTIVE window_s=", SRC_S)


class TheProvenance(unittest.TestCase):
    def test_banners_and_flags(self):
        self.assertIn('CPU_LIVE = os.environ.get("RLKV_SCHED_CPU_LIVE", "0") == "1"', SRC_S)
        self.assertIn('CPU_LIVE = os.environ.get("RLKV_SCHED_CPU_LIVE", "0") == "1"', SRC_F)
        self.assertIn("RLKV: SCHED CPU LIVE ACTIVE", SRC_S)
        self.assertIn("RLKV H2D TIMER ACTIVE", SRC_F)
        self.assertIn("_fc.h2d_listener = note_h2d_load", SRC_S)


if __name__ == "__main__":
    unittest.main()
