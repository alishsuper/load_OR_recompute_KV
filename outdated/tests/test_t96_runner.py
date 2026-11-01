"""T96 (2026-09-19): Qwen beyond the page cache. The runner is T53's machinery with ONE new mechanism -- the engine's
systemd scope held to a ceiling that leaves the page cache ~12-16 GB -- and a mechanism nobody verified would be one
more arm that measured nothing. So: the ceiling must be IN the launch line and far under T53's 120 GB, the engine's own
footprint must be checked against it at startup (a ceiling under the footprint throttles the engine instead of
bounding the cache), the cache size must be logged through the arm, and the validity rule must refuse a run whose
reads still came from RAM."""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t96_analysis as ta  # noqa: E402

RUNNER = open(os.path.join(REPO, "scripts", "t96_qwen_pagecache.sh")).read()
CODE = "\n".join(l for l in RUNNER.splitlines() if not l.lstrip().startswith("#"))


class Runner(unittest.TestCase):
    def test_it_parses_and_runs_exactly_three_rungs(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "t96_qwen_pagecache.sh")]).returncode, 0)
        runs = re.findall(r"^lm_run \$\{LMP\}_(\w+)", CODE, re.M)
        self.assertEqual(runs, ["cpuonly", "disk", "disk_wait"])
        self.assertNotIn("ADMIT", CODE, "no admission rung: on Qwen that is T102's question, gated")

    def test_the_ceiling_is_in_the_launch_line_and_far_under_t53s(self):
        m = re.search(r"systemd-run --user --scope[^\n]*", CODE)
        self.assertIsNotNone(m)
        self.assertIn("-p MemoryHigh=${LM_MEM_HIGH}", m.group(0)); self.assertIn("-p MemoryMax=${LM_MEM_MAX}", m.group(0))
        self.assertIn("-p MemorySwapMax=0", m.group(0))
        high = int(re.search(r"LM_MEM_HIGH=(\d+)G", CODE).group(1)); mx = int(re.search(r"LM_MEM_MAX=(\d+)G", CODE).group(1))
        self.assertLessEqual(high, 48, "T53's 120 GB cap held the whole hot set in cache; the ceiling must be far under it")
        self.assertGreater(mx, high, "MemoryMax is the hard stop above MemoryHigh, not the same number")
        self.assertEqual(int(re.search(r"LM_MEM_HIGH_GB=(\d+)", CODE).group(1)), high, "the numeric twin used by the footprint check drifted")

    def test_every_arm_gets_the_same_ceiling(self):
        self.assertEqual(len(re.findall(r"systemd-run --user --scope", CODE)), 1, "one launch line for all three arms, so the ceiling is not the variable")

    def test_the_footprint_is_checked_at_startup_and_a_bad_ceiling_is_not_retried(self):
        self.assertIn('systemctl --user show -p ControlGroup --value "rlkv-t96-${ARM}.scope"', CODE)
        self.assertIn("memory.stat", CODE)
        self.assertIn("(a + s) > (h - 8)", CODE, "anon + shmem must leave >= 8 GB of cache under MemoryHigh")
        self.assertIn('touch "logs/.effect_fail_${ARM}"', CODE.split("end_early()")[1].split("\n")[0], "a wrong ceiling must not be retried three times")
        self.assertIn("memory.stat is unreadable", CODE, "an unverifiable bound ends the arm too")

    def test_the_cache_size_is_logged_through_the_arm(self):
        self.assertIn("cgroup at ${N} requests: anon $(cgstat anon) shmem $(cgstat shmem) file $(cgstat file)", CODE)
        self.assertIn("memory.events", CODE)

    def test_the_analysis_is_the_tested_tool_and_the_markers_are_t96s(self):
        self.assertIn('tools/t96_analysis.py "$LMP" --bpt "$QWEN_BPT" --mem-high "$LM_MEM_HIGH"', CODE)
        self.assertIn("=== T96 COMPLETE", CODE); self.assertIn("=== T96 FAILED", CODE)
        self.assertNotIn("=== T53", CODE)
        self.assertIn("QWEN_BPT=57344", CODE)


class Analysis(unittest.TestCase):
    LINE = "LMCache INFO: Reqid: cmpl-%d, Total tokens 6770, Inference Engine computed tokens: 0, LMCache hit tokens: %d, need to load: %d\n"

    def test_loaded_tokens_are_summed_from_the_request_lines(self):
        text = "".join(self.LINE % (i, 6000, 5000) for i in range(10)) + "noise\n"
        self.assertEqual(ta.loaded_tokens(text), (60000, 50000))
        self.assertEqual(ta.loaded_tokens("nothing here"), (0, 0))

    def test_the_cpu_tiers_share_is_not_charged_to_the_device(self):
        self.assertEqual(ta.disk_attributable_bytes(3_000_000, 200_000, 57344), 2_800_000 * 57344)
        self.assertEqual(ta.disk_attributable_bytes(100, 200, 57344), 0)

    def test_validity_is_half_the_attributable_load(self):
        self.assertEqual(ta.validity(49, 100)[0], False)
        self.assertEqual(ta.validity(50, 100)[0], True)
        self.assertEqual(ta.validity(10, 0), (False, 0.0), "no attributable load at all is INVALID, not a division error")

    def test_the_verdict_follows_the_registration(self):
        self.assertTrue(ta.verdict(False, 0.1, -2000, -30).startswith("INVALID"), "an invalid run has no finding, whatever t1 says")
        self.assertIn("STILL HELPS", ta.verdict(True, 0.9, -1500, -20))
        self.assertIn("working-set story", ta.verdict(True, 0.9, +900, +12))
        self.assertIn("within noise", ta.verdict(True, 0.9, +30, +0.8))

    def test_t53s_own_numbers_would_have_been_invalid(self):
        # T87's disk arm: 3.60 M hit tokens (~206 GB of KV) and 20 GB read from the device -- about 10%
        valid, share = ta.validity(20e9, 3.6e6 * 57344)
        self.assertFalse(valid); self.assertAlmostEqual(share, 0.097, places=2)


if __name__ == "__main__":
    unittest.main()
