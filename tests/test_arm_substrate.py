"""Every banked arm must be attributable to a physical drive.

09-01: provenance never stamped RLKV_SSD_DIR, so a Kingston arm and a Crucial arm were
indistinguishable in the banked files and check_pairing's one_variable check could not see a
cross-substrate pair. The stamp is fixed going forward; data/arm_substrate.json is the record for
arms banked before the fix. These tests pin both halves.
"""
import json
import os
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import provenance  # noqa: E402

MAP = json.loads((REPO / "data" / "arm_substrate.json").read_text())


def substrate_of(tag):
    return "crucial" if tag in MAP["crucial"] else MAP["default"]


class TestProvenanceStampsTheSubstrate(unittest.TestCase):
    def test_ssd_dir_is_in_the_stamped_config(self):
        os.environ["RLKV_SSD_DIR"] = "/mnt/tier/ssd_tier"
        try:
            self.assertIn("RLKV_SSD_DIR", provenance.stamp()["config"])
        finally:
            os.environ.pop("RLKV_SSD_DIR", None)

    def test_tier_block_resolves_device_and_model(self):
        os.environ["RLKV_SSD_DIR"] = "/mnt/tier/ssd_tier"
        try:
            t = provenance.stamp()["tier"]
        finally:
            os.environ.pop("RLKV_SSD_DIR", None)
        self.assertEqual(t["dir"], "/mnt/tier/ssd_tier")
        self.assertIn("device", t)
        self.assertTrue(t["device"].startswith("/dev/"), t)
        self.assertIn("model", t)

    def test_the_two_drives_are_distinguishable(self):
        """The whole point: a Kingston arm and a Crucial arm must not look alike."""
        os.environ["RLKV_SSD_DIR"] = "/mnt/tier/ssd_tier"
        crucial = provenance.stamp()["tier"]
        os.environ.pop("RLKV_SSD_DIR", None)
        kingston = provenance.stamp()["tier"]          # default tier lives on /
        self.assertNotEqual(crucial["device"], kingston["device"])
        self.assertNotEqual(crucial.get("model"), kingston.get("model"))

    def test_stamp_never_raises_on_a_nonexistent_path(self):
        os.environ["RLKV_SSD_DIR"] = "/no/such/place/tier"
        try:
            t = provenance.stamp()["tier"]     # must not raise; an arm is worth more than a stamp
        finally:
            os.environ.pop("RLKV_SSD_DIR", None)
        self.assertEqual(t["dir"], "/no/such/place/tier")


class TestBankedArmMap(unittest.TestCase):
    def test_t31_arms_are_crucial(self):
        for tag in ("belady_rec_cr", "gated_cr", "llama2_ab_crucial"):
            self.assertEqual(substrate_of(tag), "crucial", tag)

    def test_the_reference_gate_pair_is_kingston(self):
        for tag in ("belady_rec_g10", "gated_g10", "belady_rec_v8b", "adaptive_g11"):
            self.assertEqual(substrate_of(tag), "kingston", tag)

    def test_drift_d_is_crucial(self):
        """08-27's drift arm D ran on /mnt/tier -- the one pre-T31 exception."""
        self.assertEqual(substrate_of("drift_d"), "crucial")

    def test_every_listed_drive_has_a_device_and_model(self):
        for name, d in MAP["drives"].items():
            self.assertTrue(d["device"].startswith("/dev/"), name)
            self.assertTrue(d["model"], name)

    def test_every_drive_carries_its_own_serial_and_limits(self):
        """tier_ident.sh matches on the serial first and hands each runner that drive's limits; a missing one reads as another drive's."""
        serials = [d["serial"] for d in MAP["drives"].values()]
        self.assertEqual(len(serials), len(set(serials)))
        for name, d in MAP["drives"].items():
            for k in ("serial", "temp_field", "abs_limit", "cool_c", "tbw", "limits_note"):
                self.assertTrue(d.get(k), f"{name}: {k}")

    def test_the_switch_to_the_t500_is_a_recorded_boundary(self):
        """12-16 13:01: an arm on each side is not a pair, and check_pairing reads the line from data/system_events.json."""
        ev = json.loads((REPO / "data" / "system_events.json").read_text())["events"]
        self.assertTrue([e for e in ev if e["kind"] == "tier_substrate_change" and e["at"] == "2026-12-16 13:01"])
        self.assertIn("2026-12-16T13:01", MAP["boundary_t500"])

    def test_a_tag_suffix_is_not_treated_as_evidence(self):
        """'_cr' is a naming convention. An unlisted tag falls to the default, not to 'crucial'."""
        self.assertEqual(substrate_of("something_cr_unlisted"), "kingston")


if __name__ == "__main__":
    unittest.main()
