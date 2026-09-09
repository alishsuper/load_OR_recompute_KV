"""T66 stage B: the WRITE side's randomised counterfactual (2026-09-09).

Stage A showed the write decision has the context-dependence the fetch decision lacked: a store-time-feasible policy
-- touch >= 2 AND last seen within 128,000 references, tightened to 32,000 once the tier is 90% full -- captured
30.3% of the oracle-minus-rule gap on HELD-OUT data, against a registered bar of 25%, while writing 70.9% fewer
blocks and serving MORE loads. On the fetch side every learned class collapsed to a constant.

Stage B is the live arm that produces the log stage C evaluates. It mirrors T37b on the fetch side: a seeded share
of admission decisions is FLIPPED and the request follows the flipped branch, because an off-policy estimator can
only price an action the logging policy sometimes takes. Without the flip the log is a deterministic rule replayed
against itself, and every counterfactual weight is undefined.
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


def admit_tier(flip=0.0, log=None, min_seen=2, capacity=100):
    tier, _ = make_tier(capacity, block_size=1024)
    tier._admit_min_seen = min_seen
    tier._admit_track = 500000
    tier._seen = OrderedDict()
    tier._admit_refs = 0
    tier._admit_seen_at = OrderedDict()
    tier._admit_flip_frac = flip
    import random
    tier._admit_flip_rng = random.Random(66)
    tier._admit_log_path = log or ""
    tier._admit_log_buf = []
    tier._pool = type("P", (), {"enqueue_store": lambda *a, **k: None, "enqueue_load": lambda *a, **k: None})()
    tier.events = None                 # vLLM's real submit_store consults it before enqueuing
    return tier


class TheConfigReachesTheArm(unittest.TestCase):
    def test_env_produces_the_flip_and_the_log(self):
        g = gate_config_from_env({"RLKV_STORE_ADMIT_FLIP_FRAC": "0.2",
                                  "RLKV_STORE_ADMIT_FLIP_SEED": "66",
                                  "RLKV_STORE_ADMIT_LOG": "/tmp/x.jsonl"})
        self.assertAlmostEqual(g["admit_flip_frac"], 0.2)
        self.assertEqual(g["admit_flip_seed"], 66)
        self.assertEqual(g["admit_log"], "/tmp/x.jsonl")

    def test_it_is_off_by_default_so_no_banked_arm_changes(self):
        g = gate_config_from_env({})
        self.assertEqual(g["admit_flip_frac"], 0.0)
        self.assertEqual(g["admit_log"], "")


class TheReuseGap(unittest.TestCase):
    """The signal a touch counter throws away, and the one stage A's feasible policy needs."""

    def test_a_never_seen_key_reports_gap_minus_one(self):
        t = admit_tier(log=tempfile.mktemp())
        t._seen["k"] = 5                       # touched, but never through _note_seen
        t.submit_store(FakeJob("j", ["k"]))
        recs = t._admit_log_buf
        self.assertEqual(recs[-1]["gap"], -1, "a first store must be distinguishable from a recent one")

    def test_the_gap_counts_references_since_the_key_was_last_seen(self):
        t = admit_tier(log=tempfile.mktemp())
        t._note_seen("k")                      # ref 1
        for i in range(9):
            t._note_seen(f"other{i}")          # refs 2..10
        t._seen["k"] = 2                       # make it admissible
        t.submit_store(FakeJob("j", ["k"]))
        self.assertEqual(t._admit_log_buf[-1]["gap"], 9, "10 refs total, k last seen at 1")

    def test_tier_fullness_is_recorded(self):
        t = admit_tier(log=tempfile.mktemp(), capacity=10)
        t._resident = OrderedDict((f"r{i}", 1) for i in range(5))
        t._note_seen("k"); t._seen["k"] = 2
        t.submit_store(FakeJob("j", ["k"]))
        self.assertAlmostEqual(t._admit_log_buf[-1]["full"], 0.5)


class TheRandomisedFlip(unittest.TestCase):
    def test_with_no_flip_the_action_always_equals_the_rule(self):
        t = admit_tier(flip=0.0, log=tempfile.mktemp())
        for i in range(50):
            t._note_seen(f"k{i}")
            if i % 2:
                t._seen[f"k{i}"] = 2
            t.submit_store(FakeJob(f"j{i}", [f"k{i}"]))
        for r in t._admit_log_buf:
            self.assertEqual(r["admit"], r["rule_admit"])
            self.assertFalse(r["flipped"])
            self.assertEqual(r["p"], 1.0)

    def test_a_flip_inverts_the_action_and_the_request_follows_it(self):
        t = admit_tier(flip=1.0, log=tempfile.mktemp())   # flip everything
        t._note_seen("k"); t._seen["k"] = 2               # the rule would ADMIT
        t.submit_store(FakeJob("j", ["k"]))
        r = t._admit_log_buf[-1]
        self.assertTrue(r["rule_admit"]); self.assertTrue(r["flipped"]); self.assertFalse(r["admit"])
        self.assertEqual(t.stats.get("admit_declined"), 1, "the request must FOLLOW the flip, not just log it")

    def test_the_propensity_is_the_probability_of_the_action_taken(self):
        """Stage C weights by 1/p. A constant p, or p for the wrong action, silently biases every estimate."""
        t = admit_tier(flip=0.2, log=tempfile.mktemp())
        for i in range(400):
            t._note_seen(f"k{i}"); t._seen[f"k{i}"] = 2
            t.submit_store(FakeJob(f"j{i}", [f"k{i}"]))
        recs = t._admit_log_buf
        for r in recs:
            self.assertAlmostEqual(r["p"], 0.2 if r["flipped"] else 0.8)
        share = sum(r["flipped"] for r in recs) / len(recs)
        self.assertGreater(share, 0.12, f"flip share {share:.3f} is far below the requested 0.20")
        self.assertLess(share, 0.28, f"flip share {share:.3f} is far above the requested 0.20")

    def test_the_flip_is_seeded_so_the_set_is_reproducible(self):
        def run():
            t = admit_tier(flip=0.3, log=tempfile.mktemp())
            for i in range(100):
                t._note_seen(f"k{i}"); t._seen[f"k{i}"] = 2
                t.submit_store(FakeJob(f"j{i}", [f"k{i}"]))
            return [r["flipped"] for r in t._admit_log_buf]
        self.assertEqual(run(), run(), "an unseeded flip cannot be reconstructed from the log")


class TheLogIsUsableByStageC(unittest.TestCase):
    def test_every_record_carries_what_the_feasible_policy_needs(self):
        t = admit_tier(flip=0.2, log=tempfile.mktemp())
        t._note_seen("k"); t._seen["k"] = 2
        t.submit_store(FakeJob("j", ["k"]))
        r = t._admit_log_buf[-1]
        for f in ("refs", "touch", "gap", "full", "nbytes", "nkeys", "rule_admit", "flipped", "admit", "p"):
            self.assertIn(f, r, f"stage C cannot evaluate without {f}")

    def test_it_flushes_to_disk_and_is_valid_jsonl(self):
        path = tempfile.mktemp()
        t = admit_tier(flip=0.2, log=path)
        for i in range(300):                       # past the 256 buffer
            t._note_seen(f"k{i}"); t._seen[f"k{i}"] = 2
            t.submit_store(FakeJob(f"j{i}", [f"k{i}"]))
        with open(path) as fh:
            rows = [json.loads(l) for l in fh if l.strip()]
        self.assertGreaterEqual(len(rows), 256)

    def test_a_logging_failure_does_not_take_the_serving_path_down(self):
        t = admit_tier(flip=0.2, log="/nonexistent-dir/x.jsonl")
        t._note_seen("k"); t._seen["k"] = 2
        for i in range(300):
            t.submit_store(FakeJob(f"j{i}", ["k"]))   # must not raise
        self.assertGreater(t.stats.get("admit_offers", 0), 0, "decisions must keep happening")


class ItDoesNotDisturbTheShippedRule(unittest.TestCase):
    def test_with_the_feature_off_admission_behaves_exactly_as_before(self):
        t = admit_tier(flip=0.0, log=None)
        t._note_seen("cold")
        t.submit_store(FakeJob("j1", ["cold"]))
        self.assertEqual(t.stats.get("store_declined_admission"), 1, "seen once => declined, as T21 shipped")
        t._note_seen("hot"); t._note_seen("hot")
        t.submit_store(FakeJob("j2", ["hot"]))
        self.assertEqual(t.stats.get("store_declined_admission"), 1, "seen twice => admitted")


if __name__ == "__main__":
    unittest.main()


class TheLogMustBeJOINABLE(unittest.TestCase):
    """09-09, found while building stage C and BEFORE stage B ran.

    Off-policy evaluation needs the realised OUTCOME of each decision. For a store, that outcome is whether the
    block was later loaded -- and the first version of this log carried no key, so no decision could be joined to
    anything. The estimator would have had no reward to weight, and the arm's 2.3 GPU-hours would have produced a
    log that looked complete and computed nothing. This is the check that says the log is usable, not merely
    written."""

    def test_a_store_row_carries_a_key(self):
        t = admit_tier(flip=0.2, log=tempfile.mktemp())
        t._note_seen("k"); t._seen["k"] = 2
        t.submit_store(FakeJob("j", ["k"]))
        r = t._admit_log_buf[-1]
        self.assertEqual(r["t"], "store")
        self.assertTrue(r["key"], "a store decision with no key cannot be joined to its outcome")

    def test_load_rows_are_written_so_the_join_has_a_right_hand_side(self):
        t = admit_tier(flip=0.2, log=tempfile.mktemp())
        t._note_seen("k"); t._seen["k"] = 2
        t.submit_store(FakeJob("j", ["k"]))
        t.submit_load(FakeJob("L", ["k"]))
        kinds = [r["t"] for r in t._admit_log_buf]
        self.assertIn("load", kinds, "without load rows there is no outcome to learn from")

    def test_a_store_and_its_later_load_share_a_key(self):
        t = admit_tier(flip=0.2, log=tempfile.mktemp())
        t._note_seen("k"); t._seen["k"] = 2
        t.submit_store(FakeJob("j", ["k"]))
        t.submit_load(FakeJob("L", ["k"]))
        stores = [r for r in t._admit_log_buf if r["t"] == "store"]
        loads = [r for r in t._admit_log_buf if r["t"] == "load"]
        self.assertTrue(set(r["key"] for r in stores) & set(r["key"] for r in loads),
                        "the join key must MATCH across the two record kinds, or the reward is always zero")

    def test_load_rows_are_not_written_when_the_log_is_off(self):
        """No banked arm may change because stage C wanted an outcome column."""
        t = admit_tier(flip=0.0, log=None)
        t.submit_load(FakeJob("L", ["k"]))
        self.assertEqual(t._admit_log_buf, [])
