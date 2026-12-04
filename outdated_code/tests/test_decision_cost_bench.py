"""tools/decision_cost_bench.py (2026-09-22): what OUR RULE adds to a lookup.

The user, 09-22: *"we need to make sure the decision time is very small, because if the decision time is too long we can just do
fetching as other works are doing now. so we need to prove that the decision is very quick."* That makes the decision cost a
pass/fail property of the method, not a curiosity — and it makes it important that the three things called "the decision time" stay
separated:

  1. the directory walk (tools/directory_check_bench.py) — every system with a cache pays it, rule or no rule;
  2. the rule's own arithmetic — this bench;
  3. the bounded probe — 5-7 s per window, the honest headline cost, and not arithmetic at all.

Pinned here: the bench measures the real `_wait_declines` with the rule actually deciding (a bench that silently took a cold-start
early return would report the cost of an `if`), it says what it excludes, and the measured cost stays far below one chunk's
recompute.
"""
import json
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BENCH = os.path.join(REPO, "tools", "decision_cost_bench.py")
PY = os.path.join(REPO, ".venv_lmcache", "bin", "python")
CHUNK_RECOMPUTE_US = 256 * 300.0          # one 256-token chunk at the Llama-2 prefill constant = 76,800 µs


def read():
    with open(BENCH) as fh:
        return fh.read()


@unittest.skipUnless(os.path.exists(PY), "the LMCache venv is not present")
class TheBench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = subprocess.run([PY, BENCH, "--repeat", "300", "--entries", "20000", "--json"],
                             capture_output=True, text=True, timeout=300, cwd=REPO)
        assert out.returncode == 0, out.stderr[-2000:]
        cls.d = json.loads(out.stdout)

    def test_the_rule_actually_decided(self):
        """The failure this guards: a cold-start early return would make the bench time an `if` and report ~0 µs."""
        s = self.d["stats"]
        self.assertEqual(s["decisions"], 300 * 3)
        self.assertEqual(s["declined"] + s["fetched"], s["decisions"])
        self.assertGreater(s["declined"], 0, "with a 2 s finished-load wait priced against a 13-chunk hit the rule must decline")

    def test_the_cost_grows_with_the_hit_and_stays_far_under_one_chunks_recompute(self):
        rows = {r["chunks"]: r for r in self.d["rows"]}
        self.assertLess(rows[13]["median_us"], rows[32]["median_us"], "more chunks = more dict reads")
        for r in self.d["rows"]:
            self.assertLess(r["p99_us"], CHUNK_RECOMPUTE_US / 100,
                            f"{r['label']}: p99 {r['p99_us']:.1f} µs is over 1 % of one chunk's recompute")

    def test_every_hit_size_is_reported(self):
        self.assertEqual(sorted(r["chunks"] for r in self.d["rows"]), [13, 26, 32])
        for r in self.d["rows"]:
            for k in ("median_us", "p99_us", "max_us"):
                self.assertGreater(r[k], 0.0, f"{r['label']} has no {k}")


class ItsShape(unittest.TestCase):
    def test_it_says_what_it_excludes(self):
        t = read()
        for s in ("round trip", "bounded probe", "LOWER BOUND"):
            self.assertIn(s, t, f"the bench must name {s!r} among its limits")

    def test_it_separates_the_three_costs_in_its_own_docstring(self):
        t = read()
        for s in ("THE DIRECTORY WALK", "THE RULE'S OWN ARITHMETIC", "THE INFORMATION COST"):
            self.assertIn(s, t)

    def test_it_names_no_engine_or_client_in_full(self):
        t = read()
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)


if __name__ == "__main__":
    unittest.main()
