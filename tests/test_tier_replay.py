"""tier_replay: the tier's real I/O pattern (O_DIRECT 8 MB file create / read / unlink from N threads)."""
import csv
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import tier_replay as tr  # noqa: E402

SCRATCH = os.environ.get("RLKV_TEST_SCRATCH") or "/tmp/claude-1004/-home-alisher-RL-KV/f474cffc-15b6-494d-8aca-135ccc9269eb/scratchpad"


class ReplayTest(unittest.TestCase):
    def test_small_run_writes_reads_unlinks_and_samples(self):
        d = tempfile.mkdtemp(dir=SCRATCH if os.path.isdir(SCRATCH) else None)
        csvp = os.path.join(d, "r.csv")
        rp = tr.Replay(os.path.join(d, "blk"), footprint_bytes=48 << 20, block_bytes=4 << 20, threads=3, read_ratio=0.5)
        rp.run(duration_s=4, sample_s=1, csv_path=csvp, log=lambda *_: None)
        rows = list(csv.DictReader(open(csvp)))
        self.assertGreaterEqual(len(rows), 3)
        self.assertTrue(any(int(r["r_ops"]) > 0 for r in rows), "reads happen once the footprint is filled")
        self.assertLessEqual(max(int(r["files"]) for r in rows), 12 + 3, "footprint bounded by unlink-on-overflow")
        self.assertTrue(all(float(r["w_lat_mean_ms"]) >= 0 for r in rows))
        rp.cleanup()
        self.assertEqual(len(os.listdir(os.path.join(d, "blk"))), 0)

    def test_direct_flags_match_the_tier(self):
        src = open(tr.__file__).read()
        self.assertIn("os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_TRUNC | O_DIRECT", src)
        self.assertIn("os.O_RDONLY | O_DIRECT", src)
        self.assertIn("os.readv(fd,", src); self.assertIn("os.writev(fd,", src)


class AnalyzeTest(unittest.TestCase):
    def _csv(self, tots):
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.csv")
        with open(p, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["t", "files", "footprint_gb", "read_MBps", "write_MBps", "r_ops", "w_ops",
                        "r_lat_mean_ms", "r_lat_p99_ms", "w_lat_mean_ms", "w_lat_p99_ms"])
            for i, g in enumerate(tots):
                w.writerow([i, 100, 0.8, g * 500, g * 500, 1 if i > 0 else 0, 1, 150, 400, 20, 60])
        return p

    def test_two_levels_are_detected_with_runs(self):
        r = tr.analyze(self._csv([0.0] + [1.5] * 10 + [0.9] * 10 + [1.5] * 5))
        self.assertEqual(r["n"], 25)
        self.assertAlmostEqual(r["fast_share"], 15 / 25); self.assertAlmostEqual(r["slow_share"], 10 / 25)
        self.assertEqual(r["runs"], [("F", 10), ("S", 10), ("F", 5)])

    def test_one_level_only(self):
        r = tr.analyze(self._csv([0.0] + [1.5] * 20))
        self.assertEqual(r["slow_share"], 0.0)


if __name__ == "__main__":
    unittest.main()
