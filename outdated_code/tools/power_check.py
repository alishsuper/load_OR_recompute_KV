#!/usr/bin/env python3
"""Retrospective power check: what would a SHORTER arm have concluded?

WHY. Arms cost 1.7-3.5 h each, and most of that is often precision nobody uses. This
recomputes banked pairs truncated to the first N requests, so the saving can be verified
against real data before any GPU time is committed. It costs nothing to run.

WHY IT IS NOT A LICENCE TO SHORTEN EVERYTHING. Measured 2026-08-26 on our own arms:

    Llama tier value   n=600  +956 ms  t= 6.3   <-- WRONG SIGN, and significant
                       n=4800 -4238 ms t=-21.2
    Qwen tier value    n=600 +1351 ms  t=15.7
                       n=4800 +1434 ms t=48.3   <-- stable from the start

At n=600 the Llama arm says the tier PAYS, confidently, because the tier is still filling
and has not yet paid its transfer cost. A short Llama arm would have produced a wrong
result that looked entirely publishable. Llama's effect is also still GROWING at n=4,800
(-3,713 at 2,400), so its headline is run-length sensitive and probably an underestimate.

So: verify PER COMPARISON, never globally. This tool tells you which ones may be shortened;
it does not tell you that any of them may be.

Usage:  .venv/bin/python tools/power_check.py [pair ...]     # default: the standard set
        pair syntax  keep:bypass:label
"""
import json
import math
import os
import statistics as st
import sys

RES = "results/prefetch_ceiling"
DEFAULT = [
    ("belady_rec_v4", "bypass_v4c",  "Llama tier value"),
    ("q_none",        "q_bypass",    "Qwen tier value"),
    ("none_low2_v8",  "bypass_low2", "Llama conc=2 tier value"),
    ("bypass_v4c",    "gated_v4",    "gate vs never-fetch"),
    ("gpuonly_v4",    "gated_v4",    "gate vs no-tiers"),
]
NS = [600, 1200, 1600, 2400, 4800]


def rows(a):
    p = os.path.join(RES, f"{a}.json")
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return {r["index"]: r["ttft"] for r in json.load(f)["results"]
                if not r.get("error") and r.get("ttft") is not None}


def delta(keep, byp, upto=None):
    A, B = rows(keep), rows(byp)
    if A is None or B is None:
        return None
    c = sorted(set(A) & set(B))
    if upto:
        c = [i for i in c if i < upto]
    if len(c) < 30:
        return None
    d = [B[i] - A[i] for i in c]
    m = st.mean(d)
    se = st.stdev(d) / math.sqrt(len(d))
    return m * 1000, m / se, len(c)


def main(pairs):
    print("RETROSPECTIVE POWER CHECK — banked pairs truncated to the first N requests")
    print("(effect in ms, t) — recomputed from real data, not extrapolated\n")
    print(f"{'comparison':<26}" + "".join(f"{'n=' + str(n):>17}" for n in NS))
    verdicts = []
    for keep, byp, lab in pairs:
        full = delta(keep, byp)
        if full is None:
            print(f"{lab:<26}  (arms not banked)")
            continue
        line = f"{lab:<26}"
        cells = []
        for n in NS:
            r = delta(keep, byp, upto=n)
            cells.append(r)
            line += f"{(f'{r[0]:+.0f} t={r[1]:.1f}' if r else '—'):>17}"
        print(line)
        # A truncation is SAFE only if it keeps the sign AND stays significant.
        safe = None
        for n, r in zip(NS, cells):
            if r and (r[0] > 0) == (full[0] > 0) and abs(r[1]) >= 3:
                safe = n
                break
        first = next((r for r in cells if r), None)
        flip = first and (first[0] > 0) != (full[0] > 0)
        verdicts.append((lab, safe, flip, full))

    print("\nVERDICT PER COMPARISON")
    for lab, safe, flip, full in verdicts:
        if flip:
            print(f"  {lab:<26} *** DO NOT SHORTEN — sign flips at n={NS[0]} ***")
        elif safe and safe <= 1200:
            print(f"  {lab:<26} may shorten to n={safe} "
                  f"({4800 // safe}x faster, sign and significance hold)")
        else:
            print(f"  {lab:<26} needs n>={safe or 4800}")
    print("""
  Safe means: same SIGN as the full arm AND |t| >= 3. Both, because a truncation that
  keeps significance while flipping sign is worse than no measurement at all.""")


if __name__ == "__main__":
    args = sys.argv[1:]
    pairs = [tuple(a.split(":")) for a in args] if args else DEFAULT
    main(pairs)
