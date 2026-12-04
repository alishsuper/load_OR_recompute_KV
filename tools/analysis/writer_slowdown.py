#!/usr/bin/env python3
"""What a preload gets from the drive -- quiet, and while the other job writes (11-09, the user: "add the writer slowdown numbers to a slide").

Per arm, the hook's own counters (RLKV-PF-STATS in logs/serve_lmcache_<arm>.log; running totals PER PROCESS: pf_promote_bytes,
pf_promote_ms; pf_drive_ws_ms = the finished-load wait the drive gate / E2 last measured) are split at the co-tenant driver's phase marks
(logs/cotenant_<arm>.log: DRIVER START, COTENANT ON, COTENANT OFF, DRIVER END). Per model, the arms that preload (the plain preload and the
decision-2 versions) are pooled over the task's banked sessions. MB/s = bytes a GPU worker promoted / the time it spent promoting.
The kernel's read-time counter (rd_ticks in /proc/diskstats) is NOT used: on this drive it falls by ~129 million ms every 30 s.

    tools/analysis/writer_slowdown.py                 # the table
    tools/analysis/writer_slowdown.py --json <path>   # the slide's data (slides/11162026/data/writer_slowdown.json)
"""
import argparse
import datetime as dt
import json
import os
import re
import statistics

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# (the row's model, its tasks, the arm prefixes -- session + model letter --, the preloading arm kinds, the state)
ROWS = (("Llama-3-8B", "P2", ("lm_a4t", "lm_b4t"), "pgcd", "s16b4"),
        ("Llama-3.1-8B", "L31 + E2L", ("lm_g6v", "lm_h6v", "lm_q7v", "lm_q8v"), "pgcdf", "s16b4"),
        ("Qwen3-14B", "Q14", ("lm_p6y", "lm_q6y"), "pgcdf", "s16b4"),
        ("Qwen3-8B", "Q3", ("lm_f5w", "lm_j5w"), "pgcdf", "s16b4"),
        ("Llama-3.1-8B, up to 32", "H31", ("lm_m8v", "lm_p8v"), "pgcdf", "s32b4"))
GATES = "df"                                                      # the arms whose pf_drive_ws_ms is a measurement (the drive gate, E2)
_TS = re.compile(r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")
_EV = re.compile(r"^(\d\d:\d\d:\d\d) (DRIVER START|COTENANT ON|COTENANT OFF|DRIVER END)")


def phases(cotenant_log, t0):
    """[(label, start, end)] in epoch seconds; the driver's clock times are dated from the arm's start t0 (rolling past midnight)."""
    day = dt.datetime.fromtimestamp(t0).date(); prev = None; ev = []
    for line in open(cotenant_log, errors="ignore"):
        m = _EV.match(line)
        if not m:
            continue
        t = dt.datetime.combine(day, dt.datetime.strptime(m.group(1), "%H:%M:%S").time()).timestamp()
        if prev is not None and t < prev:                         # past midnight
            day += dt.timedelta(days=1); t += 86400
        prev = t; ev.append((m.group(2), int(t)))
    out, cur, tp = [], "quiet", None
    for kind, t in ev:
        if kind == "DRIVER START":
            tp = t; continue
        if tp is not None and t > tp:
            out.append((cur, tp, t))
        cur = "writing" if kind == "COTENANT ON" else "quiet"; tp = t
    return out


def stats_series(serve_log):
    """[(t, pid, promote_bytes, promote_ms, drive_ws_ms)] from the hook's stats lines, each dated by the last timestamp before it."""
    out, last = [], None
    for line in open(serve_log, errors="ignore"):
        m = _TS.search(line)
        if m:
            last = int(dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp())
        if "RLKV-PF-STATS" in line and last is not None:
            f = dict(re.findall(r"(pf_[a-z_]+)=(-?\d+)", line)); pid = re.search(r"pid=(\d+)", line)
            out.append((last, pid.group(1) if pid else "?", int(f.get("pf_promote_bytes", 0)), int(f.get("pf_promote_ms", 0)),
                        int(f.get("pf_drive_ws_ms", -1))))
    return out


def arm_split(arm, root=REPO, gate=False):
    """{'quiet' / 'writing': [bytes, ms, [ws samples]]} for one arm; None if its logs are missing."""
    try:
        t0 = int(json.load(open(os.path.join(root, "logs", f"device_reads_{arm}.json")))["t0"])
        ph = phases(os.path.join(root, "logs", f"cotenant_{arm}.log"), t0)
        s = stats_series(os.path.join(root, "logs", f"serve_lmcache_{arm}.log"))
    except (FileNotFoundError, KeyError, ValueError):
        return None
    res = {"quiet": [0, 0, []], "writing": [0, 0, []]}
    for lab, a, b in ph:
        w = [x for x in s if a <= x[0] <= b]
        for pid in {x[1] for x in w}:                             # each process keeps its own running totals
            wp = [x for x in w if x[1] == pid]
            if len(wp) >= 2:
                res[lab][0] += max(0, wp[-1][2] - wp[0][2]); res[lab][1] += max(0, wp[-1][3] - wp[0][3])
        if gate:
            res[lab][2] += [x[4] for x in w if x[4] >= 0]
    return res


def rows(root=REPO):
    out = []
    for model, tasks, prefixes, kinds, state in ROWS:
        agg = {"quiet": [0, 0, []], "writing": [0, 0, []]}; arms = []
        for pre in prefixes:
            for k in kinds:
                arm = f"{pre}{k}_{state}"
                if not os.path.exists(os.path.join(root, "results", "prefetch_ceiling", f"{arm}.json")):
                    continue                                       # banked arms only
                r = arm_split(arm, root, gate=k in GATES)
                if r is None:
                    continue
                arms.append(arm)
                for lab in agg:
                    agg[lab][0] += r[lab][0]; agg[lab][1] += r[lab][1]; agg[lab][2] += r[lab][2]
        if not arms:
            continue
        mbps = {lab: (agg[lab][0] / 1e6) / (agg[lab][1] / 1e3) if agg[lab][1] > 0 else None for lab in agg}
        out.append({"model": model, "tasks": tasks, "arms": len(arms), "sessions": len({a[:5] for a in arms}),
                    "quiet_mbps": mbps["quiet"], "writing_mbps": mbps["writing"],
                    "slowdown": mbps["quiet"] / mbps["writing"] if mbps["quiet"] and mbps["writing"] else None,
                    "quiet_gb": agg["quiet"][0] / 1e9, "writing_gb": agg["writing"][0] / 1e9,
                    "ws_quiet_ms": statistics.median(agg["quiet"][2]) if agg["quiet"][2] else None,
                    "ws_writing_ms": statistics.median(agg["writing"][2]) if agg["writing"][2] else None})
    return out


def dump(path, root=REPO):
    json.dump({"rows": rows(root)}, open(path, "w"), indent=1)


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--json", default=None); a = ap.parse_args(argv)
    if a.json:
        dump(a.json); print(f"wrote {a.json}"); return 0
    fmt = lambda v, f="{:.0f}": "--" if v is None else f.format(v)  # noqa: E731
    print(f"{'model':24} {'tasks':10} {'arms':>4} | {'quiet MB/s':>10} {'writing MB/s':>12} {'slowdown':>8} | {'GB quiet / writing':>18} | {'drive wait ms q / w':>19}")
    for r in rows():
        print(f"{r['model']:24} {r['tasks']:10} {r['arms']:>4} | {fmt(r['quiet_mbps']):>10} {fmt(r['writing_mbps']):>12} {fmt(r['slowdown'], '{:.0f}x'):>8} | "
              f"{r['quiet_gb']:8.0f} / {r['writing_gb']:<7.0f} | {fmt(r['ws_quiet_ms']):>8} / {fmt(r['ws_writing_ms'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
