"""validation/ttft_under_changing_load/extract_logs.py: every decision line of an engine log becomes one CSV row that joins to its
request's TTFT by the client's index. Checked on a small synthetic log written here (the real logs are ~30 MB an arm)."""
import csv
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "validation", "ttft_under_changing_load"))
import extract_logs as X  # noqa: E402

LOG = """(APIServer pid=1) INFO 11-19 06:12:01 vLLM API server version 0.27.1
(EngineCore pid=3420750) RLKV-PF req=cmpl-rlkv000025-0-8a64f135 L=6757 hits=0 ahead=1 running=1/4 rtt_us=2303 pred_wait_ms=3231
(EngineCore pid=3420750) RLKV-DEC req=cmpl-rlkv000023-0-95233a67 L=6761 gpu=0 hits=3328 hC=13 hS=0 p_us=273 rC_mbps=0 rS_mbps=2198 waitS_ms=0 cut=3328 class=cpu tie=0 t_load_ms=0 t_rec_ms=0 rtt_us=1926 rule_us=392 devq=1 pf=1 admit_ms=11139
(Worker_TP1 pid=3421163) RLKV-PF-W req=cmpl-rlkv000050-0-91997a6a disk_keys=13 promoted=13 pinned=13 bytes=218103808 ms=87 pinned_total_gb=0.20
(Worker_TP0 pid=3421162) RLKV-PF-W promote failed for cmpl-rlkv000051-0-aa: OSError('x')
(EngineCore pid=3420750) RLKV-ADMIT req=cmpl-rlkv000023-0-95233a67 admit_ms=11139
(EngineCore pid=3420750) RLKV-DEC req=cmpl-rlkv001999-0-0f0f0f0f L=6770 gpu=0 hits=6656 hC=0 hS=26 p_us=280 rC_mbps=0 rS_mbps=310 waitS_ms=940 cut=0 class=rec tie=0 t_load_ms=2400 t_rec_ms=1890 rtt_us=900 rule_us=300 admit_ms=500
"""


class ExtractLogs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.tmp.name, "serve_lmcache_lm_dx1vs_s16b4.log")
        open(self.log, "w").write(LOG)
        self.arm, self.counts = X.extract(self.log, os.path.join(self.tmp.name, "out"))
        self.dest = os.path.join(self.tmp.name, "out", self.arm)

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self, kind):
        return list(csv.DictReader(open(os.path.join(self.dest, kind + ".csv"))))

    def test_the_arm_is_named_after_the_log(self):
        self.assertEqual(self.arm, "lm_dx1vs_s16b4")

    def test_each_kind_is_counted_and_warnings_are_not_rows(self):
        self.assertEqual(self.counts, {"decisions": 2, "promotions": 1, "preloads": 1, "admits": 1})

    def test_a_decision_keeps_every_field_and_the_client_index(self):
        d = self.rows("decisions")
        self.assertEqual([r["index"] for r in d], ["23", "1999"])
        self.assertEqual((d[0]["cut"], d[0]["class"], d[0]["hC"], d[0]["pf"], d[0]["admit_ms"]), ("3328", "cpu", "13", "1", "11139"))
        self.assertEqual((d[1]["class"], d[1]["t_load_ms"], d[1]["t_rec_ms"], d[1]["pf"]), ("rec", "2400", "1890", ""))
        self.assertEqual(d[0]["process"], "EngineCore")
        self.assertLess(int(d[0]["seq"]), int(d[1]["seq"]))

    def test_a_promotion_keeps_its_rank_and_bytes(self):
        p = self.rows("promotions")[0]
        self.assertEqual((p["index"], p["process"], p["bytes"], p["ms"]), ("50", "Worker_TP1", "218103808", "87"))

    def test_the_preload_lookup_is_not_read_as_a_promotion(self):
        self.assertEqual(self.rows("preloads")[0]["pred_wait_ms"], "3231")

    def test_the_command_line(self):
        out = os.path.join(self.tmp.name, "cli")
        self.assertEqual(X.main([self.log, "--out", out]), 0)
        self.assertTrue(os.path.exists(os.path.join(out, "lm_dx1vs_s16b4", "decisions.csv")))


if __name__ == "__main__":
    unittest.main()
