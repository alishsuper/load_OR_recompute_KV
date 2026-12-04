"""tools/t205_recovery_replay.py: decisions and probe counters timed by the nearest LMCache timestamp, the writer's phases from the
co-tenant log, the per-minute reading after the writer stops (10-30, the recovery replay)."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import t205_recovery_replay as R  # noqa: E402

SERVE = [
    "(Worker_TP0 pid=2) [32;20m[2026-10-29 21:14:50,000] LMCache INFO:[0m Stored 768 tokens",
    "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000500-0-a L=6761 gpu=0 hits=3328 hC=0 hS=13 p_us=256 rC_mbps=0 rS_mbps=1307 waitS_ms=2010 "
    "cut=0 class=recompute tie=0 t_load_ms=0 t_rec_ms=869 rtt_us=1 rule_us=1 hCb=0 hSb=13 t0S_ms=0 admit_ms=10",
    "(EngineCore pid=1) RLKV-SCHED sched_rule_on=1 sched_probe=3 sched_probe_held=124 sched_probe_iv_s=206 sched_probe_last=9 sched_probe_last_mbps=8",
    "(Worker_TP0 pid=2) [32;20m[2026-10-29 21:19:10,000] LMCache INFO:[0m Stored 768 tokens",
    "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000640-0-b L=6761 gpu=0 hits=3328 hC=0 hS=13 p_us=258 rC_mbps=0 rS_mbps=843 waitS_ms=576 "
    "cut=3328 class=all tie=0 t_load_ms=564 t_rec_ms=0 rtt_us=1 rule_us=1 hCb=0 hSb=13 t0S_ms=0 admit_ms=10",
    "(EngineCore pid=1) RLKV-DEC req=cmpl-rlkv000641-0-c L=6761 gpu=0 hits=3328 hC=13 hS=0 p_us=258 rC_mbps=0 rS_mbps=843 waitS_ms=576 "
    "cut=3328 class=cpu tie=0 t_load_ms=10 t_rec_ms=0 rtt_us=1 rule_us=1 hCb=13 hSb=0 t0S_ms=0 admit_ms=10",
    "(EngineCore pid=1) RLKV-SCHED sched_rule_on=1 sched_probe=9 sched_probe_held=214 sched_probe_iv_s=15 sched_probe_last=12 sched_probe_last_mbps=1333",
]
COTENANT = ["21:02:22 DRIVER START phase_reqs=250", "21:07:59 COTENANT ON at feed 250 (writer pid 1)", "W 981467136 117 0 0",
            "21:14:52 COTENANT OFF at feed 500", "21:20:51 COTENANT ON at feed 750 (writer pid 2)"]


class TheReplay(unittest.TestCase):
    def test_decisions_counters_and_phases_are_timed(self):
        decs, stats, phases = R.parse(SERVE, COTENANT)
        self.assertEqual(len(decs), 2)                                                     # the CPU-only hit (hS=0) is left out
        self.assertEqual(decs[0]["t"].time(), dt.time(21, 14, 50)); self.assertEqual((decs[0]["rS"], decs[0]["wS"], decs[0]["cls"]), (1307, 2010, "recompute"))
        self.assertEqual(decs[1]["t"].time(), dt.time(21, 19, 10)); self.assertEqual(decs[1]["cls"], "all")
        self.assertEqual([s["iv"] for s in stats], [206, 15]); self.assertEqual(stats[0]["last_mbps"], 8)
        off, on = R.quiet_window(phases)
        self.assertEqual((off.time(), on.time()), (dt.time(21, 14, 52), dt.time(21, 20, 51)))
        self.assertEqual(R.first_whole_load(decs, off, on), (258, 0))                      # the first whole load 258 s after the stop
        rows = R.minutes(decs, stats, off, on, n=5)
        self.assertEqual((rows[0]["n"], rows[0]["probes_sent"], rows[0]["iv_s"]), (0, 0, 206))   # the first minute: no decision after the stop yet, no probe sent, the interval at 206 s
        self.assertEqual((rows[4]["all"], rows[4]["rS"], rows[4]["iv_s"], rows[4]["probes_sent"]), (1, 843, 15, 6))

    def test_the_report_names_absent_logs(self):
        out = []
        R.report(root="/nonexistent", out=out.append)
        self.assertEqual(len(out), 4); self.assertTrue(all("logs absent" in o for o in out))


if __name__ == "__main__":
    unittest.main()
