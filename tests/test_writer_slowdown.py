"""tools/analysis/writer_slowdown.py (11-09): the hook's per-process running totals are split at the co-tenant's phase marks -- each process's deltas
summed, never one process's total minus another's; the drive wait only from the gate arms; banked arms only."""
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import writer_slowdown as WS  # noqa: E402

T0 = 1794200000            # 2026-11-09, the arm's start (epoch)


def _hms(t):
    import datetime as dt
    return dt.datetime.fromtimestamp(t).strftime("%H:%M:%S")


def _stamp(t):
    import datetime as dt
    return dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")


class TheSplit(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(); os.makedirs(os.path.join(self.root, "logs")); os.makedirs(os.path.join(self.root, "results", "prefetch_ceiling"))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _arm(self, arm, banked=True):
        L = os.path.join(self.root, "logs")
        json.dump({"t0": T0, "t1": T0 + 400}, open(os.path.join(L, f"device_reads_{arm}.json"), "w"))
        open(os.path.join(L, f"cotenant_{arm}.log"), "w").write(
            f"{_hms(T0)} DRIVER START phase_reqs=250\n{_hms(T0 + 100)} COTENANT ON at feed 251 (writer pid 1)\nW 1 1 0 0\n"
            f"{_hms(T0 + 200)} COTENANT OFF at feed 500\n{_hms(T0 + 300)} DRIVER END\n")
        lines = []
        # two worker processes, each with its own running totals; quiet 0-100 s: 1 GB in 1 s per worker; writing 100-200 s: 0.1 GB in 4 s
        for pid, b0 in (("11", 0), ("22", 5 * 10 ** 9)):
            for t, b, ms, ws in ((T0 + 1, b0, 0, 50), (T0 + 99, b0 + 10 ** 9, 1000, 50), (T0 + 101, b0 + 10 ** 9, 1000, 1500),
                                 (T0 + 199, b0 + 11 * 10 ** 8, 5000, 1500), (T0 + 201, b0 + 11 * 10 ** 8, 5000, 60), (T0 + 299, b0 + 12 * 10 ** 8, 5100, 60)):
                lines.append(f"[{_stamp(t)},000] INFO tick\n(Worker pid={pid}) RLKV-PF-STATS pf_on=1 pf_promote_bytes={b} pf_promote_ms={ms} pf_drive_ws_ms={ws}\n")
        open(os.path.join(L, f"serve_lmcache_{arm}.log"), "w").write("".join(sorted(lines, key=lambda x: x[1:20])))
        if banked:
            open(os.path.join(self.root, "results", "prefetch_ceiling", f"{arm}.json"), "w").write("{}")

    def test_each_process_deltas_summed_and_split_at_the_phases(self):
        self._arm("lm_zzvd_s16b4")
        r = WS.arm_split("lm_zzvd_s16b4", self.root, gate=True)
        self.assertEqual(r["quiet"][0], 2 * 10 ** 9 + 2 * 10 ** 8)          # 1 GB + 0.1 GB per worker, two workers
        self.assertEqual(r["quiet"][1], 2 * 1000 + 2 * 100)
        self.assertEqual(r["writing"][0], 2 * 10 ** 8); self.assertEqual(r["writing"][1], 2 * 4000)
        self.assertEqual(sorted(set(r["writing"][2])), [1500])               # the gate's wait while the job writes

    def test_the_row_rates_the_slowdown_and_banked_arms_only(self):
        self._arm("lm_a4tp_s16b4"); self._arm("lm_a4tg_s16b4", banked=False)
        rows = {x["model"]: x for x in WS.rows(self.root)}
        r = rows["Llama-3-8B"]
        self.assertEqual(r["arms"], 1)                                        # the unbanked arm is not counted
        self.assertAlmostEqual(r["quiet_mbps"], (2.2e9 / 1e6) / (2.2e3 / 1e3))  # 1,000 MB/s
        self.assertAlmostEqual(r["writing_mbps"], (2e8 / 1e6) / (8e3 / 1e3))   # 25 MB/s
        self.assertAlmostEqual(r["slowdown"], 40.0)
        self.assertIsNone(r["ws_writing_ms"])                                 # a plain-preload arm's ws is not a measurement


if __name__ == "__main__":
    unittest.main()
