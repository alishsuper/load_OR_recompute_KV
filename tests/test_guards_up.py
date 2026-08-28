"""guards_up: must not be fooled by its caller's argv, and must start arm_health with six args."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GU = os.path.join(REPO, "scripts", "guards_up.sh")
BODY = open(GU).read()


class GuardsUpTest(unittest.TestCase):
    def test_detection_patterns_are_self_safe(self):
        """08-28 04:33: a shell whose command line quoted 'scripts/arm_health.sh' made guards_up
        believe the guard was running; it was dead for 8 minutes."""
        for name in ("mem_guard", "chain_watchdog", "arm_health"):
            self.assertIn(f"pgrep -f '^(/bin/)?bash scripts/{name}\\.sh [0-9]'", BODY, name)
        self.assertNotRegex(BODY, r"pgrep -c?f 'scripts/(mem_guard|chain_watchdog|arm_health)\.sh'")

    def test_arm_health_gets_six_args(self):
        m = re.search(r"scripts/arm_health\.sh ([0-9 ]+?) *>/dev/null", BODY)
        self.assertIsNotNone(m)
        self.assertEqual(len(m.group(1).split()), 6, m.group(1))

    def test_a_caller_quoting_the_name_does_not_count(self):
        """Run the detection line inside a shell whose argv contains the plain name."""
        line = "pgrep -f '^(/bin/)?bash scripts/arm_health\\.sh [0-9]' | wc -l"
        out = subprocess.run(["bash", "-c", f"# scripts/arm_health.sh mentioned here\n{line}"], capture_output=True, text=True).stdout.strip()
        real = subprocess.run(["bash", "-c", "ps -eo args | grep -cE '^(/bin/)?bash scripts/arm_health\\.sh [0-9]'"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(int(out), int(real), "anchored pattern must count exactly the real guard processes")

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", GU]).returncode, 0)



class WaitWatchGuardTest(unittest.TestCase):
    def test_guards_up_starts_the_wait_watch_with_anchored_pattern(self):
        b = open(os.path.join(REPO, "scripts", "guards_up.sh")).read()
        self.assertIn("pgrep -f '^(/bin/)?bash scripts/wait_watch\\.sh [0-9]'", b)
        self.assertIn("scripts/wait_watch.sh 120 12.8 1200 8055", b)


if __name__ == "__main__":
    unittest.main()
