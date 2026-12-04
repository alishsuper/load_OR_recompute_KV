#!/usr/bin/env python3
"""T243 -- stability tests on T241's setting: what makes two sessions of one arm differ?

REGISTERED 2026-11-12 (docs/notes/t243_stability_2026-11-12.md), before any test arm ran.

One arm at a time (default x, decision 1 at the current rate) on T241's setting, each with ONE change: a GPU power cap (the user's
sudo nvidia-smi -pl), the SSD conditioned before the arm (fstrim + idle), the processes pinned to disjoint cores -- and a plain repeat
with nothing changed. Each is read against the same arm of T241's three sessions (i5, g5, h5), the reference.
WHAT IS READ (no bar on TTFT: one arm cannot show that sessions agree; it shows whether the cause it targets moved):
- the GPU clocks while the arm served (mean and lowest per GPU), power and temperature -- the power cap's target;
- the seconds the other job's 430 GB took at each start, and second / first -- the conditioning's target (reference: second > first);
- engine time (TTFT - admission wait) and TTFT over the run, and whether they fall inside the reference's range.
A change HELPED if its target moved clearly outside the reference's range in the wanted direction (steadier clocks; the two starts
within 15 % of each other) while the arm's TTFT is not worse than the reference's slowest session. A change that moves nothing is dropped.
"""
import argparse
import csv
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_decision1_current_rate as A  # noqa: E402
import analyze_heavy_writer_llama31 as H  # noqa: E402

REPO = A.REPO
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
REF = ("lm_i5", "lm_g5", "lm_h5")
STARTS_WITHIN = 1.15
_SW = re.compile(r"T243 switches for (\S+): cond=(\d) pin=(\d) .*GPU power limit W: ([\d. ]+)")


def gpu_stats(arm, root=REPO):
    """{gpu: {clock_mean, clock_min, power, temp, n}} over the samples of logs/gpu_state.csv inside the arm's client window where the
    GPU was working (utilisation over 50 %); None if the file or the window is missing."""
    w = H.window(arm, root); f = os.path.join(root, "logs", "gpu_state.csv")
    if w is None or not os.path.exists(f):
        return None
    by = {}
    for r in csv.DictReader(l.replace("\0", "") for l in open(f, errors="ignore")):
        try:
            if w[0] <= float(r["t"]) <= w[1] and float(r["util_pct"]) > 50:
                by.setdefault(r["gpu"], []).append((float(r["clock_gr_mhz"]), float(r["power_w"]), float(r["temp_c"])))
        except (KeyError, ValueError, TypeError):
            continue
    out = {g: {"clock_mean": statistics.mean(x[0] for x in v), "clock_min": min(x[0] for x in v), "power": statistics.mean(x[1] for x in v),
               "temp": statistics.mean(x[2] for x in v), "n": len(v)} for g, v in by.items() if len(v) >= 10}
    return out or None


def switches(prefix, root=REPO):
    """{arm: (cond, pin, [power limits])} from the test session's chain log; {} for a reference session."""
    try:
        t = open(os.path.join(root, "logs", f"t243_stability_{prefix[3:]}llama31_chain.log"), errors="ignore").read()
    except FileNotFoundError:
        return {}
    return {a: (int(c), int(p), [float(x) for x in w.split()]) for a, c, p, w in _SW.findall(t)}


def row(prefix, kind, root=REPO):
    s = H.session(prefix, root)
    if kind not in s:
        return None
    x = s[kind]; arm = x["arm"]; secs = x["writer"]["secs"]
    return {"prefix": prefix, "arm": arm, "bad": x["bad"], "ttft": x["whole"], "engine": statistics.mean(x["eng"].values()) if x.get("eng") else None,
            "secs": secs, "ratio": (secs[1] / secs[0]) if len(secs) == 2 and secs[0] else None, "gpu": gpu_stats(arm, root), "switches": switches(prefix, root).get(arm)}


def reading(tests, kind="x", root=REPO, ref=REF):
    refs = [r for r in (row(p, kind, root) for p in ref) if r and not r["bad"]]
    rows = [r for r in (row(p, kind, root) for p in tests) if r]
    rng = lambda key: (min(r[key] for r in refs), max(r[key] for r in refs)) if refs and all(r[key] is not None for r in refs) else None  # noqa: E731
    out = {"kind": kind, "ref": refs, "tests": rows, "ttft_range": rng("ttft"), "engine_range": rng("engine"), "ratio_range": rng("ratio")}
    for r in rows:
        tr = out["ttft_range"]
        r["ttft_vs_ref"] = None if tr is None else ("inside" if tr[0] <= r["ttft"] <= tr[1] else ("faster" if r["ttft"] < tr[0] else "slower"))
        r["starts_even"] = None if r["ratio"] is None else (max(r["ratio"], 1 / r["ratio"]) <= STARTS_WITHIN)
    return out


def report(tests, kind="x", root=REPO, out=print):
    out("T243 -- stability tests. REGISTERED " + REGISTRATION.split("\n")[0])
    for line in REGISTRATION.split("\n")[1:]:
        out("  " + line.strip())
    r = reading(tests, kind, root)
    f = lambda v, n=2: "  --" if v is None else f"{v:.{n}f}"  # noqa: E731
    def line(x, tag):
        g = x["gpu"] or {}
        gs = "; ".join(f"gpu{k} {v['clock_mean']:.0f} MHz (lowest {v['clock_min']:.0f}), {v['power']:.0f} W, {v['temp']:.0f} C" for k, v in sorted(g.items())) or "no GPU samples"
        sw = x["switches"]; ss = "" if sw is None else f" | cond={sw[0]} pin={sw[1]} power limit {' / '.join(f'{w:.0f}' for w in sw[2])} W"
        out(f"  {tag:9} {x['arm']:16} TTFT {f(x['ttft'])}  engine {f(x['engine'])}  the other job's starts {' / '.join(str(t) for t in x['secs'])} s (x{f(x['ratio'])}) | {gs}{ss}"
            + (f" | NOT AS REGISTERED: {'; '.join(x['bad'])}" if x["bad"] else ""))
    out("")
    for x in r["ref"]:
        line(x, "reference")
    for x in r["tests"]:
        line(x, "test")
        out(f"            TTFT against the reference's range {f(r['ttft_range'][0]) if r['ttft_range'] else '--'}-{f(r['ttft_range'][1]) if r['ttft_range'] else '--'}: {x['ttft_vs_ref'] or '--'};"
            f" the two starts within 15 %: {'--' if x['starts_even'] is None else ('yes' if x['starts_even'] else 'no')}")
    if not r["tests"]:
        out("  no test arm banked yet")
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("prefixes", nargs="*"); ap.add_argument("--kind", default="x")
    a = ap.parse_args(argv)
    report(a.prefixes, a.kind)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
