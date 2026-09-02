"""T32: a runner must never reference a drive it is not running on.

The Kingston and the Crucial are separate experimental worlds (the user's standing
requirement). Before T32 that separation was RECORDED but never ENFORCED: provenance
stamped the drive from 09-01 19:30 and nothing compared it, the resume guard tested only
file existence, and 20 runners read the Kingston's SMART while the tier was the Crucial.
These tests pin every part of the invariant.
"""
import json, os, subprocess, tempfile, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
IDENT = REPO / "tools" / "tier_ident.sh"
BANKED = REPO / "tools" / "arm_banked.sh"


def _result(path, device=None, temp=None, n=10):
    prov = {"epoch": 1788300000, "config": {}}
    if device:
        prov["tier"] = {"dir": "/x", "device": device}
        if temp is not None:
            prov["tier"]["temp_c"] = temp
    path.write_text(json.dumps({"summary": {"n_requests": n, "provenance": prov}, "results": []}))
    return path


class TierIdent(unittest.TestCase):
    def _run(self, d):
        out = subprocess.run(["bash", str(IDENT), d], cwd=REPO, capture_output=True, text=True).stdout
        return dict(l.split("=", 1) for l in out.strip().splitlines() if "=" in l)

    def test_crucial_resolves_its_own_limits(self):
        v = self._run("/mnt/tier/ssd_tier")
        self.assertEqual(v["TIER_DRIVE"], "crucial")
        self.assertEqual(v["TIER_TEMP_FIELD"], "4")
        self.assertEqual(v["TIER_ABS_LIMIT"], "20")

    def test_kingston_resolves_its_own_limits(self):
        v = self._run(str(REPO / "data" / "ssd_tier"))
        self.assertEqual(v["TIER_DRIVE"], "kingston")
        self.assertEqual(v["TIER_TEMP_FIELD"], "2")
        self.assertEqual(v["TIER_ABS_LIMIT"], "12.8")

    def test_the_two_drives_never_share_a_limit(self):
        c, k = self._run("/mnt/tier/ssd_tier"), self._run(str(REPO / "data" / "ssd_tier"))
        for key in ("TIER_DEVICE", "TIER_TEMP_FIELD", "TIER_ABS_LIMIT"):
            self.assertNotEqual(c[key], k[key], f"{key} identical across drives")


class ResumeGuardIsDriveAware(unittest.TestCase):
    """A Crucial arm whose label matches a banked KINGSTON arm must RE-RUN, not be skipped."""

    def _banked(self, arm, tier_dir):
        return subprocess.run(["bash", str(BANKED), arm, tier_dir],
                              cwd=REPO, capture_output=True).returncode == 0

    def test_same_drive_is_skipped(self):
        self.assertTrue(self._banked("adaptive_c1", "/mnt/tier/ssd_tier"))

    def test_other_drive_is_not_skipped(self):
        self.assertFalse(self._banked("adaptive_c1", str(REPO / "data" / "ssd_tier")))

    def test_missing_arm_runs(self):
        self.assertFalse(self._banked("no_such_arm_zzz", "/mnt/tier/ssd_tier"))


class PairingRefusesCrossDrive(unittest.TestCase):
    def setUp(self):
        import sys
        sys.path.insert(0, str(REPO / "tools"))
        import check_pairing
        self.cp = check_pairing

    def _flags(self, fn, a, b):
        got = {}
        fn(str(a), str(b), lambda n, l, m: got.__setitem__(n, (l, m)))
        return got

    def test_cross_drive_fails(self):
        with tempfile.TemporaryDirectory() as d:
            a = _result(Path(d) / "a.json", "/dev/nvme0n1p2")
            b = _result(Path(d) / "b.json", "/dev/nvme1n1")
            lvl, msg = self._flags(self.cp.check_tier_device, a, b)["tier_device"]
            self.assertEqual(lvl, "FAIL")
            self.assertIn("DIFFERENT drives", msg)

    def test_same_drive_passes(self):
        with tempfile.TemporaryDirectory() as d:
            a = _result(Path(d) / "a.json", "/dev/nvme1n1")
            b = _result(Path(d) / "b.json", "/dev/nvme1n1")
            self.assertEqual(self._flags(self.cp.check_tier_device, a, b)["tier_device"][0], "PASS")

    def test_temperature_gap_warns(self):
        with tempfile.TemporaryDirectory() as d:
            a = _result(Path(d) / "a.json", "/dev/nvme1n1", temp=45)
            b = _result(Path(d) / "b.json", "/dev/nvme1n1", temp=49)
            lvl, msg = self._flags(self.cp.check_tier_temp, a, b)["tier_temp"]
            self.assertEqual(lvl, "WARN")
            self.assertIn("did not equalise", msg)

    def test_equal_temperature_passes(self):
        with tempfile.TemporaryDirectory() as d:
            a = _result(Path(d) / "a.json", "/dev/nvme1n1", temp=48)
            b = _result(Path(d) / "b.json", "/dev/nvme1n1", temp=49)
            self.assertEqual(self._flags(self.cp.check_tier_temp, a, b)["tier_temp"][0], "PASS")

    def test_unstamped_is_a_note_not_a_pass(self):
        """Arms banked before T32 carry no temperature; that must not read as verified."""
        with tempfile.TemporaryDirectory() as d:
            a = _result(Path(d) / "a.json", "/dev/nvme1n1")
            b = _result(Path(d) / "b.json", "/dev/nvme1n1", temp=48)
            self.assertEqual(self._flags(self.cp.check_tier_temp, a, b)["tier_temp"][0], "NOTE")


    def test_a_runner_that_sets_tier_dir_must_export_it(self):
        """T39: TIER_DIR was set but not exported, so the cool_down.sh SUBPROCESS read it empty,
        fell back to data/ssd_tier and resolved the KINGSTON -- ceiling 45 instead of the Crucial's
        48. thermal() escaped this only because its tier_ident call expands $TIER_DIR in the
        runner's own shell and passes it as an argument. Found 09-02 by watching T38's first
        cool-down, hours after the T32 fix it silently defeated: running the tool directly proved
        nothing about the path that actually calls it.
        """
        import re
        bad = []
        for p in (REPO / "scripts").glob("*.sh"):
            txt = p.read_text()
            if re.search(r"^TIER_DIR=", txt, re.M) and not re.search(r"^export TIER_DIR=", txt, re.M):
                bad.append(p.name)
        self.assertEqual(bad, [], f"TIER_DIR set but not exported (subprocesses will resolve the wrong drive): {bad}")


class NoRunnerCarriesAnotherDrivesConstant(unittest.TestCase):
    def test_no_hardcoded_kingston_device_in_thermal(self):
        bad = [p.name for p in (REPO / "scripts").glob("*.sh")
               if "smart-log /dev/nvme0n1" in p.read_text()]
        self.assertEqual(bad, [], f"runners still read the Kingston's SMART unconditionally: {bad}")

    def test_no_bare_kingston_abs_limit(self):
        bad = []
        for p in (REPO / "scripts").glob("*.sh"):
            for i, line in enumerate(p.read_text().splitlines(), 1):
                if "ABS_LIMIT=12.8" in line and "ABS_LIMIT:-12.8" not in line and not line.strip().startswith("#"):
                    bad.append(f"{p.name}:{i}")
        self.assertEqual(bad, [], f"bare Kingston guard limit: {bad}")

    def test_no_existence_only_resume_guard(self):
        """The pre-run guard must consult the drive. Post-run 'BANKED' confirmations are fine."""
        import re
        pat = re.compile(r'\[ -s "results/prefetch_ceiling/\$\{?ARM\}?\.json" \] *&& *\{ *say')
        bad = []
        for p in (REPO / "scripts").glob("*.sh"):
            for i, line in enumerate(p.read_text().splitlines(), 1):
                if pat.search(line) and "BANKED" not in line:
                    bad.append(f"{p.name}:{i}")
        self.assertEqual(bad, [], f"existence-only resume guards remain: {bad}")


if __name__ == "__main__":
    unittest.main()
