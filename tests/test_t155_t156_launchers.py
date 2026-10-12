"""T155a and T156 launchers (10-12; the user: "I like you've created the tasks t155, t156 and t157"). Static pins: the chain is
T154 -> T155a (the co-tenant probe, no engine) -> T156 (the CPU-load term after the wait); each waits on its predecessor's marker,
honours its hold, merges its branch with its tests, and T156 never waits on a probe for more than three hours."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys as _sys  # noqa: E402
_sys.path.insert(0, os.path.join(REPO, "tests"))   # registration_order
A, B = "scripts/gated_t155a_launch.sh", "scripts/gated_t156_launch.sh"


def _read(p):
    return open(os.path.join(REPO, p)).read()


class TheChain(unittest.TestCase):
    def test_both_parse(self):
        for p in (A, B):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, p)]).returncode, 0, p)

    def test_t155a_waits_on_t154_merges_t155_runs_the_probe_and_always_marks(self):
        t = _read(A)
        self.assertIn('grep -qE "=== T154 (FINISHED|NOT RUN)" logs/t154_launch.log', t)
        self.assertIn("logs/T155_HOLD", t); self.assertIn("BRANCH=t155\n", t); self.assertIn("tests.test_cotenant_probe", t)
        self.assertIn("bash tools/cotenant_probe.sh", t)
        self.assertIn('done_mark "verdict', t, "T156 waits on this marker whatever the probe found")

    def test_t156_waits_on_both_markers_with_a_bound(self):
        t = _read(B)
        self.assertIn('grep -qE "=== T154 (FINISHED|NOT RUN)" logs/t154_launch.log', t)
        self.assertIn('grep -qE "=== T155a (FINISHED|NOT RUN)" logs/t155a_launch.log', t)
        self.assertIn('[ "$W" -gt 180 ]', t)
        self.assertIn("logs/T156_HOLD", t); self.assertIn("BRANCH=t156\n", t)

    def test_t156_runs_four_sessions_on_unused_names_and_reads_both_models(self):
        t = _read(B)
        for s in ("llama k1 561 forward", "llama k2 562 reverse", "qwen k1 561 forward", "qwen k2 562 reverse"):
            self.assertIn(s, t)
        names = re.search(r"for A in (lm_k1lc_s8b4[^;]+);", t).group(1).split()
        self.assertEqual(len(names), 8)
        import registration_order as RO      # 10-13: unused WHEN THE LAUNCHER WAS COMMITTED, not forever (T156 has run since)
        self.assertEqual(RO.banked_before(B, [f"results/prefetch_ceiling/{n}.json" for n in names]), [], "a session name was taken")
        self.assertIn('tools/t156_analysis.py lm_k1 lm_k2 --phase "$PHASE"', t)
        self.assertIn('bash "$RUNNER" "$PHASE" cpu "$SFX" "$SEED" "$ORDER"', t)

    def test_literals_are_split_and_names_do_not_read_as_runners(self):
        for p in (A, B):
            t = _read(p)
            self.assertIn("V='vllm '", t); self.assertNotIn("pgrep -f 'vllm serve", t)
            self.assertFalse(re.match(r"scripts/t[0-9]", p), "a launcher named scripts/tNNN... reads as a live runner")
        self.assertIn("P_='cotenant_''probe'", _read(B))


if __name__ == "__main__":
    unittest.main()
