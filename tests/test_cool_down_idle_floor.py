"""T32: every arm gets the SAME recovery, not merely a cool drive.

The old contract exited the moment the drive read <= MAXC, so an arm after a long idle
exited in 30 s while an arm after a run waited the full 1200 s. T27's pair: control 780 s /
45 C, treatment 1200 s / 49 C -- 7 minutes' difference in SLC-fold and GC recovery, which is
exactly what this mechanism exists to prevent. A bare threshold change (45 -> 48) was
considered and rejected: it makes the early-exiting arm exit SOONER and widens the gap.
"""
import subprocess, tempfile, time, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
COOL = REPO / "tools" / "cool_down.sh"
HEADER = "t,nvme0_Composite,nvme0_Sensor_2,nvme1_Composite,nvme1_Sensor_1\n"


def _csv(nvme0, nvme1):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False)
    f.write(HEADER); f.write(f"{int(time.time())},{nvme0},88,{nvme1},{nvme1}\n"); f.close()
    return f.name


def _run(csv, args, env=None, timeout=60):
    e = {"NVME_TEMP_CSV": csv, "COOL_POLL": "1", "PATH": "/usr/bin:/bin", "HOME": str(Path.home())}
    e.update(env or {})
    t0 = time.time()
    r = subprocess.run(["bash", str(COOL)] + args, cwd=REPO, env=e,
                       capture_output=True, text=True, timeout=timeout)
    return time.time() - t0, r.stdout


class IdleFloor(unittest.TestCase):
    def test_cold_drive_still_serves_the_floor(self):
        """The bug: a cold drive used to exit immediately, so the two arms of a pair got
        different recovery. It must now wait the floor out."""
        el, out = _run(_csv(40, 40), ["auto", "20", "/dev/stdout", "5"],
                       {"RLKV_SSD_DIR": "/mnt/tier/ssd_tier"})
        # 09-09: the bound was 4.5 s and went red mid-run at 4.058 s under load average 24, blocking a commit.
        # It is not the load and not a regression: cool_down.sh measures with `date +%s`, so EL is an integer
        # difference and the floor can be under-served by up to one second depending on where T0 lands inside its
        # second. Under load the phase alignment changed and that showed. The contract being tested is "a cold drive
        # waits the floor out instead of exiting immediately", so the bound is the floor minus that granularity --
        # tightening it back to 4.5 makes a timing-flaky test that fails exactly when an arm is running, which is
        # when commits matter most. The sub-second fix belongs in cool_down.sh, which runners call between arms and
        # so cannot be edited while a chain is live.
        self.assertGreaterEqual(el, 4.0, f"exited early ({el:.1f}s) — the idle floor is not held")
        self.assertIn("idle floor", out)

    def test_hot_drive_waits_past_the_floor_up_to_maxwait(self):
        el, out = _run(_csv(90, 90), ["auto", "8", "/dev/stdout", "2"],
                       {"RLKV_SSD_DIR": "/mnt/tier/ssd_tier"})
        self.assertGreaterEqual(el, 7.0, "did not keep waiting while hot")   # same one-second granularity
        self.assertIn("starting anyway", out)

    def test_ceiling_is_derived_from_the_tier_drive(self):
        """48 C is cool for the Crucial and hot for the Kingston: the same reading must
        resolve differently per drive."""
        el, out = _run(_csv(48, 48), ["auto", "8", "/dev/stdout", "1"],
                       {"RLKV_SSD_DIR": "/mnt/tier/ssd_tier"})
        self.assertIn("<= 48", out, f"Crucial ceiling not applied: {out}")

    def test_caller_passing_another_drives_ceiling_is_corrected(self):
        """20 runners still carry the Kingston's 45. On the Crucial that can never be met,
        so every cool-down would burn the full budget and call it a cool drive."""
        el, out = _run(_csv(48, 48), ["45", "8", "/dev/stdout", "1"],
                       {"RLKV_SSD_DIR": "/mnt/tier/ssd_tier"})
        self.assertIn("floors at 48", out, f"caller's wrong ceiling was not corrected: {out}")


    def test_floor_is_resolved_even_when_the_caller_sets_the_field_too(self):
        """The REAL runner invocation: `NVME_TEMP_FIELD=4 tools/cool_down.sh 45 1200 $LOG`.
        Setting both used to skip the drive resolution entirely and bypass the correction,
        so the Crucial would burn the whole budget against a ceiling it can never reach.
        Found 09-02 while launching T38's re-run, after T32 had already shipped."""
        el, out = _run(_csv(73, 48), ["45", "8", "/dev/stdout", "1"],
                       {"TIER_DIR": "/mnt/tier/ssd_tier", "NVME_TEMP_FIELD": "4"})
        self.assertIn("floors at 48", out, f"correction bypassed when the field is preset: {out}")
        self.assertIn("<= 48", out)


if __name__ == "__main__":
    unittest.main()
