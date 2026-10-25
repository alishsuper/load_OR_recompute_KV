#!/usr/bin/env python3
"""T194 -- the rule with the CPU part counted beyond the GPU prefix, against never-load and LMCache as shipped, Llama-2 under the trace.

    tools/t194_analysis.py lm_t3 lm_u3

REGISTERED 2026-10-25, before any arm ran (docs/notes/t194_cpu_beyond_gpu_2026-10-25.md).

  T190's Llama-2 design (scripts/t194_cpu_beyond_gpu.sh = T190's runner, Llama-2 only): per session three arms -- never-load (ln),
  the rule with RLKV_SCHED_CPU_BEYOND_GPU=1 (lz), LMCache as shipped (la) -- the Mooncake conversation trace re-tokenized for Llama-2
  (data/workload/mcconv1500l, 1,500 requests, open loop at the trace's arrivals, 0.55 requests/s), B = 4, disk on, our copy. Sessions
  t3 (cells forward) and u3 (reverse). Per request joined by id, ms. The better fixed policy in a session is the one with the lower
  mean TTFT. T190's bars, unchanged:
  (1) "The rule matches the better fixed policy": CONFIRMS if (the rule - the better) <= +300 ms in both sessions; REFUTES if
      > +300 ms in both; INCONCLUSIVE otherwise.
  (2) "The rule beats the worse fixed policy": CONFIRMS if (the rule - the worse) < -300 ms in both sessions; REFUTES if >= -300 in
      both; INCONCLUSIVE otherwise.
  Reported beside, never judged: the rule's decisions by class; the CPU-part decisions whose CPU part lies inside the GPU prefix
  (hCb = 0 -- the fix makes them impossible, the effect gate checks it in-run); LMCache's measured load time per class (TP0's
  Retrieved lines); T190's Llama-2 numbers for the same design (never-load 2,686 / 2,688, the rule 3,173 / 3,146, as shipped 3,587 /
  3,300 ms). VALID per arm: T182's checks (>= 1,350 answers of 1,500, the fix's banner, never-load at 8,192, as shipped without the
  rule, not stopped by its effect gate).
"""
import argparse
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t190_analysis as T190  # noqa: E402  (T182's reading per phase; Llama-2's letter is l)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
DEC_RE = re.compile(r"RLKV-DEC req=(\S+) L=\d+ gpu=(\d+) hits=\d+ hC=(\d+) hS=(\d+) .*?cut=(\d+) class=(\w+).*?(?: hCb=(\d+) hSb=(\d+))? admit_ms=")
RET_RE = re.compile(r"Worker_TP0 pid=\d+\).*?\[req_id=(\S+?)\] Retrieved \d+ out of \d+ required tokens .*?size: ([0-9.]+) gb, cost ([0-9.]+) ms")


def mechanism(arm, root=None):
    """The rule arm's decisions by class, the CPU parts inside the GPU prefix, and LMCache's load time per class."""
    p = os.path.join(root or os.getcwd(), "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return None
    text = open(p, errors="replace").read()
    dec = {}
    for m in DEC_RE.finditer(text):
        rid, gpu, hc, hs, cut, cls, hcb, hsb = m.groups()
        dec[rid] = (cls, int(cut), hcb is not None and int(hcb) == 0 and cls == "cpu", hcb is not None)
    cost = {}
    for m in RET_RE.finditer(text):
        cost[m.group(1)] = cost.get(m.group(1), 0.0) + float(m.group(3))
    by = {}
    for rid, (cls, _cut, _phantom, _) in dec.items():
        by.setdefault(cls, []).append(cost.get(rid))
    return {"n": len(dec), "classes": {c: len(v) for c, v in sorted(by.items())},
            "phantom_cpu": sum(1 for v in dec.values() if v[2]), "adjusted_lines": sum(1 for v in dec.values() if v[3]),
            "load_ms_mean": {c: (st.mean([x for x in v if x is not None]) if any(x is not None for x in v) else None) for c, v in sorted(by.items())}}


def report(prefixes, root=None, out=print):
    out(f"T194 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    res = T190.report(prefixes, "llama", root, out)
    for p in prefixes:
        m = mechanism(f"{p}lz_mc", root)
        if m is None:
            out(f"  {p}lz_mc: no serve log -- the mechanism is PENDING")
            continue
        lm = ", ".join(f"{c} {v:,.0f} ms" for c, v in m["load_ms_mean"].items() if v is not None) or "none"
        out(f"  {p}lz_mc (the rule, fixed): {m['n']} decisions {m['classes']}; {m['adjusted_lines']} lines carry the adjusted counts; "
            f"CPU parts inside the GPU prefix {m['phantom_cpu']} (T190: 142 / 132); LMCache's mean load time by class: {lm}")
    out("T190's Llama-2 numbers, the same design before the fix: never-load 2,686 / 2,688, the rule 3,173 / 3,146, as shipped 3,587 / 3,300 ms (beside, never judged).")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
