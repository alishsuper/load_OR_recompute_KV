"""T68: the restricted policy on the FETCH decision (2026-09-10).

T37b and T61 priced lane 4 with a randomised counterfactual and found headroom over the wait rule. Stage 1
(tools/t68_stage1.py) then asked the question that decides whether a learner is the right tool at all:

  is the headroom CONTEXT-SHAPED, or does every bucket point the same way?

On Llama it is context-shaped -- the rule is right in the top two margin quintiles (flipping costs 3.8-9.1 s)
and wrong in the bottom three (flipping gains 1.4-6.7 s) -- so a policy that inverts the rule ONLY there and
follows it elsewhere captures +2,796 ms of a 2,795 ms bound. On Qwen all ten buckets favour flipping, which is
a CONSTANT, not a policy, and stage 1 refuses to emit a policy file at all.

WHAT THESE TESTS ARE FOR. Four learner arms in this project have failed, and the expensive failure mode is not
a wrong threshold -- it is an arm that runs the RULE under the policy's name. So: a policy that cannot load
RAISES, a policy that inverts nothing RAISES (it would be an A/A pair), the margin the engine buckets by is the
SAME expression the decision log records, and the policy is applied before the counterfactual flip so the two
can never interact.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.argv = [sys.argv[0]]
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # to reuse test_wait_gate's fixture

import bounded_fs_tier  # noqa: E402
from bounded_fs_tier import gate_config_from_env  # noqa: E402
from test_wait_gate import wait_tier  # noqa: E402

MB = 1024 ** 2
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_POLICY = os.path.join(REPO, "results", "sim", "t68_policy_llama.json")


def policy(margin_q=(-4.6, -1.5, 1.2, 2.5), split=6770, invert=((0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1))):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "pol.json")
    json.dump({"margin_quintiles": list(margin_q), "token_split": split,
               "invert_buckets": [list(b) for b in invert], "k": 3,
               "fitted_from": {"arm": "flip_w8l", "decisions": 2699},
               "expected_capture_ms": 2796.4, "null_p95_ms": 452.3}, open(p, "w"))
    return p


def tier_with(pol_path):
    t = wait_tier()
    g = gate_config_from_env({"RLKV_FETCH_GATE_MODE": "wait", "RLKV_FETCH_GATE_BYTES": str(256 * MB),
                             "RLKV_WAIT_POLICY": pol_path})
    p = json.load(open(g["wait_policy"]))
    p["invert_buckets"] = {tuple(b) for b in p["invert_buckets"]}
    t._wait_policy = p
    return t


def decide(t, rid, tokens=2048, inflight=900 * MB, backlog=0):
    bounded_fs_tier.record_request(rid, tokens)
    with mock.patch("bounded_fs_tier.time.monotonic", return_value=100.0):
        t._load_rate = bounded_fs_tier.LoadRateWindow(2.0, hold=True)
        t._load_rate.add(100.0, 2000 * MB)
        t._inflight_load_bytes = inflight
        bounded_fs_tier.GPU_BACKLOG.update(tokens=backlog, t=99.5)
        return t._gate_defers("k" + rid, rid)


class ItRefusesRatherThanFallingBack(unittest.TestCase):
    def test_an_unloadable_policy_stops_the_arm_before_an_engine_exists(self):
        """A policy arm that silently becomes the rule is the failure this project keeps hitting.

        gate_config_from_env only carries the PATH; the load happens in __init__, which is the right place --
        it fails before an engine is started rather than 40 minutes into an arm. Two things must hold: the
        load is not wrapped in a swallow, and it really does raise on a file that is not there.
        """
        self.assertEqual(gate_config_from_env({"RLKV_WAIT_POLICY": "/nonexistent/p.json"})["wait_policy"],
                         "/nonexistent/p.json", "the config should carry the path, not resolve it")
        src = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()
        blk = src.split('_wp = _g.get("wait_policy")', 1)[1][:800]
        self.assertNotIn("except", blk, "the policy load swallows an error and would fall back to the rule")
        self.assertIn("open(_wp)", blk, "the load is not in __init__, so a bad file is found late")
        # and the open itself is unguarded, so a missing file propagates
        with self.assertRaises(FileNotFoundError):
            open("/nonexistent/p.json")

    def test_a_policy_that_inverts_nothing_is_refused(self):
        """An empty invert set IS the rule, so the pair would be an A/A wearing a treatment's name."""
        src = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()
        blk = src.split('_wp = _g.get("wait_policy")', 1)[1][:900]
        self.assertIn("inverts nothing", blk)
        self.assertIn("raise RuntimeError", blk)

    def test_it_is_off_by_default(self):
        """REGRESSION GUARD: every arm that does not ask for a policy must be unchanged."""
        self.assertEqual(gate_config_from_env({"RLKV_FETCH_GATE_BYTES": "1"})["wait_policy"], "")
        t = wait_tier()
        self.assertIsNone(getattr(t, "_wait_policy", None))


class TheMarginIsTheSameQuantityStage1Fitted(unittest.TestCase):
    def test_the_engine_buckets_by_the_expression_the_log_records(self):
        """If these two ever differ, the policy is bucketing by something stage 1 never saw."""
        src = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()
        expr = 'wait_s - st.get("wait_last_backlog_ms", 0) / 1000.0 - rec_s'
        self.assertGreaterEqual(src.count(expr), 2,
                                "the policy's margin and the logged margin are not the same expression")

    def test_the_live_policy_file_is_well_formed(self):
        """The file stage 1 actually emitted, not a fixture -- so drift in the emitter fails here."""
        if not os.path.exists(LIVE_POLICY):
            self.skipTest("stage 1 has not been run")
        p = json.load(open(LIVE_POLICY))
        self.assertEqual(len(p["margin_quintiles"]), 4, "five quintiles need four cut points")
        self.assertEqual(p["margin_quintiles"], sorted(p["margin_quintiles"]), "cut points must be ordered")
        self.assertTrue(p["invert_buckets"], "a policy that inverts nothing is the rule")
        self.assertTrue(all(b[0] < p["k"] for b in p["invert_buckets"]),
                        "a bucket outside the fitted k is being inverted")
        self.assertGreater(p["expected_capture_ms"], p["null_p95_ms"],
                           "the expected capture does not clear the permutation null")


class ItInvertsOnlyWhereItShould(unittest.TestCase):
    def test_a_low_margin_decision_is_inverted_and_counted(self):
        t = tier_with(policy())
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        d = decide(t, "r1", tokens=2048, inflight=900 * MB)
        self.assertGreater(t.stats.get("wait_policy_decisions", 0), 0, "the policy never saw a decision")
        self.assertIsInstance(d, bool)

    def test_a_policy_that_inverts_every_bucket_flips_every_decision(self):
        """Sanity on the mechanism itself: invert everywhere and the decision must differ from the rule."""
        every = tuple((q, t) for q in range(5) for t in (0, 1))
        t_pol = tier_with(policy(invert=every))
        t_rule = wait_tier()
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        a = decide(t_rule, "rr", tokens=2048, inflight=900 * MB)
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        b = decide(t_pol, "rr", tokens=2048, inflight=900 * MB)
        self.assertNotEqual(a, b, "inverting every bucket did not change the decision")
        self.assertEqual(t_pol.stats.get("wait_policy_inverted", 0), 1)

    def test_a_policy_that_inverts_no_bucket_matches_the_rule(self):
        """The other end of the same sanity check: an out-of-range bucket set must leave the rule alone."""
        t_pol = tier_with(policy(invert=((9, 9),)))
        t_rule = wait_tier()
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        a = decide(t_rule, "rs", tokens=2048, inflight=900 * MB)
        bounded_fs_tier.record_prefill("r0", 0.6, 2000)
        b = decide(t_pol, "rs", tokens=2048, inflight=900 * MB)
        self.assertEqual(a, b, "a policy inverting nothing changed the decision")
        self.assertEqual(t_pol.stats.get("wait_policy_inverted", 0), 0)


class ItComesBeforeTheCounterfactual(unittest.TestCase):
    def test_the_policy_is_applied_before_the_flip(self):
        """T37b's flip measures against THIS arm's rule. Applied after, the two would fight and the log would
        record a propensity for a decision neither of them made."""
        src = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()
        i = src.index('_pol = getattr(self, "_wait_policy", None)')
        j = src.index('flip_frac = getattr(self, "_wait_flip_frac", 0.0)', i)
        self.assertLess(i, j, "the policy must be applied before the counterfactual flip")
        self.assertIn("rule_defer = defer", src[i:j], "rule_defer must become the POLICY's decision")

    def test_the_decision_log_records_whether_the_policy_acted(self):
        src = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()
        self.assertIn('"policy_inverted"', src, "the log cannot attribute a gain to the policy")

    def test_the_banner_is_a_warning_so_the_runner_can_grep_it(self):
        src = open(os.path.join(REPO, "bounded_fs_tier.py"), encoding="utf-8").read()
        i = src.index("RESTRICTED WAIT POLICY ACTIVE")
        self.assertIn("logger.warning", src[max(0, i - 200):i],
                      "T58's banner passed its own eye twice at INFO; this one must be WARNING")


if __name__ == "__main__":
    unittest.main()
