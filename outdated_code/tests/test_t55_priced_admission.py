"""T55: the PRICED admission criterion -- the form C11 states and the code has never run (2026-09-10).

C11 says a block earns tier residency when the recompute it saves in expectation exceeds the write it costs.
What shipped is `touch >= N`, a constant. That gap IS risk 20, the highest open risk on the board, and this is
the arm that closes it:

    admit iff  P(reuse | touch) x (recompute - read) > write        <=>   P > theta = write / (recompute - read)

Nothing here is tuned. recompute is the prefill-seconds-per-token EMA the wait rule already measures, times this
run's tokens; read and write are bytes over this drive's measured service rate; and P(reuse | k) is counted
online from the engine's own sightings using the same definition as tools/sim_priced_admission.py, so the
off-engine number and the live arm mean the same quantity.

WHAT THESE TESTS ARE FOR. The failure this arm can actually have is not a wrong threshold -- it is running a
CONSTANT under a price's name. A cold start that never warms admits everything; a degenerate margin declines
everything; both look like a policy from outside and neither is one. Four previous arms in this project shipped
exactly that way, so every branch here is counted and every counter is pinned.
"""
import os
import sys
import threading
import unittest
from collections import Counter, OrderedDict

sys.argv = [sys.argv[0]]
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bounded_fs_tier  # noqa: E402
from bounded_fs_tier import BoundedFileSystemTierManager  # noqa: E402


class Ctx:
    req_id = "r1"


def tier(price=True, admit=2, min_n=3, block_mb=0.875):
    """NOTE: this fixture INJECTS _wait_prefill_s_per_token and _wait_svc_bps by hand.

    That is deliberate here -- these tests are about the price's ARITHMETIC -- but it is also exactly why
    the 09-10 cold-start failure reached an engine: production installs the prefill recorder only for a
    fetch-gate mode, T55 carries none, and no test noticed because every test supplied the value itself.
    tests/test_treatment_measurements_install.py pins the plumbing; this file pins the arithmetic.
    """
    t = object.__new__(BoundedFileSystemTierManager)
    t._resident = {}
    t._lock = threading.Lock()
    t.stats = {"loads": 0, "stores": 0, "store_failed": 0}
    t._capacity_blocks = None
    t._sync_lookup = True
    t._read_bypass = False
    t._fetch_gate_bytes = 0
    t._inflight_load_bytes = 0
    t._recent_hits = OrderedDict()
    t._recent_hits_ttl = 60.0
    t._store_backlog_cap = 4 * 1024**3
    t._inflight_store_bytes = 0
    t._synthetic_finished = []
    t._jobs = {}
    t._job_pins = Counter()
    t._block_size = int(block_mb * 1024 * 1024)
    t._admit_min_seen = admit
    t._admit_track = 500000
    t._seen = OrderedDict()
    t._admit_price = price
    t._reuse_num = {}
    t._reuse_den = {}
    t._admit_price_min_n = min_n
    t._wait_tokens_per_block = 16
    t._wait_prefill_s_per_token = None
    t._wait_svc_bps = None
    return t


def warm(t, key, times):
    """Drive the online estimator the way lookups do."""
    for _ in range(times):
        t._note_seen(key)


class TheEstimatorMatchesTheSimulatorsDefinition(unittest.TestCase):
    def test_p_of_reuse_counts_keys_that_came_back(self):
        """P(reuse|k) = (keys at k asked for AGAIN) / (keys that ever reached k)."""
        t = tier()
        warm(t, "a", 3)          # a reaches 1,2,3 -> den 1,2,3 ; num 1,2
        warm(t, "b", 1)          # b reaches 1     -> den 1
        self.assertEqual(t._reuse_den.get(1), 2, "two keys ever reached touch 1")
        self.assertEqual(t._reuse_num.get(1), 1, "one of them came back")
        self.assertEqual(t._reuse_den.get(2), 1)
        self.assertEqual(t._reuse_num.get(2), 1)
        self.assertIsNone(t._reuse_den.get(4))

    def test_it_is_off_unless_the_price_is_on(self):
        """REGRESSION GUARD: the estimator must not run, or cost anything, on a normal arm."""
        t = tier(price=False)
        warm(t, "a", 3)
        self.assertEqual(t._reuse_num, {})
        self.assertEqual(t._reuse_den, {})


class TheDecisionIsPriced(unittest.TestCase):
    def _priced(self, t, touch, nbytes=None):
        return t._priced_admit(touch, nbytes if nbytes is not None else t._block_size)

    def test_cold_start_admits_and_is_counted(self):
        """No measured prefill or service rate yet: admit (the permissive direction) and SAY so."""
        t = tier()
        self.assertTrue(self._priced(t, 5))
        self.assertEqual(t.stats["admit_price_cold"], 1)
        self.assertEqual(t.stats["admit_price_decisions"], 1)

    def test_a_thin_bucket_is_also_a_cold_start(self):
        """An estimate over three observations is not an estimate; it must not be priced against."""
        t = tier(min_n=200)
        t._wait_prefill_s_per_token = 300e-6
        t._wait_svc_bps = 1e9
        warm(t, "a", 2)
        self.assertTrue(self._priced(t, 1))
        self.assertEqual(t.stats["admit_price_cold"], 1)

    def test_a_high_reuse_bucket_is_admitted_and_a_low_one_declined(self):
        """The criterion must actually SEPARATE, or the arm is a constant wearing a price's name.

        Qwen's measured numbers: 16 tokens/block at 300 us/token = 4.8 ms recompute, 0.875 MB at 1 GB/s
        = 0.92 ms read and the same to write, so theta = 0.92 / (4.8 - 0.92) = 23.7%.
        """
        t = tier(min_n=2)
        t._wait_prefill_s_per_token = 300e-6
        t._wait_svc_bps = 1e9
        t._reuse_den[1] = 100; t._reuse_num[1] = 60      # P = 60% > theta -> admit
        t._reuse_den[9] = 100; t._reuse_num[9] = 5       # P =  5% < theta -> decline
        self.assertTrue(self._priced(t, 1), "a 60% reuse bucket was declined")
        self.assertFalse(self._priced(t, 9), "a 5% reuse bucket was admitted")
        self.assertEqual(t.stats.get("admit_price_cold", 0), 0, "neither decision should be a cold start")
        self.assertAlmostEqual(t.stats["admit_price_theta_milli"] / 1000.0, 0.237, places=2)

    def test_it_disagrees_with_the_touch_counter(self):
        """The registered gate: priced and touch>=2 must decide differently, or the pair answers nothing.

        theta is 23.7% and the workload's P(reuse|1) is 32%, so the price admits at touch 1 where the
        counter refuses -- which is the 41.7% disagreement the simulator measured on this trace.
        """
        t = tier(min_n=2)
        t._wait_prefill_s_per_token = 300e-6
        t._wait_svc_bps = 1e9
        t._reuse_den[1] = 1000; t._reuse_num[1] = 320    # the measured 32.0%
        priced = self._priced(t, 1)
        counter = 1 >= t._admit_min_seen
        self.assertTrue(priced, "the price should admit a 32% bucket against a 23.7% theta")
        self.assertFalse(counter, "touch>=2 refuses touch 1")
        self.assertNotEqual(priced, counter, "priced and counter agree; the pair would be an A/A")

    def test_a_degenerate_margin_declines_everything_and_says_so(self):
        """Llama-2's case: reading back costs more than recomputing, so the price says never write."""
        t = tier(min_n=2, block_mb=8)
        t._wait_prefill_s_per_token = 1e-6               # cheap recompute
        t._wait_svc_bps = 1e6                            # slow drive -> read dominates
        t._reuse_den[1] = 100; t._reuse_num[1] = 99
        self.assertFalse(self._priced(t, 1))
        self.assertEqual(t.stats["admit_price_degenerate"], 1)


class TheRegisteredDisagreementGate(unittest.TestCase):
    """T55 is INCONCLUSIVE below 10% disagreement, so the arm must MEASURE its own disagreement.

    Counted on the same decisions by the same engine -- what touch>=N would have said, beside what the price
    said -- rather than inferred by comparing two runs' totals, which is only a proxy for it.
    """

    def _store(self, t, jid, keys):
        from bounded_fs_tier import BoundedFileSystemTierManager as M

        class _J:
            def __init__(self, jid, keys):
                self.job_id = jid; self.keys = keys
                self.block_ids = list(range(len(keys))); self.req_context = Ctx()
        calls = []
        orig = M.__mro__[1].submit_store
        try:
            M.__mro__[1].submit_store = lambda self, j: calls.append(j)
            t.submit_store(_J(jid, keys))
        finally:
            M.__mro__[1].submit_store = orig
        return bool(calls)

    def test_the_arm_counts_where_it_differs_from_the_counter(self):
        t = tier(min_n=2)
        t._wait_prefill_s_per_token = 300e-6
        t._wait_svc_bps = 1e9
        t._admit_seen_at = OrderedDict(); t._admit_refs = 0
        t._admit_flip_frac = 0.0; t._admit_policy = None; t._admit_log_path = ""
        t._reuse_den[1] = 1000; t._reuse_num[1] = 320      # the measured 32% > theta 23.7% -> price admits
        warm(t, "k0", 1)                                    # touch 1: the counter (>=2) refuses
        self._store(t, 0, ["k0"])
        self.assertEqual(t.stats.get("admit_price_disagree", 0), 1,
                         "the price admitted where touch>=2 refused and it was not counted")
        self.assertEqual(t.stats.get("admit_price_agree", 0), 0)

    def test_agreement_is_counted_too_so_the_share_is_real(self):
        t = tier(min_n=2)
        t._wait_prefill_s_per_token = 300e-6
        t._wait_svc_bps = 1e9
        t._admit_seen_at = OrderedDict(); t._admit_refs = 0
        t._admit_flip_frac = 0.0; t._admit_policy = None; t._admit_log_path = ""
        t._reuse_den[2] = 1000; t._reuse_num[2] = 474      # 47.4% -> price admits; touch 2 -> counter admits too
        warm(t, "k1", 2)
        self._store(t, 1, ["k1"])
        self.assertEqual(t.stats.get("admit_price_agree", 0), 1)
        self.assertEqual(t.stats.get("admit_price_disagree", 0), 0)


class TheArmCannotBeAmbiguous(unittest.TestCase):
    def test_price_and_learned_policy_together_are_refused(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "bounded_fs_tier.py"), encoding="utf-8").read()
        blk = src.split("if self._admit_price:", 1)[1][:600]
        self.assertIn("raise RuntimeError", blk,
                      "two admitters can both replace the touch rule; that must be refused, not resolved")

    def test_loads_are_timed_in_priced_mode(self):
        """Without this _wait_svc_bps stays None, every decision is a cold start, and the arm is a constant.

        This is exactly how T58's measured arm ran twice over two nights without executing its own rule.
        """
        t = tier()
        self.assertTrue(t._times_loads, "loads are not timed, so the drive's rate is never measured")
        self.assertFalse(tier(price=False)._times_loads)

    def test_the_banner_is_a_warning_so_the_runner_can_grep_it(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "bounded_fs_tier.py"), encoding="utf-8").read()
        self.assertIn("PRICED STORE ADMISSION ACTIVE", src)
        i = src.index("PRICED STORE ADMISSION ACTIVE")
        self.assertIn("logger.warning", src[max(0, i - 200):i],
                      "the banner must be WARNING: T58 passed its own eye twice on a banner logged at INFO")


if __name__ == "__main__":
    unittest.main()


class TheReferenceClassWidensInsteadOfDefaulting(unittest.TestCase):
    """09-10 16:44: t55_priced_p2q was aborted at request 1,500 with 59% of decisions on the cold branch, and the
    effect gate was RIGHT -- the marginal cold share had flattened near 47%, not fallen. Touch counts have a long
    tail, each high count is individually rare, and those buckets never reached the 200-sample floor, so every
    decision in the tail admitted BY DEFAULT. Half the arm was a constant wearing a price's name.

    The estimator now widens the reference class instead. These tests pin the properties that matter: the exact
    bucket wins when it can, a sparse tail is priced rather than defaulted, and the window CONTAINS the touch
    count it is estimating for (pooling a rare high count into the mass of once-seen blocks would understate it).
    """

    def _tier(self, num, den):
        t = tier()                       # the file's own fixture, not a second one
        t._reuse_num = dict(num)
        t._reuse_den = dict(den)
        return t

    def test_the_exact_bucket_is_used_when_it_clears_the_floor(self):
        t = self._tier({2: 60}, {1: 5000, 2: 300, 3: 10})
        num, den, width = t._reuse_estimate(2, 200)
        self.assertEqual((num, den, width), (60, 300, 0), "a populated bucket must be used as-is")

    def test_a_sparse_tail_widens_rather_than_taking_the_cold_branch(self):
        """The failure: touch=40 has 3 sightings, so the old code admitted by default forever."""
        num = {k: k for k in range(1, 41)}
        den = {1: 5000, 2: 400}
        den.update({k: 3 for k in range(3, 41)})
        t = self._tier(num, den)
        n, d, width = t._reuse_estimate(40, 200)
        self.assertGreaterEqual(d, 200, "the tail still could not be priced, so it would default again")
        self.assertGreater(width, 0, "it should have had to widen")

    def test_the_window_always_contains_the_touch_count_it_estimates_for(self):
        num = {k: k for k in range(1, 41)}
        den = {1: 5000, 2: 400}
        den.update({k: 3 for k in range(3, 41)})
        t = self._tier(num, den)
        for touch in (3, 9, 25, 40):
            n, d, w = t._reuse_estimate(touch, 200)
            upper = sum(v for k, v in den.items() if k >= touch)
            self.assertGreaterEqual(d, upper,
                                    f"touch={touch}: the window dropped part of {{k >= touch}}, its own class")

    def test_it_starts_from_k_at_least_touch_and_only_then_walks_down(self):
        """{k >= touch} is the right reference class; the lower edge moves only when that is still short."""
        num = {5: 100, 6: 100, 7: 100}
        den = {1: 9999, 5: 120, 6: 120, 7: 120}
        t = self._tier(num, den)
        n, d, w = t._reuse_estimate(5, 200)
        self.assertEqual(d, 360, "it should have pooled 5,6,7 and stopped, not reached down to touch=1")
        self.assertEqual(w, 0, "widening upward is not a width step")

    def test_it_terminates_and_returns_the_full_pool_when_nothing_clears_the_floor(self):
        t = self._tier({1: 1}, {1: 5, 9: 2})
        n, d, w = t._reuse_estimate(9, 200)
        self.assertEqual(d, 7, "with too little data anywhere it must return the whole pool, not loop")

    def test_an_empty_history_is_still_a_cold_start(self):
        t = self._tier({}, {})
        n, d, w = t._reuse_estimate(3, 200)
        self.assertEqual((n, d), (0, 0), "nothing measured yet must still read as cold, not as a price")

    def test_a_decision_that_widened_is_counted_so_the_verify_can_see_it(self):
        t = tier()
        t._wait_prefill_s_per_token = 250e-6
        t._wait_svc_bps = 2e9
        t._reuse_num = {1: 400}
        t._reuse_den = {1: 1000, 40: 3}
        t._admit_price_min_n = 200
        t._priced_admit(40, 4 * 1024 * 1024)
        self.assertGreater(t.stats.get("admit_price_pooled", 0), 0,
                           "a widened decision must be countable, or the verify cannot tell a price from a default")
        self.assertEqual(t.stats.get("admit_price_cold", 0), 0, "it took the cold branch despite having data")
