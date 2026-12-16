#!/usr/bin/env python3
"""Is the tier drive declining, and how fast? — the question the Kingston answered too late.

The Kingston gave two warnings before it aborted an arm, and we read neither at the time:

  1. THE SLOW-SAMPLE FRACTION climbed for five days. Busy `sar -d` samples with await > 200 ms went
     0% (08-25) -> 15% -> 23% -> 34% (08-28) while every SMART counter stayed clean. T19 even
     reported the bimodality on 08-28 and it was read as a property of the drive, not a trend.
  2. THE ARM'S SLOPE inverted. Healthy arms peak early and settle (11.84 12.65 12.47 11.80 11.97
     11.72 11.40); degraded ones climb and never turn over (3.38 7.97 11.49 12.58 13.11).

Both are computable from data we already keep, so this tool tracks the Crucial from day one against
the Kingston's known decline curve. Usage:

    drive_health.py [--dev NAME] [--days 9]       (default: the tier's drive now, its history from the day it became the tier)
"""
import argparse
import datetime
import glob
import json
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "tools", "drive"))
import drive_ident as di  # noqa: E402

# The Kingston's decline, measured 09-01 from /var/log/sysstat/sa24..sa01. The reference curve.
KINGSTON = {"08-24": 48, "08-25": 0, "08-26": 15, "08-27": 23,
            "08-28": 34, "08-29": 30, "08-30": 21, "08-31": 43, "09-01": 17}


def _file_date(text):
    """The date in sar's first line (S_TIME_FORMAT=ISO: '... 2026-12-16 ...'), or None."""
    m = re.search(r"\b(\d{4}-\d\d-\d\d)\b", text.split("\n", 1)[0])
    return datetime.date.fromisoformat(m.group(1)) if m else None


def slow_fraction(dev, days, since=None):
    """Per-day % of BUSY samples (read+write > 300 MB/s) whose await exceeds 200 ms. `since` (an epoch): nothing from before it --
    a kernel name may have been another drive's then (12-16: until 13:01 the tier was the Crucial P5 Plus)."""
    out = {}
    cut = datetime.datetime.fromtimestamp(since) if since else None
    for f in sorted(glob.glob("/var/log/sysstat/sa[0-9][0-9]")):
        day = f[-2:]

        def sar(*extra):
            return subprocess.run(["sar", "-d", "-p", *extra, "-f", f], capture_output=True, text=True, timeout=60,
                                  env={**os.environ, "LC_ALL": "C", "S_TIME_FORMAT": "ISO"})
        try:
            r = sar()
            if cut is not None:
                at = _file_date(r.stdout)
                if at is None or at < cut.date():
                    continue
                if at == cut.date():
                    r = sar("-s", cut.strftime("%H:%M:%S"))
        except Exception:
            continue
        n = slow = mb = 0
        for line in r.stdout.splitlines():
            p = line.split()
            if len(p) < 10 or p[9] != dev:
                continue
            try:
                # sar -d -p columns (sysstat 12): time tps rkB/s wkB/s dkB/s areq-sz aqu-sz await %util DEV.
                # 09-14 (T105): this read p[3]/p[4] = wkB/s + dkB/s, so "busy" was WRITE throughput only and every
                # read-heavy sample was invisible. rkB/s is p[2].
                rk, wk, await_ms = float(p[2]), float(p[3]), float(p[7])
            except ValueError:
                continue
            if (rk + wk) / 1024 > 300:
                n += 1
                mb += (rk + wk) / 1024
                if await_ms > 200:
                    slow += 1
        if n:
            out[day] = (n, 100.0 * slow / n, mb / n)
    return dict(list(out.items())[-days:])


# what a bare kernel name meant on the arms that carry nothing else (all of them before 09-09); also how a caller may still name them
_OLD_NAMES = {"nvme1n1": "crucial", "nvme0n1": "kingston"}


def arm_drive(arm, results_dir=None, registry=None):
    """Which registered drive an arm's banked result belongs to ('crucial'), or None if unbanked.

    Mirrors tools/run/arm_banked.sh exactly: the provenance stamp wins; an unstamped banked arm falls
    back to data/arm_substrate.json (listed under 'crucial' -> Crucial, else the registry default,
    Kingston). The START line in the chain log is NOT used: on 2026-09-01/02 it printed
    `tier=data/ssd_tier` for a pair whose data went to the Crucial (TIER_DIR unset in the log
    line only). Unbanked arms (no readable result) return None so a live arm is never hidden.
    """
    results_dir = results_dir or os.path.join(REPO, "results", "prefetch_ceiling")
    registry = registry or os.path.join(REPO, "data", "arm_substrate.json")
    p = os.path.join(results_dir, f"{arm}.json")
    if not os.path.exists(p):                                           # 11-01: the arms before LMCache moved under outdated_code/
        p = os.path.join(REPO, "outdated_code", "results", "prefetch_ceiling", f"{arm}.json")
    try:
        with open(p) as fh:
            summary = json.load(fh)["summary"]
    except (OSError, KeyError, TypeError, ValueError):
        return None
    tier = (summary.get("provenance") or {}).get("tier") or {}
    if tier.get("drive") or tier.get("serial"):
        return tier.get("drive") or di.drive_of_serial(tier["serial"]) or "unregistered"
    if tier.get("device"):
        return "crucial" if "nvme1" in os.path.basename(tier["device"]) else "kingston"
    try:
        with open(registry) as fh:
            reg = json.load(fh)
    except (OSError, ValueError):
        return None
    return "crucial" if arm in reg.get("crucial", []) else reg.get("default", "kingston")


def arm_slopes(drive="crucial", logs_dir=None, results_dir=None, registry=None):
    """Every arm's milestone trajectory ON THIS DRIVE (its registered name), newest last, with a settle/climb verdict.

    Arms stamped on another drive are dropped -- a Kingston-era climb shown under the Crucial's
    header is exactly the cross-drive confusion T32 exists to prevent. Unbanked arms (still
    running, or never stamped) are kept and marked '?' so a live arm is never hidden.
    """
    logs_dir = logs_dir or os.path.join(REPO, "logs")
    drive = _OLD_NAMES.get(drive, drive)
    rows = []
    for log in glob.glob(os.path.join(logs_dir, "*_chain.log")):
        txt = open(log, errors="replace").read()
        for arm in sorted(set(re.findall(r"  (\w+) wait at \d+ requests", txt))):
            have = arm_drive(arm, results_dir, registry)
            if have is not None and have != drive:
                continue
            ms = [(int(a), float(b)) for a, b in
                  re.findall(rf"  {re.escape(arm)} wait at (\d+) requests: ([\d.]+)", txt)]
            if len(ms) < 3:
                continue
            ms.sort()
            w = [v for _, v in ms]
            peak = w.index(max(w))
            climbing = peak >= len(w) - 2 and w[-1] > w[0] * 1.15
            label = arm if have is not None else arm + " ?"
            rows.append((os.path.getmtime(log), label, w,
                         "CLIMBING — the degraded shape" if climbing else "settles"))
    rows.sort()
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", default=None, help="a kernel name; default: the drive under /mnt/tier now")
    ap.add_argument("--days", type=int, default=9)
    a = ap.parse_args()

    tier = di.tier_now()
    a.dev = os.path.basename(a.dev or tier["device"])
    drive = di.drive_of_device(a.dev) or a.dev
    since = tier["since"] if a.dev == os.path.basename(tier["device"]) else None
    print(f"=== SLOW-SAMPLE FRACTION — {a.dev} ({drive}{', since ' + datetime.datetime.fromtimestamp(since).strftime('%m-%d %H:%M') if since else ''}) ===")
    print("busy samples = read+write > 300 MB/s; slow = await > 200 ms\n")
    print(f"{'day':<8}{'busy n':>8}{'mean MB/s':>11}{'slow>200ms':>12}   Kingston at the same date")
    f = slow_fraction(a.dev, a.days, since)
    if not f:
        print("  (no busy samples yet — the drive has not been loaded enough to judge)")
    for day, (n, pct, mb) in f.items():
        k = KINGSTON.get(f"{'09' if day == '01' else '08'}-{day}")
        print(f"{day:<8}{n:>8}{mb:>11.0f}{pct:>11.0f}%   {'' if k is None else f'{k}%'}")
    print("\nREAD THIS AS A TREND, NOT A LEVEL. The Kingston went 0 -> 15 -> 23 -> 34% over four days")
    print("and aborted an arm three days after the climb began.\n")

    print(f"=== ARM TRAJECTORIES on {drive} (the second signal; '?' = unbanked, drive unverified) ===")
    for _, arm, w, verdict in arm_slopes(drive)[-12:]:
        print(f"  {arm:<22}{'  '.join(f'{x:5.2f}' for x in w)}   {verdict}")


if __name__ == "__main__":
    main()
