"""A device name means nothing without the boot that wrote it (2026-09-09).

The 09-08 23:50 reboot swapped the kernel nvme names: the Crucial went /dev/nvme1n1 -> /dev/nvme0n1 and the Kingston
took nvme1n1. Four places carried the old mapping inline as `"crucial" if "nvme1" in base else "kingston"`. Left
alone, every arm banked after the reboot would have been filed as a KINGSTON arm -- check_pairing would call a clean
Crucial pair a cross-drive comparison, and the resume guard would silently re-run arms that had already banked.

The Kingston and the Crucial are separate experimental worlds (the user's standing requirement). An arm attributed to
the wrong one is worse than an arm with no attribution, because it still compares.
"""
import json
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import drive_ident as di  # noqa: E402

BEFORE = di.RENAME_EPOCH - 3600     # 09-08 22:50, when arms 2 and 3 of T58 were failing
AFTER = di.RENAME_EPOCH + 3600      # 09-09 00:50, the alpha-0 re-run


class ADeviceNameIsReadAgainstItsBoot(unittest.TestCase):
    def test_before_the_reboot_nvme1_was_the_crucial(self):
        self.assertEqual(di.drive_of_record("/dev/nvme1n1", BEFORE), "crucial")
        self.assertEqual(di.drive_of_record("/dev/nvme0n1", BEFORE), "kingston")

    def test_after_the_reboot_the_same_names_mean_the_opposite(self):
        self.assertEqual(di.drive_of_record("/dev/nvme0n1", AFTER), "crucial")
        self.assertEqual(di.drive_of_record("/dev/nvme1n1", AFTER), "kingston")

    def test_the_partition_suffix_is_stripped_not_the_digits(self):
        """rstrip("0123456789") turns nvme1n1 into "nvme1n", which matches no drive. The old inline code survived
        that only because it asked `"nvme1" in base` instead of comparing."""
        self.assertEqual(di.drive_of_record("/dev/nvme1n1p2", AFTER), "kingston")
        self.assertEqual(di._disk("/dev/nvme1n1p2"), "nvme1n1")
        self.assertEqual(di._disk("/dev/nvme0n1"), "nvme0n1")

    def test_an_undated_record_refuses_to_guess(self):
        self.assertIsNone(di.drive_of_record("/dev/nvme1n1"),
                          "guessing across the rename is what this module exists to prevent")

    def test_an_unknown_device_is_not_attributed(self):
        self.assertIsNone(di.drive_of_record("/dev/sda1", AFTER))
        self.assertIsNone(di.drive_of_record("", AFTER))
        self.assertIsNone(di.drive_of_record(None, AFTER))


class StampedIdentityOutranksInference(unittest.TestCase):
    """Since 09-09 provenance stamps the resolved drive and the serial, so no consumer has to date a device name."""

    def test_the_stamped_drive_name_wins(self):
        tier = {"drive": "crucial", "device": "/dev/nvme1n1"}
        self.assertEqual(di.drive_of_tier(tier, AFTER), "crucial",
                         "an explicit stamp must beat an inference that would say kingston")

    def test_the_serial_resolves_without_any_date(self):
        crucial = di.registry()["drives"]["crucial"]["serial"]
        self.assertEqual(di.drive_of_tier({"serial": crucial}), "crucial")

    def test_an_old_arm_with_only_a_device_name_still_resolves_by_its_epoch(self):
        self.assertEqual(di.drive_of_tier({"device": "/dev/nvme1n1"}, BEFORE), "crucial")

    def test_the_live_tier_is_the_t500(self):
        """12-16 13:01: the tier moved from the Crucial P5 Plus to the T500; the P5 Plus stays read-only at /mnt/tier_old."""
        self.assertEqual(di.current_drive("/mnt/tier/ssd_tier"), "t500")

    def test_the_t500_resolves_by_serial_and_never_by_a_bare_name(self):
        t500 = di.registry()["drives"]["t500"]["serial"]
        self.assertEqual(di.drive_of_tier({"serial": t500}), "t500")
        self.assertIsNone(di.drive_of_record("/dev/nvme2n1", di.RENAME_EPOCH_2 + 3600), "kernel names follow probe order")


class NoRunnerTrustsADeviceName(unittest.TestCase):
    def test_no_runner_compares_the_tier_mount_to_a_hardcoded_nvme_name(self):
        """23 runners aborted on `findmnt /mnt/tier = /dev/nvme1n1`. After the reboot that guard would have refused
        every experiment in the tree -- correct in spirit, wrong in mechanism."""
        import glob
        import re
        bad = []
        for f in glob.glob(os.path.join(REPO, "scripts", "*.sh")):
            for i, line in enumerate(open(f, errors="ignore"), 1):
                if line.lstrip().startswith("#"):
                    continue
                if re.search(r"findmnt[^\n]*/mnt/tier[^\n]*/dev/nvme", line):
                    bad.append(f"{os.path.basename(f)}:{i}")
        self.assertEqual(bad, [], "these compare an unstable kernel name; ask tier_ident.sh for the drive instead")

    def test_every_launch_check_names_the_drive_the_tier_is_on(self):
        """12-16: 17 launchers, runners and probes refuse any drive but one. The one is the drive the registry says the tier moved to
        last (tier_since), so the next switch turns this red until each of them names the new drive."""
        import glob
        import re
        drives = di.registry()["drives"]
        want = max((d for d in drives if drives[d].get("tier_since")), key=lambda d: drives[d]["tier_since"])
        seen = {}
        for root in ("experiments", "scripts", "tools"):
            for f in glob.glob(os.path.join(REPO, root, "**", "*.sh"), recursive=True):
                for m in re.finditer(r"""(?:TIER_DRIVE=//p'\)"|\$\{TIER_DRIVE:-\}") = (\w+) \]""", open(f, errors="ignore").read()):
                    seen.setdefault(m.group(1), set()).add(os.path.relpath(f, REPO))
        self.assertEqual(set(seen), {want}, {k: sorted(v) for k, v in seen.items() if k != want})
        self.assertIn("experiments/network_tier/run_network_cache_on_a_drive.sh", seen[want])
        self.assertIn("experiments/network_tier/launch_network_cache_on_a_drive.sh", seen[want]); self.assertGreaterEqual(len(seen[want]), 19)


if __name__ == "__main__":
    unittest.main()


class TierIdentOutputIsEvalSafe(unittest.TestCase):
    """tools/drive/tier_ident.sh is EVAL'd by cool_down.sh, so every value it prints must survive eval.

    09-10: the Kingston's model carries a space -- 'KINGSTON SFYRD2000G' -- and the line was printed
    unquoted, so `eval` read it as a prefix assignment and tried to run SFYRD2000G. TIER_MODEL came out
    UNSET and a 'command not found' went to every caller's stderr. The Crucial's model has no space, which
    is why this only ever appeared on the other drive and survived months of use.

    The counterweight, and the reason this is not fixed by quoting everything: runners read the same output
    with `sed -n 's/^TIER_DRIVE=//p'` and compare against a BARE word. Quote that field and every runner's
    tier check fails closed and aborts the arm. So exactly one field is quoted, and both properties are
    pinned here.
    """

    import os as _os
    REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    SH = _os.path.join(REPO, "tools", "drive", "tier_ident.sh")

    def _emit(self, path):
        import subprocess
        return subprocess.run(["bash", self.SH, path], cwd=self.REPO,
                              capture_output=True, text=True, timeout=60).stdout

    def _eval(self, path):
        import subprocess
        script = f'eval "$(bash {self.SH} {path} 2>/dev/null)"\n' \
                 'echo "MODEL=${TIER_MODEL-<UNSET>}"; echo "DRIVE=${TIER_DRIVE-<UNSET>}"; echo "FLOOR=${TIER_COOL_C-<UNSET>}"'
        return subprocess.run(["bash", "-c", script], cwd=self.REPO,
                              capture_output=True, text=True, timeout=60)

    def test_eval_is_clean_on_a_model_containing_a_space(self):
        r = self._eval("data/ssd_tier")           # the Kingston: 'KINGSTON SFYRD2000G'
        self.assertNotIn("command not found", r.stderr, "tier_ident's output is not eval-safe:\n" + r.stderr)
        self.assertNotIn("MODEL=<UNSET>", r.stdout, "TIER_MODEL was eaten by the eval:\n" + r.stdout)
        self.assertIn("KINGSTON SFYRD2000G", r.stdout)

    def test_eval_is_clean_on_the_live_tier_too(self):
        r = self._eval("/mnt/tier/ssd_tier")
        self.assertNotIn("command not found", r.stderr, r.stderr)
        self.assertNotIn("DRIVE=<UNSET>", r.stdout, r.stdout)

    def test_the_sed_parsed_fields_stay_bare(self):
        """Runners compare `sed -n 's/^TIER_DRIVE=//p'` against a bare word; a quote here aborts every arm."""
        import re
        for path, want in (("/mnt/tier/ssd_tier", "t500"), ("data/ssd_tier", "kingston")):
            out = self._emit(path)
            m = re.search(r"^TIER_DRIVE=(.*)$", out, re.M)
            self.assertIsNotNone(m, out)
            self.assertEqual(m.group(1), want, f"{path}: TIER_DRIVE must be bare, got {m.group(1)!r}")
            for field in ("TIER_DEVICE", "TIER_TEMP_FIELD", "TIER_COOL_C"):
                mm = re.search(rf"^{field}=(.*)$", out, re.M)
                if mm:
                    self.assertNotIn("'", mm.group(1), f"{field} is sed-parsed and must stay bare")
