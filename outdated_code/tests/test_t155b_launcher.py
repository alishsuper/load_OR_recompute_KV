"""T155 step b's launcher (10-12): chained behind T156, merges t155b with its tests, gates, runs o1 and o2 on Qwen2.5, reads both."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys as _sys  # noqa: E402
_sys.path.insert(0, os.path.join(REPO, "tests"))   # registration_order
L = "scripts/gated_t155b_launch.sh"


def _read():
    with open(os.path.join(REPO, L)) as fh:
        return fh.read()


class TheLauncher(unittest.TestCase):
    def test_it_parses(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, L)]).returncode, 0)

    def test_it_waits_on_t156_and_its_hold(self):
        t = _read()
        self.assertIn('grep -qE "=== T156 (FINISHED|NOT RUN)" logs/t156_launch.log', t)
        self.assertIn("logs/T155B_HOLD", t)

    def test_it_merges_t155b_with_its_tests_and_verifies_the_probe(self):
        t = _read()
        self.assertIn("BRANCH=t155b\n", t)
        self.assertIn("tests.test_t155b_cotenant_phases tests.test_sched_rule_one_chunk_probe", t)
        self.assertIn("grep -q 'SCHED PROBE ACTIVE' lmcache_hook/rlkv_sched_rule.py", t)

    def test_two_sessions_on_unused_names_and_the_reading(self):
        t = _read()
        self.assertIn('for SESSION in "o3 forward" "o4 reverse"; do', t)
        self.assertIn('bash "$RUNNER" qwen "$SFX" "$ORDER"', t)
        self.assertIn("tools/t155_analysis.py lm_o3 lm_o4", t)
        import registration_order as RO      # unused when the launcher was committed, not forever
        names = re.search(r"for A in (lm_o3qn_s8b4[^;]+);", t).group(1).split()
        self.assertEqual(RO.banked_before(L, [f"results/prefetch_ceiling/{n}.json" for n in names]), [], "a session name was taken")
        self.assertIn("=== T155B FINISHED", t)

    def test_literals_are_split(self):
        t = _read()
        self.assertIn("V='vllm '", t); self.assertNotIn("pgrep -f 'vllm serve", t)


if __name__ == "__main__":
    unittest.main()
