"""
sim_joint_bound.py -- how much is the PROMOTE decision worth, versus EVICT?

WHY THIS EXISTS. Every capture number this project has quoted is eviction-only:
`CacheEnv` consults the agent solely when a victim must be chosen, and has no
promote action at all. But the thesis -- "a learned policy that decides
promotion and eviction as ONE action under a shared bandwidth budget" -- rests
entirely on the joint decision, whose headroom has never been measured. This
measures it before we build on it.

WHAT SEPARATES THE TWO LEVERS. Promotion cannot turn a miss into a hit; it only
changes WHICH TIER serves a hit. So:

    evict lever    miss -> SSD hit    saves recompute minus an SSD read
    promote lever  SSD hit -> DRAM hit    saves an SSD read minus a DRAM read

THREE DRAM POLICIES, all over an identical SSD trajectory so the eviction
lever is held constant:

  lru       reactive promotion on an SSD hit, LRU eviction from DRAM.
            What a recency policy achieves.
  belady    reactive promotion on an SSD hit, furthest-next-use eviction.
            Best achievable WITHOUT prefetching ahead of need.
  oracle    every SSD-resident access counts as a DRAM hit -- i.e. unlimited
            bandwidth and perfect lookahead. Not achievable; it is the ceiling
            on what ANY promotion policy, joint or not, could ever be worth.

If `oracle` is small, the thesis has little room no matter how clever the
policy, and we learn that for the price of a CPU run rather than a quarter of
engineering.

COST MODEL. Only `--ms-recompute` is measured (1.79 ms/block, derived in the
spec from native-vs-tiered token counts). The tier read costs are DERIVED FROM
BANDWIDTH, not measured, and are the weakest part of this analysis -- a block
is 917,504 B, so ~0.30ms at ~3GB/s from NVMe and ~0.05ms at ~20GB/s from DRAM.
Treat the promote lever's absolute ms as indicative; the RATIO between levers
is what the decision rests on, and it is robust to these constants being off by
a factor of two.

WHAT THIS DELIBERATELY DOES NOT MODEL, and why the answer may understate:
prefetching can HIDE latency off the critical path rather than merely move
bytes (that is PCR's technique 3), and a joint policy's real value may lie in
NOT SPENDING bandwidth on blocks about to be evicted -- a contention saving
this serial cost model cannot express.
"""
from __future__ import annotations

import argparse
import json
from collections import OrderedDict
from heapq import heappop, heappush


def gpu_stage(requests, cap):
    """Blocks that MISS the GPU prefix cache -- the only ones reaching the tier.
    Mirrors CacheEnv._gpu_stage so the two agree on what the tier ever sees."""
    seq = []
    if cap <= 0:
        for blocks in requests:
            seq.extend(blocks)
        return seq
    cache: OrderedDict[str, None] = OrderedDict()
    for blocks in requests:
        for key in blocks:
            if key in cache:
                cache.move_to_end(key)
                continue
            seq.append(key)
            if len(cache) >= cap:
                cache.popitem(last=False)
            cache[key] = None
    return seq


def next_use(seq):
    """`nxt[i]` = position of the next access to seq[i], or len(seq)."""
    n = len(seq)
    nxt = [n] * n
    last: dict[str, int] = {}
    for i in range(n - 1, -1, -1):
        k = seq[i]
        nxt[i] = last.get(k, n)
        last[k] = i
    return nxt


def _evict_furthest(cache, heap):
    """Belady victim via a lazy-deletion max-heap.

    The obvious `max(cache, key=cache.__getitem__)` is O(capacity) PER
    EVICTION, which at 13,500 DRAM blocks over ~500k accesses is billions of
    operations -- the first version of this file never finished. Entries are
    pushed on every update and skipped on pop when stale, so each block is
    touched O(log n) amortised.
    """
    while heap:
        neg_nu, key = heappop(heap)
        cur = cache.get(key)
        if cur is not None and cur == -neg_nu:
            del cache[key]
            return key
    # Unreachable while the heap is a superset of the cache, which the two
    # call sites maintain by pushing on every insert and every refresh.
    return cache.popitem()[0]


def simulate(seq, nxt, ssd_cap, dram_cap):
    """One pass; SSD uses Belady so the eviction lever is identical across the
    three DRAM policies and only the promote lever varies."""
    n = len(seq)
    ssd: dict[str, int] = {}          # key -> next use
    ssd_heap: list = []
    dram_lru: OrderedDict[str, None] = OrderedDict()
    dram_bel: dict[str, int] = {}
    bel_heap: list = []
    out = {"miss": 0, "ssd_resident": 0,
           "dram_hit_lru": 0, "dram_hit_bel": 0}

    def bel_put(k, nu):
        dram_bel[k] = nu
        heappush(bel_heap, (-nu, k))
        if len(dram_bel) > dram_cap:
            _evict_furthest(dram_bel, bel_heap)

    for i in range(n):
        k, nu = seq[i], nxt[i]
        if k in ssd:
            out["ssd_resident"] += 1
            if k in dram_lru:
                out["dram_hit_lru"] += 1
                dram_lru.move_to_end(k)
            else:                                   # reactive promotion
                dram_lru[k] = None
                if len(dram_lru) > dram_cap:
                    dram_lru.popitem(last=False)
            if k in dram_bel:
                out["dram_hit_bel"] += 1
            bel_put(k, nu)
            ssd[k] = nu
            heappush(ssd_heap, (-nu, k))
        else:
            out["miss"] += 1
            if len(ssd) >= ssd_cap:
                victim = _evict_furthest(ssd, ssd_heap)
                dram_lru.pop(victim, None)
                dram_bel.pop(victim, None)
            ssd[k] = nu
            heappush(ssd_heap, (-nu, k))
            dram_lru[k] = None
            if len(dram_lru) > dram_cap:
                dram_lru.popitem(last=False)
            bel_put(k, nu)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/derived/loaded1200.jsonl")
    ap.add_argument("--gpu-blocks", type=int, default=1755)
    ap.add_argument("--tier-blocks", type=int, default=27000)
    ap.add_argument("--dram-blocks", type=int, default=13500)
    ap.add_argument("--requests", type=int, default=1200)
    ap.add_argument("--ms-recompute", type=float, default=1.79)
    ap.add_argument("--ms-ssd", type=float, default=0.30)
    ap.add_argument("--ms-dram", type=float, default=0.05)
    a = ap.parse_args()

    with open(a.trace) as f:
        reqs = [json.loads(line) for line in f]
    n_req = len(reqs)
    seq = gpu_stage(reqs, a.gpu_blocks)
    nxt = next_use(seq)
    print(f"trace {a.trace}: {n_req} requests, {len(seq):,} tier accesses, "
          f"{len({k for k in seq}):,} unique")
    print(f"tier={a.tier_blocks:,} dram={a.dram_blocks:,} gpu={a.gpu_blocks:,}\n")

    r = simulate(seq, nxt, a.tier_blocks, a.dram_blocks)
    res, miss = r["ssd_resident"], r["miss"]

    def ms(dram_hits):
        ssd_hits = res - dram_hits
        return (miss * a.ms_recompute + ssd_hits * a.ms_ssd
                + dram_hits * a.ms_dram) / n_req

    print(f"{'DRAM policy':<12}{'DRAM hits':>12}{'SSD hits':>11}{'misses':>10}"
          f"{'ms/req':>10}")
    for name, dh in (("lru", r["dram_hit_lru"]), ("belady", r["dram_hit_bel"]),
                     ("oracle", res)):
        print(f"{name:<12}{dh:>12,}{res - dh:>11,}{miss:>10,}{ms(dh):>10.1f}")

    promote_real = ms(r["dram_hit_lru"]) - ms(r["dram_hit_bel"])
    promote_max = ms(r["dram_hit_lru"]) - ms(res)
    evict = (a.ms_recompute - a.ms_ssd) * miss / n_req

    print(f"\nPROMOTE lever  realistic (lru->belady DRAM) : {promote_real:6.1f} ms/req")
    print(f"PROMOTE lever  ceiling   (lru->perfect     ) : {promote_max:6.1f} ms/req")
    print(f"EVICT   lever  for scale (every miss -> SSD ) : {evict:6.1f} ms/req")
    if evict:
        print(f"\nratio ceiling/evict = {promote_max / evict:.3f}")
    print("\nMeasured Belady TTFT edge over LRU, live, drift-corrected: 98.2 ms/req.")
    print("If the promote ceiling is a small fraction of the evict lever, the")
    print("joint-decision thesis has little room and should be rescoped BEFORE")
    print("any policy is built. See the header for what this model omits.")


if __name__ == "__main__":
    main()
