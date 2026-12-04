"""tools/analysis/preload_pays.py (11-11): a preload pays when its read took less time than recomputing the hit; the share a test at the last
three preloads' rate would have started."""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import preload_pays as P  # noqa: E402


def log(ms_list, bytes_=218103808, p_us=250):
    dec = f"(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000001-0-a L=6000 hits=3328 p_us={p_us} class=cpu admit_ms=1\n"
    return dec + "".join(f"(Worker_TP0 pid=2) RLKV-PF-W req=cmpl-rlkv{i:06d}-0-a disk_keys=13 promoted=13 pinned=13 bytes={bytes_} ms={ms} pinned_total_gb=0.2\n"
                         for i, ms in enumerate(ms_list))


class TheTest(unittest.TestCase):
    def test_a_fast_drive_pays_and_a_slow_one_does_not(self):
        # 13 chunks x 256 tokens = 3,328 tokens at 250 us = 0.832 s to recompute the hit
        fast = P.read(log([100] * 30)); slow = P.read(log([5000] * 30))
        self.assertEqual((fast["paid"], fast["would_start"]), (1.0, 1.0))
        self.assertEqual(slow["paid"], 0.0); self.assertAlmostEqual(slow["would_start"], 1 / 30)      # only the first, before any rate is known
        self.assertAlmostEqual(fast["kv_kb_token_rank"], 218103808 / 13 / 256 / 1e3, places=3); self.assertEqual(fast["prefill_us_token"], 250)
        self.assertAlmostEqual(fast["mbps"], 218.103808 / 0.1, places=3)

    def test_the_test_follows_the_drive_with_a_lag_of_the_last_three(self):
        r = P.read(log([100] * 10 + [5000] * 10))
        self.assertEqual(r["paid"], 0.5)
        self.assertAlmostEqual(r["would_start"], 11 / 20)            # the first slow preload is still started at the fast rate

    def test_too_few_preloads_or_no_prefill_cost_is_not_read(self):
        self.assertIsNone(P.read(log([100] * 5))); self.assertIsNone(P.read("")); self.assertIsNone(P.read(log([100] * 30).split("\n", 1)[1]))

    def test_the_arms_on_record(self):
        rows = P.rows()
        if not rows:
            self.skipTest("the arms' serve logs are not on this tree")
        by = {r["arm"]: r for r in rows}
        if "lm_v7lp_s16b4" in by and "lm_g4tp_s32b4" in by:
            self.assertLess(by["lm_v7lp_s16b4"]["paid"], 0.3); self.assertGreater(by["lm_g4tp_s32b4"]["paid"], 0.9)


if __name__ == "__main__":
    unittest.main()
