"""Byte-dose instrument (RLKV_TIER_PAD_FACTOR): contract tests.

The instrument exists to make bytes-per-block a knob on ONE model, so the
fetch-vs-recompute crossover can be measured rather than inferred from two
models that differ in more than bytes. Its whole validity rests on one
property: **the KV data handed back to the engine must be byte-identical to
what was stored** -- the padding is transfer cost only, never data. If that
ever broke, the arm would silently corrupt the cache and the run would look
like a performance result instead of a correctness bug.

These are contract tests for a monkeypatch of vLLM's block I/O (project rule:
every monkeypatch ships with one), exercised against real files on disk.
"""
import importlib
import os
import tempfile
import unittest


class PadInstrumentTest(unittest.TestCase):
    BLOCK = 8192            # 512-aligned, multiple of the 4 KiB filler page

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._saved = os.environ.get("RLKV_TIER_PAD_FACTOR")

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("RLKV_TIER_PAD_FACTOR", None)
        else:
            os.environ["RLKV_TIER_PAD_FACTOR"] = self._saved
        # Restore vLLM's real I/O for any later test in the process.
        from vllm.v1.kv_offload.tiering.fs import io as vio
        from vllm.v1.kv_offload.tiering.fs import manager as mgr
        mgr.store_block, mgr.load_block = vio.store_block, vio.load_block

    def _install(self, factor):
        os.environ["RLKV_TIER_PAD_FACTOR"] = str(factor)
        import bounded_fs_tier
        importlib.reload(bounded_fs_tier)       # re-read the env constant
        bounded_fs_tier.install_pad_instrument()
        from vllm.v1.kv_offload.tiering.fs import manager as mgr
        return mgr.store_block, mgr.load_block

    def _payload(self):
        return bytes((i * 7 + 3) & 0xFF for i in range(self.BLOCK))

    def test_roundtrip_is_byte_identical_and_file_is_n_times_larger(self):
        """The property the whole experiment depends on."""
        store, load = self._install(4)
        path = os.path.join(self.tmp.name, "blk")
        payload = self._payload()
        store(path, memoryview(bytearray(payload)), 0, self.BLOCK)

        self.assertEqual(os.path.getsize(path), self.BLOCK * 4,
                         "padded object must be N x block_size on disk")

        dest = bytearray(self.BLOCK)
        load(path, memoryview(dest), 0, self.BLOCK)
        self.assertEqual(bytes(dest), payload,
                         "KV handed to the engine must be byte-identical")

    def test_factor_one_leaves_vllm_io_untouched(self):
        """The instrument must be inert unless deliberately switched on."""
        from vllm.v1.kv_offload.tiering.fs import io as vio
        from vllm.v1.kv_offload.tiering.fs import manager as mgr
        real_store, real_load = vio.store_block, vio.load_block
        mgr.store_block, mgr.load_block = real_store, real_load
        self._install(1)
        self.assertIs(mgr.store_block, real_store)
        self.assertIs(mgr.load_block, real_load)

    def test_padding_is_not_a_repeat_of_the_block(self):
        """Filler must be distinct bytes: a re-read of the same block could be
        served from the drive's own cache, and the arm would move fewer bytes
        than it claims."""
        store, _ = self._install(3)
        path = os.path.join(self.tmp.name, "blk2")
        payload = self._payload()
        store(path, memoryview(bytearray(payload)), 0, self.BLOCK)
        with open(path, "rb") as f:
            whole = f.read()
        self.assertEqual(whole[:self.BLOCK], payload)
        self.assertNotEqual(whole[self.BLOCK:2 * self.BLOCK], payload)
        self.assertNotEqual(whole[self.BLOCK:2 * self.BLOCK],
                            whole[2 * self.BLOCK:3 * self.BLOCK],
                            "filler slots must differ from each other too")

    def test_offset_slice_is_respected(self):
        """Loads write at the caller's offset inside a larger staging view."""
        store, load = self._install(2)
        path = os.path.join(self.tmp.name, "blk3")
        payload = self._payload()
        store(path, memoryview(bytearray(payload)), 0, self.BLOCK)
        big = bytearray(self.BLOCK * 3)
        load(path, memoryview(big), self.BLOCK, self.BLOCK)
        self.assertEqual(bytes(big[self.BLOCK:2 * self.BLOCK]), payload)
        self.assertEqual(bytes(big[:self.BLOCK]), bytes(self.BLOCK))   # untouched
        self.assertEqual(bytes(big[2 * self.BLOCK:]), bytes(self.BLOCK))


if __name__ == "__main__":
    unittest.main()
