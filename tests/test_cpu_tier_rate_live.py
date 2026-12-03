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


class TheProvenance(unittest.TestCase):
    def test_banners_and_flags(self):
        self.assertIn('CPU_LIVE = os.environ.get("RLKV_SCHED_CPU_LIVE", "0") == "1"', SRC_S)
        self.assertIn('CPU_LIVE = os.environ.get("RLKV_SCHED_CPU_LIVE", "0") == "1"', SRC_F)
        self.assertIn("RLKV: SCHED CPU LIVE ACTIVE", SRC_S)
        self.assertIn("RLKV H2D TIMER ACTIVE", SRC_F)
        self.assertIn("_fc.h2d_listener = note_h2d_load", SRC_S)


if __name__ == "__main__":
    unittest.main()
