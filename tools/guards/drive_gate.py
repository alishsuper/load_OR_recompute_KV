#!/usr/bin/env python3
"""DRIVE GATE (T105, 2026-09-14): stop BEFORE a collapsing tier drive voids arms -- at launch, and inside the arm.

WHY. Both tier drives we have run on failed the same way: not by dying, but by getting SLOW under the working
footprint while every reliability counter stayed clean. The Kingston's slow-sample fraction climbed for four days
(0 -> 15 -> 23 -> 34 %) before an arm aborted, and the collapse cost three days and nine arms because nobody read the
trend. On 09-14 the Crucial sits at 562 of its 600 TBW with spare 99 % and zero errors -- and its slow-sample fraction
(busy sar samples with await > 200 ms; re-derived 09-14 after tools/drive/drive_health.py's column fix) went
0 / 0 / 0 / 14 / 10 / 31 / 51 / 21 % over 09-06..13, the 51 % on the store-all LMCache day. The experiments are
unapproved and there is no replacement drive (memory: approval-is-the-goal), so every arm this week runs at the
user's own risk: "make sure we don't run the experiments on bad SSD and we stop earlier". This tool is that stop:

  --launch   (called by tools/guards/chain_gate.sh before any engine starts)
     REFUSE  : logs/DRIVE_HOLD present (a human must look and remove it); SMART critical_warning or media_errors
               above zero, or available_spare within 5 points of its threshold; tools/drive/drain_check.py SUSPECTED.
     PROBE   : drain_check WATCH, or the tier's slow-sample fraction at or above 40 % on the latest busy day, or at or
               above 30 % on the last two busy days. The gate then runs tools/drive/drive_probe.sh (the 400 GB footprint
               replay, ~20 min) and launches only if the probe passes against this drive's own baseline;
               logs/DRIVE_ALLOW launches without it, on the human's word, and says so.
     LAUNCH  : otherwise. Exit codes: 0 LAUNCH, 4 PROBE, 1 REFUSE.
     Calibration: the Kingston's daily fractions (0/15/23/34/30/21/43 over 08-25..31) would have asked for a probe on
     08-29 (34/30, two days) -- the day before its first aborted arm -- and on 08-31; the Crucial's ask for one only
     on the 12th evening (51 %) and launch on the 13th (21 %), the day whose arms all banked with flat slopes.

  --arm ARM --since EPOCH   (called by tools/guards/drive_keeper.sh every 60 s while an arm is live)
     Two rules, both about CAPACITY, neither about the level of the wait:
       slope  -- our-tier arms print "ARM wait at N requests: X s/lookup" every 600 requests; drain_check's
                 least-squares slope over the last four marks (after six exist, so the fill phase is excluded) is
                 ABORT at +500 ms per 1,000 requests and WATCH at +250. Calibrated 09-08 on 48 healthy Crucial arms
                 (-508..+93) and the three Kingston collapses (+302..+4,048), tests/test_drain_check.py.
       stall  -- from the keeper's 30-second /proc/diskstats rows: a sample where the device was >= 90 % utilised
                 yet delivered under the stall bar (350 MB/s, or 35 % of the drive's probe-baseline p25 when one
                 exists) is a stall. In the trailing 10 minutes after a 10-minute warm-up, with at least 8 utilised
                 samples, ABORT when half or more are stalls, WATCH at a fifth. A device that is busy and slow is
                 delivering its capacity, so this cannot be fooled by demand (memory: throughput is demand, not
                 capacity -- unless the device is saturated). Calibration: every utilised sar sample of the healthy
                 Crucial days delivered >= 1,180 MB/s; the purchase case's collapse sat at 220-340 MB/s.
     NOT a rule: the await level. On the banked-healthy days 09-11/12/13 the tier's 10-minute await reached 1.1-1.9 s
     under LMCache's store-all arms -- a 1,600-deep queue makes await a queueing number, not a health number -- so any
     await bar that catches a collapse also voids healthy arms. It is recorded for the log and judged by nothing.
     On ABORT the keeper ends the client BY PID, writes logs/ARM_ALERT, logs/DRIVE_HOLD, logs/.effect_fail_<arm>
     (the runners' no-retry marker) and logs/.substrate_void_<arm>: VOID (substrate), never FAIL. Exit 0 OK/WATCH, 2 ABORT.

  --probe-verdict CSV --serial S   (called by tools/drive/drive_probe.sh)
     tier_replay.analyze on the probe's csv. The FIRST probe for a serial becomes its baseline (the Crucial never had a
     day-0 number; the Kingston taught us that without one there is no slope to read). Later probes pass iff p25 mixed
     throughput >= 60 % of the baseline's and the slow-window share <= max(10 %, 2x the baseline's). On the Kingston
     the collapse read p25 1.22 vs a healthy 3.15 GB/s (39 %): a fail.

DEVICE NAMES ARE NOT IDENTITY. sar labels a device by TODAY's name table, and the kernel swaps nvme0/nvme1 between
boots (09-08 and again 09-14). So the tier's history is read from whichever name was BUSY that day (a root disk is never
busy at 1 GB/s for eighty samples), and the live device is resolved by serial through tools/drive/tier_ident.sh.
"""
from __future__ import annotations

import argparse
import glob
import os
import shutil
import statistics as st
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "tools"))
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path (12-04)

BUSY_MBPS = 300.0            # a sample is "busy" above this (drive_health's definition)
PROBE_LATEST_PCT = 40.0      # latest busy day's slow-sample fraction at/above -> probe
PROBE_TWO_DAY_PCT = 30.0     # last two busy days both at/above -> probe
UTIL_BUSY = 0.90             # a sample is "utilised" when the device was busy this share of the interval
STALL_MBPS = 350.0           # utilised yet below this = a stall (no baseline); see the calibration above
STALL_OF_BASELINE = 0.35     # with a probe baseline: stall bar = this share of the baseline p25
ABORT_STALL_SHARE = 0.50
WATCH_STALL_SHARE = 0.20
WINDOW_S = 600
WARMUP_S = 600
MIN_UTILISED = 8             # utilised samples a window needs before the stall rule speaks (30-s sampling: 8 of 20)
PROBE_P25_FLOOR = 0.60       # probe passes iff p25 >= this share of the baseline's p25 ...
PROBE_STALL_CEIL = 0.10      # ... and slow-window share <= max(this, 2x baseline)
PROBE_MAX_AGE_S = 12 * 3600
SPARE_MARGIN = 5             # available_spare within this many points of its threshold -> REFUSE

HOLD = os.path.join("logs", "DRIVE_HOLD")
ALLOW = os.path.join("logs", "DRIVE_ALLOW")
AWAIT_CSV = os.path.join("logs", "tier_await.csv")
PROBE_DIR = os.path.join("logs", "drive_probe")
CSV_HEADER = "t,dev,rd_ios,wr_ios,rd_sec,wr_sec,rd_ticks,wr_ticks,io_ticks"


# ----------------------------------------------------------------------------------------------- the launch verdict
def day_date(day, today=None):
    """The calendar date a sar day label names. sar keeps ONE file per day-of-month (sa01..sa31), so a 'DD' label is the
    most recent such day not after `today`: on 10-08, '30' is 09-30 and '09' is 09-09. A 'MM-DD' label (drive_health's
    Kingston record) is that day of the current year, or of last year when it lies ahead. None for a label that is no day.
    Added 10-08: the string order put 'sa30' (09-30: 10 busy samples, 90 % slow) AFTER '07' and '08', so T146's and T147's
    gates each read the stale day as the latest busy day and ran a needless 0.7 TB probe on a drive at 86 % of its endurance."""
    import datetime as dt
    today = today or dt.date.today()
    p = str(day).split("-")
    try:
        if len(p) == 2:
            m, d = int(p[0]), int(p[1])
            cand = dt.date(today.year, m, d)
            return cand if cand <= today else dt.date(today.year - 1, m, d)
        d = int(p[0])
        y, m = today.year, today.month
        for _ in range(13):
            try:
                cand = dt.date(y, m, d)
                if cand <= today:
                    return cand
            except ValueError:
                pass                       # no such day in this month (a 31st in September): look one month back
            m -= 1
            if m == 0:
                m, y = 12, y - 1
    except (ValueError, TypeError):
        pass
    return None


def nvme_names():
    """Every NVMe namespace the kernel knows now, and the two names the older records use."""
    return sorted({"nvme0n1", "nvme1n1"} | {os.path.basename(p) for p in glob.glob("/sys/block/nvme*n1")})


def tier_days(days=3, names=None, today=None, dev=None, since=None):
    """[(day, busy_n, slow_pct, mean_mbps)] for the last `days` busy days of THE TIER, whichever kernel name it wore,
    in DATE order (day_date), so the last row is the latest busy day and not the largest day number.
    12-16: `since` (an epoch) leaves out everything from before the tier moved to the drive it is on now, and `dev`, its name now,
    is believed first -- another drive's samples count for a day only when that name has none (the drive wore another name then)."""
    names = list(names or nvme_names())
    if dev in names:
        names = [dev] + [n for n in names if n != dev]
    kw = {"since": since} if since else {}
    try:
        import drive_health as dh
    except Exception:
        return []
    import datetime as dt
    per, own = {}, set()
    for name in names:
        try:
            for day, (n, pct, mb) in dh.slow_fraction(name, 60, **kw).items():
                if n and (day not in per or (n > per[day][0] and day not in own)):
                    per[day] = (n, pct, mb)
                    if name == dev:
                        own.add(day)
        except Exception:
            continue
    rows = [(d, n, pct, mb) for d, (n, pct, mb) in
            sorted(per.items(), key=lambda kv: (day_date(kv[0], today) or dt.date.min, str(kv[0])))]
    return rows[-days:]


def launch_verdict(fractions, smart, drain, hold=False, allow=False, probe=None):
    """(verdict, reasons). fractions: tier_days() rows; smart: drain_check.smart() dict; drain: the first line of
    tools/drive/drain_check.py ('drain: OK | ...'); probe: None, or (passed, detail) from a probe younger than 12 h."""
    reasons = []
    if hold:
        return "REFUSE", [f"{HOLD} present -- a human must look, then remove it"]
    refuse = []
    if smart:
        cw = smart.get("critical_warning", 0) or 0
        me = smart.get("media_errors", 0) or 0
        sp = smart.get("available_spare")
        th = smart.get("available_spare_threshold", 5) or 5
        used = smart.get("percentage_used")
        reasons.append(f"SMART: used {used}% spare {sp}% (threshold {th}%) media_errors {me} critical_warning {cw}")
        if cw > 0 or me > 0:
            refuse.append(f"SMART counter moved: critical_warning={cw} media_errors={me}")
        if sp is not None and sp < th + SPARE_MARGIN:
            refuse.append(f"available_spare {sp}% within {SPARE_MARGIN} points of its threshold {th}%")
    else:
        reasons.append("SMART: unreadable -- no verdict from the counters")
    need_probe = []
    if drain:
        reasons.append(drain.strip())
        head = drain.split("|")[0].strip().lower()
        if "suspected" in head:
            refuse.append("drain_check SUSPECTED (an arm's wait climbed past the suspect bar)")
        elif "watch" in head:
            need_probe.append("drain_check WATCH")
    if fractions:
        reasons.append("slow-sample fraction by busy day: " + ", ".join(f"{d} {pct:.0f}% ({n} busy, {mb:.0f} MB/s)" for d, n, pct, mb in fractions))
        latest = fractions[-1]
        prev = fractions[-2] if len(fractions) >= 2 else None
        if latest[2] >= PROBE_LATEST_PCT:
            need_probe.append(f"latest busy day {latest[0]} at {latest[2]:.0f}% >= {PROBE_LATEST_PCT:.0f}%")
        elif prev is not None and latest[2] >= PROBE_TWO_DAY_PCT and prev[2] >= PROBE_TWO_DAY_PCT:
            need_probe.append(f"two busy days {prev[0]}/{latest[0]} at {prev[2]:.0f}%/{latest[2]:.0f}% >= {PROBE_TWO_DAY_PCT:.0f}%")
    else:
        reasons.append("slow-sample fraction: no sar history (sysstat absent or no busy day)")
    if refuse:
        return "REFUSE", reasons + ["REFUSE: " + r for r in refuse]
    if need_probe:
        why = "; ".join(need_probe)
        if probe is not None:
            ok, detail = probe
            if ok:
                return "LAUNCH", reasons + [f"probe required ({why}) and PASSED: {detail}"]
            return "REFUSE", reasons + [f"REFUSE: probe required ({why}) and FAILED: {detail}"]
        if allow:
            return "LAUNCH", reasons + [f"WARN: probe required ({why}) but {ALLOW} present -- launching on the human's word"]
        return "PROBE", reasons + [f"PROBE required: {why}"]
    return "LAUNCH", reasons


def _tier_identity(tier_dir):
    out = {}
    try:
        r = subprocess.run(["bash", os.path.join(REPO, "tools", "drive", "tier_ident.sh"), tier_dir],
                           cwd=REPO, capture_output=True, text=True, timeout=30)
        for line in r.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip("'")
    except Exception:
        pass
    return out


def _drain_line():
    try:
        r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "drive", "drain_check.py")],
                           cwd=REPO, capture_output=True, text=True, timeout=180)
        for line in r.stdout.splitlines():
            if line.startswith("drain:"):
                return line
    except Exception:
        pass
    return ""


def last_probe(serial, now=None):
    """(passed, detail) from logs/drive_probe/last_<serial> if younger than PROBE_MAX_AGE_S, else None."""
    now = time.time() if now is None else now
    p = os.path.join(REPO, PROBE_DIR, f"last_{serial}")
    try:
        with open(p) as fh:
            t, ok, detail = fh.read().strip().split("\t", 2)
        if now - float(t) <= PROBE_MAX_AGE_S:
            return ok == "PASS", detail
    except (OSError, ValueError):
        pass
    return None


def baseline_p25_mbps(serial):
    """The drive's probe-baseline p25 in MB/s, or None when no probe has run on it."""
    p = os.path.join(REPO, PROBE_DIR, f"baseline_{serial}.csv")
    if not os.path.exists(p):
        return None
    try:
        import tier_replay as tr
        r = tr.analyze(p)
        return 1000.0 * r["p25_gbps"] if r.get("n") else None
    except Exception:
        return None


def tier_since(tier_dir):
    """The epoch at which the tier moved to the drive under tier_dir (data/arm_substrate.json), or None."""
    try:
        import drive_ident as di
        return di.tier_now(tier_dir)["since"]
    except Exception:
        return None


def run_launch(args):
    ident = _tier_identity(args.tier_dir)
    dev = ident.get("TIER_DEVICE", "")
    serial = ident.get("TIER_SERIAL", "unknown")
    print(f"drive gate: tier {args.tier_dir} on {dev or '?'} ({ident.get('TIER_DRIVE') or 'UNREGISTERED'}, serial {serial})")
    smart = {}
    if dev:
        try:
            import drain_check as dc
            smart = dc.smart(dev)
        except Exception:
            smart = {}
    since = tier_since(args.tier_dir)
    if since:
        print(f"  history: from {time.strftime('%m-%d %H:%M', time.localtime(since))}, when the tier moved to this drive")
    verdict, reasons = launch_verdict(
        tier_days(args.days, dev=os.path.basename(dev) or None, since=since), smart, _drain_line(),
        hold=os.path.exists(os.path.join(REPO, HOLD)), allow=os.path.exists(os.path.join(REPO, ALLOW)),
        probe=last_probe(serial))
    for r in reasons:
        print("  " + r)
    print(f"drive gate: {verdict}")
    return {"LAUNCH": 0, "PROBE": 4}.get(verdict, 1)


# ----------------------------------------------------------------------------------------------- the in-arm verdict
def read_diskstats(dev, path="/proc/diskstats"):
    """/proc/diskstats: name, rd_ios, rd_merges, rd_sectors, rd_ticks, wr_ios, wr_merges, wr_sectors, wr_ticks,
    in_flight, io_ticks, time_in_queue (ticks in ms)."""
    with open(path) as fh:
        for line in fh:
            p = line.split()
            if len(p) >= 13 and p[2] == dev:
                return {"rd_ios": int(p[3]), "rd_sec": int(p[5]), "rd_ticks": int(p[6]),
                        "wr_ios": int(p[7]), "wr_sec": int(p[9]), "wr_ticks": int(p[10]), "io_ticks": int(p[12])}
    return None


def await_series(rows, split=False):
    """rows: (t, rd_ios, wr_ios, rd_sec, wr_sec, rd_ticks, wr_ticks, io_ticks) in time order ->
    [(t, mbps, await_ms, util)] per interval. A counter that went backwards (a reboot) ends the interval without a
    sample. split (12-28): each sample also carries (read MB/s, write MB/s), for stall_verdict's reads_only."""
    out = []
    prev = None
    for r in rows:
        if prev is not None:
            dt = r[0] - prev[0]
            d = [r[i] - prev[i] for i in range(1, 8)]
            if dt > 0 and all(x >= 0 for x in d):
                ios = d[0] + d[1]
                mbps = (d[2] + d[3]) * 512.0 / dt / 1e6
                aw = (d[4] + d[5]) / ios if ios > 0 else 0.0
                util = min(1.0, d[6] / (dt * 1000.0))
                out.append((r[0], mbps, aw, util) + ((d[2] * 512.0 / dt / 1e6, d[3] * 512.0 / dt / 1e6) if split else ()))
        prev = r
    return out


def load_await_csv(path, dev=None, tail=4000):
    rows = []
    try:
        with open(path) as fh:
            lines = fh.readlines()[-tail:]
    except OSError:
        return rows
    for line in lines:
        p = line.strip().split(",")
        if len(p) < 9 or not p[0].isdigit():
            continue
        if dev and p[1] != dev:
            continue
        try:
            rows.append((int(p[0]),) + tuple(int(x) for x in p[2:9]))
        except ValueError:
            continue
    rows.sort()
    return rows


def slope_verdict(marks):
    """(verdict, detail) from an arm's wait marks [(requests, wait_s)] by drain_check's calibrated bars; ('OK', ...)
    while fewer than six marks exist (the tail would be the fill phase)."""
    import drain_check as dc
    if not marks:
        return "OK", "no wait marks (an LMCache arm, or none printed yet)"
    s = dc.slope_ms_per_1k(sorted(marks), min_total=dc.MIN_TOTAL_MARKS)
    if s is None:
        return "OK", f"{len(marks)} wait marks (< {dc.MIN_TOTAL_MARKS}): the tail would still be the fill phase"
    detail = f"wait slope {s:+.0f} ms/1k over the last {dc.TAIL_MARKS} of {len(marks)} marks (watch {dc.WATCH_SLOPE:.0f}, suspect {dc.SUSPECT_SLOPE:.0f})"
    if s >= dc.SUSPECT_SLOPE:
        return "ABORT", detail
    if s >= dc.WATCH_SLOPE:
        return "WATCH", detail
    return "OK", detail


def stall_verdict(series, now, t_start, stall_mbps=STALL_MBPS, window_s=WINDOW_S, warmup_s=WARMUP_S, reads_only=False):
    """(verdict, detail) from [(t, mbps, await, util)]: the share of UTILISED samples in the trailing window that
    delivered under the stall bar. reads_only (12-28, the user's word; the trace runs, whose own stores of new prefixes
    keep the device utilised at a few hundred MB/s in every arm alike): the series is await_series(rows, split=True) and
    a utilised sample is judged only if it moved at least as many bytes by reads as by writes; the others are counted in
    the detail and not judged. A read stall under a larger write stream is then not seen by this rule."""
    floor = t_start + warmup_s
    win = [s for s in series if now - window_s <= s[0] <= now and s[0] >= floor and s[3] >= UTIL_BUSY]
    note = ""
    if reads_only:
        kept = [s for s in win if s[4] >= s[5]]
        note = f"; reads only: {len(win) - len(kept)} utilised sample(s) moving mostly writes not judged"
        win = kept
    win = [(s[1], s[2]) for s in win]
    if len(win) < MIN_UTILISED:
        return "OK", f"{len(win)} utilised samples in the trailing window (< {MIN_UTILISED}); the stall rule has nothing to judge" + note
    stalls = sum(1 for mb, _ in win if mb < stall_mbps)
    share = stalls / len(win)
    med_mb = st.median(mb for mb, _ in win)
    med_aw = st.median(aw for _, aw in win)
    detail = (f"{stalls} of {len(win)} utilised samples under {stall_mbps:.0f} MB/s ({share:.0%}); utilised median "
              f"{med_mb:.0f} MB/s, await {med_aw:.0f} ms (recorded, not judged)") + note
    if share >= ABORT_STALL_SHARE:
        return "ABORT", detail + f" -- >= {ABORT_STALL_SHARE:.0%}: the device is saturated and delivering stalls"
    if share >= WATCH_STALL_SHARE:
        return "WATCH", detail
    return "OK", detail


READS_ONLY_MARK = ".stall_reads_only_{arm}"   # logs/<this>: written by a runner at the arm's start (12-28: the trace runs)


def arm_verdict(series, now, t_start, marks=None, stall_mbps=STALL_MBPS, reads_only=False):
    """The in-arm verdict: the worse of the slope rule (our-tier marks) and the stall rule (any arm)."""
    rank = {"OK": 0, "WATCH": 1, "ABORT": 2}
    sv, sd = slope_verdict(marks or [])
    tv, td = stall_verdict(series, now, t_start, stall_mbps, reads_only=reads_only)
    v = sv if rank[sv] >= rank[tv] else tv
    return v, f"slope: {sd} | stall: {td}"


def arm_marks(arm, logs_dir=None):
    """The live arm's wait marks from the chain logs, via drain_check's parser."""
    import drain_check as dc
    paths = glob.glob(os.path.join(logs_dir or os.path.join(REPO, "logs"), "*_chain.log"))
    out, _ = dc.marks(paths)
    return out.get(arm, [])


def run_arm(args):
    ident = _tier_identity(args.tier_dir)
    dev = os.path.basename(ident.get("TIER_DEVICE", "")) or None
    serial = ident.get("TIER_SERIAL", "unknown")
    rows = load_await_csv(os.path.join(REPO, args.csv), dev)
    now = args.now if args.now else time.time()
    base = baseline_p25_mbps(serial)
    bar = STALL_OF_BASELINE * base if base else STALL_MBPS
    ro = os.path.exists(os.path.join(REPO, "logs", READS_ONLY_MARK.format(arm=args.arm)))   # the runner's mark, by arm
    verdict, detail = arm_verdict(await_series(rows, split=ro), now, args.since, arm_marks(args.arm), bar, reads_only=ro)
    print(f"{verdict} {args.arm}: {detail}")
    return 2 if verdict == "ABORT" else 0


def run_sample(args):
    d = read_diskstats(args.dev)
    if d is None:
        print(f"no {args.dev} in /proc/diskstats"); return 1
    path = os.path.join(REPO, args.csv)
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a") as fh:
        if new:
            fh.write(CSV_HEADER + "\n")
        fh.write(f"{int(time.time())},{args.dev},{d['rd_ios']},{d['wr_ios']},{d['rd_sec']},{d['wr_sec']},{d['rd_ticks']},{d['wr_ticks']},{d['io_ticks']}\n")
    return 0


# ----------------------------------------------------------------------------------------------- the probe verdict
def probe_verdict(csv_path, baseline_path):
    """(passed, detail, became_baseline). tier_replay.analyze on both; the first probe for a drive IS its baseline."""
    import tier_replay as tr
    r = tr.analyze(csv_path)
    if not r or not r.get("n"):
        return False, "probe csv has no steady windows", False
    if not os.path.exists(baseline_path):
        return True, (f"BASELINE recorded: p25 {r['p25_gbps']:.2f} GB/s, mean {r['mean_gbps']:.2f}, "
                      f"slow share {100 * r['slow_share']:.0f}% over {r['n']} windows"), True
    b = tr.analyze(baseline_path)
    p25_ok = r["p25_gbps"] >= PROBE_P25_FLOOR * b["p25_gbps"]
    stall_ok = r["slow_share"] <= max(PROBE_STALL_CEIL, 2.0 * b["slow_share"])
    detail = (f"p25 {r['p25_gbps']:.2f} vs baseline {b['p25_gbps']:.2f} GB/s (floor {PROBE_P25_FLOOR:.0%}); "
              f"slow share {100 * r['slow_share']:.0f}% vs baseline {100 * b['slow_share']:.0f}% "
              f"(ceiling {100 * max(PROBE_STALL_CEIL, 2.0 * b['slow_share']):.0f}%); {r['n']} windows")
    return p25_ok and stall_ok, detail, False


def run_probe_verdict(args):
    os.makedirs(os.path.join(REPO, PROBE_DIR), exist_ok=True)
    base = os.path.join(REPO, PROBE_DIR, f"baseline_{args.serial}.csv")
    ok, detail, became = probe_verdict(args.probe_verdict, base)
    if became:
        shutil.copy(args.probe_verdict, base)
    with open(os.path.join(REPO, PROBE_DIR, f"last_{args.serial}"), "w") as fh:
        fh.write(f"{time.time():.0f}\t{'PASS' if ok else 'FAIL'}\t{detail}\n")
    print(f"drive probe {args.serial}: {'PASS' if ok else 'FAIL'} -- {detail}")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--launch", action="store_true")
    ap.add_argument("--arm")
    ap.add_argument("--since", type=float, help="epoch at which the arm's client started (the warm-up counts from here)")
    ap.add_argument("--now", type=float, default=0.0)
    ap.add_argument("--sample", dest="dev", help="append one /proc/diskstats row for DEV to --csv")
    ap.add_argument("--probe-verdict", help="a tier_replay csv to judge against the drive's baseline")
    ap.add_argument("--serial", default="unknown")
    ap.add_argument("--tier-dir", default="/mnt/tier/ssd_tier")
    ap.add_argument("--csv", default=AWAIT_CSV)
    ap.add_argument("--days", type=int, default=3)
    a = ap.parse_args(argv)
    if a.launch:
        return run_launch(a)
    if a.arm:
        if a.since is None:
            ap.error("--arm needs --since EPOCH")
        return run_arm(a)
    if a.dev:
        return run_sample(a)
    if a.probe_verdict:
        return run_probe_verdict(a)
    ap.print_help()
    return 3


if __name__ == "__main__":
    sys.exit(main())
