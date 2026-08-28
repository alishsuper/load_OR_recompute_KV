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
