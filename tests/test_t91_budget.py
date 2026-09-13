"""T91: the learner prices its own footprint -- a self-rising bar on deferring inversions while its excess deferral over
the rule exceeds a budget (2026-09-13).

T89 measured the externality as a convex curve (~1 s per excess deferral within 10 points of the rule, ~4.4 s beyond 20)
and T90 showed a FIXED bar bounds nothing. These tests pin: off by default (T80/T90 unchanged); refusals; the excess is
counted on every sticky priced decision from the rule's own answer and the learner's; the bar rises while the excess is
above the budget and falls back to 0 below it; only DEFERRING inversions pay it; a fetching inversion never does; the
banner; the stamps; the preflight wiring.
"""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO); sys.path.insert(0, os.path.join(REPO, "tests"))
from bounded_fs_tier import gate_config_from_env, online_policy_state    # noqa: E402
import test_t68_restricted_policy as T68T                                # noqa: E402
from test_t79_live_quantiles import go                                   # noqa: E402
from test_t89_t90 import priced_learner, seed_stats                      # noqa: E402

MB = T68T.MB
SRC = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()


def budgeted(budget, eta=0.5, price_ms=0):
    t = priced_learner(price_ms)
    o = t._wait_policy_online
    o["eps"] = 1e-9; o["eps_locked"] = 0.0          # no coin: every decision is greedy
    o["budget"] = budget; o["eta"] = eta; o["bar_s"] = 0.0
    o["n_dec"] = 0; o["n_defer_learner"] = 0; o["n_defer_rule"] = 0
    o["window"].extend([1e6] * 20)                   # every decision ranks in q0
    return t


def plain():
    p = T68T.wait_tier(); p._wait_policy = None; p._wait_policy_online = None; return p


class Config(unittest.TestCase):
    def test_off_by_default(self):
        g = gate_config_from_env({"RLKV_WAIT_POLICY_ONLINE": "1"})
        self.assertEqual(g["wait_policy_excess_budget"], -1.0); self.assertEqual(g["wait_policy_excess_eta"], 0.5)
        o = online_policy_state(0.2, 10, 500, 100, 80, 300)
        self.assertNotIn("budget", o)

    def test_parsed_when_set(self):
        g = gate_config_from_env({"RLKV_WAIT_POLICY_EXCESS_BUDGET": "0.08", "RLKV_WAIT_POLICY_EXCESS_ETA": "0.25"})
        self.assertEqual((g["wait_policy_excess_budget"], g["wait_policy_excess_eta"]), (0.08, 0.25))

    def test_refusals_in_the_source(self):
        blk = SRC.split('_bud = float(_g.get("wait_policy_excess_budget")', 1)[1][:700]
        self.assertIn("a fraction of decisions, not points", blk)
        self.assertIn("cannot be negative", blk)

    def test_stamped(self):
        with open(os.path.join(REPO, "tools", "provenance.py")) as fh:
            src = fh.read()
        for k in ("RLKV_WAIT_POLICY_EXCESS_BUDGET", "RLKV_WAIT_POLICY_EXCESS_ETA"):
            self.assertIn(f'"{k}"', src, k)

    def test_preflight_wires_it(self):
        with open(os.path.join(REPO, "tools", "treatment_preflight.py")) as fh:
            src = fh.read()
        self.assertIn('tier._wait_policy_online["budget"]', src)


class TheExcess(unittest.TestCase):
    def test_counted_from_the_rules_answer_and_the_learners(self):
        t = budgeted(budget=0.5)                                  # a budget nobody reaches
        seed_stats(t, 0, follow=[8.0] * 10, invert=[4.0] * 10)    # est +4 s: the learner inverts
        for i in range(4):
            go(t, f"a{i}", inflight=0)                            # the rule FETCHES, the learner defers
        o = t._wait_policy_online
        self.assertEqual((o["n_dec"], o["n_defer_rule"], o["n_defer_learner"]), (4, 0, 4))

    def test_a_learner_that_follows_the_rule_has_zero_excess(self):
        t = budgeted(budget=0.05)
        seed_stats(t, 0, follow=[4.0] * 10, invert=[8.0] * 10)    # est -4 s: follow
        for i in range(6):
            go(t, f"b{i}", inflight=900 * MB)                     # the rule DEFERS; the learner follows
        o = t._wait_policy_online
        self.assertEqual(o["n_defer_rule"], o["n_defer_learner"]); self.assertEqual(o["bar_s"], 0.0)


class TheBar(unittest.TestCase):
    def test_it_rises_while_the_excess_exceeds_the_budget_and_blocks_deferring_inversions(self):
        t = budgeted(budget=0.10, eta=2.0)
        seed_stats(t, 0, follow=[8.0] * 10, invert=[6.0] * 10)    # est +2 s
        p = plain()
        inverted = []
        for i in range(30):
            inverted.append(go(t, f"c{i}", inflight=0) != go(p, f"c{i}", inflight=0))
        o = t._wait_policy_online
        self.assertTrue(inverted[0], "the first inversion is free: no excess yet")
        self.assertGreater(o["bar_s"], 2.0, "after ~30 inversions the bar has risen past the 2 s estimate")
        self.assertFalse(inverted[-1], "the last decisions follow the rule: the bar exceeds the estimate")
        self.assertLess(sum(inverted), 30)

    def test_it_falls_back_to_zero_while_the_excess_is_under_the_budget(self):
        t = budgeted(budget=0.10, eta=2.0); o = t._wait_policy_online
        o["bar_s"] = 5.0; o["n_dec"] = 100; o["n_defer_rule"] = 50; o["n_defer_learner"] = 50   # excess 0 < budget
        seed_stats(t, 0, follow=[8.0] * 10, invert=[6.0] * 10)
        for i in range(10):
            go(t, f"d{i}", inflight=900 * MB)                     # rule defers; inverting would FETCH: never charged
        self.assertLess(o["bar_s"], 5.0)                          # the bar decays while under budget
        self.assertGreaterEqual(o["bar_s"], 0.0)

    def test_a_fetching_inversion_is_never_charged(self):
        t = budgeted(budget=0.01, eta=2.0); o = t._wait_policy_online
        o["bar_s"] = 100.0                                        # an absurd bar
        t._wait_policy_online["window"].clear(); t._wait_policy_online["window"].extend([-1e6] * 20)   # rank at the top: q4
        seed_stats(t, 4, follow=[8.0] * 10, invert=[4.0] * 10)    # est +4 s
        p = plain()
        self.assertTrue(go(p, "e", inflight=900 * MB), "the fixture must DEFER here")
        self.assertNotEqual(go(t, "e", inflight=900 * MB), go(p, "e", inflight=900 * MB),
                            "inverting a deferral into a fetch relieves the queue and pays no bar")

    def test_the_fixed_price_and_the_self_bar_combine_as_a_max(self):
        blk = SRC.split('_bar = _onl.get("price_s", 0.0)', 1)[1][:900]
        self.assertIn('_bar = max(_bar, _onl["bar_s"])', blk)

    def test_the_stats_report_the_excess_and_the_bar(self):
        t = budgeted(budget=0.10, eta=2.0)
        seed_stats(t, 0, follow=[8.0] * 10, invert=[6.0] * 10)
        for i in range(5):
            go(t, f"f{i}", inflight=0)
        self.assertIn("wait_policy_excess_milli", t.stats); self.assertIn("wait_policy_bar_milli", t.stats)


class TheBanner(unittest.TestCase):
    def test_it_names_the_mechanism(self):
        blk = SRC.split('if _o.get("budget") is not None:', 1)[1][:900]
        self.assertIn("ONLINE POLICY EXCESS BUDGET ACTIVE", blk); self.assertIn("prices its own footprint", blk)

    def test_the_effect_gate_reports_it(self):
        with open(os.path.join(REPO, "tools", "effect_gate.py")) as fh:
            self.assertIn("EXCESS BUDGET ACTIVE", fh.read())


if __name__ == "__main__":
    unittest.main()
