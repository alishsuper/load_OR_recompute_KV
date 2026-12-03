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
        self.assertIn("pgrep -af 'bash (scripts|experiments/[a-z0-9_]+)/[a-z0-9_]+\\.sh'", WD)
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


class DetectorsMustNotMatchTheirOwnMention(unittest.TestCase):
    """09-09: an hour of idle GPU (15:44-16:46) went unflagged and the user noticed before the watchdog did.

    ENGINE was `pgrep -f 'vllm serve'` -- a bare literal, which matches ANY process whose command line merely
    MENTIONS an engine, including every health check that greps for one. A phantom engine resets the idle counter,
    so the watchdog can be permanently blind for as long as anyone is looking at the machine. This is the same
    self-match that has bitten pkill here before; the tree's convention is the bracket form.
    """

    def setUp(self):
        with open(os.path.join(REPO, "scripts", "chain_watchdog.sh")) as fh:
            self.src = fh.read()

    def test_the_engine_detector_is_bracketed(self):
        self.assertNotIn("pgrep -f 'vllm serve'", self.src,
                         "a bare literal matches any command that names an engine, including this watchdog's own "
                         "callers -- use the vll[m] serv[e] form")
        self.assertIn("vll[m] serv[e]", self.src)

    def test_no_detector_in_the_file_uses_a_bare_engine_or_client_literal(self):
        """Executable lines only -- the comment above the fix quotes the bare literal to explain it, and forbidding
        the string everywhere would ban the explanation along with the defect."""
        code = [l for l in self.src.splitlines() if l.strip() and not l.lstrip().startswith("#")]
        for i, line in enumerate(code, 1):
            for bad in ("'vllm serve'", '"vllm serve"', "'bench_client'", '"bench_client"'):
                self.assertNotIn(bad, line, f"line {i} uses {bad}, which self-matches; bracket one character")

    def test_it_reports_liveness_so_silence_is_not_ambiguous(self):
        """A watchdog that logs nothing while healthy cannot be distinguished from a wedged one -- establishing that
        the loop was even running took /proc archaeology on 09-09."""
        self.assertIn("alive (chain=", self.src)
        self.assertIn("BEAT", self.src)


