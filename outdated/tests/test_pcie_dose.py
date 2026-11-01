"""PCIe byte-dose instrument (RLKV_PCIE_PAD_FACTOR): contract tests.

This instrument exists because the disk-leg one silently failed to test what it
was built for: an 8x dose moved CPU->GPU bytes by 1.04x, because padding inflates
the on-disk object while the engine is handed only the real block. That failure
was invisible for a day and cost a wrong falsification. So the properties below
are pinned explicitly, and the one that matters most is first:

    the REAL descriptors must reach swap_blocks_batch bit-for-bit unchanged.

If that ever broke, the arm would corrupt KV and the run would look like a
performance result instead of a correctness bug -- the same trap the disk
instrument's roundtrip test guards.

The GPU-side scratch allocation is stubbed out here so these run on a box whose
GPUs are busy with an arm; test_dose_smoke_gpu.py covers the real transfer.
"""
import importlib
import os
import subprocess
import sys
import unittest

import torch


def _load(factor, chunk=1 << 20, max_ops=8192, slots=32):
    os.environ["RLKV_PCIE_PAD_FACTOR"] = str(factor)
    os.environ["RLKV_PCIE_CHUNK_BYTES"] = str(chunk)
    os.environ["RLKV_PCIE_MAX_OPS"] = str(max_ops)
    os.environ["RLKV_PCIE_SLOTS"] = str(slots)
    import pcie_dose
    importlib.reload(pcie_dose)
    # Stub the CUDA scratch: descriptors are plain host int64, and the pointer
    # VALUES are all these tests need. Avoids opening a CUDA context on a busy box.
    def fake_state():
        hp, gp = 0x10_000_000, 0x20_000_000
        src = torch.empty(max_ops, dtype=torch.int64)
        dst = torch.empty(max_ops, dtype=torch.int64)
        siz = torch.empty(max_ops, dtype=torch.int64)
        for i in range(max_ops):
            slot = i % slots
            src[i], dst[i], siz[i] = hp + slot * chunk, gp + slot * chunk, chunk
        return dict(host=None, gpu=None, src=src, dst=dst, siz=siz, cat={})
    pcie_dose._make_dose_state = fake_state
    return pcie_dose


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, src, dst, sizes, *a, **kw):
        self.calls.append((src.clone(), dst.clone(), sizes.clone(), a, kw))


def _batch(n, size):
    return (torch.arange(1, n + 1, dtype=torch.int64) * 4096,
            torch.arange(1, n + 1, dtype=torch.int64) * 8192,
            torch.full((n,), size, dtype=torch.int64))


class PcieDoseTest(unittest.TestCase):
    def tearDown(self):
        for k in ("RLKV_PCIE_PAD_FACTOR", "RLKV_PCIE_CHUNK_BYTES",
                  "RLKV_PCIE_MAX_OPS", "RLKV_PCIE_SLOTS"):
            os.environ.pop(k, None)

    # -- the property the whole experiment depends on -----------------------
    def test_real_descriptors_pass_through_unchanged(self):
        m = _load(4)
        rec = Recorder()
        src, dst, siz = _batch(6, 1 << 20)
        m._wrap(rec)(src, dst, siz)
        got_src, got_dst, got_siz = rec.calls[0][:3]
        self.assertTrue(torch.equal(got_src[:6], src), "real src pointers altered")
        self.assertTrue(torch.equal(got_dst[:6], dst), "real dst pointers altered")
        self.assertTrue(torch.equal(got_siz[:6], siz), "real sizes altered")

    def test_filler_is_appended_not_substituted(self):
        m = _load(4)
        rec = Recorder()
        src, dst, siz = _batch(6, 1 << 20)
        m._wrap(rec)(src, dst, siz)
        self.assertGreater(rec.calls[0][0].numel(), 6, "batch did not grow")

    # -- the dose is the right SIZE (the disk instrument's exact failure) ---
    def test_total_bytes_are_factor_times_real(self):
        for factor in (2, 4, 8):
            with self.subTest(factor=factor):
                m = _load(factor)
                rec = Recorder()
                src, dst, siz = _batch(10, 1 << 20)          # 10 MiB real
                m._wrap(rec)(src, dst, siz)
                total = int(rec.calls[0][2].sum())
                real = int(siz.sum())
                self.assertAlmostEqual(total / real, factor, delta=0.02,
                                       msg=f"dose is {total/real:.2f}x, expected {factor}x")

    def test_factor_one_leaves_the_batch_untouched(self):
        m = _load(1)
        rec = Recorder()
        src, dst, siz = _batch(5, 1 << 20)
        m._wrap(rec)(src, dst, siz)
        self.assertEqual(rec.calls[0][0].numel(), 5)
        self.assertEqual(int(rec.calls[0][2].sum()), int(siz.sum()))

    def test_stores_are_never_dosed(self):
        """GPU->CPU is off the critical path; dosing it would confound the
        asymmetry the experiment measures."""
        m = _load(8)
        sentinel = object()
        import vllm.v1.kv_offload.cpu.gpu_worker as gw
        real_select = gw._select_swap_blocks_fn
        try:
            gw._select_swap_blocks_fn = lambda refs, gpu_to_cpu: sentinel
            m._installed = False
            m.install_pcie_dose()
            self.assertIs(gw._select_swap_blocks_fn([], True), sentinel,
                          "a store handler was wrapped")
            self.assertIsNot(gw._select_swap_blocks_fn([], False), sentinel,
                             "a load handler was NOT wrapped")
        finally:
            gw._select_swap_blocks_fn = real_select

    def test_filler_slots_are_distinct(self):
        """Successive filler ops must read different host regions, so nothing in
        the path can serve them from one cached page."""
        m = _load(8, slots=4)
        rec = Recorder()
        src, dst, siz = _batch(1, 4 << 20)      # 4 MiB real -> 28 filler ops
        m._wrap(rec)(src, dst, siz)
        filler = rec.calls[0][0][1:]
        self.assertGreater(len(set(filler.tolist())), 1, "all filler read one address")

    def test_empty_batch_passes_straight_through(self):
        m = _load(8)
        rec = Recorder()
        empty = torch.empty(0, dtype=torch.int64)
        m._wrap(rec)(empty, empty, empty)
        self.assertEqual(rec.calls[0][0].numel(), 0)

    def test_oversized_dose_is_clamped_and_counted(self):
        """A clamp means the arm under-dosed; it must be visible, not silent."""
        m = _load(8, max_ops=4)
        rec = Recorder()
        src, dst, siz = _batch(1, 64 << 20)     # would need 448 filler ops
        m._wrap(rec)(src, dst, siz)
        self.assertEqual(rec.calls[0][0].numel(), 5)
        self.assertGreater(m.STATS["clamped"], 0, "clamping was not recorded")

    def test_stats_track_the_dose(self):
        m = _load(4)
        rec = Recorder()
        src, dst, siz = _batch(8, 1 << 20)
        m._wrap(rec)(src, dst, siz)
        self.assertEqual(m.STATS["real_bytes"], 8 << 20)
        self.assertAlmostEqual(m.STATS["filler_bytes"] / m.STATS["real_bytes"], 3, delta=0.02)


class PcieHookTest(unittest.TestCase):
    """The hook must patch the WORKER process, not just this one.

    The disk instrument's failure was invisible because nobody checked the leg it
    actually moved. The equivalent failure here would be a patch applied in the
    engine-core process while the bytes cross PCIe in a TP worker -- an inert
    control, trap #7. These run a FRESH interpreter that imports vLLM normally.
    """
    REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def _probe(self, factor):
        env = dict(os.environ,
                   RLKV_PCIE_PAD_FACTOR=str(factor),
                   PYTHONPATH=f"{self.REPO}/pcie_hook:{self.REPO}")
        code = ("import vllm.v1.kv_offload.cpu.gpu_worker as gw;"
                "print('QN=' + gw._select_swap_blocks_fn.__qualname__)")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True,
                           text=True, env=env, timeout=600)
        line = [l for l in r.stdout.splitlines() if l.startswith("QN=")]
        self.assertTrue(line, f"probe produced no verdict: {r.stdout[-500:]} {r.stderr[-500:]}")
        return line[0][3:]

    def test_hook_wraps_the_worker_module_when_enabled(self):
        self.assertIn("install_pcie_dose", self._probe(8),
                      "the dose did NOT reach the module that moves the bytes")

    def test_hook_is_inert_at_factor_one(self):
        self.assertNotIn("install_pcie_dose", self._probe(1),
                         "a normal run was modified")


if __name__ == "__main__":
    unittest.main()
