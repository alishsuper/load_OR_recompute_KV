"""cool_down.sh must watch the tier's OWN drive.

09-01: the field was hard-coded to column 2 (nvme0, the Kingston), so the Crucial-tier arm at
02:05 cooled down against the wrong disk. NVME_TEMP_FIELD selects the column; these tests pin
that it is honoured and that the default stays nvme0.
"""
import subprocess, tempfile, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
COOL = REPO / "tools" / "run" / "cool_down.sh"
HEADER = "t,nvme0_Composite,nvme0_Sensor_2,nvme1_Composite,nvme1_Sensor_1\n"


def run(csv, field=None, maxc=45, maxwait=1):
    env = {"NVME_TEMP_CSV": str(csv), "COOL_POLL": "1", "PATH": "/usr/bin:/bin"}
    if field is not None:
        env["NVME_TEMP_FIELD"] = str(field)
    r = subprocess.run(["bash", str(COOL), str(maxc), str(maxwait)],
                       capture_output=True, text=True, cwd=REPO, env=env)
    return r.stdout


class TestCoolDownField(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.csv = self.d / "nvme_temp.csv"
        # nvme0 HOT (70), nvme1 COOL (40)
        self.csv.write_text(HEADER + "1000,70,88,40,40\n")

    def test_default_field_watches_nvme0_and_waits(self):
        out = run(self.csv)                      # nvme0 = 70 C > 45 -> must time out, not pass
        self.assertIn("still", out)
        self.assertIn("70", out)

    def test_field_4_watches_nvme1_and_passes_immediately(self):
        out = run(self.csv, field=4)             # nvme1 = 40 C <= 45 -> passes
        self.assertIn("<=", out)
        self.assertIn("40", out)
        self.assertNotIn("still", out)

    def test_field_appears_in_the_log_line(self):
        self.assertIn("field 4", run(self.csv, field=4))


if __name__ == "__main__":
    unittest.main()
