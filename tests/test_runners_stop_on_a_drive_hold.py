"""Every live runner stops before its next arm when the drive keeper has stopped one (12-04).

On 12-04 05:41 the drive keeper aborted lm_cl1vs_s16b4 (the SSD read under 433 MB/s in 4 of 8 samples) and wrote logs/DRIVE_HOLD. The
runner checked only its own logs/T276_HOLD at the top of each cell, so it went on to lm_cl1vu_s16b4 at 05:42 and would have started
its engine after the cool-down -- a restart after a drive abort without the user's word, and a treatment arm without its control.
Pinned: in each experiments/*/run_*.sh the per-cell loop checks logs/DRIVE_HOLD before it runs the cell, and stops (break).
12-05 (T279): a runner that writes nothing to the tier drive (declared "# NO SSD WRITER:", no s / b phase, no local disk tier) is
exempt -- the drive keeper's stop concerns SSD-writer runs -- and its loop must still stop on logs/ARM_ALERT.
12-07 (T280): run_twin_network.sh is the second such runner (its middle-link letters t and o start no writer).
12-08 (T281): run_network_preload.sh is the third (stage 2's network, decision 2 added; still no disk tier, no writer).
"""
import glob
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def runners():
    return sorted(glob.glob(os.path.join(REPO, "experiments", "*", "run_*.sh")))


NO_WRITER = "# NO SSD WRITER:"


def writes_nothing_to_the_drive(text):
    """12-05 (T279, the network tier): a runner that DECLARES it has no SSD writer is exempt from the drive hold -- keyed on the
    property, not the name: the declaration, no SSD-busy letter (s, b) in any of its schedules, and no local disk tier."""
    if NO_WRITER not in text:
        return False
    schedules = re.findall(r'SCHEDULE="([^"]*)"', text)
    return bool(schedules) and all(not re.search(r"\b[sb]\b", s) for s in schedules) and "LMCACHE_LOCAL_DISK" not in text


class EachRunnerHonoursTheDriveHold(unittest.TestCase):
    def test_there_are_runners(self):
        self.assertGreaterEqual(len(runners()), 3)

    def test_the_cell_loop_checks_the_drive_hold_before_running_a_cell(self):
        for p in runners():
            with open(p) as fh:
                text = fh.read()
            loop = re.search(r"^for C in \$LIST; do\n(.*?)^done", text, re.S | re.M)
            self.assertIsNotNone(loop, p)
            body = loop.group(1)
            if writes_nothing_to_the_drive(text):                    # T279: no SSD writer -- but ARM_ALERT must still stop the loop
                self.assertIn("[ -f logs/ARM_ALERT ] && {", body, p)
                continue
            self.assertNotIn(NO_WRITER, text, f"{p} declares no SSD writer but schedules one or keeps a disk tier")
            hold = body.find("[ -f logs/DRIVE_HOLD ] && {")
            cell = body.find('run_cell "$ARM"')
            self.assertGreaterEqual(hold, 0, f"{p}: no DRIVE_HOLD check in the cell loop")
            self.assertGreaterEqual(cell, 0, p)
            self.assertLess(hold, cell, f"{p}: the DRIVE_HOLD check comes after the cell starts")
            self.assertIn("break;", body[hold:body.find("\n", hold)], p)

    def test_the_check_stops_a_loop_when_the_file_exists(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "logs"))
            open(os.path.join(d, "logs", "DRIVE_HOLD"), "w").close()
            p = runners()[0]
            with open(p) as fh:
                line = next(l for l in fh if "[ -f logs/DRIVE_HOLD ] && {" in l)
            script = ('say() { echo "$*"; }\nLIST="a b"\nfor ARM in $LIST; do\n' + line + '  echo "CELL-RAN $ARM"\ndone\n')
            out = subprocess.run(["bash", "-c", script], cwd=d, capture_output=True, text=True).stdout
            self.assertNotIn("CELL-RAN", out)
            self.assertIn("logs/DRIVE_HOLD is set", out)


if __name__ == "__main__":
    unittest.main()
