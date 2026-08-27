"""chain_watchdog: its runner list must name every script that writes a *_chain.log, or a
parked/waiting runner reads as 'chain idle' (false CHAIN_IDLE at 08-27 21:14 during drift_ab's
quiet wait)."""
import glob
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WD = open(os.path.join(REPO, "scripts", "chain_watchdog.sh")).read()


def runner_names():
    names = []
    for p in glob.glob(os.path.join(REPO, "scripts", "*.sh")):
        body = open(p).read()
        if re.search(r"logs/[a-z0-9_]+_chain\.log", body) and "LOG=logs/" in body:
            names.append(os.path.basename(p)[:-3])
    return sorted(names)


class WatchdogTest(unittest.TestCase):
    def test_generic_runner_pattern_excludes_only_the_guards(self):
        """A hand-kept runner list went stale immediately (30 runners missing on 08-27);
        the watchdog must count ANY `bash scripts/<x>.sh` and exclude only the guards."""
        self.assertIn("pgrep -af 'bash scripts/[a-z0-9_]+\\.sh'", WD)
        self.assertIn("grep -vcE 'chain_watchdog|mem_guard|arm_health|guards_up'", WD)

    def test_live_count_sees_a_parked_runner(self):
        """Run the exact counting line against a fake parked runner."""
        import tempfile, time
        d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "scripts"))
        fake = os.path.join(d, "scripts", "zz_parked_runner.sh")
        open(fake, "w").write("#!/bin/bash\nsleep 30\n")
        p = subprocess.Popen(["bash", "scripts/zz_parked_runner.sh"], cwd=d)
        try:
            time.sleep(0.5)
            line = re.search(r"CHAIN=\$\((.*)\)\n", WD).group(1)
            n = int(subprocess.run(["bash", "-c", line], capture_output=True, text=True).stdout.strip() or 0)
            self.assertGreaterEqual(n, 1, "a parked runner must count as the chain being alive")
        finally:
            p.kill(); p.wait(timeout=5)

    def test_dumps_the_most_recent_chain_logs(self):
        self.assertIn("ls -t logs/*_chain.log", WD)

    def test_no_auto_restart(self):
        self.assertIn("no auto-restart by design", WD)

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, "scripts", "chain_watchdog.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
