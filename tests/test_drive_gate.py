"""tools/guards/drive_gate.py + tools/guards/drive_keeper.sh + the chain gate's drive step (T105, 2026-09-14).

Both tier drives failed by getting SLOW with clean counters. These tests pin the bars against the two drives' real
histories (the Crucial's 09-06..13 sar days must launch or probe exactly as they in fact behaved; the Kingston's
08-25..31 would have asked for a probe a day before its first aborted arm), check the in-arm rules on synthetic
collapses and on every busy sar sample of the healthy Crucial days (a bar that trips on a banked-healthy day is a
false positive), and drive the REAL chain gate in a sandbox to show it fails CLOSED -- a missing or broken drive gate
is a refusal, never a pass (T60's lesson: a guard that is not there is a guard that passes).

The calibration pass of 09-14 removed a rule: the await level. Healthy days 09-11/12/13 reached 1.1-1.9 s of 10-minute
await under LMCache's store-all arms, so an await bar cannot separate saturation from collapse; the test below keeps
that fact on the record so the rule is not re-added.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)
import drive_gate as dg  # noqa: E402
import drain_check as dc  # noqa: E402

SMART_OK = {"critical_warning": 0, "media_errors": 0, "available_spare": 99, "available_spare_threshold": 5, "percentage_used": 55}
DRAIN_OK = "drain: OK | worst within-arm slope admit_t21 +93 ms/1k (watch 250, suspect 500) | wear 55% spare 99% media_err 0 throttled 0min | free 486G"
# tools/drive/drive_health.py on 09-14 for the Crucial, after its column fix (day, busy n, slow %, mean MB/s)
CRUCIAL = [("06", 93, 0, 1292), ("07", 79, 0, 1277), ("08", 84, 0, 1241), ("09", 97, 14, 1127),
           ("10", 48, 10, 1146), ("11", 55, 31, 1070), ("12", 70, 51, 1075), ("13", 84, 21, 1205)]
# drive_health.KINGSTON, the reference decline (08-25 .. 08-31); busy n / MB/s are not recorded there
KINGSTON = [("08-25", 100, 0, 1500), ("08-26", 100, 15, 1500), ("08-27", 100, 23, 1500), ("08-28", 100, 34, 1500),
            ("08-29", 100, 30, 1500), ("08-30", 100, 21, 1500), ("08-31", 100, 43, 1500)]


class BusyDayOrder(unittest.TestCase):
    """10-08, T147's gate: sar keeps one file per day-of-month and tier_days() ordered the days as STRINGS, so on 10-07 and
    10-08 the stale 'sa30' (09-30: 10 busy samples, 90 % slow) sorted after '07' and '08' and was read as the latest busy
    day -- two needless 0.7 TB probes (T146's and T147's gates) on a drive at 86 % of its endurance. The latest busy day
    is the latest DATE; these pin day_date() and the order tier_days() hands launch_verdict()."""
    TODAY = __import__("datetime").date(2026, 10, 8)

    def test_a_day_of_month_label_is_the_most_recent_such_date_not_ahead_of_today(self):
        import datetime as dt
        self.assertEqual(dg.day_date("08", self.TODAY), dt.date(2026, 10, 8))
        self.assertEqual(dg.day_date("07", self.TODAY), dt.date(2026, 10, 7))
        self.assertEqual(dg.day_date("30", self.TODAY), dt.date(2026, 9, 30), "sa30 on 10-08 is September's 30th")
        self.assertEqual(dg.day_date("09", self.TODAY), dt.date(2026, 9, 9), "a day ahead of today belongs to last month")
        self.assertEqual(dg.day_date("31", self.TODAY), dt.date(2026, 8, 31), "September has no 31st")
        self.assertEqual(dg.day_date("01", dt.date(2026, 1, 1)), dt.date(2026, 1, 1))
        self.assertEqual(dg.day_date("31", dt.date(2026, 1, 1)), dt.date(2025, 12, 31), "the year rolls back too")
        self.assertEqual(dg.day_date("08-25", self.TODAY), dt.date(2026, 8, 25))
        self.assertEqual(dg.day_date("12-25", self.TODAY), dt.date(2025, 12, 25), "a month-day ahead of today is last year's")
        self.assertIsNone(dg.day_date("xx", self.TODAY)); self.assertIsNone(dg.day_date("00", self.TODAY))

    def test_the_gates_of_10_07_and_10_08_launch_once_the_days_are_in_date_order(self):
        import types
        fake = types.ModuleType("drive_health")
        fake.slow_fraction = lambda dev, days: ({"07": (36, 28.0, 857.0), "08": (31, 23.0, 928.0), "30": (10, 90.0, 726.0)}
                                                if dev == "nvme1n1" else {})
        saved = sys.modules.get("drive_health")
        sys.modules["drive_health"] = fake
        try:
            rows = dg.tier_days(days=3, today=self.TODAY)
            two = dg.tier_days(days=2, today=self.TODAY)
        finally:
            if saved is not None:
                sys.modules["drive_health"] = saved
            else:
                del sys.modules["drive_health"]
        self.assertEqual([r[0] for r in rows], ["30", "07", "08"], rows)
        self.assertEqual([r[0] for r in two], ["07", "08"], two)
        v, reasons = dg.launch_verdict(rows, SMART_OK, DRAIN_OK)
        self.assertEqual(v, "LAUNCH", reasons)
        # the string order that ran on 10-07 and 10-08 read the stale day as the latest one and asked for a probe
        v, reasons = dg.launch_verdict(sorted(rows), SMART_OK, DRAIN_OK)
        self.assertEqual(v, "PROBE"); self.assertIn("latest busy day 30 at 90%", "\n".join(reasons))

    def test_the_tier_s_name_now_is_believed_first_and_the_cut_is_handed_on(self):
        """12-16: the old tier drive stays in the box under its own name; its samples must not stand in for the new one's."""
        import types
        got = []
        data = {"nvme2n1": {"17": (12, 0.0, 4000.0)}, "nvme1n1": {"16": (90, 60.0, 900.0), "17": (40, 80.0, 900.0)}}
        fake = types.ModuleType("drive_health")
        fake.slow_fraction = lambda dev, days, since=None: (got.append(since), data.get(dev, {}))[1]
        saved = sys.modules.get("drive_health"); sys.modules["drive_health"] = fake
        try:
            rows = dg.tier_days(days=3, names=("nvme0n1", "nvme1n1", "nvme2n1"), dev="nvme2n1", since=5.0,
                                today=__import__("datetime").date(2026, 12, 17))
        finally:
            if saved is not None: sys.modules["drive_health"] = saved
            else: del sys.modules["drive_health"]
        self.assertEqual(rows[-1], ("17", 12, 0.0, 4000.0), rows)
        self.assertEqual(set(got), {5.0}, "every name's history is cut at the moment the tier moved")


class LaunchVerdict(unittest.TestCase):
    def test_the_crucial_history_launches_every_day_but_the_12th(self):
        for i in range(2, len(CRUCIAL) + 1):
            v, _ = dg.launch_verdict(CRUCIAL[:i][-3:], SMART_OK, DRAIN_OK)
            day = CRUCIAL[i - 1][0]
            self.assertEqual(v, "PROBE" if day == "12" else "LAUNCH", f"day {day}: {v}")

    def test_the_12th_names_its_reason_and_the_13th_is_a_launch_not_a_two_day_probe(self):
        v, reasons = dg.launch_verdict(CRUCIAL[:7][-3:], SMART_OK, DRAIN_OK)
        self.assertEqual(v, "PROBE"); self.assertIn("51%", "\n".join(reasons))
        v, _ = dg.launch_verdict(CRUCIAL[-3:], SMART_OK, DRAIN_OK)     # 11 31%, 12 51%, 13 21%
        self.assertEqual(v, "LAUNCH", "21% after 51% is not two days >= 30%")

    def test_the_kingston_would_have_probed_on_the_29th_and_the_31st(self):
        asked = [KINGSTON[i - 1][0] for i in range(2, len(KINGSTON) + 1)
                 if dg.launch_verdict(KINGSTON[:i][-3:], SMART_OK, DRAIN_OK)[0] == "PROBE"]
        self.assertEqual(asked, ["08-29", "08-31"], asked)

    def test_hold_marker_refuses_everything(self):
        v, reasons = dg.launch_verdict(CRUCIAL[-3:], SMART_OK, DRAIN_OK, hold=True)
        self.assertEqual(v, "REFUSE"); self.assertIn("DRIVE_HOLD", reasons[0])

    def test_a_moved_smart_counter_refuses(self):
        for k in ("critical_warning", "media_errors"):
            self.assertEqual(dg.launch_verdict(CRUCIAL[-3:], dict(SMART_OK, **{k: 1}), DRAIN_OK)[0], "REFUSE", k)

    def test_spare_within_five_points_of_its_threshold_refuses(self):
        self.assertEqual(dg.launch_verdict(CRUCIAL[-3:], dict(SMART_OK, available_spare=9), DRAIN_OK)[0], "REFUSE")
        self.assertEqual(dg.launch_verdict(CRUCIAL[-3:], dict(SMART_OK, available_spare=10), DRAIN_OK)[0], "LAUNCH")

    def test_drain_suspected_refuses_and_watch_asks_for_a_probe(self):
        self.assertEqual(dg.launch_verdict(CRUCIAL[-3:], SMART_OK, DRAIN_OK.replace("drain: OK", "drain: SUSPECTED"))[0], "REFUSE")
        self.assertEqual(dg.launch_verdict(CRUCIAL[-3:], SMART_OK, DRAIN_OK.replace("drain: OK", "drain: WATCH"))[0], "PROBE")

    def test_a_probe_result_or_the_allow_marker_resolves_a_probe_request(self):
        hi = CRUCIAL[:7][-3:]
        self.assertEqual(dg.launch_verdict(hi, SMART_OK, DRAIN_OK, probe=(True, "p25 1.4 vs 1.5"))[0], "LAUNCH")
        self.assertEqual(dg.launch_verdict(hi, SMART_OK, DRAIN_OK, probe=(False, "p25 0.6 vs 1.5"))[0], "REFUSE")
        v, reasons = dg.launch_verdict(hi, SMART_OK, DRAIN_OK, allow=True)
        self.assertEqual(v, "LAUNCH"); self.assertTrue(any(r.startswith("WARN") for r in reasons), reasons)

    def test_unreadable_smart_and_no_sar_do_not_refuse_on_their_own(self):
        v, reasons = dg.launch_verdict([], {}, "")
        self.assertEqual(v, "LAUNCH"); self.assertIn("unreadable", "\n".join(reasons))


class AwaitSeries(unittest.TestCase):
    def test_counters_become_mbps_await_and_util(self):
        # 30 s apart: 1000 ios, 2,048,000 sectors (1,048 MB), 150,000 ms of ticks, device busy 27 of 30 s
        rows = [(0, 0, 0, 0, 0, 0, 0, 0), (30, 600, 400, 1024000, 1024000, 90000, 60000, 27000)]
        (t, mb, aw, ut), = dg.await_series(rows)
        self.assertEqual(t, 30); self.assertAlmostEqual(mb, 1024000 * 2 * 512 / 30 / 1e6, places=3)
        self.assertAlmostEqual(aw, 150.0); self.assertAlmostEqual(ut, 0.9)

    def test_a_counter_reset_yields_no_sample(self):
        rows = [(0,) + (100,) * 7, (30,) + (5,) * 7, (60,) + (10,) * 7]
        self.assertEqual(len(dg.await_series(rows)), 1)

    def test_the_csv_loader_reads_the_keeper_row_shape(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "a.csv")
            with open(p, "w") as fh:
                fh.write(dg.CSV_HEADER + "\n1,nvme1n1,1,2,3,4,5,6,7\n2,nvme0n1,9,9,9,9,9,9,9\n")
            self.assertEqual(dg.load_await_csv(p, "nvme1n1"), [(1, 1, 2, 3, 4, 5, 6, 7)])
        finally:
            shutil.rmtree(d, ignore_errors=True)


def series(mbps_by_sample, util=1.0, await_ms=150.0, step=30, start=0):
    """[(t, mbps, await, util)] one sample per `step` s."""
    return [(start + i * step, mb, await_ms, util) for i, mb in enumerate(mbps_by_sample)]


class StallRule(unittest.TestCase):
    def test_a_saturated_healthy_arm_is_ok(self):
        s = series([1200] * 80)                                   # 40 min at 1.2 GB/s, device busy throughout
        self.assertEqual(dg.stall_verdict(s, now=2400, t_start=0)[0], "OK")

    def test_a_collapse_aborts(self):
        s = series([1200] * 60 + [300] * 20)                      # then 10 min busy at 0.3 GB/s (the 09-01 state)
        v, d = dg.stall_verdict(s, now=2400, t_start=0)
        self.assertEqual(v, "ABORT", d); self.assertIn("20 of 20", d)

    def test_the_onset_is_a_watch(self):
        s = series([1200] * 60 + [300, 1200, 1200, 300, 1200] * 4)   # 40% of the window stalled
        self.assertEqual(dg.stall_verdict(s, now=2400, t_start=0)[0], "WATCH")

    def test_an_idle_device_is_not_evidence(self):
        s = series([100] * 80, util=0.3)                          # slow because nobody asked: demand, not capacity
        self.assertEqual(dg.stall_verdict(s, now=2400, t_start=0)[0], "OK")

    def test_the_fill_phase_is_not_judged(self):
        s = series([300] * 20 + [1200] * 20)                      # stalled through the fill, healthy after
        self.assertEqual(dg.stall_verdict(s, now=600, t_start=0)[0], "OK", "the first ten minutes must not count")
        self.assertEqual(dg.stall_verdict(s, now=1200, t_start=0)[0], "OK", "only post-warm-up samples are judged")
        s = series([1200] * 20 + [300] * 20)                      # healthy through the fill, stalled after
        self.assertEqual(dg.stall_verdict(s, now=1200, t_start=0)[0], "ABORT", "past the warm-up the stalls count")

    def test_reads_only_does_not_judge_samples_that_move_mostly_writes(self):
        # 12-28 (the trace runs): the arm's own stores keep the device utilised at a few hundred MB/s; those samples are not judged
        def rw(pairs, start=0):
            return [(start + i * 30, r + w, 150.0, 1.0, r, w) for i, (r, w) in enumerate(pairs)]
        own = rw([(4400, 400)] * 60 + [(50, 250)] * 20)           # the reading job, then ten minutes of the arm's own writes
        self.assertEqual(dg.stall_verdict([s[:4] for s in own], now=2400, t_start=0)[0], "ABORT", "as before without the mark")
        v, d = dg.stall_verdict(own, now=2400, t_start=0, reads_only=True)
        self.assertEqual(v, "OK", d); self.assertIn("reads only: 20 utilised sample(s) moving mostly writes not judged", d)
        slow = rw([(4400, 400)] * 60 + [(250, 50)] * 20)          # reads themselves under the bar: still a stall
        v, d = dg.stall_verdict(slow, now=2400, t_start=0, reads_only=True)
        self.assertEqual(v, "ABORT", d); self.assertIn("20 of 20", d)
        self.assertEqual(dg.arm_verdict(own, 2400, 0, reads_only=True)[0], "OK")
        self.assertEqual(dg.arm_verdict([s[:4] for s in own], 2400, 0)[0], "ABORT")

    def test_the_split_series_and_the_runners_mark(self):
        rows = [(0, 0, 0, 0, 0, 0, 0, 0), (30, 10, 10, 2 * 10**6, 10**6, 100, 100, 30000)]
        (t, mb, aw, ut), = dg.await_series(rows)
        (t2, mb2, aw2, ut2, rd, wr), = dg.await_series(rows, split=True)
        self.assertEqual((t, mb, aw, ut), (t2, mb2, aw2, ut2)); self.assertAlmostEqual(rd + wr, mb); self.assertAlmostEqual(rd, 2 * wr)
        self.assertEqual(dg.READS_ONLY_MARK.format(arm="lm_x"), ".stall_reads_only_lm_x")
        src = open(os.path.join(REPO, "tools", "guards", "drive_gate.py")).read()
        self.assertIn('ro = os.path.exists(os.path.join(REPO, "logs", READS_ONLY_MARK.format(arm=args.arm)))', src)
        self.assertIn("await_series(rows, split=ro), now, args.since, arm_marks(args.arm), bar, reads_only=ro)", src)
        run = open(os.path.join(REPO, "experiments", "mooncake_traces_chat_and_agents", "run_mooncake_traces_two_models.sh")).read()
        self.assertIn('[ "$DMODE" = rate ] || touch "logs/.stall_reads_only_${ARM}"', run)   # the traces only, never the RAG workload
        for other in ("ttft_under_changing_load", "just_in_time_preload"):
            for f in glob.glob(os.path.join(REPO, "experiments", other, "*.sh")):
                self.assertNotIn("stall_reads_only", open(f).read(), f)

    def test_the_await_level_is_recorded_and_not_judged(self):
        s = series([1200] * 80, await_ms=1900.0)                  # the 09-12 level: banked-healthy under a deep queue
        v, d = dg.stall_verdict(s, now=2400, t_start=0)
        self.assertEqual(v, "OK", d); self.assertIn("1900 ms (recorded, not judged)", d)

    def test_a_probe_baseline_moves_the_bar(self):
        s = series([1200] * 60 + [600] * 20)
        self.assertEqual(dg.stall_verdict(s, now=2400, t_start=0)[0], "OK")                       # 600 > 350
        self.assertEqual(dg.stall_verdict(s, now=2400, t_start=0, stall_mbps=0.35 * 2000)[0], "ABORT")  # a 2 GB/s drive


class SlopeRule(unittest.TestCase):
    def test_drain_checks_bars_are_the_bars(self):
        collapse = [(600 * (i + 1), w) for i, w in enumerate([3.38, 7.97, 11.49, 12.58, 13.11, 3.10, 6.38, 9.62, 11.95, 13.70])]
        v, d = dg.slope_verdict(collapse)
        self.assertEqual(v, "ABORT", d)
        healthy = [(600 * (i + 1), w) for i, w in enumerate([5.91, 6.42, 6.32, 6.10, 6.06, 6.08, 6.04])]
        self.assertEqual(dg.slope_verdict(healthy)[0], "OK")
        self.assertEqual(dg.slope_verdict(healthy[:4])[0], "OK", "four marks are the fill phase, not a slope")
        self.assertEqual(dg.slope_verdict([])[0], "OK")

    def test_the_arm_verdict_takes_the_worse_rule(self):
        s = series([1200] * 80)
        # adaptive_c1 (+4,048 ms/1k) is the suspect case; adaptive_ps (+315) is drain_check's WATCH case -- both real
        collapse = [(600 * (i + 1), w) for i, w in enumerate([3.38, 7.97, 11.49, 12.58, 13.11, 3.10, 6.38, 9.62, 11.95, 13.70])]
        watch = [(600 * (i + 1), w) for i, w in enumerate([4.39, 9.85, 13.51, 13.74, 13.45, 14.53, 14.01])]
        self.assertEqual(dg.arm_verdict(s, 2400, 0, marks=collapse)[0], "ABORT")
        self.assertEqual(dg.arm_verdict(s, 2400, 0, marks=watch)[0], "WATCH")
        self.assertEqual(dg.arm_verdict(s, 2400, 0, marks=None)[0], "OK")

    def test_live_marks_are_read_from_the_chain_logs(self):
        d = tempfile.mkdtemp()
        try:
            with open(os.path.join(d, "x_chain.log"), "w") as fh:
                for i, w in enumerate([5.0, 5.1, 5.0]):
                    fh.write(f"00:0{i}:00   arm_q wait at {600 * (i + 1)} requests: {w:.2f} s/lookup\n")
            self.assertEqual(dg.arm_marks("arm_q", d), [(600, 5.0), (1200, 5.1), (1800, 5.0)])
            self.assertEqual(dg.arm_marks("other", d), [])
        finally:
            shutil.rmtree(d, ignore_errors=True)


FROZEN_HEALTHY_DAY = os.path.join(REPO, "tests", "fixtures", "sar_crucial_healthy_0913.csv")


def frozen_samples(path, dev):
    """[(mbps, await_ms, util_pct)] for `dev` from a frozen sar day (tests/fixtures; '#' lines are its provenance)."""
    out = []
    with open(path) as fh:
        rows = [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]
    head = rows[0].split(",")
    for ln in rows[1:]:
        r = dict(zip(head, ln.split(",")))
        if r["dev"] == dev:
            out.append((float(r["mbps"]), float(r["await_ms"]), float(r["util_pct"])))
    return out


class SarCalibration(unittest.TestCase):
    """The stall bar and the no-await-bar decision, calibrated on a banked-healthy Crucial day -- from a FROZEN copy.

    09-22 00:25: this class read /var/log/sysstat/sa06..sa13 LIVE, and the chain gate refused T122 with a red suite: sysstat keeps
    seven days (HISTORY=7), the 00:07 rotation had just deleted sa13, the last of the healthy days, and "the calibration ran on
    nothing" is a failure by design. A calibration is a historical fact, so it is frozen: 09-13 (84 busy samples, every arm banked
    with a flat slope) was recovered from sysstat's daily text report hours before that rotated out too. 09-06..12 are lost; their
    result stays on the record in tools/guards/drive_gate.py's docstring (utilised healthy floor >= 1,180 MB/s over the eight days; 09-13
    alone: 1,267). The live glob could not simply be kept as a fallback: it selects files by DAY OF MONTH, so from 10-06 it would
    have calibrated "the healthy days of September" on whatever October does to the drive."""

    def days(self):
        per = {d: frozen_samples(FROZEN_HEALTHY_DAY, d) for d in ("nvme0n1", "nvme1n1")}
        dev = max(per, key=lambda d: sum(1 for mb, _, _ in per[d] if mb > dg.BUSY_MBPS))   # names swap between boots
        if sum(1 for mb, _, _ in per[dev] if mb > dg.BUSY_MBPS) >= 10:
            yield "13", dev, per[dev]

    def test_the_frozen_day_is_the_day_it_says_it_is(self):
        """The fixture must stay the busy tier day the gate itself reported for 09-13 (84 busy samples, mean 1,205 MB/s)."""
        (day, dev, rows), = list(self.days())
        busy = [mb for mb, _, _ in rows if mb > dg.BUSY_MBPS]
        self.assertTrue(80 <= len(busy) <= 88, len(busy))
        self.assertAlmostEqual(sum(busy) / len(busy), 1205, delta=40)

    def test_no_utilised_healthy_sample_is_under_the_stall_bar(self):
        checked, floor = 0, float("inf")
        for day, dev, rows in self.days():
            util = [mb for mb, _, ut in rows if ut >= 100 * dg.UTIL_BUSY]
            if not util:
                continue
            checked += 1; floor = min(floor, min(util))
            self.assertGreaterEqual(min(util), dg.STALL_MBPS, f"09-{day} {dev}: a utilised sample at {min(util):.0f} MB/s is under the stall bar")
        self.assertGreater(checked, 0, "no utilised Crucial sample found -- the calibration ran on nothing")
        print(f"\n  stall calibration over {checked} days: utilised healthy floor {floor:.0f} MB/s vs bar {dg.STALL_MBPS:.0f}")

    def test_the_await_level_would_have_voided_healthy_days_so_it_is_not_a_bar(self):
        peaks = {day: max(aw for mb, aw, _ in rows if mb > dg.BUSY_MBPS) for day, _, rows in self.days()}
        self.assertTrue(any(p >= 1000 for p in peaks.values()), f"the premise moved: no healthy day reached 1 s of await: {peaks}")
        self.assertFalse(hasattr(dg, "ABORT_AWAIT_MS"), "an await bar was re-added; see the docstring for why it cannot work")


class ProbeVerdict(unittest.TestCase):
    HEADER = "t,files,footprint_gb,read_MBps,write_MBps,r_ops,w_ops,r_lat_mean_ms,r_lat_p99_ms,w_lat_mean_ms,w_lat_p99_ms\n"

    def _csv(self, d, name, gbps, slow_every):
        """A tier_replay-shaped csv: steady windows at `gbps` GB/s mixed, every `slow_every`-th window at 0.5."""
        p = os.path.join(d, name)
        with open(p, "w") as fh:
            fh.write(self.HEADER)
            for i in range(60):
                g = 0.5 if slow_every and i % slow_every == 0 else gbps
                fh.write(f"{i * 10},1000,400,{g * 500:.0f},{g * 500:.0f},60,60,80,200,60,150\n")
        return p

    def test_first_probe_is_the_baseline_and_a_collapse_fails_against_it(self):
        d = tempfile.mkdtemp()
        try:
            base = self._csv(d, "b.csv", 2.0, 0)
            bp = os.path.join(d, "baseline.csv")
            ok, detail, became = dg.probe_verdict(base, bp)
            self.assertTrue(ok and became, detail)
            shutil.copy(base, bp)
            ok, detail, _ = dg.probe_verdict(self._csv(d, "same.csv", 1.9, 0), bp)
            self.assertTrue(ok, detail)
            ok, detail, _ = dg.probe_verdict(self._csv(d, "slow.csv", 1.0, 0), bp)      # p25 at 50% of baseline
            self.assertFalse(ok, detail)
            ok, detail, _ = dg.probe_verdict(self._csv(d, "stall.csv", 2.0, 4), bp)     # 25% of windows stalled
            self.assertFalse(ok, detail)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class Wiring(unittest.TestCase):
    GATE = open(os.path.join(REPO, "tools", "guards", "chain_gate.sh")).read()
    KEEPER = open(os.path.join(REPO, "tools", "guards", "drive_keeper.sh")).read()
    PROBE = open(os.path.join(REPO, "tools", "drive", "drive_probe.sh")).read()
    UP = open(os.path.join(REPO, "scripts", "keepers_up.sh")).read()

    def test_the_chain_gate_calls_the_drive_gate_and_only_tests_may_skip_it(self):
        self.assertIn("tools/guards/drive_gate.py --launch", self.GATE)
        self.assertIn("RLKV_GATE_SKIP_DRIVE", self.GATE)
        self.assertIn("tools/drive/drive_probe.sh", self.GATE)
        self.assertIn("pgrep -f '^bash tools/guards/drive_keeper\\.sh'", self.GATE, "a keeper that is not running must refuse the launch")

    def test_the_probe_always_clears_the_scratch_residue_before_it_measures(self):
        """10-04 22:08: 494 GB free was enough for the 400 GB footprint, so 361 GB of LMCache residue stayed under it; the
        drive was 85 % full during the probe, failed, and the stop rule printed REPLACE. The clearing is unconditional now."""
        clear = self.PROBE.index("bash tools/drive/clear_dir.sh /mnt/tier/ssd_tier /mnt/tier/lmcache_disk")
        # 10-06: the glob form failed silently on 23,868 files and the probe started on 373 GB of residue it had "cleared"
        self.assertNotIn("rm -rf /mnt/tier/ssd_tier/*", self.PROBE)
        self.assertIn('[ "${PIPESTATUS[0]}" = 0 ] || { say "the scratch directories could NOT be emptied -- refusing to probe on top of residue"; exit 1; }', self.PROBE)
        start = self.PROBE.index("probe start:")
        self.assertLess(clear, start)
        guard = self.PROBE[self.PROBE.rindex("\n", 0, self.PROBE.rindex("if [", 0, clear)):clear]
        self.assertIn('"${RES:-0}" -gt 1', guard, "cleared whenever there is residue -- not only when the footprint would not fit")
        self.assertNotIn("FOOT + 30", guard)
        self.assertIn("tier before the probe:", self.PROBE)
        self.assertNotIn("/mnt/tier/models", self.PROBE.replace("never touches /mnt/tier/models", ""))

    def test_the_keeper_is_armed_at_boot_and_listed_in_the_snapshot(self):
        self.assertIn("start '^bash tools/guards/drive_keeper\\.sh'       bash tools/guards/drive_keeper.sh 30 logs/tier_await.csv", self.UP)
        self.assertIn("logs/tier_await.csv:120", self.UP)
        self.assertIn("drive_keeper", open(os.path.join(REPO, "tools", "analysis", "status_snapshot.sh")).read())

    def test_the_keeper_kills_by_pid_and_carries_no_engine_or_client_literal(self):
        for script in (self.KEEPER, self.PROBE, self.GATE):
            self.assertNotIn("bench_client", script); self.assertNotIn("vllm serve", script)
        self.assertIn('kill -TERM "$p"', self.KEEPER)
        self.assertNotIn("pkill", self.KEEPER)
        for marker in ("logs/ARM_ALERT", "logs/DRIVE_HOLD", "logs/.effect_fail_${A}", "logs/.substrate_void_${A}"):
            self.assertIn(marker, self.KEEPER, marker)
        self.assertIn("tools/drive/tier_ident.sh", self.KEEPER, "the device must come from the serial, not a kernel name")
        self.assertIn("$13", self.KEEPER, "io_ticks is the utilisation the stall rule needs")

    def test_the_probe_refuses_beside_an_engine_and_holds_the_trim_keeper(self):
        self.assertIn('pgrep -f "vll[m] serv[e]"', self.PROBE)
        self.assertIn("touch logs/TRIM_HOLD", self.PROBE); self.assertIn("rm -f logs/TRIM_HOLD", self.PROBE)
        code = "\n".join(l for l in self.PROBE.splitlines() if not l.startswith("#"))
        self.assertNotIn("/mnt/tier/models", code)

    def test_the_shell_parses(self):
        for s in ("tools/guards/drive_keeper.sh", "tools/drive/drive_probe.sh", "tools/guards/chain_gate.sh", "scripts/keepers_up.sh"):
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(REPO, s)]).returncode, 0, s)


def run_gate(drive_rc, probe_rc=1, drive_present=True, gpu_rc=0):
    """The REAL chain gate in a sandbox: host check, disk tools, git and pgrep stubbed; the drive gate stubbed to a
    given exit code; the space step satisfied; the suite skipped. Returns (rc, output, DRIVE_HOLD written?)."""
    d = tempfile.mkdtemp()
    for sub in ("tools", "tools/analysis", "tools/cotenants", "tools/drive", "tools/figures", "tools/guards", "tools/hooks", "tools/run", "logs", "bin"):
        os.makedirs(os.path.join(d, sub))
    shutil.copy(os.path.join(REPO, "tools", "guards", "chain_gate.sh"), os.path.join(d, "tools", "guards", "chain_gate.sh"))
    os.symlink(os.path.join(REPO, ".venv"), os.path.join(d, ".venv"))
    stubs = {"tools/run/post_reboot_check.sh": "#!/bin/bash\necho host ok\nexit 0\n",
             "tools/drive/drive_probe.sh": f"#!/bin/bash\necho probe stub\nexit {probe_rc}\n",
             "bin/df": "#!/bin/bash\necho Avail\necho 500G\n",
             "bin/du": "#!/bin/bash\nprintf '0G\\t%s\\n' \"${!#}\"\n",
             "bin/git": "#!/bin/bash\nexit 0\n",
             "bin/pgrep": "#!/bin/bash\nexit 0\n"}
    if drive_present:
        stubs["tools/guards/drive_gate.py"] = f"import sys\nprint('drive gate: stub')\nsys.exit({drive_rc})\n"
    # 09-19: the gate grew a GPU block (2c) after this one. These tests are about the DRIVE half failing closed, so
    # the GPU half is stubbed to LAUNCH here and exercised in tests/test_gpu_gate.py. Without the stub the sandbox
    # has no tools/guards/gpu_gate.py and the gate refuses -- correctly, since a missing gate is a refusal, but for a
    # reason that has nothing to do with what these tests assert.
    stubs["tools/guards/gpu_gate.py"] = f"import sys\nprint('gpu gate: stub')\nsys.exit({gpu_rc})\n"
    for rel, body in stubs.items():
        p = os.path.join(d, rel)
        with open(p, "w") as fh:
            fh.write(body)
        os.chmod(p, 0o755)
    runner = os.path.join(d, "runner.sh")
    with open(runner, "w") as fh:
        fh.write("#!/bin/bash\necho runner\n")
    env = dict(os.environ, PATH=os.path.join(d, "bin") + os.pathsep + os.environ["PATH"], RLKV_GATE_SKIP_SUITE="1")
    p = subprocess.run(["bash", os.path.join(d, "tools", "guards", "chain_gate.sh"), runner], capture_output=True, text=True, env=env, cwd=d)
    held = os.path.exists(os.path.join(d, "logs", "DRIVE_HOLD"))
    try:
        gate_log = open(os.path.join(d, "logs", "chain_gate.log")).read()   # the probe's own lines go here, not to stdout
    except OSError:
        gate_log = ""
    shutil.rmtree(d, ignore_errors=True)
    return p.returncode, p.stdout + p.stderr + "\n--- chain_gate.log ---\n" + gate_log, held


class GateFailsClosed(unittest.TestCase):
    def test_launch_passes_through(self):
        rc, out, _ = run_gate(0)
        self.assertEqual(rc, 0, out); self.assertIn("GATE PASSED", out)

    def test_refuse_refuses(self):
        rc, out, _ = run_gate(1)
        self.assertEqual(rc, 1, out); self.assertIn("REFUSE: drive gate", out)

    def test_probe_required_and_probe_failed_refuses_and_holds(self):
        rc, out, held = run_gate(4, probe_rc=1)
        self.assertEqual(rc, 1, out); self.assertIn("probe FAILED", out); self.assertTrue(held, "DRIVE_HOLD must be written")

    def test_probe_required_runs_the_probe_and_asks_again(self):
        rc, out, _ = run_gate(4, probe_rc=0)
        # a stub gate still answers 4 after the probe, so the sandbox ends in a refusal; what is asserted is that the
        # probe RAN and the gate re-asked, which is the path a real PASS resolves.
        stdout, gate_log = out.split("--- chain_gate.log ---")
        self.assertEqual(stdout.count("drive gate: stub"), 2, out); self.assertIn("probe stub", gate_log)

    def test_a_missing_drive_gate_is_a_refusal_not_a_pass(self):
        rc, out, _ = run_gate(0, drive_present=False)
        self.assertEqual(rc, 1, out); self.assertIn("REFUSE: drive gate", out)


if __name__ == "__main__":
    unittest.main()
