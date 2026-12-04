"""cool_down.sh: wait for the drive's temperature, not for a clock; give up after MAXWAIT."""
import os
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(REPO, "tools", "run", "cool_down.sh")


class CoolDownTest(unittest.TestCase):
    def _run(self, temp, maxc="45", maxwait="2"):
        d = tempfile.mkdtemp(); csv = os.path.join(d, "t.csv"); log = os.path.join(d, "l.log")
        open(csv, "w").write(f"1,{temp},88\n")
        env = dict(os.environ, NVME_TEMP_CSV=csv, COOL_POLL="1")
        subprocess.run(["bash", S, maxc, maxwait, log], env=env, cwd=REPO, timeout=30)
        return open(log).read()

    def test_returns_at_once_when_cool(self):
        # T67 (09-10): elapsed is reported to the millisecond now that the clock is EPOCHREALTIME rather
        # than a truncating `date +%s`; "after 2s" became "after 2.022s".
        self.assertRegex(self._run("40"), r"drive\(field \d\) 40 C <= 45 after \d+\.\d+s \(idle floor")

    def test_waits_then_starts_anyway_at_maxwait(self):
        body = self._run("70", maxwait="2")
        self.assertIn("still 70 C after 2s", body); self.assertIn("starting anyway", body)

    def test_runners_call_it_before_the_preflight(self):
        import glob, re
        for p in sorted(glob.glob(os.path.join(REPO, "scripts", "*.sh"))):
            b = open(p).read()
            if "hw_etiquette.py" not in b or re.search(r"weekend_chain|friday_chain|drive_replay|tier_replay", p):
                continue
            # T99 (10-11): the cap is that runner's TREATMENT (1200 s standard, 3600 s long), written as a variable whose default is the
            # standard cap -- the floor every other runner hard-codes. The property guarded here (a cool-down before the preflight,
            # standard by default) holds; only the spelling differs. Its launcher rolled main back on this regex, 18:26.
            call = r"tools/run/cool_down\.sh (45|auto) (1200|\"\$\{COOLCAP:-1200\}\")"
            self.assertRegex(b, call, os.path.basename(p))
            self.assertLess(re.search(call, b).start(), b.index("hw_etiquette.py"), os.path.basename(p))

    def test_syntax(self):
        self.assertEqual(subprocess.run(["bash", "-n", S]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
