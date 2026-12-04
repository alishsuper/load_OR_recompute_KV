"""How much of the KV tier's WRITE volume is avoidable?

WHY THIS EXISTS. The live runs write 7.14 TB (baseline) to 8.77 TB (trough) of
KV blocks per 4,800-request run -- ~30 TB/day, enough to exhaust a 1-DWPD NVMe
in weeks -- while the tier's READS were measured net-negative (+2.163s vs simply
recomputing). So we pay write bandwidth to maintain a tier whose reads do not
pay for themselves. This prices the obvious question BEFORE building a policy:
what fraction of those writes were never read at all?

A store that is evicted without ever being read is pure waste: skipping it saves
a write AND frees capacity for a block that would have been read, so removing it
cannot reduce hits. `wasted/stores` is therefore a valid LOWER bound on the write
reduction any store-admission policy could achieve.

Model: GPU prefix cache (LRU, capacity G) absorbs the hot set; only its misses
reach the tier, matching vLLM's external-hit-rate definition. The tier is LRU
with capacity T; a tier miss is recomputed and then stored.

Usage: .venv/bin/python sim_write_bound.py [--trace PATH] [--limit N]
"""
from __future__ import annotations

import argparse
import json
from collections import OrderedDict

from sim_tier_bound import gpu_stage


def load_derived(path: str, limit: int | None = None) -> list[str]:
    seq: list[str] = []
    with open(path) as f:
        for i, line in enumerate(f):
            if limit is not None and i >= limit:
                break
            seq.extend(json.loads(line))
    return seq


def tier_pass(residue: list[str], cap: int, skip: set[int] | None = None):
    """One LRU pass over the tier. Returns (stores, loads, wasted, skipped).

    `skip` holds positions in `residue` whose store is suppressed (the oracle
    pass). A stored entry carries a read flag; if it is evicted still False, the
    write bought nothing.
    """
    tier: OrderedDict[str, bool] = OrderedDict()
    stores = loads = wasted = skipped = 0
    for i, k in enumerate(residue):
        if k in tier:
            loads += 1
            tier[k] = True
            tier.move_to_end(k)
            continue
        if skip is not None and i in skip:
            skipped += 1
            continue
        stores += 1
        if len(tier) >= cap:
            _, was_read = tier.popitem(last=False)
            if not was_read:
                wasted += 1
        tier[k] = False
    wasted += sum(1 for v in tier.values() if not v)
    return stores, loads, wasted, skipped


def wasted_positions(residue: list[str], cap: int) -> set[int]:
    """Positions whose store is never read before eviction (oracle knowledge)."""
    tier: OrderedDict[str, int] = OrderedDict()   # key -> position that stored it
    read: dict[int, bool] = {}
    for i, k in enumerate(residue):
        if k in tier:
            read[tier[k]] = True
            tier.move_to_end(k)
            continue
        if len(tier) >= cap:
            tier.popitem(last=False)
        tier[k] = i
        read.setdefault(i, False)
    return {p for p, r in read.items() if not r}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/derived/hiloc4800L.jsonl")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()

    seq = load_derived(a.trace, a.limit)
    uniq = len(set(seq))
    print(f"trace: {a.trace}")
    print(f"  {len(seq):,} block refs, {uniq:,} unique (reuse {1-uniq/len(seq):.1%})\n")

    print(f"{'GPU cap':>8} {'tier cap':>9} {'ext_hit':>8} {'stores':>10} {'loads':>10} "
          f"{'wasted':>10} {'waste%':>7} | {'oracle_stores':>13} {'oracle_loads':>12} {'write_cut':>10}")
    for gcap in (4096, 8320):  # NB: 8320 = DRAM tier (65GiB/8MiB), 4096 = GPU KV (16GiB x TP2). Verified 2026-08-18.
        residue, ghits = gpu_stage(seq, gcap)
        for tcap in (12800, 25600, 51200):
            stores, loads, wasted, _ = tier_pass(residue, tcap)
            ext = loads / len(residue) if residue else 0.0
            skip = wasted_positions(residue, tcap)
            o_stores, o_loads, _, o_skipped = tier_pass(residue, tcap, skip=skip)
            cut = 1 - o_stores / stores if stores else 0.0
            print(f"{gcap:>8} {tcap:>9} {ext:>7.1%} {stores:>10,} {loads:>10,} "
                  f"{wasted:>10,} {wasted/stores:>6.1%} | {o_stores:>13,} {o_loads:>12,} "
                  f"{cut:>9.1%}")


if __name__ == "__main__":
    main()


# --- heuristics: does a TRIVIAL rule already capture the oracle's prize? ------
# This is the check that killed lanes 1-4: if a one-line rule gets most of the
# way, there is nothing for a learner to do. Run: --heuristics
def heuristic_pass(residue, cap, rule, ghost_cap=200000):
    """rule='always' | 'second_touch' | 'third_touch'.

    second_touch keeps a bounded 'ghost' set of keys seen-but-not-stored, the
    standard admission trick: a key is admitted only on its 2nd miss.
    """
    tier: OrderedDict[str, bool] = OrderedDict()
    ghost: OrderedDict[str, int] = OrderedDict()
    stores = loads = wasted = 0
    need = {"always": 1, "second_touch": 2, "third_touch": 3}[rule]
    for k in residue:
        if k in tier:
            loads += 1
            tier[k] = True
            tier.move_to_end(k)
            continue
        seen = ghost.get(k, 0) + 1
        ghost[k] = seen
        ghost.move_to_end(k)
        if len(ghost) > ghost_cap:
            ghost.popitem(last=False)
        if seen < need:
            continue
        stores += 1
        if len(tier) >= cap:
            _, was_read = tier.popitem(last=False)
            if not was_read:
                wasted += 1
        tier[k] = False
    wasted += sum(1 for v in tier.values() if not v)
    return stores, loads, wasted


def heuristics_main(trace, limit, gcap=8320, tcap=51200):
    seq = load_derived(trace, limit)
    residue, _ = gpu_stage(seq, gcap)
    base_s, base_l, base_w, _ = tier_pass(residue, tcap)
    skip = wasted_positions(residue, tcap)
    o_s, o_l, _, _ = tier_pass(residue, tcap, skip=skip)
    print(f"\n=== store-admission rules (GPU cap {gcap}, tier cap {tcap}) ===")
    print(f"{'rule':>16} {'stores':>11} {'loads':>11} {'write_cut':>10} {'load_change':>12}")
    print(f"{'always (current)':>16} {base_s:>11,} {base_l:>11,} {'--':>10} {'--':>12}")
    for rule in ("second_touch", "third_touch"):
        s, l, _ = heuristic_pass(residue, tcap, rule)
        print(f"{rule:>16} {s:>11,} {l:>11,} {1-s/base_s:>9.1%} {l/base_l-1:>11.1%}")
    print(f"{'ORACLE':>16} {o_s:>11,} {o_l:>11,} {1-o_s/base_s:>9.1%} {o_l/base_l-1:>11.1%}")
    gap = (o_s - min(o_s, heuristic_pass(residue, tcap, 'second_touch')[0]))
    print(f"\ngap between best heuristic and oracle = {gap:,} stores "
          f"({100*gap/base_s:.1f} pp of baseline writes) <- this is RL's room")
