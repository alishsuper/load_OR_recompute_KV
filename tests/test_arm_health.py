"""arm_health: the disk floor must STOP the writer, not only raise a flag (08-28 04:23: an
unbounded stock fs tier wrote the OS disk at 42 GB/min; a flag at 100 GB is ~2 min of margin)."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AH = os.path.join(REPO, "scripts", "arm_health.sh")
BODY = open(AH).read()


class ArmHealthTest(unittest.TestCase):
    def test_disk_low_ends_the_client_not_the_engine(self):
        i = BODY.index('=== DISK LOW:')   # the code, not the header comment
        block = BODY[i:i + 900]
        self.assertIn("pkill -TERM -f 'bench_cl[i]ent.py'", block, "client first, via the runner's own teardown")
        self.assertNotIn("VLLM::", block, "never kill the engine directly from the disk floor")
        self.assertIn("PROTECTIVE STOP", block)

    def test_pgrep_pattern_cannot_match_the_guard_itself(self):
        self.assertIn("bench_cl[i]ent.py", BODY)

    def test_still_flags(self):
        self.assertIn('echo "DISK_LOW ${DFREE}G', BODY)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", AH]).returncode, 0)


if __name__ == "__main__":
    unittest.main()


class StallSignalTest(unittest.TestCase):
    def test_stall_requires_both_partial_and_200ok_flat(self):
        """08-28 08:07: a false STALLED on a healthy arm -- the 200-request checkpoint cadence
        (~7 min) sits inside the 8-min window. The engine's 200-OK count must also be flat."""
        b = open(AH).read()
        self.assertIn("grep -c '200 OK'", b)
        self.assertIn('[ "${OK:-0}" = "${LAST_OK:-x}" ]', b)
        self.assertIn("LAST_OK=${OK:-0}", b)

    def test_orphan_check_honours_a_fresh_hold_and_the_orphan_test_raises_it(self):
        # 09-06 18:44: the orphan test's fake client tripped the live guard (ORPHANED_CLIENT in logs/ARM_ALERT mid-commit).
        self.assertIn("HOLD=logs/.arm_health_orphan_hold", BODY)
        self.assertIn('if [ -f "$HOLD" ] && [ -n "$(find "$HOLD" -mmin -10 2>/dev/null)" ]; then VERDICT="OK held', BODY)
        self.assertIn("else VERDICT=$(tools/run/orphaned_client_check.sh 2>/dev/null); fi", BODY)
        T = open(os.path.join(REPO, "tests", "test_orphaned_client_check.py")).read()
        self.assertIn('HOLD = os.path.join(REPO, "logs", ".arm_health_orphan_hold")', T)
        self.assertIn("def setUp(self):", T); self.assertIn("def tearDown(self):", T); self.assertIn("os.unlink(HOLD)", T)
        # the hold is a live-guard concern only: the detector under test must not read it
        D = open(os.path.join(REPO, "tools", "run", "orphaned_client_check.sh")).read()
        self.assertNotIn("arm_health_orphan_hold", D)

