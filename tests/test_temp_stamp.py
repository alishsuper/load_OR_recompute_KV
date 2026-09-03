"""T42 (2026-09-03): the tier temperature is stamped at the runner's START epoch, not when the client initialises."""
import os
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import provenance  # noqa: E402

CSV = "ts,nvme0n1 Composite,nvme0n1 Sensor1,nvme1n1 Composite,nvme1n1 Sensor1\n1000,40,41,44,44\n1060,40,41,50,50\n1120,40,41,56,56\n"


class TempStamp(unittest.TestCase):
    def _csv(self):
        d = tempfile.mkdtemp(); p = os.path.join(d, "t.csv"); open(p, "w").write(CSV); return p

    def test_without_an_epoch_the_last_row_is_used(self):
        with mock.patch.dict(os.environ, {"NVME_TEMP_CSV": self._csv()}, clear=False):
            os.environ.pop("RLKV_TEMP_STAMP_EPOCH", None)
            self.assertEqual(provenance._tier_temp_c("/dev/nvme1n1"), 56)

    def test_with_the_runner_epoch_the_nearest_sample_is_used(self):
        with mock.patch.dict(os.environ, {"NVME_TEMP_CSV": self._csv(), "RLKV_TEMP_STAMP_EPOCH": "1010"}, clear=False):
            self.assertEqual(provenance._tier_temp_c("/dev/nvme1n1"), 44)
            self.assertEqual(provenance._tier_temp_c("/dev/nvme0n1"), 40)

    def test_a_stale_epoch_falls_back_to_the_last_row(self):
        with mock.patch.dict(os.environ, {"NVME_TEMP_CSV": self._csv(), "RLKV_TEMP_STAMP_EPOCH": "99999"}, clear=False):
            self.assertEqual(provenance._tier_temp_c("/dev/nvme1n1"), 56)

    def test_runners_export_the_epoch_before_the_start_line(self):
        for name in ("t34b_qwen_quad.sh", "t29_cap_sweep.sh", "t34a_crucial_rerun.sh"):
            b = open(os.path.join(REPO, "scripts", name)).read()
            i = b.index("run_arm() {")
            body = b[i:b.index('say "=== $ARM START', i)]
            self.assertIn("export RLKV_TEMP_STAMP_EPOCH=$(date +%s)", body, name)
