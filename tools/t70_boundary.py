#!/usr/bin/env python3
"""T70 — C10's QWEN BOUNDARY: does the wait rule start paying at a heavier load? (2026-09-10)

C10's headline is Llama-only. On Qwen the same final rule ties always-fetch (-23 +/- 11 ms, T47qwen), and the paper
writes that as "it does no harm on the light load" -- a hedge. This turns it into a boundary condition or into an
honest statement of scope, by measuring V = TTFT(always-fetch) - TTFT(wait rule) at two offered loads.

The analysis lives in a tool rather than in the runner's heredoc so it can be re-run off-engine against banked arms
(and so it can be tested). It prints the registration BEFORE any number.

  tools/t70_boundary.py --suffix s1 --model q --levels "8:4 32:8"
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASS_MS, PASS_T = 100.0, 3.0


def ttfts(arm):
    p = os.path.join(REPO, "results", "prefetch_ceiling", f"{arm}.json")
    if not os.path.exists(p):
        return {}
    rows = json.load(open(p))["results"]
    return {r["index"]: r["ttft"] for r in rows if not r.get("error") and r.get("ttft") is not None}


def paired(a, b):
    """V = mean(a) - mean(b) over the common indices, with its paired SE and t."""
    A, B = ttfts(a), ttfts(b)
    common = sorted(set(A) & set(B))
    if len(common) < 2:
        return None
    d = [A[i] - B[i] for i in common]
    V = st.mean(d)
    se = st.stdev(d) / math.sqrt(len(d))
    # A zero-variance paired difference means every request moved by the same amount: t is INFINITE with V's
    # sign, not nan. Real arms never do this, but nan compares False against every bar, so a perfect win would
    # have read as the registered null -- the failure mode is silent and in the direction of under-claiming.
    t = (V / se) if se else (math.copysign(float("inf"), V) if V else 0.0)
    return dict(V=V * 1000.0, se=se * 1000.0, t=t, n=len(common),
                mean_a=st.mean(A[i] for i in common) * 1000.0, mean_b=st.mean(B[i] for i in common) * 1000.0)


def lookup_delay(arm):
    """Mean of the milestone lookup delays the runner recorded for this arm (s/lookup)."""
    p = os.path.join(REPO, "logs", f"gate_v2_waits_{arm}.txt")
    if not os.path.exists(p):
        return None
    vals = [float(l.split()[1]) for l in open(p) if len(l.split()) == 2]
    return st.mean(vals) if vals else None


def deferral(arm):
    """(share, decisions) from the arm's serve log -- descriptive, never a gate on Qwen."""
    p = os.path.join(REPO, "logs", f"serve_standard_lru_{arm}.log")
    if not os.path.exists(p):
        return None, 0
    txt = open(p, errors="ignore").read()
    def mx(k):
        v = [int(x) for x in re.findall(r"\b%s=(\d+)" % k, txt)]
        return max(v) if v else 0
    d, f = mx("wait_defer"), mx("wait_fetch")
    return (100.0 * d / (d + f) if (d + f) else None), d + f


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--suffix", default="s1")
    ap.add_argument("--model", default="q")
    ap.add_argument("--levels", default="8:4 32:8")
    a = ap.parse_args(argv)
    levels = [tuple(int(x) for x in lv.split(":")) for lv in a.levels.split()]

    print("(T70) C10's QWEN BOUNDARY: the load at which the wait rule starts paying")
    print("  registration: V_L = mean TTFT(always-fetch) - mean TTFT(wait rule), paired on common indices.")
    print(f"  PASSES if V_L > +{PASS_MS:.0f} ms with t > {PASS_T:.0f} at SOME level -- C10 states 'the rule pays above")
    print("          load X and is free below it', a boundary rather than a hedge, and risk 4 closes.")
    print("  FAILS  if the rule ties or loses at EVERY level up to saturation -- C10's scope is Llama-class KV")
    print("          sizes, and the paper must SAY so rather than implying generality from one model.")
    print("  MANIPULATION CHECK gates the reading: the heavier level must actually be heavier (control TTFT up,")
    print("          tier lookup delay up). A tie at a level that was not heavier is INCONCLUSIVE, not a FAIL.")
    print("  load = (client concurrency, engine batch cap). The cap moves with the client because vLLM reports")
    print("          this config's own ceiling: 'GPU KV cache size: 65,536 tokens / Maximum concurrency for")
    print("          8,192 tokens per request: 8.00x' -- so batch 8 IS saturation here, not a chosen number.")
    print()

    rows, ok = [], True
    for conc, seqs in levels:
        keep = f"t70_keep_{a.suffix}c{conc}{a.model}"
        wait = f"t70_wait_{a.suffix}c{conc}{a.model}"
        r = paired(keep, wait)
        if r is None:
            print(f"  level conc={conc:<3} seqs={seqs}: MISSING ({keep} / {wait} did not both bank)")
            ok = False
            continue
        share, dec = deferral(wait)
        r.update(conc=conc, seqs=seqs, keep=keep, wait=wait, share=share, dec=dec,
                 lk_keep=lookup_delay(keep), lk_wait=lookup_delay(wait))
        rows.append(r)
        sh = "n/a" if share is None else f"{share:.1f}%"
        print(f"  level conc={conc:<3} seqs={seqs}   always-fetch {r['mean_a']:>7.0f} ms   wait rule {r['mean_b']:>7.0f} ms"
              f"   n={r['n']}")
        print(f"      V = always-fetch minus wait (+ = the RULE is faster): {r['V']:+.0f} +/- {r['se']:.0f} ms, t={r['t']:+.1f}")
        print(f"      tier lookup delay: always-fetch {r['lk_keep']} s, wait {r['lk_wait']} s"
              f"   |   deferral share {sh} of {dec} decisions (reported, not gated)")

    if not rows:
        print("\n  VERDICT: NO DATA -- no level has both arms banked.")
        return 1

    # ---- manipulation check: the heavier level must be heavier, on the CONTROL arms (the rule cannot flatter it)
    base, heavy = rows[0], rows[-1]
    heavier = None
    if len(rows) > 1:
        d_ttft = heavy["mean_a"] - base["mean_a"]
        d_lk = (None if (heavy["lk_keep"] is None or base["lk_keep"] is None)
                else heavy["lk_keep"] - base["lk_keep"])
        heavier = d_ttft > 0 and (d_lk is None or d_lk > 0)
        print()
        print(f"  MANIPULATION CHECK on the always-fetch controls: conc {base['conc']} -> {heavy['conc']} moved TTFT "
              f"{d_ttft:+.0f} ms and the lookup delay {'n/a' if d_lk is None else f'{d_lk:+.2f} s'} "
              f"-- {'the heavier level IS heavier' if heavier else 'THE LOAD DID NOT RISE'}")

    # ---- out-of-session corroboration. T47qwen's banked pair is the same rule against the same always-fetch
    # control on the same workload and drive, at the light level, under a code sha from 09-06. It is NOT one of
    # the sweep's points -- the sweep's content is the difference BETWEEN levels and that difference must not
    # straddle a code change -- but it says whether this session's light level reproduces.
    c = paired("belady_rec_g7q", "wait_g7q")
    if c is not None:
        print()
        print(f"  corroboration (out of session, T47qwen 09-06, conc 8): V = {c['V']:+.0f} +/- {c['se']:.0f} ms, "
              f"t={c['t']:+.1f}, n={c['n']}")
        if rows and rows[0]["conc"] == 8:
            print(f"      this session's conc 8: {rows[0]['V']:+.0f} +/- {rows[0]['se']:.0f} ms -- "
                  f"{'reproduces' if abs(rows[0]['V'] - c['V']) < 2 * (rows[0]['se'] + c['se']) else 'DOES NOT reproduce'}")

    winners = [r for r in rows if r["V"] > PASS_MS and r["t"] > PASS_T]
    losers = [r for r in rows if r["V"] < -PASS_MS and r["t"] < -PASS_T]
    print()
    if winners:
        w = min(winners, key=lambda r: r["conc"])
        print(f"  VERDICT: PASS -- the rule pays at concurrency {w['conc']} ({w['V']:+.0f} +/- {w['se']:.0f} ms, "
              f"t={w['t']:+.1f}). C10 can state a BOUNDARY: the rule pays at and above this load on Qwen and is")
        print("           free below it. Risk 4 closes; the 'no harm on the light load' hedge is replaced by a")
        print("           scope condition that a reviewer can check.")
    elif losers and len(losers) == len(rows):
        detail = ", ".join("conc {}: {:+.0f} ms".format(r["conc"], r["V"]) for r in rows)
        print(f"  VERDICT: FAIL CONDITION MET -- the rule LOSES at every level measured ({detail}).")
        print("           C10 must be scoped to Llama-class KV sizes and say so.")
    elif len(rows) > 1 and heavier is False:
        print("  VERDICT: INCONCLUSIVE -- the manipulation check failed: the heavier level was not heavier, so a tie")
        print("           there is evidence about the workload, not about the rule. Re-run with a load that moves.")
    else:
        print("  VERDICT: REGISTERED NULL -- the rule neither pays nor harms at any load this engine can reach "
              f"(up to concurrency {heavy['conc']} against its own KV ceiling of {heavy['seqs']} sequences).")
        print("           This is a RESULT and it is the honest one: C10's benefit is a property of Llama-class KV")
        print("           sizes (0.5 MB/token), not of load. On a 56 KB/token GQA model the read is cheap enough")
        print("           that deferring it never buys a prefill, at any concurrency the engine's KV budget allows.")
        print("           The paper states that as a scope condition, and risk 4 closes with a boundary on the")
        print("           MODEL axis rather than the load axis.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
