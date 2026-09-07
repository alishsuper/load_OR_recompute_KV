"""Equal caps are not an A/A' when the arms run different gate MODES (2026-09-08, T41).

T41's pair -- their published Eq. 9 rule against ours -- came back PAIRING FAIL on the substrate check: 11.5 s/lookup
against 8.1, judged as "arms in different substrate states". It was not. The runner sets RLKV_FETCH_GATE_BYTES on BOTH
arms merely to switch the gate path on; the treatment is the MODE, and the two modes deferred 0 of 2,785 (mtds) and
1,250 of 2,689 (wait) loads. The checker ranked restrictiveness by the cap alone, saw the caps tie, concluded "same gate
on both sides, an A/A', judge it" and judged a ratio the treatment fully causes. T30's identical pair at a LARGER ratio
(1.46x) escaped only because its control carried no gate variable at all.

The fix ranks by MEASURED deferrals when the caps tie. These tests pin the three things that matter: T41 is explained,
a real A/A' is still judged, and a pair whose more-deferring arm is the SLOWER one still fails -- that is the confound
the check exists for and no amount of mode-awareness may excuse it.
"""
import importlib.util
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("cp_under_test", os.path.join(REPO, "tools", "check_pairing.py"))
cp = importlib.util.module_from_spec(_spec)
sys.modules["cp_under_test"] = cp
_spec.loader.exec_module(cp)

CAP = 268435456


class Ranking(unittest.TestCase):
    """_gate_explains_ratio: the more restrictive arm must be the faster one for the treatment to explain the ratio."""

    def test_equal_caps_with_different_deferrals_rank_by_what_was_measured(self):
        ca = cb = {"RLKV_FETCH_GATE_BYTES": CAP}
        # A deferred nothing and is slower; B deferred 1,319 and is faster -> the treatment explains it
        self.assertTrue(cp._gate_explains_ratio(ca, cb, 11.5, 8.1, 0, 1319))

    def test_the_confound_still_fails_when_the_deferring_arm_is_the_slower_one(self):
        ca = cb = {"RLKV_FETCH_GATE_BYTES": CAP}
        self.assertFalse(cp._gate_explains_ratio(ca, cb, 8.1, 11.5, 0, 1319),
                         "deferral can only LOWER an arm's wait; if the deferring arm is slower, judge the state")

    def test_a_real_a_over_a_prime_is_still_judged(self):
        ca = cb = {"RLKV_FETCH_GATE_BYTES": CAP}
        self.assertFalse(cp._gate_explains_ratio(ca, cb, 11.5, 8.1, 700, 700),
                         "identical deferrals means nothing separates the arms; the ratio must be judged")

    def test_no_measurement_keeps_the_old_conservative_answer(self):
        ca = cb = {"RLKV_FETCH_GATE_BYTES": CAP}
        self.assertFalse(cp._gate_explains_ratio(ca, cb, 11.5, 8.1, None, None),
                         "the fix may never relax the check on data it cannot see")

    def test_the_cap_branch_is_unchanged_where_caps_differ(self):
        self.assertTrue(cp._gate_explains_ratio({}, {"RLKV_FETCH_GATE_BYTES": CAP}, 11.6, 7.9))
        self.assertFalse(cp._gate_explains_ratio({}, {"RLKV_FETCH_GATE_BYTES": CAP}, 7.9, 11.6))


class DeferralReader(unittest.TestCase):
    def log(self, body):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "logs"))
        open(os.path.join(d, "logs", "serve_standard_lru_x.log"), "w").write(body)
        open(os.path.join(d, "x.json"), "w").write("{}")
        cwd = os.getcwd()
        os.chdir(d)
        try:
            return cp._deferred_loads("x.json")
        finally:
            os.chdir(cwd)

    def test_the_explicit_counter_is_used_when_present(self):
        self.assertEqual(self.log("RLKV-SSD tier=/t loads=10 wait_defer=7 fetch_gate_deferred=9\n"), 9)

    def test_decisions_minus_fetches_covers_a_mode_that_omits_a_zero_defer_key(self):
        """mtds prints mtds_decisions and mtds_fetch and no defer key at all when it declined nothing."""
        self.assertEqual(self.log("RLKV-SSD tier=/t loads=99 mtds_decisions=2785 mtds_fetch=2785\n"), 0)

    def test_a_partial_mode_counter_still_reads(self):
        self.assertEqual(self.log("RLKV-SSD tier=/t mtds_decisions=2785 mtds_fetch=2000\n"), 785)

    def test_a_cold_fetch_counter_is_not_mistaken_for_the_fetch_count(self):
        v = self.log("RLKV-SSD tier=/t wait_decisions=2689 wait_cold_fetch=1 wait_fetch=1439\n")
        self.assertEqual(v, 2689 - 1439)

    def test_no_log_means_no_answer_rather_than_a_guess(self):
        self.assertIsNone(cp._deferred_loads("/nonexistent/arm_that_never_ran.json"))

    def test_the_last_stats_line_wins(self):
        body = ("RLKV-SSD tier=/t fetch_gate_deferred=1\n"
                "RLKV-SSD tier=/t fetch_gate_deferred=1319\n")
        self.assertEqual(self.log(body), 1319)


class RealPairs(unittest.TestCase):
    """The banked arms themselves, so a later edit that moves these verdicts fails here."""

    def setUp(self):
        self.main = "/home/alisher/RL_KV"
        if not os.path.exists(os.path.join(self.main, "results/prefetch_ceiling/mtds_m6.json")):
            self.skipTest("T41's arms are not in this checkout")
        self.cwd = os.getcwd()
        os.chdir(self.main)

    def tearDown(self):
        os.chdir(self.cwd)

    def verdict(self, a, b):
        out = []
        cp.check_substrate(f"results/prefetch_ceiling/{a}.json", f"results/prefetch_ceiling/{b}.json",
                           lambda n, lvl, msg: out.append((lvl, msg)))
        return out[0]

    def test_t41_is_explained_by_its_treatment(self):
        lvl, msg = self.verdict("mtds_m6", "wait_m6")
        self.assertEqual(lvl, "NOTE")
        self.assertIn("closed loop", msg)

    def test_t30_is_unchanged(self):
        lvl, msg = self.verdict("belady_rec_w6l", "wait_w6l")
        self.assertEqual(lvl, "NOTE")

    def test_the_measured_deferrals_are_what_separate_t41s_arms(self):
        self.assertEqual(cp._deferred_loads("results/prefetch_ceiling/mtds_m6.json"), 0)
        self.assertGreater(cp._deferred_loads("results/prefetch_ceiling/wait_m6.json"), 1000)


if __name__ == "__main__":
    unittest.main()
