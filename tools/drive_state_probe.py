"""T19 — drive-internal state probe from host-observable proxies (no GPU).

Risk 1 (2026-08-28): the slow substrate state IS the SSD's per-request service latency under the
tier's ~1,600-deep queue (sar `await`: fast arms 121-163 ms, slow arms 187-227). CPU power reaches it,
thermal-throttle depth does not separate the states, and a trim + 10 min idle did not prevent an onset
(rec_c). The remaining candidate is drive-internal: pSLC-cache exhaustion / garbage collection under
sustained mixed I/O. No host counter exposes it directly, but its FINGERPRINT would be: latency rising
with the bytes written since the drive last had idle time, and recovering with idle time.

This tool reads sysstat's 10-minute disk samples for nvme0n1 over a date range and reports:
  1. onsets: busy samples where await first crosses SLOW_MS after >= 2 fast samples in the same busy
     period, with the cumulative bytes written since the last idle period and the time since idle;
  2. a binned table: cumulative TB written since idle  x  mean await and share of slow samples, for
     "hit-phase" samples (reads >= READ_MIN MB/s, the Llama regime);
  3. per busy period: idle minutes before it, TB written inside it, first and last hit-phase await.
"busy" = wkB/s + rkB/s >= BUSY_MBPS; an "idle period" = >= IDLE_MIN consecutive minutes below it.

Usage: drive_state_probe.py [--days 20-28] [--month 8] [--csv out.csv]
Reads /var/log/sysstat/saDD via `sar -d -p`. Pure analysis; nothing is started or changed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import statistics as st
import subprocess

SLOW_MS = 180.0
FAST_MS = 160.0
READ_MIN = 200.0     # MB/s: a sample in the hit phase of a Llama tier arm
BUSY_MBPS = 50.0     # below this the drive is "idle"
IDLE_MIN = 10        # minutes of idle that count as a rest


def read_sar(day: int, month: int = 8, year: int = 2026, dev: str = "nvme0n1", sysstat="/var/log/sysstat"):
    f = os.path.join(sysstat, f"sa{day:02d}")
    if not os.path.exists(f):
        return []
    out = subprocess.run(["sar", "-f", f, "-d", "-p"], capture_output=True, text=True, env={"LC_ALL": "C"}).stdout
    rows = []
    for line in out.splitlines():
        p = line.split()
        if len(p) >= 10 and p[-1] == dev and p[0][0].isdigit() and p[0] != "Average:":
            h, m, s = map(int, p[0].split(":"))
            t = dt.datetime(year, month, day, h, m, s)
            rows.append({"t": t, "tps": float(p[1]), "rMB": float(p[2]) / 1024, "wMB": float(p[3]) / 1024,
                         "aqu": float(p[6]), "await": float(p[7]), "util": float(p[8])})
    return rows


def parse_sar_text(text: str, day: int, month: int = 8, year: int = 2026, dev: str = "nvme0n1"):
    """Same parser on sar text (for tests)."""
    rows = []
    for line in text.splitlines():
        p = line.split()
        if len(p) >= 10 and p[-1] == dev and p[0][0].isdigit():
            h, m, s = map(int, p[0].split(":"))
            rows.append({"t": dt.datetime(year, month, day, h, m, s), "tps": float(p[1]), "rMB": float(p[2]) / 1024,
                         "wMB": float(p[3]) / 1024, "aqu": float(p[6]), "await": float(p[7]), "util": float(p[8])})
    return rows


def annotate(rows):
    """Add per-sample: busy flag, period id, TB written since the last idle period, minutes since idle."""
    rows = sorted(rows, key=lambda r: r["t"])
    period = -1
    idle_run = 0.0
    tb_since_idle = 0.0
    last_idle_end = None
    prev_t = None
    in_busy = False
    for r in rows:
        dt_min = (r["t"] - prev_t).total_seconds() / 60 if prev_t else 10.0
        prev_t = r["t"]
        r["busy"] = (r["rMB"] + r["wMB"]) >= BUSY_MBPS
        if not r["busy"]:
            idle_run += dt_min
            if idle_run >= IDLE_MIN:
                tb_since_idle = 0.0
                last_idle_end = r["t"]
                in_busy = False
            r["period"] = None
        else:
            if not in_busy:
                period += 1
                in_busy = True
                r["idle_before_min"] = idle_run
            idle_run = 0.0
            tb_since_idle += r["wMB"] * dt_min * 60 / 1e6
            r["period"] = period
        r["tb_since_idle"] = tb_since_idle
        r["min_since_idle"] = (r["t"] - last_idle_end).total_seconds() / 60 if last_idle_end else float("nan")
        r["hit_phase"] = r["busy"] and r["rMB"] >= READ_MIN
    return rows


def onsets(rows):
    """First crossing of SLOW_MS inside a busy period after >= 2 fast hit-phase samples."""
    out = []
    by_period: dict = {}
    for r in rows:
        if r.get("period") is not None:
            by_period.setdefault(r["period"], []).append(r)
    for pid, rs in by_period.items():
        fast_seen = 0
        for r in rs:
            if not r["hit_phase"]:
                continue
            if r["await"] >= SLOW_MS and fast_seen >= 2:
                out.append(r)
                break
            if r["await"] < FAST_MS:
                fast_seen += 1
    return out


def binned(rows, edges=(0.5, 1.0, 2.0, 4.0, 8.0)):
    """Hit-phase samples binned by TB written since idle: n, mean await, share slow."""
    bins = {}
    for r in rows:
        if not r["hit_phase"]:
            continue
        k = next((i for i, e in enumerate(edges) if r["tb_since_idle"] < e), len(edges))
        bins.setdefault(k, []).append(r["await"])
    labels = [f"<{edges[0]}"] + [f"{edges[i-1]}-{edges[i]}" for i in range(1, len(edges))] + [f">={edges[-1]}"]
    return [(labels[k], len(v), st.mean(v), sum(1 for a in v if a >= SLOW_MS) / len(v)) for k, v in sorted(bins.items())]


def periods(rows):
    by_period: dict = {}
    for r in rows:
        if r.get("period") is not None:
            by_period.setdefault(r["period"], []).append(r)
    out = []
    for pid, rs in sorted(by_period.items()):
        hp = [r for r in rs if r["hit_phase"]]
        if len(hp) < 2:
            continue
        out.append({"start": rs[0]["t"], "end": rs[-1]["t"], "idle_before_min": rs[0].get("idle_before_min", float("nan")),
                    "tb_written": sum(r["wMB"] * 600 / 1e6 for r in rs), "first_hit_await": hp[0]["await"],
                    "last_hit_await": hp[-1]["await"], "max_hit_await": max(r["await"] for r in hp),
                    "n_hit": len(hp), "n_slow": sum(1 for r in hp if r["await"] >= SLOW_MS)})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", default="20-28"); ap.add_argument("--month", type=int, default=8)
    ap.add_argument("--csv", default=None)
    a = ap.parse_args(argv)
    d0, d1 = map(int, a.days.split("-"))
    rows = []
    for d in range(d0, d1 + 1):
        rows += read_sar(d, a.month)
    rows = annotate(rows)
    hp = [r for r in rows if r["hit_phase"]]
    print(f"{len(rows)} samples, {len(hp)} in the hit phase (reads >= {READ_MIN:.0f} MB/s)")
    print("\n== onsets (first await >= %.0f after >= 2 fast hit-phase samples in the same busy period) ==" % SLOW_MS)
    print(f"{'time':<17}{'await':>7}{'IOPS':>7}{'r/w MB/s':>11}{'TB since idle':>14}{'min since idle':>15}")
    for r in onsets(rows):
        print(f"{r['t'].strftime('%m-%d %H:%M'):<17}{r['await']:7.0f}{r['tps']:7.0f}{r['rMB']:5.0f}/{r['wMB']:<5.0f}{r['tb_since_idle']:14.2f}{r['min_since_idle']:15.0f}")
    print("\n== hit-phase samples by TB written since the last idle period ==")
    print(f"{'TB bin':<10}{'n':>5}{'mean await':>12}{'share slow':>12}")
    for lab, n, m, s in binned(rows):
        print(f"{lab:<10}{n:5d}{m:12.0f}{100*s:11.0f}%")
    print("\n== busy periods: idle before, TB written, first/last/max hit-phase await ==")
    print(f"{'start':<13}{'end':<7}{'idle min':>9}{'TB':>6}{'first':>7}{'last':>6}{'max':>6}{'slow/hit':>10}")
    for p in periods(rows):
        print(f"{p['start'].strftime('%m-%d %H:%M'):<13}{p['end'].strftime('%H:%M'):<7}{p['idle_before_min']:9.0f}{p['tb_written']:6.2f}{p['first_hit_await']:7.0f}{p['last_hit_await']:6.0f}{p['max_hit_await']:6.0f}{p['n_slow']:5d}/{p['n_hit']:<4d}")
    if a.csv:
        import csv
        with open(a.csv, "w", newline="") as f:
            w = csv.writer(f); w.writerow(["t", "tps", "rMB", "wMB", "aqu", "await", "util", "busy", "period", "tb_since_idle", "min_since_idle", "hit_phase"])
            for r in rows:
                w.writerow([r["t"].isoformat(), r["tps"], round(r["rMB"]), round(r["wMB"]), round(r["aqu"]), round(r["await"]), round(r["util"]), int(r["busy"]), r["period"], round(r["tb_since_idle"], 3), round(r["min_since_idle"]) if r["min_since_idle"] == r["min_since_idle"] else "", int(r["hit_phase"])])
        print(f"\ncsv: {a.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
