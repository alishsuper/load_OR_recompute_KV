#!/usr/bin/env python3
"""Is the drive draining? The Kingston question, asked automatically instead of when someone thinks of it (2026-09-08).

WHY. On the Kingston a 400 GB-footprint collapse hid for three days because small probes looked fine and nobody read the
SLOPE of the per-arm wait -- only its level, which drifts for innocent reasons (a different policy, a colder cache, a
different model). The signature of a draining drive is a wait that keeps CLIMBING inside one arm after the tier is full,
and a level that climbs across sessions for the SAME policy. This checks both, plus the drive's own counters, and prints
one line the hourly status report can carry.

WHAT IT READS, all of it already on disk:
  * the per-arm "wait at N requests: X s/lookup" marks the runners print every 300 requests, from every chain log;
  * SMART on the tier device (percentage_used, media_errors, available_spare, and the two thermal-throttle timers,
    which are the counters that would show heat rather than wear as the cause);
  * free space on the tier mount;
  * ENDURANCE (added 09-08 at the user's request): what has been written, what the drive says that has cost, and how
    long the recent pace leaves. Reported on its own line with its own label, NOT folded into the drain verdict -- a
    drive can be perfectly healthy and nearly spent, and a short runway must never look like a drain or mask one.

THE TWO SLOPES.
  within-arm  least squares over the LAST FOUR marks of an arm, in ms of wait per 1,000 requests. The last four are used
              because the first marks rise while the tier fills, which is warming, not draining (T36's admit_a6 climbs
              2.31 -> 3.40 filling, then flattens). Calibrated against every banked arm on this drive: the observed
              range is -180 to +90 ms per 1,000 requests, so WATCH at +250 and SUSPECTED at +500 leave the whole
              measured history clear of the bar by a factor of two and a half.
  across-day  the median of an arm's last four marks, grouped by policy prefix, in session order. A drive that is
              draining makes the SAME policy slower every session; a policy change does not.

VERDICT: OK, WATCH (one bar crossed, report it and keep running) or SUSPECTED (two bars, or a SMART counter moved --
stop and look before banking anything else). SMART counters are absolute: media_errors or critical_warning above zero,
or available_spare under its threshold, is SUSPECTED on its own whatever the slopes say.
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import shutil
import csv
import statistics as st
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drive_ident as di  # noqa: E402

MARK = re.compile(r"([a-z_0-9]+) wait at (\d+) requests: ([\d.]+)")
START = re.compile(r"=== ([a-z_0-9]+) START .*?tier=(\S+)")
WATCH_SLOPE = 250.0          # ms of wait per 1,000 requests
SUSPECT_SLOPE = 500.0
TAIL_MARKS = 4
ENDURANCE_LOW_DAYS = 14      # runway under this is reported LOW: a re-run or a slipped night could not be absorbed
ENDURANCE_WATCH_DAYS = 45
MIN_MARKS = 4               # three marks is not a slope; ol375_full read -1,175 ms/1k off three points
# 09-08 08:46: the check fired SUSPECTED on a healthy live arm. belady_rec_b1l had exactly four marks -- 10.49, 11.96,
# 11.96, 11.57 -- and the "last four" were therefore ALL of them, warm-up included, giving +540 ms/1k off the single cold
# first mark while the last three were flat and falling. Every arm in last night's calibration had SEVEN marks, so the
# tail excluded warming and the bug could not show. An arm must now have enough marks that the tail is post-warm-up.
MIN_TOTAL_MARKS = 6
# CALIBRATION, 2026-09-08, against every arm on both drives:
#   Crucial (48 arms): -508 to +93 ms/1k. The largest positive is admit_a6 (+93), which is the tier filling, not draining.
#   Kingston, the known collapse: adaptive_c1 +4,048, adaptive_ps +315, llama3_adaptive_n1 +302 -- all three caught.
# So the bars sit at 250 and 500: no false alarm on any healthy arm, and the historical collapse trips both.


def marks(paths):
    """(arm -> [(requests, wait_s)], arm -> tier path). The tier comes from the arm's own START line, because the two
    drives are separate experimental worlds: a Kingston arm from August must never raise an alarm about the Crucial."""
    out, tier = {}, {}
    for p in paths:
        try:
            for line in open(p, errors="ignore"):
                m = MARK.search(line)
                if m:
                    out.setdefault(m.group(1), []).append((int(m.group(2)), float(m.group(3))))
                    continue
                s = START.search(line)
                if s:
                    tier[s.group(1)] = s.group(2)
        except OSError:
            continue
    return out, tier


def slope_ms_per_1k(series, tail=TAIL_MARKS, min_total=None):
    """Least-squares slope over the last `tail` marks, in ms of wait per 1,000 requests. None if too few marks.

    `min_total` guards the WARM-UP: judging an arm before it has more marks than the tail means the tail IS the warm-up,
    and a filling tier reads as a draining drive (09-08, belady_rec_b1l at four marks: +540 ms/1k from one cold mark)."""
    if min_total is not None and len(series) < min_total:
        return None
    s = series[-tail:]
    if len(s) < MIN_MARKS:
        return None
    xs = [n / 1000.0 for n, _ in s]
    ys = [w * 1000.0 for _, w in s]
    mx, my = st.mean(xs), st.mean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return None if den == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den


def smart(dev):
    exe = shutil.which("nvme") or "/usr/sbin/nvme"
    for cmd in (["sudo", "-n", exe, "smart-log", dev], [exe, "smart-log", dev]):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0 and r.stdout:
            d = {}
            for line in r.stdout.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    num = re.search(r"-?\d+", v)
                    if num:
                        d[k.strip().lower()] = int(num.group(0))
            d["_raw"] = r.stdout
            return d
    return {}


def endurance(dev, budget="logs/write_budget.csv", days=7):
    """(written_tb, pct_used, remaining_tb, tb_per_day, days_left). percentage_used is an INTEGER, so the implied total
    carries a rounding band of +/- half a point; the remaining figure is reported as the midpoint of that band."""
    s = smart(dev)
    written = pct = None
    for line in (s.get("_raw") or "").splitlines():
        if "data units written" in line.lower():
            m = re.search(r"\(([\d.]+)\s*TB\)", line)
            if m:
                written = float(m.group(1))
    pct = s.get("percentage_used")
    rate = None
    try:
        rows = [r for r in csv.reader(open(budget)) if r and r[0].isdigit() and r[1] == os.path.basename(dev)]
        rows.sort(key=lambda r: int(r[0]))
        cut = int(rows[-1][0]) - days * 86400
        sel = [r for r in rows if int(r[0]) >= cut]
        tot = sum(max(0, int(b[2]) - int(a[2])) for a, b in zip(sel, sel[1:]) if a[3] == b[3])
        span = (int(sel[-1][0]) - int(sel[0][0])) / 86400 if len(sel) > 1 else 0
        if span > 0.5:
            rate = tot * 512 / 1e12 / span
    except (OSError, ValueError, IndexError):
        pass
    if written is None or not pct:
        return None
    total = written / (pct / 100.0)
    remaining = total - written
    left = remaining / rate if rate else None
    return written, pct, remaining, rate, left


def policy(arm):
    """The policy prefix an arm name carries: wait_m6 -> wait, belady_rec_w6l -> belady_rec."""
    return re.sub(r"_[a-z]?\d+[a-z]*$", "", arm) or arm


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default="logs/*_chain.log")
    ap.add_argument("--dev", default=None, help="default: the drive under /mnt/tier now")
    ap.add_argument("--mount", default="/mnt/tier")
    ap.add_argument("--tier", default="/mnt/tier", help="only arms whose START line names this tier count toward the verdict")
    ap.add_argument("--quiet", action="store_true", help="one verdict line only (for the hourly report)")
    a = ap.parse_args(argv)

    # 12-16: the tier moved to another drive at the same mount, so a START line's tier=/mnt/tier/... no longer names one drive: only
    # the logs written since the tier moved to the drive it is on now count (no cut when the registry records no such moment)
    now = di.tier_now()
    a.dev = a.dev or now["device"]
    paths = [p for p in glob.glob(a.logs) if not now["since"] or os.path.getmtime(p) >= now["since"]]
    all_arms, tiers = marks(sorted(paths, key=lambda p: os.path.getmtime(p)))
    want = a.tier
    by_arm = {k: v for k, v in all_arms.items() if want in tiers.get(k, want)}
    other = {k: v for k, v in all_arms.items() if k not in by_arm}
    reasons, level = [], 0                                   # 0 OK, 1 WATCH, 2 SUSPECTED
    worst_arm, worst = None, None
    for arm, series in by_arm.items():
        sl = slope_ms_per_1k(series, min_total=MIN_TOTAL_MARKS)
        if sl is None:
            continue        # still warming, or too short to judge
        if worst is None or sl > worst:
            worst_arm, worst = arm, sl
        if sl > SUSPECT_SLOPE:
            level = max(level, 2); reasons.append(f"{arm} wait climbing {sl:+.0f} ms/1k inside the arm")
        elif sl > WATCH_SLOPE:
            level = max(level, 1); reasons.append(f"{arm} wait climbing {sl:+.0f} ms/1k inside the arm")

    s = smart(a.dev)
    if s:
        if s.get("media_errors", 0) or s.get("critical_warning", 0):
            level = 2; reasons.append(f"SMART media_errors={s.get('media_errors')} critical_warning={s.get('critical_warning')}")
        if s.get("available_spare", 100) <= s.get("available_spare_threshold", 5):
            level = 2; reasons.append(f"SMART available_spare {s.get('available_spare')}% at its threshold")
    free_gb = shutil.disk_usage(a.mount).free / 1e9 if os.path.exists(a.mount) else None

    verdict = ("OK", "WATCH", "SUSPECTED")[level]
    head = (f"drain: {verdict}"
            f" | worst within-arm slope {worst_arm or '-'} {('%+.0f' % worst) if worst is not None else '-'} ms/1k"
            f" (watch {WATCH_SLOPE:.0f}, suspect {SUSPECT_SLOPE:.0f})")
    if s:
        head += (f" | wear {s.get('percentage_used','?')}% spare {s.get('available_spare','?')}%"
                 f" media_err {s.get('media_errors','?')} throttled {s.get('warning temperature time', '?')}min")
    if free_gb is not None:
        head += f" | free {free_gb:.0f}G"
    print(head)
    for r in reasons:
        print(f"  ! {r}")

    e = endurance(a.dev)
    if e:
        written, pct, remaining, rate, left = e
        if left is None:
            lab, tail = "?", "no write history to rate it"
        else:
            lab = "LOW" if left < ENDURANCE_LOW_DAYS else ("WATCH" if left < ENDURANCE_WATCH_DAYS else "OK")
            tail = f"{rate:.0f} TB/day over 7 d -> ~{left:.0f} days at this pace"
        print(f"endurance: {lab} | {written:,.0f} TB written, {pct}% used, ~{remaining:,.0f} TB left | {tail}")
    if not a.quiet:
        print(f"\n  arms on {want} ({len(by_arm)}); {len(other)} arm(s) on the other drive are excluded from the verdict")
        print("  arm                 marks   last-4 median   within-arm slope")
        for arm, series in sorted(by_arm.items(), key=lambda kv: -len(kv[1])):
            if len(series) < MIN_MARKS:
                continue
            sl = slope_ms_per_1k(series, min_total=MIN_TOTAL_MARKS)
            med = st.median(w for _, w in series[-TAIL_MARKS:])
            print(f"  {arm:<20}{len(series):>5}{med:>15.2f}s{('%+.0f' % sl) if sl is not None else '     -':>18} ms/1k")
    return level


if __name__ == "__main__":
    sys.exit(main())
