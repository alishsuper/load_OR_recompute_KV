"""T66 stage A: is the write lane's oracle prize reachable without seeing the future? (2026-09-08)

RL is negative twice on the FETCH decision (T57 stage 1; T64 with congestion and history in the state), for a reason
that is arithmetic and does not carry over: a Llama tier read costs 524 us/token against 250 to recompute, so the
optimal fetch policy degenerates and T37b's oracle defers in all ten buckets. The WRITE decision cannot degenerate.
This stage prices how much of its oracle gap a store-time policy can reach, and gates whether an arm is worth spending.

The trap it must avoid is my own: thresholds picked by looking at results are selection, not evidence. Hence the
held-out split, and hence these tests.
"""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, REPO)
import sim_write_policy as wp  # noqa: E402
from sim_write_bound import heuristic_pass, tier_pass, wasted_positions  # noqa: E402


def synth(n_keys=400, reps=6):
    return [f"k{i % n_keys}" for i in range(n_keys * reps)]


class ContractWithTheBankedSimulator(unittest.TestCase):
    """policy_pass must be the same replay heuristic_pass already is, or stage A prices a different machine."""

    def test_touch_two_matches_the_existing_heuristic(self):
        r = synth()
        for cap in (50, 200, 1000):
            mine = wp.policy_pass(r, cap, wp.touch(2))[:2]
            theirs = heuristic_pass(r, cap, "second_touch")[:2]
            self.assertEqual(mine, theirs, f"cap {cap}: the replays disagree")

    def test_touch_three_matches_too(self):
        r = synth()
        self.assertEqual(wp.policy_pass(r, 200, wp.touch(3))[:2], heuristic_pass(r, 200, "third_touch")[:2])

    def test_admitting_everything_matches_store_everything(self):
        r = synth()
        self.assertEqual(wp.policy_pass(r, 200, lambda f: True)[:2], tier_pass(r, 200)[:2])


class FeaturesArePastFacing(unittest.TestCase):
    def test_the_first_sighting_has_no_gap(self):
        """Decline everything, so every reference is a miss and every miss is a decision -- otherwise the tier serves
        a's second reference as a HIT and there is no third decision to inspect."""
        seen = []
        wp.policy_pass(["a", "b", "a"], 10, lambda f: seen.append(dict(f)) or False)
        self.assertEqual(len(seen), 3)
        self.assertIsNone(seen[0]["gap"], "a block seen for the first time cannot have a previous gap")
        self.assertIsNone(seen[1]["gap"])
        self.assertEqual(seen[2]["gap"], 2, "a's second sighting is two references after its first")

    def test_a_zero_capacity_tier_does_not_crash_an_admitting_policy(self):
        """cap 0 is a real configuration -- T55's simulator uses one -- and popping an empty tier would raise."""
        s, l, dec, adm = wp.policy_pass(["a", "b", "a"], 0, lambda f: True)
        self.assertEqual((l, dec, adm), (0, 3, 3), "nothing is retained, so nothing is ever loaded")
        self.assertEqual(s, 3)

    def test_the_count_is_the_number_of_PREVIOUS_sightings_plus_this_one(self):
        seen = []
        wp.policy_pass(["a", "a", "a"], 0, lambda f: seen.append(dict(f)) or False)
        self.assertEqual([s["n"] for s in seen], [1, 2, 3])

    def test_occupancy_never_exceeds_one(self):
        seen = []
        wp.policy_pass(synth(50, 4), 20, lambda f: seen.append(dict(f)) or True)
        self.assertLessEqual(max(s["occ"] for s in seen), 1.0)

    def test_a_policy_that_declines_everything_stores_nothing_and_loads_nothing(self):
        s, l, dec, adm = wp.policy_pass(synth(), 200, lambda f: False)
        self.assertEqual((s, l, adm), (0, 0, 0))
        self.assertGreater(dec, 0, "declining is still deciding")


class Selection(unittest.TestCase):
    def test_a_gap_rule_can_beat_the_touch_counter_on_a_trace_where_reuse_distance_matters(self):
        """Half the keys recur immediately, half only after a long delay. A touch counter cannot tell them apart;
        a gap feature can. This is the structure the write lane is claimed to have."""
        near = [f"n{i}" for i in range(50)]
        far = [f"f{i}" for i in range(50)]
        seq = []
        for _ in range(8):
            seq += near + near              # tight reuse
            seq += far                      # far apart, only revisited next round
        cap = 60
        _, l_touch, _, _ = wp.policy_pass(seq, cap, wp.touch(2))
        _, l_gap, _, _ = wp.policy_pass(seq, cap, wp.touch_and_gap(2, 120))
        self.assertGreaterEqual(l_gap, l_touch, "a gap-aware rule should not be worse where reuse distance separates keys")


class BankedResult(unittest.TestCase):
    PATH = os.path.join(REPO, "results", "sim", "t66_stage_a.json")

    def setUp(self):
        if not os.path.exists(self.PATH):
            self.skipTest("stage A not run in this checkout")
        import json
        self.d = json.load(open(self.PATH))

    def test_the_oracle_reproduces_C11s_banked_figures(self):
        """C11 states the oracle cuts writes 92.2% and raises hits 51.7%. If this replay does not reproduce that, it is
        pricing a different simulator than the claim rests on."""
        w = self.d["oracle_stores"] / self.d["store_all"] - 1
        h = self.d["oracle_loads"] / self.d["loads_all"] - 1
        self.assertAlmostEqual(w, -0.922, delta=0.005)
        self.assertAlmostEqual(h, 0.517, delta=0.005)

    def test_stage_a_is_judged_on_held_out_data_and_cleared_its_bar(self):
        self.assertIsNotNone(self.d["best"])
        self.assertGreater(self.d["best"]["captured"], 0.25, "stage A's registered bar")
        self.assertLess(self.d["best"]["captured"], 0.571,
                        "the held-out figure must be BELOW the in-sample 57.1%, or the split is not being applied")


if __name__ == "__main__":
    unittest.main()
