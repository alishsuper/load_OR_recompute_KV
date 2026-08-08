"""
How much TTFT is available to ANY tier eviction policy, ever?

WHY THIS EXISTS. Every policy comparison so far landed within 0.003s of LRU.
The cause was found on 2026-08-07: vLLM's FileSystemTierManager has no capacity
and no eviction, so the SSD tier accumulates the entire working set (26,183
files = 99.9% of the 26,203-block unique set, from ONE run). A DRAM eviction
therefore never causes a recompute -- it only demotes a hit from DRAM speed to
SSD speed. The policies were competing over hit LATENCY, not hit RATE.

Bounding the SSD tier is the proposed fix, but bounding it can only ever make
coverage WORSE than it is today (today the tier is infinite). The research claim
becomes "under realistic bounded storage, a good policy retains more of the
achievable coverage than LRU does". This script prices that claim BEFORE we
build it: at each total tier capacity, how far is LRU from Belady's optimum?

That gap is the upper bound on what an RL agent can win. If it is small, no
amount of policy engineering saves the project and the workload itself has to
change.

FIDELITY / LIMITS. This models cache MEMBERSHIP only -- which blocks are
resident, hence which prefills are avoided. It deliberately does NOT model the
DRAM-vs-SSD split, because the measurements already showed that split is worth
~0.003s. It is an upper bound in two further ways: Belady is clairvoyant, and
the GPU stage is modelled as plain LRU over block hashes rather than vLLM's
actual prefix-tree eviction.

Usage: PYTHONPATH=. .venv/bin/python3 sim_tier_bound.py
"""
from __future__ import annotations

import argparse
import heapq
from collections import OrderedDict

from sim_bayesian_ties import load_traces

INF = float("inf")

# Marginal cost of a recomputed block, derived empirically rather than assumed.
# Native vLLM (no tiering) recomputes ~82% of prompt tokens at TTFT 1.214s;
# tiering at a 1.5GB GPU cache recomputes ~64.8% at 1.083s. That is 1,170 fewer
# recomputed tokens per 6.8k-token request buying 131ms, i.e. 0.112 ms/token, or
# 1.79 ms per 16-token block. Using the measured slope keeps the ms column
# anchored to this machine instead of to a hardware datasheet.
MS_PER_BLOCK = 16 * 0.112


def lru_misses(seq: list[bytes], cap: int) -> int:
    """Misses for an LRU cache of `cap` blocks. cap<=0 means every access misses."""
    if cap <= 0:
        return len(seq)
    cache: OrderedDict[bytes, None] = OrderedDict()
    misses = 0
    for k in seq:
        if k in cache:
            cache.move_to_end(k)
            continue
        misses += 1
        if len(cache) >= cap:
            cache.popitem(last=False)
        cache[k] = None
    return misses


def belady_misses(seq: list[bytes], cap: int) -> int:
    """Misses for the optimal (clairvoyant MIN) policy: evict the block whose
    next use is furthest in the future."""
    if cap <= 0:
        return len(seq)
    # next_use[i] = index of the next access to seq[i] after i, else INF.
    next_use: list[float] = [INF] * len(seq)
    seen: dict[bytes, int] = {}
    for i in range(len(seq) - 1, -1, -1):
        next_use[i] = seen.get(seq[i], INF)
        seen[seq[i]] = i

    cache: dict[bytes, float] = {}
    # Lazy-deletion heap: entries go stale when a key's next_use is updated on a
    # later access, so validate against `cache` before honouring a pop.
    heap: list[tuple[float, bytes]] = []
    misses = 0
    for i, k in enumerate(seq):
        if k not in cache:
            misses += 1
            if len(cache) >= cap:
                while heap:
                    negn, kk = heapq.heappop(heap)
                    if cache.get(kk) == -negn:
                        del cache[kk]
                        break
        cache[k] = next_use[i]
        heapq.heappush(heap, (-next_use[i], k))
    return misses


def gpu_stage(seq: list[bytes], cap: int) -> tuple[list[bytes], int]:
    """Run the GPU prefix cache first; return (misses passed to the tiers, hits).

    Only GPU misses ever reach the offload tiers -- vLLM computes the external
    hit rate over exactly this residue (scheduler.py:782), so the tier stage
    must see the same sequence.
    """
    if cap <= 0:
        return list(seq), 0
    cache: OrderedDict[bytes, None] = OrderedDict()
    residue, hits = [], 0
    for k in seq:
        if k in cache:
            cache.move_to_end(k)
            hits += 1
            continue
        residue.append(k)
        if len(cache) >= cap:
            cache.popitem(last=False)
        cache[k] = None
    return residue, hits


def load_engine_trace(path: str) -> list[list[str]]:
    """Per-request block keys as the ENGINE actually saw them.

    Recorded by belady_oracle.ArrivalObserver. Preferred over
    sim_bayesian_ties.load_traces, which re-derives block identity by
    prefix-chaining blake2b over locally tokenized prompts: that reproduces the
    reuse STRUCTURE but not vLLM's actual hashes, and it cannot see anything
    the server does to a prompt before hashing (chat template, special tokens,
    block alignment). Since the entire headroom estimate rests on this
    sequence, reading it off the engine removes a whole class of doubt.
    """
    import json
    with open(path) as f:
        return [json.loads(line)["blocks"] for line in f if line.strip()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--requests",
                    default="data/workload/short100/requests.jsonl")
    ap.add_argument("--trace", default=None,
                    help="engine-recorded trace (data/traces/*.jsonl); "
                         "overrides --requests and needs no tokenizer")
    ap.add_argument("--gpu-blocks", type=int, default=1755,
                    help="1.5GB GPU KV cache = 28,080 tokens = 1,755 blocks")
    ap.add_argument("--caps", default="1170,2340,4681,9362,18724,28000,100000",
                    help="tier capacities in blocks (2GB=2340, 8GB=9362)")
    args = ap.parse_args()

    if args.trace:
        traces = load_engine_trace(args.trace)
        print(f"source: engine trace {args.trace}")
    else:
        traces = load_traces(args.requests, None)
        print(f"source: re-derived from {args.requests} "
              f"(structural approximation)")
    seq = [k for t in traces for k in t]
    total, uniq = len(seq), len(set(seq))
    print(f"requests={len(traces)} block-touches={total} unique={uniq} "
          f"reuse={1 - uniq / total:.1%}")
    print(f"block=0.9175MB  working set={uniq * 0.9175 / 1024:.1f}GB  "
          f"cost of a recompute={MS_PER_BLOCK:.2f}ms/block\n")

    residue, gpu_hits = gpu_stage(seq, args.gpu_blocks)
    print(f"GPU stage: {args.gpu_blocks} blocks -> {gpu_hits} hits "
          f"({gpu_hits / total:.1%} of all touches); "
          f"{len(residue)} touches reach the tiers\n")

    # Ceiling: an infinite tier recomputes only first-sight blocks. This is
    # what the project measures TODAY, because the SSD tier is unbounded.
    inf_miss = len(set(residue))
    print(f"INFINITE tier (today's unbounded SSD): recompute={inf_miss} "
          f"({inf_miss / total:.1%} of touches), "
          f"coverage={1 - inf_miss / total:.1%}  <-- current behaviour\n")

    caps = [int(c) for c in args.caps.split(",")]
    print(f"{'tier cap':>9} {'GB':>6} | {'LRU recomp':>11} {'Belady':>9} "
          f"{'gap':>7} | {'LRU cov':>8} {'OPT cov':>8} | {'ms/req':>7}")
    print("-" * 78)
    for cap in caps:
        lru = lru_misses(residue, cap)
        opt = belady_misses(residue, cap)
        gap_ms = (lru - opt) * MS_PER_BLOCK / len(traces)
        print(f"{cap:>9} {cap * 0.9175 / 1024:>6.1f} | {lru:>11} {opt:>9} "
              f"{lru - opt:>7} | {1 - lru / total:>7.1%} {1 - opt / total:>7.1%} "
              f"| {gap_ms:>6.1f}")

    print("\nms/req = TTFT a PERFECT policy wins over LRU at that capacity.")
    print("Compare against: 26ms adapter overhead, +/-4ms noise floor.")


def windowed_belady_misses(seq: list[bytes], cap: int, window: int) -> int:
    """Belady restricted to picking victims from the `window` coldest blocks.

    WHY. The live bounded tier ranks only a bounded prefix of its eviction
    order (`bounded_fs_tier._enforce_capacity` uses max(over*4, 256)), copied
    from the DRAM-side fix for the hot-path ranking stall. Full Belady may
    evict ANY resident block. If a policy can only reorder the coldest 256 of
    4,681 residents, most of Belady's advantage may be unreachable no matter
    how good the policy is -- which would explain a live null result sitting
    next to a large simulated headroom.
    """
    if cap <= 0:
        return len(seq)
    next_use: list[float] = [INF] * len(seq)
    seen: dict[bytes, int] = {}
    for i in range(len(seq) - 1, -1, -1):
        next_use[i] = seen.get(seq[i], INF)
        seen[seq[i]] = i

    lru: OrderedDict[bytes, float] = OrderedDict()   # key -> next_use, coldest first
    misses = 0
    for i, k in enumerate(seq):
        if k in lru:
            lru.move_to_end(k)
        else:
            misses += 1
            if len(lru) >= cap:
                # Consider only the coldest `window` by recency, then apply
                # Belady's rule within that restricted set.
                victim, best = None, None
                for idx, (kk, nu) in enumerate(lru.items()):
                    if idx >= window:
                        break
                    if best is None or nu > best:
                        victim, best = kk, nu
                del lru[victim]
        lru[k] = next_use[i]
        lru.move_to_end(k)
    return misses


if __name__ == "__main__":
    main()
