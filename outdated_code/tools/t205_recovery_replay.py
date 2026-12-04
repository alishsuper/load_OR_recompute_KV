#!/usr/bin/env python3
"""The recovery replay (10-30, the user: "then the replay"): after another job stops writing to the SSD, how fast does the rule load
again -- T195's arms (the plain 15-s probe) against T205's (the probe priced from its last read, T192's setting, plus the slope)?

    tools/t205_recovery_replay.py            # c3tz, d3tz (T195), x6tz, y6tz (T205)

Off-engine, from each rule arm's own logs: the decision lines (class, the held rate, the finished-load wait W_S, the fixed cost, the
recompute price), timed by the nearest LMCache timestamp in the serve log; the writer's phases from the co-tenant log; the scheduler's
probe counters. Per minute after the first writer phase ends: the decisions by class, the medians of the price terms, the probes sent
and withheld. Results: results/notes/t205_recovery_replay_2026-10-30.md.
"""
import collections
import datetime as dt
import os
import re
import statistics as st
import sys

ARMS = (("T195 c3", "lm_c3tz_s8b4"), ("T195 d3", "lm_d3tz_s8b4"), ("T205 x6", "lm_x6tz_s8b4"), ("T205 y6", "lm_y6tz_s8b4"))
TS = re.compile(r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+\]")
DEC = re.compile(r"RLKV-DEC req=\S+ L=\d+ gpu=(\d+) hits=(\d+) hC=(\d+) hS=(\d+) p_us=(\d+) rC_mbps=(\d+) rS_mbps=(\d+) waitS_ms=(\d+) "
                 r"cut=(\d+) class=(\w+) tie=\d+ t_load_ms=(\d+) t_rec_ms=(\d+)(?:.*? t0S_ms=(\d+))?")
STATS = re.compile(r"RLKV-SCHED .*?sched_probe=(\d+) .*?sched_probe_held=(\d+) sched_probe_iv_s=(\d+) sched_probe_last=\d+ sched_probe_last_mbps=(\d+)")
CO = re.compile(r"^(\d\d:\d\d:\d\d) COTENANT (ON|OFF) at feed (\d+)")


def _med(x):
    return st.median(x) if x else None


def parse(serve_lines, cotenant_lines):
    """Decisions (with SSD chunks) and the scheduler's probe counters, each timed by the last LMCache timestamp seen; the writer's phases."""
    t, decs, stats = None, [], []
    for line in serve_lines:
        m = TS.search(line)
        if m:
            t = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
        m = DEC.search(line)
        if m and t:
            g = m.groups()
            if int(g[3]) > 0:
                decs.append(dict(t=t, hS=int(g[3]), p=int(g[4]), rS=int(g[6]), wS=int(g[7]), cls=g[9], tl=int(g[10]), tr=int(g[11]), t0=int(g[12] or 0)))
            continue
        m = STATS.search(line)
        if m and t and "EngineCore" in line:
            stats.append(dict(t=t, probes=int(m.group(1)), held=int(m.group(2)), iv=int(m.group(3)), last_mbps=int(m.group(4))))
    day = decs[0]["t"].date() if decs else dt.date.today()
    phases = []
    for line in cotenant_lines:
        m = CO.match(line)
        if m:
            phases.append((dt.datetime.combine(day, dt.datetime.strptime(m.group(1), "%H:%M:%S").time()), m.group(2), int(m.group(3))))
    return decs, stats, phases


def quiet_window(phases):
    """The first writer phase's end and the second's start."""
    off = next(p[0] for p in phases if p[1] == "OFF")
    on = next(p[0] for p in phases if p[1] == "ON" and p[0] > off)
    return off, on


def minutes(decs, stats, off, on, n=6):
    """Per minute after `off`: the decisions by class, the medians of the terms, the probes sent in the minute and the interval held."""
    out = []
    for k in range(n):
        a, b = off + dt.timedelta(seconds=60 * k), off + dt.timedelta(seconds=60 * (k + 1))
        dd = [d for d in decs if a <= d["t"] < b]
        ss = [s for s in stats if s["t"] < b]
        s0 = [s for s in stats if s["t"] < a]
        cls = collections.Counter(d["cls"] for d in dd)
        out.append(dict(minute=k, n=len(dd), all=cls["all"], cpu=cls["cpu"], recompute=cls["recompute"], probe=cls["probe"],
                        rS=_med([d["rS"] for d in dd]), wS=_med([d["wS"] for d in dd]), t0=_med([d["t0"] for d in dd]), p=_med([d["p"] for d in dd]),
                        probes_sent=(ss[-1]["probes"] - (s0[-1]["probes"] if s0 else 0)) if ss else None, iv_s=ss[-1]["iv"] if ss else None,
                        last_mbps=ss[-1]["last_mbps"] if ss else None))
    return out


def first_whole_load(decs, off, on):
    q = [d for d in decs if off <= d["t"] < on]
    k = next((i for i, d in enumerate(q) if d["cls"] == "all"), None)
    return None if k is None else ((q[k]["t"] - off).seconds, k)


def report(root=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), out=print):
    for tag, arm in ARMS:
        sp, cp = os.path.join(root, "logs", f"serve_lmcache_{arm}.log"), os.path.join(root, "logs", f"cotenant_{arm}.log")
        if not (os.path.exists(sp) and os.path.exists(cp)):
            out(f"== {tag}: logs absent"); continue
        decs, stats, phases = parse(open(sp, errors="replace"), open(cp))
        off, on = quiet_window(phases)
        fw = first_whole_load(decs, off, on)
        out(f"\n== {tag} ({arm}): the writer stops {off.time()}, starts again {on.time()}; first whole load after the stop: "
            + (f"+{fw[0]} s, {fw[1]} decisions in" if fw else "none"))
        out("   min   n  all/cpu/rec/probe |  rS MB/s |  W_S ms | t0 ms | p us | probes sent | interval held s | last read MB/s")
        for r in minutes(decs, stats, off, on):
            out(f"   +{r['minute']}  {r['n']:3}  {r['all']:3}/{r['cpu']:3}/{r['recompute']:3}/{r['probe']:3}   | {r['rS']!s:>8} | {r['wS']!s:>7} | {r['t0']!s:>5} | {r['p']!s:>4} | "
                f"{r['probes_sent']!s:>11} | {r['iv_s']!s:>15} | {r['last_mbps']!s:>8}")
    return 0


if __name__ == "__main__":
    sys.exit(report())
