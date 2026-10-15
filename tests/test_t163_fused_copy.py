"""T163 (10-15) -- the fused-layout copy fix (lmcache_hook/rlkv_fused_copy.py). CPU-only: the load and the store are exact
inverses on both fused layouts (NHD, HND) in vLLM 0.27.1's geometry; the load honours LMCache's skip of vLLM-cached tokens and
its -1 slots; the store reads exactly the slots asked; the fix is off unless RLKV_FUSED_COPY_FIX=1 and sitecustomize installs
it only then. The GPU behaviour (every byte verified, 74-87 % of the link) is the copy probe's (results/notes)."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "lmcache_hook"))
import rlkv_fused_copy as F  # noqa: E402

try:
    import torch
except ImportError:  # pragma: no cover
    torch = None

L, H, D, BS, NB = 3, 2, 4, 16, 8


def _caches(kind, gen):
    shape = (NB, BS, H, 2 * D) if kind == "NHD" else (NB, H, BS, 2 * D)
    return [torch.randn(shape, generator=gen) for _ in range(L)]


def _row(kind, t, slot):
    b, o = divmod(int(slot), BS)
    return t[b, o] if kind == "NHD" else t[b, :, o]                  # [H, 2D]


@unittest.skipIf(torch is None, "torch not in this environment")
class TheCopy(unittest.TestCase):
    def test_store_then_load_restores_every_layer_head_and_token_on_both_layouts(self):
        for kind in ("NHD", "HND"):
            gen = torch.Generator().manual_seed(163)
            kv = _caches(kind, gen)
            src = torch.tensor([17, 18, 19, 40, 41, 77, 78, 3])          # scattered source slots
            dst = torch.tensor([96, 97, 98, 99, 100, 101, 102, 103])     # a different block
            mt = torch.zeros((2, L, len(src), H * D))
            self.assertEqual(F.d2h(kind, kv, mt, src), len(src))
            for li in range(L):                                          # the memory object holds K plane, V plane
                for j, s in enumerate(src):
                    r = _row(kind, kv[li], s)
                    self.assertTrue(torch.equal(mt[0, li, j], r[:, :D].reshape(-1)), (kind, li, j))
                    self.assertTrue(torch.equal(mt[1, li, j], r[:, D:].reshape(-1)), (kind, li, j))
            for t in kv:
                for s in dst:
                    _row(kind, t, s).zero_()
            self.assertEqual(F.h2d(kind, kv, mt, dst), len(dst))
            for li in range(L):
                for s, d in zip(src, dst):
                    self.assertTrue(torch.equal(_row(kind, kv[li], d), _row(kind, kv[li], s)), (kind, li, int(s)))

    def test_the_load_skips_vllm_cached_tokens_and_empty_slots(self):
        kind = "NHD"
        kv = _caches(kind, torch.Generator().manual_seed(1))
        mt = torch.randn((2, L, 6, H * D), generator=torch.Generator().manual_seed(2))
        dst = torch.tensor([32, 33, 34, -1, 36, 37])
        before = [t.clone() for t in kv]
        self.assertEqual(F.h2d(kind, kv, mt, dst, skip=2), 3)            # tokens 0-1 skipped, token 3 has no slot
        for li in range(L):
            for j, s in enumerate(dst.tolist()):
                r = _row(kind, kv[li], s) if s >= 0 else None
                if j < 2:
                    self.assertTrue(torch.equal(r, _row(kind, before[li], s)), "a vLLM-cached token must not be written")
                elif s >= 0:
                    self.assertTrue(torch.equal(r[:, :D].reshape(-1), mt[0, li, j]))
                    self.assertTrue(torch.equal(r[:, D:].reshape(-1), mt[1, li, j]))

    def test_nothing_to_move(self):
        kv = _caches("HND", torch.Generator().manual_seed(3))
        self.assertEqual(F.h2d("HND", kv, torch.zeros((2, L, 2, H * D)), torch.tensor([-1, -1])), 0)
        self.assertEqual(F.d2h("HND", kv, torch.zeros((2, L, 2, H * D)), torch.tensor([-1, -1])), 0)


class TheInstall(unittest.TestCase):
    def test_off_by_default_and_installed_only_under_its_flag(self):
        self.assertFalse(F.ENABLED and os.environ.get("RLKV_FUSED_COPY_FIX", "0") != "1")
        site = open(os.path.join(REPO, "lmcache_hook", "sitecustomize.py")).read()
        self.assertIn('if os.environ.get("RLKV_FUSED_COPY_FIX", "0") == "1":', site)
        self.assertIn("rlkv_fused_copy.install_fused_copy_fix()", site)
        code = ("import sys; sys.path.insert(0, %r); import rlkv_fused_copy as F; print(F.install_fused_copy_fix())"
                % os.path.join(REPO, "lmcache_hook"))
        env = {k: v for k, v in os.environ.items() if k != "RLKV_FUSED_COPY_FIX"}
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(r.stdout.strip(), "False", r.stderr)


if __name__ == "__main__":
    unittest.main()
