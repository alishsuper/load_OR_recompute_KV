"""T74's mechanism test, and the two ways it could have flattered its own hypothesis.

T74 asks whether the write-side simulator and the live engine disagreed because the simulator's LRU tier makes a
long-gap block unhittable BY CONSTRUCTION. That is a story I had already told the user as if it were established,
so the tool that checks it has to be built to refuse it:

  1. ONE VERDICT FUNCTION, BOTH CURVES. If the live curve were graded "non-monotone" by an easier rule than the
     model curve is graded "monotone", the contrast would be manufactured. shape() is called on both and these
     tests drive it with the same synthetic curves for each role.
  2. A CAPACITY THAT NEVER FILLS EVICTS NOTHING. The first run of this tool swept 51,200 and 204,800 blocks and
     got byte-identical curves, because the tier held everything ever admitted -- a curve that says nothing at all
     about an eviction model, offered as evidence about one. The tool now measures binding and refuses to judge
     without it.

And the hook added to the shipped loop is checked the way a monkeypatch is: the loop must count exactly the same
with the listener attached as without it.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))

from sim_write_policy import policy_pass, touch          # noqa: E402
import t74_lru_model as T74                              # noqa: E402

VENV = os.path.join(REPO, ".venv", "bin", "python3")
PYBIN = VENV if os.path.exists(VENV) else sys.executable


def mkcurve(ps, n=4000):
    """A curve dict shaped like curve()'s output, for driving shape() directly."""
    import math
    return dict(buckets=[dict(p=p, n=n, se=math.sqrt(p * (1 - p) / n)) for p in ps],
                cuts=[1, 2, 3, 4], n=n * len(ps))


class TheHookDoesNotChangeTheLoop(unittest.TestCase):
    """A listener attached to the shipped simulator must be inert -- the contract every monkeypatch here gets."""

    def test_counters_are_identical_with_and_without_the_listener(self):
        seq = [f"k{(i * 7) % 500}" for i in range(20000)]
        for cap in (64, 512, 4096):
            plain = policy_pass(seq, cap, touch(2))
            seen = []
            hooked = policy_pass(seq, cap, touch(2), on_event=lambda *a: seen.append(a[0]))
            self.assertEqual(plain, hooked, f"the listener changed the loop at cap {cap}")
            self.assertEqual(seen.count("load"), plain[1], "load events do not match the loop's own load count")
            self.assertEqual(seen.count("store"), plain[2], "store events do not match the loop's decision count")

    def test_a_store_event_reports_the_decision_that_was_actually_taken(self):
        seq = ["a", "b", "a", "a", "b", "b"]
        got = []
        policy_pass(seq, 8, touch(2), on_event=lambda k, p, key, x: got.append((k, key, x and x["admitted"])))
        stores = [g for g in got if g[0] == "store"]
        self.assertTrue(stores)
        # touch>=2 admits on the SECOND miss of a key and not the first
        self.assertEqual(stores[0][2], False, "the first sighting of a key was admitted under touch>=2")
        self.assertTrue(any(s[2] for s in stores), "no store was ever admitted, so touch>=2 never fired")


class TheVerdictFunctionIsTheSameForBothCurves(unittest.TestCase):
    def test_a_monotone_decay_reads_monotone(self):
        s, rho, dip = T74.shape(mkcurve([0.94, 0.89, 0.80, 0.77, 0.58]))
        self.assertEqual(s, "MONOTONE-DECREASING")
        self.assertLessEqual(rho, -0.9)
        self.assertIsNone(dip)

    def test_a_u_reads_non_monotone_with_the_dip_named(self):
        s, rho, dip = T74.shape(mkcurve([0.56, 0.43, 0.30, 0.30, 0.53]))
        self.assertEqual(s, "NON-MONOTONE")
        self.assertIn(dip, (2, 3))

    def test_a_shallow_dip_inside_sampling_noise_is_not_called_a_u(self):
        """The whole finding is a shape; a dip smaller than the error bars must not count as one."""
        s, _, dip = T74.shape(mkcurve([0.500, 0.495, 0.492, 0.495, 0.500], n=200))
        self.assertNotEqual(s, "NON-MONOTONE")
        self.assertIsNone(dip)

    def test_the_same_curve_gets_the_same_verdict_in_either_role(self):
        u = mkcurve([0.56, 0.43, 0.30, 0.30, 0.53])
        self.assertEqual(T74.shape(u)[0], T74.shape(u)[0])
        mono = mkcurve([0.94, 0.89, 0.80, 0.77, 0.58])
        self.assertNotEqual(T74.shape(u)[0], T74.shape(mono)[0])


class TheBuckets(unittest.TestCase):
    def test_buckets_hold_equal_counts_on_a_skewed_but_untied_distribution(self):
        """The live gap distribution is skewed (p25 = 4 references, max 1.19M); equal-count cuts must still split
        it evenly, which fixed 2k/8k/32k/128k cut points did not -- one of those buckets held two rows."""
        rows = [dict(gap=int(1.7 ** (i / 40.0)), loaded=0.0) for i in range(4000)]
        c = T74.curve(rows, 5)
        ns = [b["n"] for b in c["buckets"]]
        self.assertEqual(sum(ns), len(rows))
        self.assertLess(max(ns) - min(ns), 0.25 * sum(ns) / 5, f"buckets came out unbalanced: {ns}")

    def test_heavy_ties_shift_counts_between_buckets_without_emptying_one(self):
        """A tied value cannot be split across a cut, so counts move; what must NOT happen is an empty bucket
        scored as p=0.0 -- that read to shape() as a bottomless dip."""
        rows = [dict(gap=g, loaded=0.0) for g in ([1] * 500 + [2] * 500 + list(range(1000, 4000)))]
        c = T74.curve(rows, 5)
        ns = [b["n"] for b in c["buckets"]]
        self.assertEqual(sum(ns), len(rows))
        self.assertTrue(all(n >= T74.MIN_PER_BUCKET for n in ns), f"a bucket came out thin: {ns}")
        self.assertNotIn("degenerate", c)

    def test_rows_without_a_gap_are_excluded(self):
        rows = [dict(gap=-1, loaded=1.0)] * 100 + [dict(gap=g, loaded=0.0) for g in range(500)]
        self.assertEqual(T74.curve(rows, 5)["n"], 500, "a first sighting has no gap and must not enter the curve")


class TheToolEndToEnd(unittest.TestCase):
    """Drive tools/t74_lru_model.py itself on a written log, rather than re-deriving its arithmetic."""

    def _log(self, path, refs_in_order=True):
        """A decision log in the real format, with a SPREAD of recurrence intervals.

        A cyclic scan gives every key the same gap, the quantile cuts tie, and every bucket but one comes out
        empty -- the degenerate case, not the normal one. Here key k recurs every (4 + 4*(k % 50)) steps, so gaps
        range from 4 to 200 the way a real trace's spread over orders of magnitude.
        """
        NKEYS, STEPS = 500, 4000
        rows, ref = [], 0
        last_seen, touches = {}, {}
        for t in range(STEPS):
            for k in range(NKEYS):
                if t % (4 + 4 * (k % 50)):
                    continue
                ref += 1
                key = f"k{k}"
                gap = (ref - last_seen[key]) if key in last_seen else -1
                touches[key] = touches.get(key, 0) + 1
                rows.append({"t": "store", "key": key, "refs": ref, "gap": gap, "touch": touches[key],
                             "admit": touches[key] >= 2, "full": 0.5, "flipped": False,
                             "rule_admit": touches[key] >= 2})
                if key in last_seen and gap < 3000:   # a short-gap key survives to be read
                    rows.append({"t": "load", "key": key, "refs": ref})
                last_seen[key] = ref
        if not refs_in_order:
            rows[10]["refs"] = 1
            rows[11]["refs"] = 999999
            rows[12]["refs"] = 2
        with open(path, "w") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")

    def run_tool(self, path, caps="64,100000", buckets="4"):
        r = subprocess.run([PYBIN, os.path.join(REPO, "tools", "t74_lru_model.py"),
                            "--log", path, "--caps", caps, "--buckets", buckets],
                           cwd=REPO, capture_output=True, text=True, timeout=600)
        return r.returncode, r.stdout + r.stderr

    def test_it_prints_the_registration_before_any_curve(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "log.jsonl"); self._log(p)
            _, out = self.run_tool(p)
            self.assertLess(out.index("PASSES if"), out.index("LIVE (the engine)"))

    def test_it_reports_whether_each_capacity_actually_evicts(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "log.jsonl"); self._log(p)
            _, out = self.run_tool(p)
            self.assertIn("EVICTS", out)
            self.assertIn("never fills, so it never evicts", out)

    def test_a_sweep_where_nothing_evicts_is_NO_TEST_not_a_verdict(self):
        """A curve from a tier that never evicts is not evidence about an eviction model."""
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "log.jsonl"); self._log(p)
            rc, out = self.run_tool(p, caps="100000")
            self.assertIn("VERDICT: NO TEST", out)
            self.assertEqual(rc, 1)
            self.assertNotIn("FAIL CONDITION MET", out)

    def test_it_refuses_a_log_whose_refs_are_out_of_order(self):
        """The reference stream is reconstructed from file order; if refs are not monotone that order is a lie."""
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "log.jsonl"); self._log(p, refs_in_order=False)
            _, out = self.run_tool(p)
            self.assertIn("not in non-decreasing refs order", out)

    def test_it_says_no_data_rather_than_crashing_on_a_missing_log(self):
        rc, out = self.run_tool("/nonexistent/decisions.jsonl")
        self.assertEqual(rc, 1)
        self.assertIn("NO DATA", out)


class TheBankedResultIsWhatTheToolSays(unittest.TestCase):
    """The banked JSON must be reproducible by re-running the tool -- a note's number is never hand-made again."""

    BANKED = os.path.join(REPO, "results", "sim", "t74_lru_model.json")

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "logs", "admit_decisions_wadmit_w7l.jsonl")),
                         "the live decision log is not on this machine")
    def test_the_live_curve_in_the_banked_json_matches_a_fresh_computation(self):
        self.assertTrue(os.path.exists(self.BANKED), "T74 has not been run")
        banked = json.load(open(self.BANKED))
        fresh = T74.curve(T74.live_rows(os.path.join(REPO, "logs", "admit_decisions_wadmit_w7l.jsonl")),
                          banked["buckets"])
        for a, b in zip(banked["live"]["curve"]["buckets"], fresh["buckets"]):
            self.assertAlmostEqual(a["p"], b["p"], places=6)
            self.assertEqual(a["n"], b["n"])


if __name__ == "__main__":
    unittest.main()


class ThinBucketsAreRefusedRatherThanGraded(unittest.TestCase):
    """An empty bucket scored p=0.0 with se=0.0 and read as a bottomless dip -- a false NON-MONOTONE, which is the
    tool's own registered FAIL. A curve it cannot grade must say so."""

    def test_a_curve_with_an_empty_bucket_is_ungraded(self):
        rows = [dict(gap=5, loaded=1.0) for _ in range(300)] + [dict(gap=5, loaded=0.0) for _ in range(300)]
        c = T74.curve(rows, 5)
        self.assertIn("degenerate", c, "a curve whose gaps all tie was graded anyway")
        self.assertEqual(T74.shape(c)[0], "UNGRADED (thin buckets)")

    def test_a_populated_curve_is_still_graded(self):
        rows = [dict(gap=g, loaded=1.0 if g < 250 else 0.0) for g in range(500)]
        c = T74.curve(rows, 5)
        self.assertNotIn("degenerate", c)
        self.assertNotEqual(T74.shape(c)[0], "UNGRADED (thin buckets)")
