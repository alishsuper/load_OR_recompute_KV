#!/usr/bin/env python3
"""T142 -- the coin on Llama-3-8B, the model between the two: the registered reading.

    tools/t142_analysis.py lm_j1              (one session: PENDING)
    tools/t142_analysis.py lm_j1 lm_j2        (both: the registered verdict)

REGISTERED 2026-10-05, before any arm ran (docs/notes/t142_llama3_coin_2026-10-05.md). KV cache per token: Qwen2.5 57,344 B,
Llama-3-8B 131,072 B, Llama-2 524,288 B. At the anchor load, per hit token, loading is faster by 207-320 us on Qwen2.5 (T137,
its 7,936-token hits) and slower by 238-282 us on Llama-2 (T136, the slope over its hit lengths); one effective load rate of
about 0.8 GB/s reproduces both, and puts Llama-3 at about 164 us/token to load.

  d = mean TTFT(loaded) - mean TTFT(recomputed) per cell, on hits with SSD chunks (hS > 0); interval d +/- 1.96 se;
  g = d / the mean hit length of those hits, in us per token.
  (a) anchor load: loading is faster in every cell     -- d's interval wholly below zero;
  (b) the session's mean anchor g lies BETWEEN the two models' means (QWEN_G, LLAMA2_G): the three order by KV bytes per token;
  (c) under deep waiting g moves toward zero or beyond -- g(deep) > g(anchor) in a (length, B) pair.
  A pair FLIPS if d under deep waiting is wholly above zero (recompute faster): reported whenever it occurs.
  CONFIRMS the ordering: in BOTH sessions (a) holds in every anchor cell, (b) holds, and (c) holds in at least 3 of 4 pairs.
  REFUTES the ordering: in BOTH sessions the mean anchor g is outside (QWEN_G, LLAMA2_G).
  INCONCLUSIVE otherwise.
  VALID per arm as T136's coin arm AND at least MIN_SSD hits with SSD chunks on each coin side. CPU-only hits (the 16 GB CPU
  tier holds four times as many of Llama-3's tokens as of Llama-2's) are tabulated beside the SSD hits and never enter the verdict.
"""
from __future__ import annotations

import argparse
import os
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t136_analysis as A  # noqa: E402

LENGTHS = (("s", "hiloc4800T3S"), ("l", "hiloc4800T3L"))
LOADS = ("s8", "s32")
BATCHES = (4, 8)
MIN_SSD = 15
KV_BYTES = {"Qwen2.5-7B": 57344, "Llama-3-8B": 131072, "Llama-2-7B": 524288}
QWEN_G = -258.0        # us per hit token at the anchor load: T137's four 7,936-token cells, -1,645 / -1,991 / -2,540 / -2,026 ms
LLAMA2_G = 260.0       # T136's slope of d on hit length at the anchor load, both sessions: +238 (B=4), +282 (B=8)
LOAD_RATE_BPS = 0.8e9  # the one effective load rate that reproduces both models' gaps

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def cells(prefix):
    return [(f"{prefix}{lab}_{ld}b{b}", lab, wl, ld, b) for lab, wl in LENGTHS for ld in LOADS for b in BATCHES]


def predicted_load_us(model):
    return KV_BYTES[model] / LOAD_RATE_BPS * 1e6


def split(r):
    """(ssd_rows, cpu_rows): [(heads, ttft_ms, hit_tokens)] for hits with / without SSD chunks, joined by request id."""
    ssd, cpu = [], []
    for rid, d in r["dec"].items():
        t = r["feed"].get(rid)
        if t is None or d["beyond"] <= 0:
            continue
        (ssd if d["hS"] > 0 else cpu).append((d["heads"], t * 1e3, d["beyond"]))
    return ssd, cpu


def diff(rows):
    """{d, lo, hi, g, nh, nt, hit} or None when a coin side has fewer than MIN_SSD requests."""
    h = [t for heads, t, _ in rows if heads]; tl = [t for heads, t, _ in rows if not heads]
    if len(h) < MIN_SSD or len(tl) < MIN_SSD:
        return None
    d = st.mean(h) - st.mean(tl)
    se = (st.variance(h) / len(h) + st.variance(tl) / len(tl)) ** 0.5
    hit = st.mean(n for _, _, n in rows)
    return {"d": d, "lo": d - 1.96 * se, "hi": d + 1.96 * se, "g": 1000.0 * d / hit, "nh": len(h), "nt": len(tl), "hit": hit}


def session_findings(per):
    """per: {(length, B, load): diff-dict or None} -> {'a': bool, 'b': bool, 'c': n pairs, 'g_anchor': mean, 'flips': [...], 'open': n}."""
    anchors = [per.get((lab, b, "s8")) for lab, _ in LENGTHS for b in BATCHES]
    have = [x for x in anchors if x is not None]
    a_ok = len(have) == len(anchors) and all(x["hi"] < 0 for x in have)
    g_anchor = st.mean(x["g"] for x in have) if have else None
    b_ok = g_anchor is not None and QWEN_G < g_anchor < LLAMA2_G
    c_n, flips, opened = 0, [], 0
    for lab, _ in LENGTHS:
        for b in BATCHES:
            an, dp = per.get((lab, b, "s8")), per.get((lab, b, "s32"))
            if an is None or dp is None:
                opened += 1; continue
            if dp["g"] > an["g"]:
                c_n += 1
            if dp["lo"] > 0:
                flips.append((lab, b))
    return {"a": a_ok, "b": b_ok, "c": c_n, "g_anchor": g_anchor, "flips": flips, "open": opened}


def verdict(findings):
    """findings: [session_findings, ...] -> (word, reasons)."""
    if not findings:
        return "INCONCLUSIVE", ["no session"]
    reasons = []
    for k, f in enumerate(findings, 1):
        g = "-" if f["g_anchor"] is None else f"{f['g_anchor']:+.0f}"
        reasons.append(f"session {k}: (a) {'holds' if f['a'] else 'does not hold'}; mean anchor g {g} us/token against "
                       f"{QWEN_G:+.0f} (Qwen2.5) and {LLAMA2_G:+.0f} (Llama-2): (b) {'holds' if f['b'] else 'does not hold'}; "
                       f"(c) in {f['c']} of 4 pairs" + (f"; FLIPS under deep waiting: {f['flips']}" if f["flips"] else ""))
    if all(f["a"] and f["b"] and f["c"] >= 3 for f in findings):
        return "CONFIRMS the ordering by KV size, the gap closing under load", reasons
    if all(f["g_anchor"] is not None and not (QWEN_G < f["g_anchor"] < LLAMA2_G) for f in findings):
        return "REFUTES the ordering by KV size", reasons
    return "INCONCLUSIVE", reasons


def session(prefix, root=None, out=print):
    arms = [A.read_arm(c, root) for c in cells(prefix)]
    _, bad = A.validity(arms)
    per = {}
    for r in arms:
        if not r["banked"]:
            continue
        ssd, cpu = split(r)
        ds, dc = diff(ssd), diff(cpu)
        if ds is None:
            bad.append(f"{r['arm']} has fewer than {MIN_SSD} SSD hits on a coin side")
        per[(r["len"], r["B"], r["load"])] = ds
        s = r["sched"]
        fmt = lambda x: "-" if x is None else (f"{x['d']:+7,.0f} ms [{x['lo']:+,.0f}, {x['hi']:+,.0f}]  g {x['g']:+5.0f} us/token "   # noqa: E731
                                               f"(hit {x['hit']:,.0f}; {x['nh']}/{x['nt']})")
        out(f"  {r['arm']:<16} B={r['B']} {r['load']:<4} p {s['p_us']:>4} us/token  decisions {s['decisions']:>4}  SSD hits: {fmt(ds)}   CPU-only: {fmt(dc)}")
    word = "VALID" if not bad else "INVALID"
    out(f"== {prefix}: {word}" + ("" if not bad else "\n   " + "\n   ".join(bad)))
    return word, session_findings(per), per


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("(T142) REGISTERED " + REGISTRATION)
    print("\nthe registration's arithmetic at %.1f GB/s: " % (LOAD_RATE_BPS / 1e9)
          + ", ".join(f"{m} {predicted_load_us(m):.0f} us/token to load" for m in KV_BYTES))
    found, valid = [], True
    for p in a.prefixes:
        word, f, _ = session(p, a.root)
        valid = valid and word == "VALID"
        found.append(f)
    v, reasons = verdict(found)
    if len(a.prefixes) < 2:
        v = "PENDING (one session; the verdict needs both)"
    print(f"\nVERDICT: {v if valid else 'NOT JUDGED -- a session is INVALID'}")
    for r in reasons:
        print("  " + r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
