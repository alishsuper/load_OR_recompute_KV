"""T66 stage C: the gate that decides whether T65 is worth five GPU-hours (2026-09-09).

Four learner arms have already lost -- T26 (-208 ms), T38 (-176 with a corrected reward), T24's hybrid, T64 (-7 with
richer state). Each cost hours to discover something an estimator could have said from data already in hand. Stage C
exists so the fifth is different, which means the failure that matters is not a wrong number: it is stage C saying
"run it" when the log cannot actually tell the candidate apart from the rule.

So these tests are mostly attempts to fool it.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "tools", "t66_stage_c.py")
sys.path.insert(0, os.path.join(REPO, "tools"))
import t66_stage_c as sc  # noqa: E402


def write_log(rows):
    fh = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
    for r in rows:
        fh.write(json.dumps(r) + "\n")
    fh.close()
    return fh.name


def store(key, touch=2, gap=100, full=0.5, admit=True, flipped=False, p=0.8, refs=1000):
    return {"t": "store", "key": key, "refs": refs, "touch": touch, "gap": gap, "full": full,
            "nbytes": 1024, "nkeys": 1, "rule_admit": touch >= 2, "flipped": flipped, "admit": admit, "p": p}


def load(key, refs=2000):
    return {"t": "load", "key": key, "refs": refs}


class TheJoin(unittest.TestCase):
    def test_a_store_followed_by_a_load_is_rewarded(self):
        rows = sc.load_log(write_log([store("a", refs=10), load("a", refs=20)]))
        self.assertEqual(rows[0]["loaded"], 1.0)

    def test_a_load_BEFORE_the_store_does_not_count(self):
        """Crediting an earlier load would let a policy score on the past."""
        rows = sc.load_log(write_log([load("a", refs=5), store("a", refs=10)]))
        self.assertEqual(rows[0]["loaded"], 0.0)

    def test_an_unloaded_store_is_a_wasted_write(self):
        rows = sc.load_log(write_log([store("a", refs=10), load("b", refs=20)]))
        self.assertEqual(rows[0]["loaded"], 0.0)

    def test_a_torn_final_line_is_survived(self):
        p = write_log([store("a", refs=10), load("a", refs=20)])
        with open(p, "a") as fh:
            fh.write('{"t":"sto')
        self.assertEqual(len(sc.load_log(p)), 1, "a SIGTERM mid-write must not void the whole log")


class ItRefusesRatherThanGuesses(unittest.TestCase):
    def run_tool(self, rows, extra=()):
        out = tempfile.mktemp(suffix=".json")
        p = subprocess.run([sys.executable, TOOL, write_log(rows), "--out", out, "--reps", "60", *extra],
                           capture_output=True, text=True, cwd=REPO)
        return p.returncode, p.stdout + p.stderr, out

    def test_too_few_flips_is_a_refusal(self):
        rows = [store(f"k{i}", flipped=(i < 10), p=0.2 if i < 10 else 0.8) for i in range(400)]
        rc, out, _ = self.run_tool(rows)
        self.assertEqual(rc, 1)
        self.assertIn("fewer than 200 flipped", out)

    def test_a_log_where_nothing_was_ever_loaded_is_a_JOIN_failure_not_a_result(self):
        """Every reward identical means no policy can be ranked. Reporting a winner there would be inventing one."""
        rows = [store(f"k{i}", flipped=(i % 5 == 0), p=0.2 if i % 5 == 0 else 0.8) for i in range(1200)]
        rc, out, _ = self.run_tool(rows)
        self.assertEqual(rc, 1)
        self.assertIn("JOIN failure", out)

    def test_an_empty_log_is_refused(self):
        rc, out, _ = self.run_tool([])
        self.assertEqual(rc, 1)
        self.assertIn("nothing to evaluate", out)


class ItDoesNotInventAWinner(unittest.TestCase):
    def run_tool(self, rows):
        out = tempfile.mktemp(suffix=".json")
        p = subprocess.run([sys.executable, TOOL, write_log(rows), "--out", out, "--reps", "60"],
                           capture_output=True, text=True, cwd=REPO)
        return p.returncode, p.stdout + p.stderr, out

    def test_when_the_gap_carries_no_signal_no_policy_wins(self):
        """The decisive case. If loads are independent of the reuse gap, a gap-based policy is the rule with extra
        steps, and saying otherwise sends T65 to burn five hours proving it."""
        rows = []
        for i in range(2000):
            fl = i % 5 == 0
            k = f"k{i}"
            rows.append(store(k, touch=2, gap=(i * 977) % 200000, full=0.5,
                              admit=(not fl), flipped=fl, p=0.2 if fl else 0.8, refs=i))
            if i % 2 == 0:                       # loaded at random, unrelated to gap
                rows.append(load(k, refs=i + 1))
        rc, out, path = self.run_tool(rows)
        self.assertEqual(rc, 3, out[-600:])
        self.assertIn("NO CANDIDATE", out)
        self.assertFalse(os.path.exists(path), "no policy file may be written when nothing cleared")
        self.assertTrue(os.path.exists(path + ".rejected"), "the rejection must still be recorded")

    def test_the_refusal_says_it_is_the_gate_working(self):
        rows = []
        for i in range(1200):
            fl = i % 5 == 0
            rows.append(store(f"k{i}", gap=(i * 31) % 150000, admit=(not fl), flipped=fl,
                              p=0.2 if fl else 0.8, refs=i))
            if i % 3 == 0:
                rows.append(load(f"k{i}", refs=i + 1))
        _, out, _ = self.run_tool(rows)
        self.assertIn("gate working", out)


class ThePolicyMatchesTheEngine(unittest.TestCase):
    """decide() here and the learned admitter in bounded_fs_tier.py must agree, or stage C prices a policy the
    engine will not run."""

    def test_the_occupancy_tightening_applies_above_the_threshold(self):
        pol = dict(min_touch=2, max_gap=128000, occ_threshold=0.9, max_gap_when_full=32000)
        self.assertTrue(sc.decide(pol, {"touch": 2, "gap": 64000, "full": 0.5}))
        self.assertFalse(sc.decide(pol, {"touch": 2, "gap": 64000, "full": 0.95}))

    def test_an_unknown_gap_falls_back_to_the_touch_test(self):
        pol = dict(min_touch=2, max_gap=1000, occ_threshold=1.1, max_gap_when_full=None)
        self.assertTrue(sc.decide(pol, {"touch": 2, "gap": -1, "full": 0.0}))
        self.assertFalse(sc.decide(pol, {"touch": 1, "gap": -1, "full": 0.0}))

    def test_the_rule_candidate_is_touch_only(self):
        pol = dict(CANDIDATES=None) if False else sc.CANDIDATES[0][1]
        self.assertTrue(sc.decide(pol, {"touch": 2, "gap": 10 ** 9, "full": 0.99}),
                        "the reference must be the shipped rule: touch alone, whatever the gap")


if __name__ == "__main__":
    unittest.main()


class ItDOESFindASignalWhenThereIsOne(unittest.TestCase):
    """The other half. A gate that can only ever say no is as useless as one that always says yes -- it would veto
    the RL result the whole project is trying to reach. Here the reuse gap genuinely predicts reuse: recently-seen
    blocks come back, stale ones do not, which is exactly what stage A claims to have found in the simulator."""

    def test_a_gap_that_predicts_reuse_is_detected(self):
        rows = []
        # 20,000 rows, not 3,000. The bar requires the paired interval to clear zero at EVERY judged lambda, and at
        # the smallest (0.05) the true effect here is +0.025 -- 3,000 rows cannot resolve that, so the test failed
        # while the tool was right. The bar stays strict on purpose: a win that vanishes once a write costs anything
        # is fragile, and stage B's real log is orders of magnitude larger than this.
        for i in range(20000):
            fl = i % 5 == 0
            k = f"k{i}"
            gap = 500 if i % 2 == 0 else 400000          # half recent, half stale
            rule_admit = True                            # touch>=2 everywhere: the rule cannot tell them apart
            acted = (not rule_admit) if fl else rule_admit
            rows.append(store(k, touch=2, gap=gap, full=0.5, admit=acted,
                              flipped=fl, p=0.2 if fl else 0.8, refs=i))
            # THE CAUSAL STRUCTURE, which the first version of this test got wrong: a block can only be loaded from
            # the tier if it was actually STORED. Emitting a load for a declined block let "decline everything"
            # collect the rewards of blocks it had refused, and stage C duly crowned touch>=3.
            if acted and gap == 500:                     # stored AND recently seen -> comes back
                rows.append(load(k, refs=i + 1))
        out = tempfile.mktemp(suffix=".json")
        p = subprocess.run([sys.executable, TOOL, write_log(rows), "--out", out, "--reps", "60"],
                           capture_output=True, text=True, cwd=REPO)
        text = p.stdout + p.stderr
        self.assertEqual(p.returncode, 0, f"a real signal must be found, not vetoed:\n{text[-800:]}")
        self.assertIn("WINNER", text)
        self.assertTrue(os.path.exists(out), "the winning policy must be written for T65 to run")
        with open(out) as fh:
            pol = json.load(fh)
        self.assertLessEqual(pol["max_gap"], 128000, f"it should pick a gap-bounded policy, got {pol}")
        self.assertEqual(pol["min_touch"], 2)
