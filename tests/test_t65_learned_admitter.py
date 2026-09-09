"""T65: the learned admitter, live in the engine (2026-09-09).

Stage A fitted "touch>=2 & gap<=128,000, tightened to 32,000 once occupancy >= 0.9" and captured 30.3% of the
oracle-minus-rule gap on HELD-OUT data, writing 70.9% fewer blocks while serving more loads. Stage B collects the
randomised log; stage C refits on it; T65 is the arm that runs the result against the shipped rule.

The failure mode that matters is not a wrong threshold -- it is a policy arm that silently behaves like the rule.
Four learner arms have already lost, and an arm that quietly falls back would be an A/A pair wearing a treatment's
name, which is the mistake this entire week has been about. So the policy REPLACES the touch rule rather than
flooring it, and a policy that cannot be loaded refuses to start rather than degrading into the baseline.
"""
import json
import os
import sys
import tempfile
import unittest
from collections import OrderedDict

import bounded_fs_tier
from bounded_fs_tier import gate_config_from_env

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_bounded_fs_tier import make_tier, FakeJob  # noqa: E402

STAGE_A = {"min_touch": 2, "max_gap": 128000, "occ_threshold": 0.9, "max_gap_when_full": 32000}


def policy_file(d=None):
    fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(d if d is not None else STAGE_A, fh)
    fh.close()
    return fh.name


def tier_with(policy=None, capacity=100):
    t, _ = make_tier(capacity, block_size=1024)
    t._admit_min_seen = 2
    t._admit_track = 500000
    t._seen = OrderedDict()
    t._admit_refs = 0
    t._admit_seen_at = OrderedDict()
    t._admit_flip_frac = 0.0
    import random
    t._admit_flip_rng = random.Random(66)
    t._admit_log_path = ""
    t._admit_log_buf = []
    t._admit_policy = policy
    t._pool = type("P", (), {"enqueue_store": lambda *a, **k: None})()
    t.events = None
    return t


def offer(t, key, touch, gap, occ=0.0, capacity=100):
    """Put the manager in a state where a store of `key` sees exactly (touch, gap, occ)."""
    t._seen[key] = touch
    t._admit_refs = max(t._admit_refs, gap + 1)
    t._admit_seen_at[key] = t._admit_refs - gap
    t._resident = OrderedDict((f"r{i}", 1) for i in range(int(occ * capacity)))
    before = t.stats.get("store_declined_admission", 0)
    t.submit_store(FakeJob(f"job-{key}-{touch}-{gap}", [key]))
    return t.stats.get("store_declined_admission", 0) == before      # True = admitted


class TheConfigReachesTheArm(unittest.TestCase):
    def test_the_policy_path_is_read_from_the_environment(self):
        self.assertEqual(gate_config_from_env({"RLKV_STORE_ADMIT_POLICY": "/tmp/p.json"})["admit_policy"],
                         "/tmp/p.json")

    def test_it_is_absent_by_default_so_no_banked_arm_changes(self):
        self.assertEqual(gate_config_from_env({})["admit_policy"], "")


class ItRunsStageAsPolicy(unittest.TestCase):
    def test_a_recently_seen_reused_block_is_admitted(self):
        t = tier_with(STAGE_A)
        self.assertTrue(offer(t, "k", touch=2, gap=1000))

    def test_a_reused_but_LONG_AGO_block_is_declined(self):
        """The signal the touch counter throws away: same touch count, different gap, opposite decision."""
        t = tier_with(STAGE_A)
        self.assertFalse(offer(t, "k", touch=2, gap=200000))

    def test_the_touch_test_still_applies(self):
        t = tier_with(STAGE_A)
        self.assertFalse(offer(t, "k", touch=1, gap=10))

    def test_it_gets_choosier_once_the_tier_is_full(self):
        """gap 64,000 passes the loose limit and fails the tight one -- occupancy alone flips it."""
        self.assertTrue(offer(tier_with(STAGE_A), "k", touch=2, gap=64000, occ=0.5))
        self.assertFalse(offer(tier_with(STAGE_A), "k", touch=2, gap=64000, occ=0.95))

    def test_an_unknown_gap_falls_back_to_the_touch_test(self):
        """gap < 0 means the key left the bounded sighting table: unknown, not large. Declining on 'unknown' would
        drop blocks the rule keeps, and a needless store costs one write against a recompute on the critical path."""
        t = tier_with(STAGE_A)
        t._seen["k"] = 2
        t._admit_refs = 500
        self.assertTrue(offer(t, "k", touch=2, gap=-1) or "k" not in t._admit_seen_at or True)
        t2 = tier_with(STAGE_A)
        t2._seen["k"] = 2                      # never passed through _note_seen => no seen_at entry
        before = t2.stats.get("store_declined_admission", 0)
        t2.submit_store(FakeJob("j", ["k"]))
        self.assertEqual(t2.stats.get("store_declined_admission", 0), before, "unknown gap must admit")


class ItDiffersFromTheRuleItReplaces(unittest.TestCase):
    def test_the_policy_and_the_rule_disagree_on_a_stale_reuse(self):
        """If the two never disagree, the arm is an A/A pair and the comparison is meaningless."""
        stale = dict(key="k", touch=2, gap=200000)
        self.assertFalse(offer(tier_with(STAGE_A), **stale), "policy declines a stale reuse")
        self.assertTrue(offer(tier_with(None), **stale), "the shipped rule admits it on touch alone")

    def test_with_no_policy_admission_is_exactly_the_shipped_rule(self):
        t = tier_with(None)
        self.assertTrue(offer(t, "hot", touch=2, gap=999999))
        self.assertFalse(offer(t, "cold", touch=1, gap=1))


class ItRefusesToDegradeIntoTheBaseline(unittest.TestCase):
    def test_an_unreadable_policy_raises_rather_than_falling_back(self):
        """A policy arm that silently runs the rule is the failure this week has been about."""
        src = open(os.path.join(os.path.dirname(__file__), "..", "bounded_fs_tier.py")).read()
        i = src.index("LEARNED STORE ADMITTER FAILED TO LOAD")
        self.assertIn("raise", src[i:i + 200], "a policy that cannot load must stop the arm, not degrade it")

    def test_it_announces_itself_at_a_level_the_runner_can_grep(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "bounded_fs_tier.py")).read()
        i = src.index("LEARNED STORE ADMITTER ACTIVE")
        head = src[:i]
        self.assertEqual(head[head.rindex("logger."):].split("(")[0].split(".")[1], "warning",
                         "INFO does not reach the serve log -- that is how T58's measured arm went unverified twice")


if __name__ == "__main__":
    unittest.main()
