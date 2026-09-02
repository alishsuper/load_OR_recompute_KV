"""T32: a banked result is never silently overwritten.

09-02: the Crucial run of T26 overwrote results/prefetch_ceiling/adaptive_c1.json from the
Kingston run of the same name. Nothing was lost only because both Kingston attempts had
guard-aborted with nothing banked. The archive tags the prior file with the drive and bank
time IT recorded for itself, so two runs of one label on two drives both survive.
"""
import json, logging, sys, tempfile, time, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from bench_client import _archive_existing


def _banked(p, device, bank_epoch=1788300000.0):
    p.write_text(json.dumps({"summary": {"provenance": {
        "bank_epoch": bank_epoch, "tier": {"device": device}}}, "results": []}))


class Archive(unittest.TestCase):
    def setUp(self):
        self.log = logging.getLogger("t"); self.d = tempfile.TemporaryDirectory()
        self.p = Path(self.d.name) / "adaptive_c1.json"

    def tearDown(self):
        self.d.cleanup()

    def test_prior_result_is_moved_aside_tagged_with_ITS_drive(self):
        _banked(self.p, "/dev/nvme0n1p2")
        _archive_existing(self.p, self.log)
        self.assertFalse(self.p.exists(), "prior result was not moved")
        moved = list(Path(self.d.name).glob("adaptive_c1.nvme0n1p2.*.json"))
        self.assertEqual(len(moved), 1, f"expected one archived file, got {moved}")

    def test_tag_uses_the_priors_own_bank_time_not_now(self):
        _banked(self.p, "/dev/nvme1n1", bank_epoch=1788300000.0)
        _archive_existing(self.p, self.log)
        name = list(Path(self.d.name).glob("adaptive_c1.nvme1n1.*.json"))[0].name
        self.assertIn(time.strftime("%Y%m%dT", time.localtime(1788300000.0)), name)

    def test_missing_file_is_a_noop(self):
        _archive_existing(self.p, self.log)
        self.assertEqual(list(Path(self.d.name).iterdir()), [])

    def test_partial_or_unreadable_is_left_alone(self):
        """An aborted arm's leftovers are not a result; archiving them on every guard retry
        would bury the directory."""
        self.p.write_text("{ not json")
        _archive_existing(self.p, self.log)
        self.assertTrue(self.p.exists())

    def test_no_summary_is_left_alone(self):
        self.p.write_text(json.dumps({"partial": True, "results": []}))
        _archive_existing(self.p, self.log)
        self.assertTrue(self.p.exists())

    def test_two_archives_of_the_same_drive_and_second_both_survive(self):
        _banked(self.p, "/dev/nvme1n1"); _archive_existing(self.p, self.log)
        _banked(self.p, "/dev/nvme1n1"); _archive_existing(self.p, self.log)
        self.assertEqual(len(list(Path(self.d.name).glob("adaptive_c1.nvme1n1.*"))), 2)

    def test_unknown_drive_still_archives(self):
        self.p.write_text(json.dumps({"summary": {"provenance": {}}, "results": []}))
        _archive_existing(self.p, self.log)
        self.assertFalse(self.p.exists())
        self.assertEqual(len(list(Path(self.d.name).glob("adaptive_c1.unknown.*"))), 1)


if __name__ == "__main__":
    unittest.main()
