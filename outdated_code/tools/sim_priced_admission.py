#!/usr/bin/env python3
"""T55 step 1 (2026-09-07): does the PRICED admission criterion admit different blocks than the touch counter?

WHY. C11 says a KV write is worth P(reuse) x (recompute - read), but the shipped rule is `seen[k] >= 2` -- a pure reuse
count with a tuned constant (bounded_fs_tier.py:1091-1093, risk 20). T55 would implement the priced form live: 9 work
hours, 8 machine hours, serving-path code. This step is the registered gate on that spend: if the two criteria admit
almost the same blocks, TTFT cannot tell them apart and the live arm is not worth running.

WHAT IT DOES, off-engine, on the same trace and tier model as tools/sim_write_bound.py (which produced C11's figures):
  1. P(reuse | k) -- measured, not assumed: of the keys that have missed the tier k times, what fraction miss again?
  2. The price. Every tier block here is the same size, so recompute_s, read_s and write_s are per-block CONSTANTS and
         admit iff P(reuse | k) x (recompute_s - read_s) > write_s
     reduces to a threshold on the reuse probability, theta = write_s / (recompute_s - read_s), and -- since P(reuse|k)
     rises with k -- to "k >= k*". The priced rule is therefore ANOTHER touch counter whose constant is derived from
     measurements instead of chosen. That is the honest form of the claim, and this tool reports k* for the measured
     timings rather than asserting it.
  3. Disagreement: the share of store decisions where touch>=2 and the priced rule differ. T55's registration needs
     >= 10% for the live arm to be worth running.
  4. The guard branch: recompute_s <= read_s means reading back cannot pay however certain the reuse, so nothing is
     admitted. On a saturated consumer SSD that branch is not hypothetical, which is the point of pricing at all.

TIMINGS come from the measured runs, not from a spec sheet (--recompute-us-per-token, --read-mbps, --write-mbps), and
the tool sweeps them, because the live rule would recompute the price continuously from the same measured quantities
the fetch rule already uses.

Usage: .venv/bin/python3 tools/sim_priced_admission.py [--trace PATH] [--limit N] [--json OUT]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import OrderedDict

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.dirname(_HERE))                     # sim_tier_bound lives at the repo root
from sim_write_bound import load_derived                      # noqa: E402
from sim_tier_bound import gpu_stage                          # noqa: E402

BLOCK_TOKENS = 16                                              # vLLM block granularity
KV_BYTES_PER_TOKEN = 512 * 1024                                # Llama-2-7B: 2 x 32 layers x 32 heads x 128 dim x 2 B
BLOCK_BYTES = BLOCK_TOKENS * KV_BYTES_PER_TOKEN                # 8 MB


def reuse_by_sighting(residue, cap, ghost_cap=200000, kmax=6):
    """P(reuse | k): among keys whose k-th tier MISS we have just seen, how many miss again later?

    Measured on the same residue the tier sees (GPU-stage misses), with the same bounded ghost list the live rule uses.
    A key's k-th miss is 'reused' if the key misses again at any later point in the trace.

    The LAST row is truncated by construction -- a (kmax+1)-th miss is not counted, so P(reuse | kmax) would read 0 --
    so the table is computed to kmax+1 and returned to kmax. (Found 09-07: the first run printed a bogus 0.0% tail and
    made the curve look non-monotone.)
    """
    seen: "OrderedDict[str, int]" = OrderedDict()
    top = kmax + 1
    total = [0] * (top + 2)           # k -> times a k-th miss happened
    tier: "OrderedDict[str, bool]" = OrderedDict()
    for k in residue:
        if k in tier:
            tier.move_to_end(k)
            continue
        n = seen.get(k, 0) + 1
        seen[k] = n
        seen.move_to_end(k)
        if len(seen) > ghost_cap:
            seen.popitem(last=False)
        if n <= top:
            total[n] += 1
        tier[k] = False
        if len(tier) > cap:
            tier.popitem(last=False)
    # a k-th miss was "reused" exactly when the same key later reaches k+1
    return {n: ((total[n + 1] / total[n]) if total[n] else 0.0, total[n]) for n in range(1, kmax + 1)}


def priced_pass(residue, cap, theta, ghost_cap=200000, counter_need=2):
    """Admit iff P(reuse | k) > theta, with P measured online exactly as a live rule would have to estimate it.

    Returns (stores, loads, disagreements, decisions, priced_k_star). Disagreement is counted per store DECISION:
    the two rules are asked the same question and their answers compared, while the PRICED one acts.
    """
    tier: "OrderedDict[str, bool]" = OrderedDict()
    ghost: "OrderedDict[str, int]" = OrderedDict()
    hits_at = {}                       # k -> [reused, total] running estimate of P(reuse | k)
    stores = loads = decisions = disagree = 0
    for k in residue:
        if k in tier:
            loads += 1
            tier[k] = True
            tier.move_to_end(k)
            continue
        n = ghost.get(k, 0) + 1
        ghost[k] = n
        ghost.move_to_end(k)
        if len(ghost) > ghost_cap:
            ghost.popitem(last=False)
        # online estimate: this key reaching n proves its (n-1)-th miss was reused
        if n >= 2:
            r = hits_at.setdefault(n - 1, [0, 0]); r[0] += 1; r[1] += 1
        r = hits_at.setdefault(n, [0, 0]); r[1] += 1
        p = (hits_at[n][0] / hits_at[n][1]) if hits_at[n][1] else 0.0
        priced_admit = p > theta
        counter_admit = n >= counter_need
        decisions += 1
        if priced_admit != counter_admit:
            disagree += 1
        if not priced_admit:
            continue
        stores += 1
        if len(tier) >= cap:
            tier.popitem(last=False)
        tier[k] = False
    k_star = next((n for n in sorted(hits_at) if hits_at[n][1] and hits_at[n][0] / hits_at[n][1] > theta), None)
    return stores, loads, disagree, decisions, k_star


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/derived/hiloc4800L.jsonl")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--gpu-cap", type=int, default=8320)
    ap.add_argument("--tier-cap", type=int, default=51200)
    ap.add_argument("--recompute-us-per-token", type=float, default=250.0, help="T30/T36 measured 233-320 on Llama-2")
    ap.add_argument("--read-mbps", type=float, default=1000.0, help="T30 measured 483-1,706 MB/s per load")
    ap.add_argument("--write-mbps", type=float, default=1000.0)
    ap.add_argument("--kv-bytes-per-token", type=float, default=float(KV_BYTES_PER_TOKEN),
                    help="Llama-2-7B MHA: 524,288. Qwen2.5-7B GQA (28 layers, 4 KV heads, dim 128): 57,344")
    ap.add_argument("--sweep", action="store_true", help="price the two models we serve across the measured rate range")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()

    print(__doc__.split("WHY.")[0].strip())
    seq = load_derived(a.trace, a.limit)
    residue, _ = gpu_stage(seq, a.gpu_cap)
    print(f"trace {a.trace}: {len(seq):,} block references, {len(residue):,} reach the tier (GPU cap {a.gpu_cap})")

    print("\n=== P(reuse | k), measured on this trace ===")
    tbl = reuse_by_sighting(residue, a.tier_cap)
    for n, (p, tot) in tbl.items():
        print(f"  k={n}: P(another miss) = {p:6.1%}   over {tot:>9,} k-th misses")

    block_bytes = BLOCK_TOKENS * a.kv_bytes_per_token
    recompute_s = BLOCK_TOKENS * a.recompute_us_per_token / 1e6
    read_s = block_bytes / (a.read_mbps * 1e6)
    write_s = block_bytes / (a.write_mbps * 1e6)
    if a.sweep:
        print("\n=== the price PER TOKEN, both models, over the measured rate range ===")
        print("  the criterion's guard is recompute <= read: a tier whose read loses to the recompute can never pay for a write")
        print(f"  {'model':<26}{'KV B/token':>11}{'recompute us/token':>20}{'read us/token @1 GB/s':>23}{'@1.7':>7}{'@3.5':>7}   verdict at 1 GB/s")
        for name, kvb, rus in (("Llama-2-7B (MHA)", 524288.0, 250.0), ("Qwen2.5-7B (GQA, 4 KV heads)", 57344.0, 300.0)):
            r1, r17, r35 = kvb / 1e9 * 1e6, kvb / 1.7e9 * 1e6, kvb / 3.5e9 * 1e6
            verdict = "read LOSES to recompute -> admit nothing" if r1 >= rus else "read pays -> the price is a real threshold"
            print(f"  {name:<26}{kvb:>11,.0f}{rus:>20.0f}{r1:>23.0f}{r17:>7.0f}{r35:>7.0f}   {verdict}")
        print("  (this is C10's model-dependent sign, restated on the write side: T34a Llama the tier costs 1.8 s, T34b Qwen it saves 1.4 s)")
    print(f"\n=== the price, per {block_bytes / 1e6:.1f} MB block ({a.kv_bytes_per_token / 1024:.0f} KB/token) ===")
    print(f"  recompute {recompute_s * 1e3:6.1f} ms   read {read_s * 1e3:6.1f} ms   write {write_s * 1e3:6.1f} ms")
    out = {"trace": a.trace, "residue": len(residue), "reuse_table": {str(k): v for k, v in tbl.items()},
           "recompute_ms": recompute_s * 1e3, "read_ms": read_s * 1e3, "write_ms": write_s * 1e3}
    if recompute_s <= read_s:
        print("  recompute <= read: the criterion admits NOTHING -- reading the block back cannot pay, however certain")
        print("  the reuse. On this drive under load that is the measured regime, not a corner case.")
        out.update(theta=None, k_star=None, degenerate=True)
    else:
        theta = write_s / (recompute_s - read_s)
        print(f"  theta = write / (recompute - read) = {theta:.3f}  -> admit iff P(reuse | k) > {theta:.1%}")
        k_star = next((n for n, (p, _) in tbl.items() if p > theta), None)
        print(f"  implied k* = {k_star}   (the counter's constant is 2)")
        out.update(theta=theta, k_star=k_star, degenerate=False)
        s, l, dis, dec, ks = priced_pass(residue, a.tier_cap, theta)
        share = dis / dec if dec else 0.0
        print("\n=== priced vs touch>=2, run online over the same decisions ===")
        print(f"  priced: {s:,} stores, {l:,} loads;  disagreement {dis:,} of {dec:,} store decisions = {share:.1%}")
        print(f"  T55 gate: the live arm is worth running only at >= 10% disagreement -> "
              f"{'RUN IT' if share >= 0.10 else 'DO NOT RUN IT (TTFT cannot distinguish the two rules)'}")
        out.update(priced_stores=s, priced_loads=l, disagreements=dis, decisions=dec, disagreement_share=share,
                   verdict=("run" if share >= 0.10 else "skip"))
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)
        print(f"\nwrote {a.json}")


if __name__ == "__main__":
    main()
