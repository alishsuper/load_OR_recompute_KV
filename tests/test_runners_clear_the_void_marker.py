"""A repeated arm is judged by the GPU keeper and the drive keeper again (12-30).

WHY THIS EXISTS. When another user's process appears on a GPU during an arm, tools/guards/gpu_keeper.sh ends the client and
writes logs/.substrate_void_<arm>; tools/guards/drive_keeper.sh does the same for the drive. Both keepers then leave an arm
whose marker exists alone, so that one attempt is voided once and not again every minute. The marker stayed on disk after the
attempt. On 12-29 an arm voided at 12:04 was started again under the same name at 18:40: the marker of 12:04 was still there,
so the GPU keeper did not judge the second attempt at all. It ran without the guard until the marker was renamed by hand.

THE RULE. The runner removes the marker at the arm's start, in the function that starts an arm, before any engine exists.
Nothing else may remove it: the keepers need it for as long as the attempt they voided is alive.
"""
import glob
import os
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNERS = sorted(glob.glob(os.path.join(REPO, "experiments", "*", "run_*.sh")))
START = '  rm -f "logs/.effect_fail_${ARM}"'          # the first line of an arm's own start, in lm_arm()
CLEAR = '  if [ -f "logs/.substrate_void_${ARM}" ]; then say '
# this runner starts its own drive guard per arm and removes the marker on the line that does so
OWN_GUARD = os.path.join("experiments", "network_tier", "run_network_cache_on_a_drive.sh")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def code_lines(text):
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]


class EveryRunnerClearsTheMarkerAtAnArmsStart(unittest.TestCase):
    def test_there_are_runners_to_check(self):
        self.assertGreaterEqual(len(RUNNERS), 13)

    def test_the_line_follows_the_arms_first_line_in_every_runner(self):
        checked = 0
        for path in RUNNERS:
            rel = os.path.relpath(path, REPO)
            lines = code_lines(read(path))
            starts = [i for i, l in enumerate(lines) if l == START]
            if rel == OWN_GUARD:
                self.assertEqual(starts, [], rel)
                continue
            self.assertEqual(len(starts), 1, rel + ": one start of an arm")
            nxt = lines[starts[0] + 1]
            self.assertTrue(nxt.startswith(CLEAR), rel + ": the marker is removed right after the arm's first line\n" + nxt)
            self.assertTrue(nxt.rstrip().endswith('rm -f "logs/.substrate_void_${ARM}"; fi'), rel)
            self.assertEqual(sum("substrate_void" in l for l in lines), 1, rel + ": removed at the arm's start and nowhere else")
            checked += 1
        self.assertEqual(checked, len(RUNNERS) - 1)

    def test_it_is_removed_inside_the_function_that_starts_an_arm_and_before_the_gpu_preflight(self):
        for path in RUNNERS:
            rel = os.path.relpath(path, REPO)
            if rel == OWN_GUARD:
                continue
            text = read(path)
            body = text.split("\nlm_arm() {", 1)[1]
            self.assertIn(CLEAR, body.split("\n}\n", 1)[0], rel + ": in lm_arm()")
            self.assertLess(body.index(CLEAR), body.index("hw_etiquette.py"), rel + ": before the GPU preflight, so before any engine")

    def test_the_runner_with_its_own_drive_guard_removes_it_before_that_guard_starts(self):
        text = read(os.path.join(REPO, OWN_GUARD))
        line = [l for l in text.splitlines() if "substrate_void" in l and not l.lstrip().startswith("#")]
        self.assertEqual(len(line), 1)
        self.assertIn('rm -f "logs/kv_drive_guard_${ARM}.csv" "logs/kv_drive_guard_${ARM}.abort" "logs/.substrate_void_${ARM}"', line[0])
        self.assertLess(text.index(line[0]), text.index("python3 tools/guards/kv_drive_guard.py \"$ARM\""))

    def test_a_runner_never_writes_the_marker(self):
        """Only a keeper voids an arm."""
        for path in RUNNERS:
            for l in code_lines(read(path)):
                if "substrate_void" in l:
                    self.assertNotIn("touch", l.split("substrate_void")[0].rsplit(";", 1)[-1], os.path.relpath(path, REPO))


class TheLineDoesWhatItSays(unittest.TestCase):
    """Each runner's own line, run by bash in an empty directory with a stand-in say()."""

    def run_line(self, line, marker):
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(tmp, "logs"))
            other = os.path.join(tmp, "logs", ".substrate_void_lm_zz9vb_s16b4")       # another arm's marker stays
            open(other, "w").close()
            mine = os.path.join(tmp, "logs", ".substrate_void_lm_zz9va_s16b4")
            if marker:
                open(mine, "w").close()
            script = 'say() { echo "SAID $*"; }\nlm_arm() {\n  local ARM=$1\n' + line + '\n  echo "the arm goes on rc=$?"\n}\nlm_arm lm_zz9va_s16b4\n'
            r = subprocess.run(["bash", "-c", script], cwd=tmp, capture_output=True, text=True, timeout=30)
            return r.returncode, r.stdout + r.stderr, os.path.exists(mine), os.path.exists(other)

    def lines(self):
        out = []
        for path in RUNNERS:
            hit = [l for l in read(path).splitlines() if l.startswith(CLEAR)]
            if hit:
                out.append((os.path.relpath(path, REPO), hit[0]))
        self.assertEqual(len(out), len(RUNNERS) - 1)
        return out

    def test_a_leftover_marker_is_removed_and_the_log_says_so(self):
        for rel, line in self.lines():
            rc, out, mine, other = self.run_line(line, marker=True)
            self.assertEqual(rc, 0, rel + out)
            self.assertFalse(mine, rel + ": the arm's marker is gone")
            self.assertTrue(other, rel + ": another arm's marker is not touched")
            self.assertIn("SAID   lm_zz9va_s16b4: the void marker of an earlier attempt is removed", out, rel)
            self.assertIn("the arm goes on rc=0", out, rel)

    def test_without_a_marker_nothing_is_said_and_the_arm_goes_on(self):
        for rel, line in self.lines():
            rc, out, mine, other = self.run_line(line, marker=False)
            self.assertEqual(rc, 0, rel + out)
            self.assertNotIn("SAID", out, rel)
            self.assertIn("the arm goes on rc=0", out, rel)
            self.assertTrue(other, rel)

    def test_the_line_is_the_same_in_every_runner(self):
        self.assertEqual(len({line for _, line in self.lines()}), 1)


class WhyTheRunnerMustDoIt(unittest.TestCase):
    """The keepers leave an arm alone while its marker exists, and do not remove the marker themselves."""

    def test_both_keepers_skip_an_arm_whose_marker_exists(self):
        for name in ("gpu_keeper.sh", "drive_keeper.sh"):
            text = read(os.path.join(REPO, "tools", "guards", name))
            self.assertIn('if [ ! -f "logs/.substrate_void_${A}" ]; then', text, name)
            self.assertIn('"logs/.substrate_void_${A}"', [l for l in text.splitlines() if l.lstrip().startswith("touch ")][0], name)
            for l in code_lines(text):
                if "substrate_void" in l:
                    self.assertNotIn("rm -f", l, name + " never removes the marker")

    def test_the_gpu_keepers_skip_is_what_a_leftover_marker_switches_off(self):
        """The keeper's own judging block, run with a stand-in judge: it is called without a marker and not called with one."""
        text = read(os.path.join(REPO, "tools", "guards", "gpu_keeper.sh"))
        block = text.split('      if [ ! -f "logs/.substrate_void_${A}" ]; then\n', 1)[1].split("\n      fi\n", 1)[0]
        self.assertIn("gpu_gate.py --arm", block)
        for marker, want in ((False, "JUDGED"), (True, "")):
            with tempfile.TemporaryDirectory() as tmp:
                os.makedirs(os.path.join(tmp, "logs"))
                os.makedirs(os.path.join(tmp, ".venv", "bin"))
                stand_in = os.path.join(tmp, ".venv", "bin", "python3")
                with open(stand_in, "w") as fh:
                    fh.write("#!/bin/bash\necho JUDGED >> judged.txt\necho OK\nexit 0\n")
                os.chmod(stand_in, 0o755)
                if marker:
                    open(os.path.join(tmp, "logs", ".substrate_void_lm_zz9va_s16b4"), "w").close()
                script = ('say() { :; }; A=lm_zz9va_s16b4\n      if [ ! -f "logs/.substrate_void_${A}" ]; then\n' + block + "\n      fi\n")
                r = subprocess.run(["bash", "-c", script], cwd=tmp, capture_output=True, text=True, timeout=30)
                self.assertEqual(r.returncode, 0, r.stderr)
                judged = os.path.join(tmp, "judged.txt")
                got = read(judged).strip() if os.path.exists(judged) else ""
                self.assertEqual(got, want, "marker present: %s" % marker)


if __name__ == "__main__":
    unittest.main()
