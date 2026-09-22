"""tools/mk_stoch_sched.py's load axis (2026-09-22).

`--concurrency` is not a load axis on this harness. The client's in-flight count is capped PER REQUEST INDEX by the schedule file
(segments of `workers` by regime: burst 8, mid 4, drain 1), and `--concurrency` is only an upper bound on that. Measured on the
T123 pilot: at `--concurrency 16` the mean in-flight was 6.77 against 6.76 at 8, so the two arms were one experiment run twice and
their TTFTs matched to 3 ms.

The axis therefore lives in the schedule, and the property that makes it a clean one is pinned here: the RNG draws regime names,
segment counts and pause lengths, and never the worker allowance -- so the same seed and N at a different level must emit the
SAME PATTERN. If that ever stops holding, two arms at different load are no longer index-locked and per-index pairing silently
breaks (the bb2 lesson this generator's docstring already carries).
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN = os.path.join(REPO, "tools", "mk_stoch_sched.py")


def make(tmp, seed, n, tag, workers=None):
    argv = [sys.executable, GEN, str(seed), str(n), tag] + ([workers] if workers else [])
    r = subprocess.run(argv, cwd=tmp, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-1500:]
    with open(os.path.join(tmp, "data", "sched", f"{tag}.json")) as fh:
        return json.load(fh), r.stdout


class TheLoadAxis(unittest.TestCase):
    def test_the_level_changes_and_the_pattern_does_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, _ = make(tmp, 20260814, 400, "base")
            hi, _ = make(tmp, 20260814, 400, "hi", "burst=32,mid=16,drain=4")
            self.assertEqual([s["start"] for s in base["segments"]], [s["start"] for s in hi["segments"]])
            self.assertEqual([s["count"] for s in base["segments"]], [s["count"] for s in hi["segments"]])
            self.assertEqual([s["regime"] for s in base["segments"]], [s["regime"] for s in hi["segments"]])
            self.assertEqual(base["pauses"], hi["pauses"], "pause indices and lengths must not move with the level")
            self.assertNotEqual([s["workers"] for s in base["segments"]], [s["workers"] for s in hi["segments"]])

    def test_the_truth_labels_are_identical_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            make(tmp, 7, 300, "a")
            make(tmp, 7, 300, "b", "burst=24,mid=12,drain=2")
            t = lambda tag: json.load(open(os.path.join(tmp, "data", "sched", f"{tag}_truth.json")))
            self.assertEqual(t("a"), t("b"))

    def test_each_regime_carries_the_level_it_was_given(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, out = make(tmp, 20260814, 400, "x", "burst=32,mid=16,drain=4")
            got = {s["regime"]: s["workers"] for s in d["segments"]}
            self.assertEqual(got, {"burst": 32, "mid": 16, "drain": 4})
            self.assertEqual(d["regimes"]["burst"]["workers"], 32, "the level is recorded in the file itself")
            self.assertIn("peak 32", out, "the generator states the peak it produced")

    def test_an_unknown_regime_is_refused_rather_than_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sys.executable, GEN, "1", "100", "bad", "burts=32"], cwd=tmp, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("unknown regime", r.stdout + r.stderr)

    def test_the_default_is_unchanged_so_every_banked_arm_stays_reproducible(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, _ = make(tmp, 20260814, 4800, "same")
            live = json.load(open(os.path.join(REPO, "data", "sched", "stoch_a.json")))
            self.assertEqual(d["segments"], live["segments"], "stoch_a must still regenerate byte-for-byte")
            self.assertEqual(d["pauses"], live["pauses"])


if __name__ == "__main__":
    unittest.main()
