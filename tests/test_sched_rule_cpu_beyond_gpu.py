"""T194 (10-25) -- the CPU part counted BEYOND the GPU's prefix. The worker counts a hit's CPU / disk chunks (h_c / h_s) from token 0,
the CPU chunks taken as the prefix; the rule's cut is applied beyond num_computed, the tokens vLLM's GPU prefix cache holds. In T190's
Llama-2 trace arms the GPU held the CPU chunks in 142 of 144 and 132 of 134 "CPU part" decisions (gpu = 512, hC = 2), so the "CPU
part" loaded was the next chunks, from the SSD, priced at the link rate (9 ms) and measured at 328-382 ms. With
RLKV_SCHED_CPU_BEYOND_GPU=1 the GPU-covered chunks come off the CPU count, then the disk count, before the cuts are priced. Off by
default (every arm before T194 unchanged); the decision line keeps the raw counts and adds the adjusted ones; banner under its variable."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "lmcache_hook")
sys.path.insert(0, HOOK)
import rlkv_sched_rule as S  # noqa: E402

CH = 256
MB = 1 << 20


class TheCounts(unittest.TestCase):
    def test_off_by_default(self):
        self.assertFalse(S.CPU_BEYOND_GPU)

    def test_the_gpu_covered_chunks_come_off_the_cpu_count_then_the_disk_count(self):
        self.assertEqual(S.beyond_gpu(2, 2, 512, CH), (0, 2))        # T190 req 126: hC=2 hS=2 gpu=512 -> no CPU part beyond the GPU
        self.assertEqual(S.beyond_gpu(2, 18, 512, CH), (0, 18))      # T190 req 368: the 16-18 SSD chunks stay
        self.assertEqual(S.beyond_gpu(4, 4, 512, CH), (2, 4))        # a CPU part longer than the GPU's: its tail is a real CPU part
        self.assertEqual(S.beyond_gpu(2, 4, 1024, CH), (0, 2))       # the GPU past the CPU chunks: the disk count shrinks too
        self.assertEqual(S.beyond_gpu(2, 2, 2048, CH), (0, 0))       # the GPU holds the whole hit
        self.assertEqual(S.beyond_gpu(3, 5, 0, CH), (3, 5))          # nothing on the GPU: the counts unchanged
        self.assertEqual(S.beyond_gpu(3, 5, 200, CH), (3, 5))        # less than one chunk on the GPU: no whole chunk covered
        self.assertEqual(S.beyond_gpu(None, None, 512, CH), (0, 0))

    def test_t190s_cpu_cut_and_what_it_becomes(self):
        """req 368 of lm_t0lz_mc: hits 5,120, gpu 512, hC 2, hS 18, p 391 us, rS 900 MB/s, the CPU part at the link rate. The raw counts
        price a 512-token 'CPU part' at about 9 ms and pick it (cut 512, class cpu); beyond the GPU there is no CPU part, so the cpu cut
        is the same tokens as recompute and the choice is between recomputing and loading the 18 SSD chunks."""
        hits_beyond = 5120 - 512
        bpc = 128 * MB                                                 # Llama-2: 512 KB a token, 256-token chunks (both ranks)
        raw = S._cands(hits_beyond, 2, 18, CH, bpc, 391, 0, 900e6, 0.517, None)
        self.assertEqual(raw[1][0], 512); self.assertLess(raw[1][2], 0.05)     # the raw "CPU part": 512 tokens priced under 50 ms
        c, d = S.beyond_gpu(2, 18, 512, CH)
        fixed = S._cands(hits_beyond, c, d, CH, bpc, 391, 0, 900e6, 0.517, None)
        self.assertEqual(fixed[1][0], 0)                               # no CPU part beyond the GPU
        self.assertEqual(fixed[2][0], hits_beyond)                     # loading all = the 18 SSD chunks
        cut, cls, _tie, t_load, _t_rec = S.decide(hits_beyond, c, d, CH, bpc, 391, 0, 900e6, 0.517)
        self.assertIn(cls, ("recompute", "all"))                       # the phantom CPU part is no longer an option
        self.assertNotEqual((cut, cls), (512, "cpu"))


class TheDecisionPathAndTheBanner(unittest.TestCase):
    def test_the_wiring(self):
        src = open(os.path.join(HOOK, "rlkv_sched_rule.py")).read()
        self.assertIn('CPU_BEYOND_GPU = os.environ.get("RLKV_SCHED_CPU_BEYOND_GPU", "0") == "1"', src)
        # 11-28 (T274): applied to the counts read_split returned (the every-rank ones when RLKV_SCHED_CPU_EVERY_RANK is on)
        self.assertIn("h_c, h_s = beyond_gpu(h_c_e, h_s_e, num_computed, CHUNK)", src)
        # the adjustment comes BEFORE the cuts are priced
        self.assertLess(src.index("h_c, h_s = beyond_gpu(h_c_e, h_s_e, num_computed, CHUNK)"),
                        src.index("cut, cls, tie, t_load, t_rec = decide(hits_beyond, h_c, h_s, CHUNK"))
        # the decision line keeps the worker's raw counts (every reader of hC / hS unchanged) and carries the adjusted ones
        self.assertIn("% (lookup_id, L, num_computed, hits, h_c_raw, h_s_raw, p_us,", src)
        # 11-28 (T274, a1): APPENDED to the drive flag's fields (devq / hold / onset), which it used to replace
        self.assertIn('bg += " hCb=%d hSb=%d" % (h_c, h_s)', src); self.assertIn("coin += bg", src)
        self.assertNotIn('bg = " hCb=', src)
        self.assertIn("coin += _pf_note(lookup_id, h_c_raw, h_s_raw)", src)   # the preload's notes keep the raw counts
        self.assertIn("RLKV: SCHED CPU PART COUNTED BEYOND THE GPU PREFIX", src)
        self.assertIn("if wrapped and CPU_BEYOND_GPU:", src)
        for k in ("sched_beyond_gpu", "sched_beyond_gpu_cpu_chunks"):
            self.assertIn(k, S.stats)

    def test_the_variable_is_read_and_a_bare_import_is_quiet(self):
        code = "import rlkv_sched_rule as S; print('BEYOND', S.CPU_BEYOND_GPU)"
        base = dict(os.environ, PYTHONPATH=HOOK, RLKV_SCHED_RULE="1", RLKV_SCHED_KEY="t194test")
        on = subprocess.run([sys.executable, "-c", code], env=dict(base, RLKV_SCHED_CPU_BEYOND_GPU="1"), capture_output=True, text=True, timeout=120)
        off = subprocess.run([sys.executable, "-c", code], env=base, capture_output=True, text=True, timeout=120)
        self.assertEqual(on.returncode, 0, on.stderr[-400:]); self.assertEqual(off.returncode, 0, off.stderr[-400:])
        self.assertIn("BEYOND True", on.stdout); self.assertIn("BEYOND False", off.stdout)
        self.assertNotIn("COUNTED BEYOND THE GPU PREFIX", off.stdout + off.stderr)

    def test_the_variable_is_stamped(self):
        self.assertIn('"RLKV_SCHED_CPU_BEYOND_GPU"', open(os.path.join(REPO, "tools", "run", "provenance.py")).read())


if __name__ == "__main__":
    unittest.main()
