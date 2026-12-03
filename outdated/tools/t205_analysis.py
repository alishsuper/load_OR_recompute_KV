#!/usr/bin/env python3
"""T205 -- the drive's rate from the fit's slope: every fix and the probe, on the Llama-2 trace and on Llama-3 with another job writing.

    tools/t205_analysis.py --all                      # both cells, the registered prefixes, the overall verdict
    tools/t205_analysis.py --cell trace lm_v6         # one cell (a runner's own reading at its session's end)

REGISTERED 2026-10-29, before any arm ran (docs/notes/t205_read_slope_2026-10-29.md).

  The rule arm's setting on both cells: T201's one rule, every fix and the probe (RLKV_SCHED_CPU_BEYOND_GPU=1, RLKV_SCHED_READ_AFFINE=1,
  the probe priced from its last read: RLKV_SCHED_PROBE_S=15 _DUTY=100 _MAX_S=300 _LAST=1) + RLKV_SCHED_READ_SLOPE=1 and
  RLKV_SCHED_READ_AFFINE_N=24: the fit over whole loads only, the published disk rate 1 / its slope while it holds, a read over 3x the
  line's prediction drops it. Two cells, each its base design's runner, arms and bars, two sessions:
    trace    Llama-2 under the Mooncake trace (T204's / T194's / T190's design; v6 / w6): never-load, the rule, LMCache as shipped
    shared3  Llama-3 with another job writing to the SSD (T201's shared3 / T195's / T178's design; x6 / y6): the same three arms
  Judged by the base design's own registered bars, unchanged:
    trace   T190's (1) the rule - the better fixed policy <= +300 ms per request, both sessions (T204, no probe: +222 / +65; T201, the
            probe on: +375 / +388); (2) the rule - the worse < -300 ms, both.
    shared3 T195's (1) quiet half: the rule - always-load <= +300 ms, both; (2) writer on: the rule - never-load <= +300 ms, both;
            (3) T178's d = the rule - the better fixed policy < -300 ms, both (T195: +432 / +473; +81 / +112; -1,148 / -1,120).
  "The slope keeps every bar the probe-less and the probe-built rows met" (overall): CONFIRMS if trace (1) and (2) and shared3 (2) and (3)
  all CONFIRM; REFUTES if any of them REFUTES; INCONCLUSIVE otherwise. shared3 (1) is reported with it: slide 14's Llama-3 block takes
  T205's numbers only if (1) CONFIRMS; otherwise T195's stay (as T200's and T203's registrations set).
  Reported beside, never judged: the rule's decisions by class and the median held rate on its decision lines (T204's mechanism()); the
  workers' slope counters (reads published at the slope, drops, fits / rejects, the held fixed cost); from the RLKV-READ lines, the
  probe reads' median time and rate against the whole loads' -- the reading the probe check could not make from LMCache's lines.
"""
import argparse
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (verdict)
import t190_analysis as T190  # noqa: E402
import t195_analysis as T195  # noqa: E402
import t204_analysis as T204  # noqa: E402  (mechanism)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAND = 300.0
CELLS = {"trace": ("lm_v6", "lm_w6"), "shared3": ("lm_x6", "lm_y6")}
RULE_ARM = {"trace": "{}lz_mc", "shared3": "{}tz_s8b4"}
PRIMARY = {"trace": ("1", "2"), "shared3": ("2", "3")}
READ = re.compile(r"RLKV-READ tier=S bytes=(\d+) ms=(\d+) keys=(\d+) r_mbps=(\d+) t0_ms=(\d+) held_mbps=(\d+)")


def _med(x):
    return st.median(x) if x else None


def reads(arm, root=None):
    """The rule arm's RLKV-READ lines: one-chunk reads (the probes) against whole loads -- count, median ms, median MB/s each; the
    workers' last slope counters. None when the log is absent."""
    p = os.path.join(root or os.getcwd(), "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return None
    text = open(p, errors="replace").read()
    rows = [tuple(int(x) for x in m.groups()) for m in READ.finditer(text)]
    one = [r for r in rows if r[2] == 1]; whole = [r for r in rows if r[2] >= 2]
    last = {}
    for m in re.finditer(r"RLKV-SCHED .*", text):
        for k in ("sched_read_slope_held", "sched_read_slope_drops", "sched_read_fits", "sched_read_fit_rejects", "sched_read_t0_us", "sched_r_s_mbps"):
            v = re.search(r"\b%s=(\d+)" % k, m.group(0))
            if v:
                last[k] = max(last.get(k, 0), int(v.group(1))) if k != "sched_r_s_mbps" else int(v.group(1))
    return {"one_chunk": (len(one), _med([r[1] for r in one]), _med([r[0] / r[1] / 1e3 for r in one if r[1]])),
            "whole": (len(whole), _med([r[1] for r in whole]), _med([r[0] / r[1] / 1e3 for r in whole if r[1]])),
            "held_mbps_med": _med([r[5] for r in rows]), "counters": last}


def beside(name, prefixes, root=None, out=print):
    for p in prefixes:
        arm = RULE_ARM[name].format(p)
        m = T204.mechanism(arm, root); r = reads(arm, root)
        if m:
            out(f"  beside, {arm}: decisions {m['classes']}; median held rate on the decision lines {m['median_rS']} MB/s")
        if r:
            o, w, c = r["one_chunk"], r["whole"], r["counters"]
            out(f"  beside, {arm}: RLKV-READ one-chunk reads {o[0]} (median {o[1]} ms, {o[2] and round(o[2])} MB/s), whole loads {w[0]} (median {w[1]} ms, "
                f"{w[2] and round(w[2])} MB/s); median held {r['held_mbps_med']} MB/s; slope held on {c.get('sched_read_slope_held')} reads, dropped "
                f"{c.get('sched_read_slope_drops')}x, fits / rejects {c.get('sched_read_fits')} / {c.get('sched_read_fit_rejects')}, t0 {(c.get('sched_read_t0_us') or 0) // 1000} ms")


def cell(name, prefixes, root=None, out=print):
    """The cell's base reading and its registered verdicts, {bar: verdict}."""
    out(f"\n######## T205, cell {name}: {', '.join(prefixes)}")
    if name == "trace":
        d1, d2 = T190.report(prefixes, "llama", root, out)
        v = {"1": T7.verdict(d1, lambda d: d <= BAND, lambda d: d > BAND), "2": T7.verdict(d2, lambda d: d < -BAND, lambda d: d >= -BAND)}
    elif name == "shared3":
        res = [T195.session(p, root, out) for p in prefixes]
        qs, ws, ds = [r[0] for r in res], [r[1] for r in res], [r[2] for r in res]
        v = {"1": T195.verdict(qs, lambda d: d <= BAND, lambda d: d > BAND), "2": T195.verdict(ws, lambda d: d <= BAND, lambda d: d > BAND),
             "3": T195.verdict(ds, lambda d: d < -BAND, lambda d: d >= -BAND)}
    else:
        raise ValueError(name)
    beside(name, prefixes, root, out)
    out(f"T205 {name}: " + ", ".join(f"({k}) {x}" for k, x in v.items()))
    return v


def overall(vs):
    xs = [vs[c][k] for c, ks in PRIMARY.items() for k in ks]
    if any(x == "REFUTES" for x in xs):
        return "REFUTES"
    if all(x == "CONFIRMS" for x in xs):
        return "CONFIRMS"
    if any(x == "PENDING" for x in xs):
        return "PENDING"
    return "INCONCLUSIVE"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--cell", choices=sorted(CELLS))
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("T205 REGISTERED " + REGISTRATION.splitlines()[0])
    if a.cell and not a.all:
        cell(a.cell, a.prefixes or CELLS[a.cell], a.root)
        return 0
    vs = {c: cell(c, p, a.root) for c, p in CELLS.items()}
    print(f"\nVERDICT (the slope keeps every bar: trace (1) (2), shared3 (2) (3)): {overall(vs)}")
    print(f"  with it, Llama-3's quiet half (T195's bar 1; slide 14 takes T205's numbers only on CONFIRMS): {vs['shared3']['1']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
