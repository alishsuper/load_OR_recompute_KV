"""T55 step 1 (2026-09-07): the priced-admission simulator -- the gate on whether the live arm is worth 8 machine hours.

The criterion is admit iff P(reuse | k) x (recompute_s - read_s) > write_s, with a guard: when recompute_s <= read_s
nothing is admitted, because reading the block back cannot pay however certain the reuse. This test pins the arithmetic,
the guard, the online estimator and the disagreement counter on synthetic traces whose answers are known by hand.
"""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, REPO)
import sim_priced_admission as sp  # noqa: E402


class ReuseTable(unittest.TestCase):
    def test_the_last_row_is_not_truncated_to_zero(self):
        """09-07: the first run printed P(reuse | kmax) = 0.0% because a (kmax+1)-th miss was never counted, which made
        a monotone curve look non-monotone. The table is computed one row deeper than it is returned."""
        residue = [f"k{i % 50}" for i in range(50 * 8)]        # every key missed 8 times, tier cap 0 so nothing sticks
        tbl = sp.reuse_by_sighting(residue, cap=0, kmax=4)
        self.assertEqual(sorted(tbl), [1, 2, 3, 4])
        for k, (p, n) in tbl.items():
            self.assertEqual(n, 50, k)
            self.assertEqual(p, 1.0, f"every k-th miss here is followed by another, including k={k}")

    def test_a_key_seen_once_never_reused_reads_zero(self):
        tbl = sp.reuse_by_sighting([f"u{i}" for i in range(100)], cap=0, kmax=3)
        self.assertEqual(tbl[1][1], 100); self.assertEqual(tbl[1][0], 0.0)


class Price(unittest.TestCase):
    def test_the_guard_fires_when_reading_back_loses_to_recompute(self):
        """Llama-2 geometry on this drive: 512 KB/token at ~1 GB/s is 524 us/token to read against 250 to recompute."""
        out = self.run_cli(["--limit", "40", "--kv-bytes-per-token", "524288", "--recompute-us-per-token", "250",
                            "--read-mbps", "1000"])
        self.assertIn("admits NOTHING", out)
        self.assertNotIn("theta =", out)

    def test_the_price_is_a_real_threshold_when_the_read_pays(self):
        """Qwen geometry: 56 KB/token reads in 57 us against ~300 to recompute, so theta is a probability the table can
        actually cross."""
        out = self.run_cli(["--limit", "40", "--kv-bytes-per-token", "57344", "--recompute-us-per-token", "300",
                            "--read-mbps", "1000"])
        self.assertIn("theta = write / (recompute - read)", out)
        self.assertIn("implied k* =", out)
        self.assertIn("disagreement", out)

    def test_theta_is_write_over_recompute_minus_read(self):
        # 16 tokens x 300 us = 4.8 ms recompute; 16 x 57,344 B at 1 GB/s = 0.917 ms read and write
        recompute, read, write = 16 * 300e-6, 16 * 57344 / 1e9, 16 * 57344 / 1e9
        self.assertAlmostEqual(write / (recompute - read), 0.2363, places=3)

    def run_cli(self, extra):
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "sim_priced_admission.py")] + extra,
                           cwd=REPO, capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return r.stdout


class PricedPass(unittest.TestCase):
    def test_a_low_threshold_admits_everything_and_disagrees_with_the_counter_on_first_sightings(self):
        residue = [f"k{i % 20}" for i in range(20 * 5)]
        stores, loads, dis, dec, k_star = sp.priced_pass(residue, cap=10_000, theta=0.0)
        self.assertEqual(dec, 20 * 5 - loads, "every miss is one store decision")
        self.assertEqual(k_star, 1, "with theta 0 the first sighting already clears the bar")
        self.assertGreater(dis, 0, "the counter refuses first sightings, the price admits them")

    def test_an_unreachable_threshold_admits_nothing(self):
        residue = [f"k{i % 20}" for i in range(20 * 5)]
        stores, loads, dis, dec, k_star = sp.priced_pass(residue, cap=10_000, theta=1.5)
        self.assertEqual(stores, 0); self.assertIsNone(k_star)
        self.assertGreater(dis, 0, "the counter admits repeats, the price admits none: they disagree")

    def test_disagreement_is_counted_per_decision_not_per_key(self):
        residue = ["a", "a", "a", "b"]
        _, _, dis, dec, _ = sp.priced_pass(residue, cap=0, theta=1.5)
        self.assertEqual(dec, 4); self.assertEqual(dis, 2, "a's 2nd and 3rd sightings: counter yes, price no")


if __name__ == "__main__":
    unittest.main()
