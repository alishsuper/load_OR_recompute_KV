"""nvme_temp_sampler.sh: contract tests. The sampler exists because no banked arm carried a
disk temperature when the tier drive turned out to be running at its throttle threshold."""
import csv, os, subprocess, tempfile, time, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(REPO, "tools", "drive", "nvme_temp_sampler.sh")


class NvmeTempSamplerTest(unittest.TestCase):
    def _run(self, seconds=2.5):
        out = os.path.join(tempfile.mkdtemp(), "t.csv")
        p = subprocess.Popen(["bash", S, "1", out])
        try:
            time.sleep(seconds)
        finally:
            p.kill(); p.wait(timeout=5)
        return out

    def test_writes_header_then_numeric_rows(self):
        out = self._run()
        rows = list(csv.reader(open(out)))
        self.assertGreaterEqual(len(rows), 2, "header plus at least one sample")
        self.assertEqual(rows[0][0], "t")
        self.assertTrue(any(c.startswith("nvme") for c in rows[0][1:]), rows[0])
        for r in rows[1:]:
            self.assertEqual(len(r), len(rows[0]), "ragged row")
            self.assertTrue(r[0].isdigit())
            temps = [int(c) for c in r[1:] if c]
            self.assertTrue(temps and all(10 < v < 130 for v in temps), f"implausible temps {r}")

    def test_appends_without_repeating_header(self):
        out = self._run(1.5)
        n1 = sum(1 for _ in open(out))
        p = subprocess.Popen(["bash", S, "1", out]); time.sleep(1.5); p.kill(); p.wait(timeout=5)
        rows = list(csv.reader(open(out)))
        self.assertGreater(len(rows), n1)
        self.assertEqual(sum(1 for r in rows if r and r[0] == "t"), 1, "header repeated on append")


if __name__ == "__main__":
    unittest.main()
