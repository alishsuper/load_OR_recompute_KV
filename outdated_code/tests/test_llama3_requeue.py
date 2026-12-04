"""llama3_requeue: parks behind the queue's tail marker, then hands to llama3_pair.sh."""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = open(os.path.join(REPO, "scripts", "llama3_requeue.sh")).read()


class RequeueTest(unittest.TestCase):
    def test_waits_for_the_ol375_marker_that_ol375_pair_writes(self):
        o = open(os.path.join(REPO, "scripts", "ol375_pair.sh")).read()
        self.assertIn("OL375 PAIR COMPLETE", o); self.assertIn("OL375 PAIR FAILED", o)
        self.assertIn('grep -qE "OL375 PAIR (COMPLETE|FAILED)" logs/ol375_pair_chain.log', B)

    def test_hands_to_llama3_pair_with_the_go_marker(self):
        self.assertLess(B.index("OL375 marker seen"), B.index("touch logs/LLAMA3_GO"))
        self.assertLess(B.index("touch logs/LLAMA3_GO"), B.index("bash scripts/llama3_pair.sh"))

    def test_lock_and_syntax(self):
        self.assertRegex(B, r'mkdir "\$LOCK" 2>/dev/null \|\|')
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "llama3_requeue.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
