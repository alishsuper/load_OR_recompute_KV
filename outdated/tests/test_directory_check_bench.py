"""tools/directory_check_bench.py: the cost of checking LMCache's in-DRAM directory, on the real class (board of 09-14).

The proposal's assumption A3 (t_chk ~ 0) and the 09-21 deck's model slide rest on this number, so the tool is pinned: it must time
the REAL LocalDiskBackend.contains (not a reimplementation -- memory: check-with-the-real-tool), walk a prefix and stop at the first
miss, and come out orders of magnitude under one chunk's recompute (256 tokens x 300 us = 77 ms)."""
import json
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(REPO, ".venv_lmcache", "bin", "python")
TOOL = os.path.join(REPO, "tools", "directory_check_bench.py")


class Source(unittest.TestCase):
    def test_it_times_lmcaches_own_contains_and_says_what_it_leaves_out(self):
        src = open(TOOL, encoding="utf-8").read()
        self.assertIn("from lmcache.v1.storage_backend.local_disk_backend import LocalDiskBackend", src)
        self.assertIn("b.contains(k, pin=True)", src); self.assertIn("break", src)
        self.assertIn("does NOT include", src); self.assertIn("lower bound", src)


@unittest.skipUnless(os.path.exists(PY), "LMCache venv not present")
class Run(unittest.TestCase):
    def test_a_full_prompt_is_checked_in_well_under_a_millisecond(self):
        r = subprocess.run([PY, TOOL, "--entries", "20000", "--repeat", "200", "--json"], capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        d = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual([x["chunks"] for x in d["rows"]], [13, 26, 32])
        for x in d["rows"]:
            self.assertGreater(x["median_us"], 0.0)
            self.assertLess(x["median_us"], 1000.0, "three orders of magnitude of slack: the claim is 'microseconds, not milliseconds'")
        self.assertLess(d["rows"][0]["median_us"], d["rows"][2]["median_us"] * 1.5, "cost grows with the chunks walked, roughly")


if __name__ == "__main__":
    unittest.main()
