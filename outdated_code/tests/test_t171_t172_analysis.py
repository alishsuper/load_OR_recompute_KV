"""T171 / T172 (10-17) -- the off-GPU readings of the waiting queue. The FIFO reconstruction of T150's single promote thread; the
opportunity count and the bound; the verdict words; the registration precedes the reader; and, on the banked arms, the
reconstruction agrees with the readiness the logs record."""
import math
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t171_t172_analysis as A  # noqa: E402

NOTE = "docs/notes/t171_t172_queue_analyses_2026-10-17.md"


class TheReconstruction(unittest.TestCase):
    def test_one_thread_serves_in_enqueue_order_and_the_later_rank_counts(self):
        enq = [("rlkv000001", 100, 0.0), ("rlkv000002", 100, 0.0), ("rlkv000003", 0, 0.0)]
        arrival = {"rlkv000001": 0.0, "rlkv000002": 0.5, "rlkv000003": 0.6}
        done = {"Worker_TP0": [("rlkv000001", 1, 2.0), ("rlkv000002", 1, 1.0)],
                "Worker_TP1": [("rlkv000001", 1, 2.5), ("rlkv000002", 1, 0.5)]}
        c = A.fifo_finish(enq, done, arrival)
        self.assertEqual(c["rlkv000001"], 2.5)                       # TP1 finishes later
        self.assertEqual(c["rlkv000002"], 3.0)                       # TP0: starts at 2.0 (behind 1), +1.0; TP1: 2.5 + 0.5
        self.assertNotIn("rlkv000003", c)                            # no promotion line

    def test_an_opportunity_needs_a_ready_waiting_request_and_the_bound_weights_the_stall(self):
        a = dict(adm={"r1": 10.0, "r2": 12.0}, arrival={"r1": 0.0, "r2": 1.0},
                 c={"r1": math.inf, "r2": 5.0}, times={"r1": (0.0, 20.0), "r2": (1.0, 25.0)},
                 dec={"r1": {"hS": 3, "hits": 100}, "r2": {"hS": 0, "hits": 100}},
                 ret={"r1": (0, 2000.0, 100)}, n=10)
        rows, ub = A.t171(a)
        self.assertEqual(rows, [("r1", True, 2000.0, 2)])            # r2 waits, ready since 5.0; r1 itself is in the system (its own
        self.assertEqual(ub, 2000.0 * 2 / 10)                         # stall is part of the upper bound)

    def test_the_verdict_words(self):
        self.assertEqual(A.word172([0.0] * 50 + [1.0] * 50, [100.0] * 100), "within")
        self.assertEqual(A.word172([50.0] * 100, [100.0] * 100), "outside")
        self.assertEqual(A.verdict(["within", "within"], "within", "outside"), "CONFIRMS")
        self.assertEqual(A.verdict(["outside", "outside"], "within", "outside"), "REFUTES")
        self.assertEqual(A.verdict(["within", "outside"], "within", "outside"), "INCONCLUSIVE")


class TheRegistration(unittest.TestCase):
    def test_the_note_fixes_the_gate_and_the_band(self):
        with open(os.path.join(REPO, NOTE)) as fh:
            n = fh.read()
        for s in ("UB >= 300 ms", "+/- 0.10 x mean T_SSD", "`_promote_loop`", "before any number was computed"):
            self.assertIn(s, n, s)
        self.assertIn("2026-10-17", A.REGISTRATION)

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "serve_lmcache_lm_a5lf_s8b4.log")), "T165's logs not on this tree")
    def test_the_reconstruction_matches_the_logged_readiness(self):
        a = A.read_arm("lm_a5", "llama")
        r = A.t172(a, "lm_a5", "llama")
        self.assertGreaterEqual(r["agree"], 0.95)                    # 10-17: 98 % on a5


if __name__ == "__main__":
    unittest.main()
