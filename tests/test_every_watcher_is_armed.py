"""Every watcher must be armed by a script, not by hand (2026-09-09).

The 09-08 23:50 reboot brought back nine of eleven watchers. The two it did not -- effect_keeper and
serve_log_archiver -- were absent because nothing armed them: they had always been started by hand per run, and a
reboot was the first event that made that matter. The first session afterwards ran with no out-of-runner effect gate
and no failed-attempt log archiver, and nobody would have found out until an arm failed with its evidence already
overwritten by the retry.

The rule these tests hold: if a watcher is worth running, it is named in an arming script, and the arming uses an
ANCHORED pattern -- keepers_up.sh already carries the scar from bare-substring pgrep matching its own backgrounded
subshell, which silently skipped every start while reporting success.
"""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARMING = [os.path.join(REPO, "scripts", n) for n in ("guards_up.sh", "keepers_up.sh")]

# every long-lived watcher we rely on, and which of them the reboot exposed as unarmed
WATCHERS = ["mem_guard", "chain_watchdog", "arm_health", "wait_watch", "engine_start_watchdog",
            "profile_keeper", "trim_keeper", "write_budget_keeper",
            "effect_keeper", "serve_log_archiver", "drive_keeper"]


def arming_text():
    out = []
    for p in ARMING:
        if os.path.exists(p):
            with open(p) as fh:
                out.append(fh.read())
    return "\n".join(out)


class EveryWatcherIsArmed(unittest.TestCase):
    def test_each_one_is_named_in_an_arming_script(self):
        text = arming_text()
        missing = [w for w in WATCHERS if f"{w}.sh" not in text]
        self.assertEqual(missing, [], f"started by hand only -- a reboot loses them silently: {missing}")

    def test_the_two_the_reboot_lost_are_covered(self):
        """Named explicitly so a later cleanup cannot quietly drop them again."""
        text = arming_text()
        for w in ("effect_keeper", "serve_log_archiver"):
            self.assertIn(f"{w}.sh", text, f"{w} was absent for a whole session after the 09-08 reboot")

    def test_arming_patterns_are_anchored(self):
        """keepers_up.sh's own header: a bare substring pgrep matched its own backgrounded subshell, so every start
        was skipped while the report said success. Every pattern must anchor to the process's own argv."""
        for p in ARMING:
            if not os.path.exists(p):
                continue
            with open(p) as fh:
                for i, line in enumerate(fh, 1):
                    if "pgrep" not in line or line.lstrip().startswith("#"):
                        continue
                    if "-cf" in line:            # the counting form used in reports, not for start decisions
                        continue
                    m = re.search(r"pgrep[^'\"]*['\"]([^'\"]+)['\"]", line)
                    if m and not m.group(1).startswith("$"):    # "$pat" is start()'s own parameter, not a pattern
                        self.assertTrue(m.group(1).startswith("^"),
                                        f"{os.path.basename(p)}:{i} pattern {m.group(1)!r} is not anchored")

    def test_every_start_call_supplies_an_anchored_pattern(self):
        """The helper takes the pattern as an argument, so anchoring lives at the CALL SITES."""
        for p in ARMING:
            if not os.path.exists(p):
                continue
            with open(p) as fh:
                for i, line in enumerate(fh, 1):
                    if not line.startswith("start "):
                        continue
                    m = re.match(r"start\s+'([^']+)'", line)
                    self.assertIsNotNone(m, f"{os.path.basename(p)}:{i} start call has no quoted pattern")
                    self.assertTrue(m.group(1).startswith("^"),
                                    f"{os.path.basename(p)}:{i} start pattern {m.group(1)!r} is not anchored")


class TheArchiverIsStillNeeded(unittest.TestCase):
    def test_the_real_fix_has_not_landed_so_the_stopgap_stays(self):
        """serve_log_archiver calls itself a stopgap that retires when run_baseline.sh gives each attempt its own
        log. That never landed, so retries still overwrite the previous attempt's evidence -- which is how T58
        attempt 2's log was lost on 09-08 before it could be classified. If the real fix ever lands, this test
        fails and the archiver can go."""
        rb = os.path.join(REPO, "scripts", "run_baseline.sh")
        if not os.path.exists(rb):
            self.skipTest("run_baseline.sh absent")
        with open(rb) as fh:
            src = fh.read()
        if re.search(r"attempt", src, re.I):
            self.fail("run_baseline.sh now mentions attempts -- check whether the per-attempt log landed, and if so "
                      "retire tools/run/serve_log_archiver.sh and drop it from keepers_up.sh")


if __name__ == "__main__":
    unittest.main()
