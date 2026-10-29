"""tools/probe_check_1029.py: the parser joins a decision line with its request's Retrieved lines and keeps each worker's last
counters; the split puts each request under the rule's choice for it (10-29, the probe check)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import probe_check_1029 as P  # noqa: E402

LINES = [
    "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000233-0-9c8d1eff L=6027 gpu=512 hits=4608 hC=2 hS=16 p_us=278 rC_mbps=0 "
    "rS_mbps=2010 waitS_ms=588 cut=256 class=probe tie=1 t_load_ms=0 t_rec_ms=1140 rtt_us=2981 rule_us=2146 hCb=0 hSb=16 "
    "t0S_ms=189 admit_ms=3077",
    "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000240-0-aaaa L=5000 gpu=512 hits=4096 hC=2 hS=14 p_us=300 rC_mbps=0 rS_mbps=1500 "
    "waitS_ms=100 cut=4096 class=all tie=0 t_load_ms=900 t_rec_ms=0 rtt_us=1 rule_us=1 hCb=0 hSb=14 t0S_ms=0 admit_ms=10",
    "(Worker_TP0 pid=2) [32;20m[2026-10-27 17:37:59,755] LMCache INFO:[0m [req_id=cmpl-rlkv000233-0-9c8d1eff] Retrieved 256 out "
    "of 256 required tokens (from 1024 total tokens). size: 0.0625 gb, cost 210.0 ms, throughput: 0.3 GB/s;",
    "(Worker_TP1 pid=3) [32;20m[2026-10-27 17:37:59,756] LMCache INFO:[0m [req_id=cmpl-rlkv000233-0-9c8d1eff] Retrieved 256 out "
    "of 256 required tokens (from 1024 total tokens). size: 0.0625 gb, cost 220.0 ms, throughput: 0.3 GB/s;",
    "(Worker_TP0 pid=2) RLKV-SCHED sched_rule_on=1 sched_r_s_mbps=900 sched_read_fits=1 sched_read_fit_rejects=2 sched_read_t0_us=5",
    "(Worker_TP0 pid=2) RLKV-SCHED sched_rule_on=1 sched_r_s_mbps=9304 sched_read_fits=6 sched_read_fit_rejects=117 sched_read_t0_us=189157",
]


class ProbeCheck(unittest.TestCase):
    def test_a_decision_joins_its_retrieved_lines_and_the_last_worker_counters_stay(self):
        decs, workers = P.parse(LINES)
        self.assertEqual([d["cls"] for d in decs], ["probe", "all"])
        probe = decs[0]
        self.assertEqual((probe["t0"], probe["rS"], probe["cut"]), (189, 2010, 256))
        self.assertAlmostEqual(probe["gb"], 0.125); self.assertEqual(probe["ms"], 220.0)            # the ranks' bytes, the slowest rank
        self.assertAlmostEqual(probe["alt"], 278 * (4608 - 512) / 1e3)                             # the whole hit's recompute, ms
        self.assertNotIn("ms", decs[1])                                                            # no Retrieved line, no join
        old_line = LINES[1].replace(" hCb=0 hSb=14 t0S_ms=0", "")                                  # a line from before T195 (no t0S_ms)
        self.assertEqual(P.parse([old_line])[0][0]["t0"], 0)
        self.assertEqual(workers["Worker_TP0"]["sched_r_s_mbps"], "9304")                           # the last line wins

    def test_each_request_lands_under_the_rules_choice_for_it(self):
        decs, _ = P.parse(LINES)
        g = P.where_it_lands(decs, {"rlkv000233": 2.0, "rlkv000240": 3.0, "rlkv000001": 1.5},
                             {"rlkv000233": 1.0, "rlkv000240": 2.5, "rlkv000001": 1.0})
        self.assertEqual(dict(g), {"probe": [1000.0], "all": [500.0], "none": [500.0]})


if __name__ == "__main__":
    unittest.main()
