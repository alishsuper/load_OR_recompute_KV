"""scripts/gated_t114_launch.sh (2026-09-22): run the sweep overnight, behind T113's merge.

The value of chaining is that the first arm's effect gate says within ~10 minutes whether the timers work in a real serving
process -- the one thing their unit tests cannot establish. The risk is that it starts a 7-hour run on freshly merged serving-path
code with nobody watching, so what is pinned here is that it refuses on every condition that would make the night worthless, and
that it can be stopped with a file.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = os.path.join(REPO, "scripts", "gated_t114_launch.sh")


def read():
    with open(L) as fh:
        return fh.read()


class TheLauncher(unittest.TestCase):
    def test_it_parses_and_is_not_named_like_a_runner(self):
        self.assertEqual(subprocess.run(["bash", "-n", L]).returncode, 0)
        self.assertIsNone(re.match(r"t[0-9]", os.path.basename(L)))

    def test_the_order_is_merge_marker_then_quiet_then_holds_then_clean_tree_then_gate_then_run(self):
        t = read()[read().index('say "armed;'):]
        idx = [t.index(x) for x in ("=== T113 MERGED", 'pgrep -f "${V}serve"', "logs/T114_HOLD", "logs/ARM_ALERT",
                                    "logs/DRIVE_HOLD", "DIRT=$(", "chain_gate.sh", "for PHASE in llama qwen")]
        self.assertEqual(idx, sorted(idx))

    def test_a_refused_merge_stops_it_rather_than_waiting_twelve_hours(self):
        t = read()
        self.assertIn("=== T113 NOT MERGED", t)
        self.assertLess(t.index("=== T113 NOT MERGED"), t.index("twelve hours"))

    def test_it_refuses_if_the_merge_did_not_carry_the_runner(self):
        self.assertIn('[ -f "$RUNNER" ] || stop', read())

    def test_a_hold_file_stops_it_before_every_session_not_only_at_the_start(self):
        """The property, not a count: the hold is honoured once before the gate and again inside the loop, so a file dropped
        after llama has started still prevents qwen. (An earlier version of this test counted occurrences and was simply
        wrong -- the same mistake the suite caught in sitecustomize's install count this afternoon.)"""
        t = read()
        pre = t.index("[ -f logs/T114_HOLD ] && stop")
        loop = t.index("for PHASE in llama qwen")
        inloop = t.index("logs/T114_HOLD", loop)
        self.assertLess(pre, loop, "checked before the gate")
        self.assertGreater(inloop, loop, "and again inside the session loop")

    def test_llama_runs_first_because_it_carries_the_timers_pair(self):
        self.assertIn("for PHASE in llama qwen", read())

    def test_it_names_no_engine_or_client_in_full(self):
        t = read()
        for word in ("vllm" + " serve", "bench_" + "client"):
            self.assertNotIn(word, t)
