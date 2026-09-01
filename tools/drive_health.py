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

    drive_health.py [--dev nvme1n1] [--days 9]
"""
import argparse
import glob
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The Kingston's decline, measured 09-01 from /var/log/sysstat/sa24..sa01. The reference curve.
KINGSTON = {"08-24": 48, "08-25": 0, "08-26": 15, "08-27": 23,
            "08-28": 34, "08-29": 30, "08-30": 21, "08-31": 43, "09-01": 17}


def slow_fraction(dev, days):
    """Per-day % of BUSY samples (read+write > 300 MB/s) whose await exceeds 200 ms."""
    out = {}
    for f in sorted(glob.glob("/var/log/sysstat/sa[0-9][0-9]")):
        day = f[-2:]
        try:
            r = subprocess.run(["sar", "-d", "-p", "-f", f], capture_output=True, text=True,
                               timeout=60, env={**os.environ, "LC_ALL": "C"})
        except Exception:
            continue
        n = slow = mb = 0
        for line in r.stdout.splitlines():
            p = line.split()
            if len(p) < 10 or p[9] != dev:
                continue
            try:
                rk, wk, await_ms = float(p[3]), float(p[4]), float(p[7])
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


def arm_slopes(substrate_dev="nvme1n1"):
    """Every arm's milestone trajectory, newest last, with a settle/climb verdict."""
    rows = []
    for log in glob.glob(os.path.join(REPO, "logs", "*_chain.log")):
        txt = open(log, errors="replace").read()
        for arm in sorted(set(re.findall(r"  (\w+) wait at \d+ requests", txt))):
            ms = [(int(a), float(b)) for a, b in
                  re.findall(rf"  {re.escape(arm)} wait at (\d+) requests: ([\d.]+)", txt)]
            if len(ms) < 3:
                continue
            ms.sort()
            w = [v for _, v in ms]
            peak = w.index(max(w))
            climbing = peak >= len(w) - 2 and w[-1] > w[0] * 1.15
            rows.append((os.path.getmtime(log), arm, w,
                         "CLIMBING — the degraded shape" if climbing else "settles"))
    rows.sort()
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", default="nvme1n1")
    ap.add_argument("--days", type=int, default=9)
    a = ap.parse_args()

    name = {"nvme1n1": "Crucial CT1000P5PSSD8", "nvme0n1": "Kingston SFYRD2000G"}.get(a.dev, a.dev)
    print(f"=== SLOW-SAMPLE FRACTION — {a.dev} ({name}) ===")
    print("busy samples = read+write > 300 MB/s; slow = await > 200 ms\n")
    print(f"{'day':<8}{'busy n':>8}{'mean MB/s':>11}{'slow>200ms':>12}   Kingston at the same date")
    f = slow_fraction(a.dev, a.days)
    if not f:
        print("  (no busy samples yet — the drive has not been loaded enough to judge)")
    for day, (n, pct, mb) in f.items():
        k = KINGSTON.get(f"{'09' if day == '01' else '08'}-{day}")
        print(f"{day:<8}{n:>8}{mb:>11.0f}{pct:>11.0f}%   {'' if k is None else f'{k}%'}")
    print("\nREAD THIS AS A TREND, NOT A LEVEL. The Kingston went 0 -> 15 -> 23 -> 34% over four days")
    print("and aborted an arm three days after the climb began.\n")

    print("=== ARM TRAJECTORIES (the second signal) ===")
    for _, arm, w, verdict in arm_slopes()[-12:]:
        print(f"  {arm:<22}{'  '.join(f'{x:5.2f}' for x in w)}   {verdict}")


if __name__ == "__main__":
    main()
