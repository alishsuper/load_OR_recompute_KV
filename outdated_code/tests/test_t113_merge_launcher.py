"""scripts/gated_t113_merge.sh (2026-09-22): land the term timers on main only when the pilot chain is over.

lmcache_hook/ is a serving path, and check_pairing fails a pair whose arms differ in one by the letter. A "session" is not just a
live engine: T123 runs four sessions back to back with 20-minute cool-downs, and a merge landing in a cool-down splits a session
as surely as one landing mid-arm (the 09-09 lesson that voided T56). So the order of the checks is the safety property, and it is
pinned here -- along with the two things that make a bad merge recoverable: main is untouched if git cannot merge cleanly, and
rolled back if the MERGED tree fails the task's own tests.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = os.path.join(REPO, "scripts", "gated_t113_merge.sh")


def read():
    with open(L) as fh:
        return fh.read()


class TheLauncher(unittest.TestCase):
    def test_it_parses_and_is_not_named_like_a_runner(self):
        self.assertEqual(subprocess.run(["bash", "-n", L]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(L)), "a t-prefixed name reads as a live runner to the commit guard")

    def test_the_order_is_marker_then_quiet_then_holds_then_clean_tree_then_merge_then_tests(self):
        t = read()[read().index('say "armed;'):]
        idx = [t.index(x) for x in ("=== T123 COMPLETE", 'pgrep -f "${V}serve"', "logs/T113_HOLD", "logs/ARM_ALERT",
                                    "logs/DRIVE_HOLD", "DIRT=$(", "git merge --no-ff", "unittest")]
        self.assertEqual(idx, sorted(idx))

    def test_it_waits_for_all_four_sessions_not_just_one(self):
        self.assertIn("-ge 4", read(), "one COMPLETE marker is one session of four")

    def test_the_quiet_check_counts_a_runner_not_only_an_engine(self):
        """A cool-down has no engine and is still inside a session."""
        t = read()
        self.assertIn("bash scripts/t[0-9][0-9a-z_]*", t)

    def test_a_dirty_merge_leaves_main_untouched(self):
        t = read()
        self.assertIn("git merge --abort", t)
        self.assertLess(t.index("git merge --abort"), t.index("merged:"), "abort before anything is reported as merged")

    def test_a_merged_tree_that_fails_its_tests_is_rolled_back_and_alerts(self):
        t = read()
        self.assertIn('git reset --hard "$BEFORE"', t)
        self.assertIn("T113_MERGE_FAILED", t)
        self.assertLess(t.index("BEFORE=$(git rev-parse HEAD)"), t.index("git merge --no-ff"), "the rollback point is taken first")

    def test_it_starts_nothing(self):
        """T113's deliverable is merged code. A launcher that also started a run would arm an unregistered experiment."""
        t = read()
        for word in ("chain_gate.sh", "gpu_load_pilot.sh", "t110_finished_wait.sh"):
            self.assertNotIn(word, t)

    def test_it_names_no_engine_or_client_in_full(self):
        t = read()
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)
