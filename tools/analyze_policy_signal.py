"""
analyze_policy_signal.py -- do the baselines' FEATURES carry information about
time-to-reuse, on the decisions the engine actually presents?

WHY THIS EXISTS. The oracle arm proved 109ms/request was available and that
LRU, PCR and Bayesian captured essentially none of it. That leaves two very
different diagnoses, and end-to-end TTFT cannot separate them:

  (i) the papers' signals genuinely do not predict reuse on this workload;
  (ii) our implementations lose signal that is really there, or were run in a
       regime where the signal does not exist.

This scores the SIGNAL, not our code, and gives each feature its BEST POSSIBLE
form:
  * Bayesian's reuse probabilities are calibrated with full hindsight over the
    whole trace -- strictly better than the online Beta posteriors could be.
  * PCR is handed a queue of depth K drawn from the real future arrival order,
    which is the deep queue the paper assumes and which our 0.10 req/s runs
    never produced (q_busy=0.04, q_max=1, so `_needed` was empty and
    `rank_eviction` returned its input unchanged -- byte-identical to LRU).

If a feature cannot beat LRU even under those conditions, (i) holds and
implementation work does not pay. If it can, (ii) holds and the gap is ours to
close.

METHOD. Replay the engine-recorded trace through the GPU prefix cache, then an
LRU tier at the configured capacity. Every arm is scored at the SAME eviction
decisions over the SAME candidate window, so this isolates ranking quality
from any difference in cache trajectory. Because the whole future is known,
each victim is scored directly by when it is next needed.

WHAT THE NUMBERS MEAN.
  mean/median next-use gap -- accesses until the evicted block is needed
      again; HIGHER IS BETTER. Capped at the sequence length for never-again.
  never-again %  -- victims never touched again: the free win any competent
      policy should collect.
  = oracle -- decisions where the arm's victim was as good as Belady's.

Usage: PYTHONPATH=. .venv/bin/python3 analyze_policy_signal.py
"""
from __future__ import annotations

import argparse
import random
from collections import OrderedDict

from sim_tier_bound import INF, load_engine_trace


def bucket(n: int) -> int:
    """BayesianReusePredictor._bucket, copied so this stays a pure analysis."""
    if n <= 0:
        return 0
    if n == 1:
        return 1
    if n < 4:
        return 2
    if n < 16:
        return 3
    return 4


BUCKET_LABEL = {0: "0", 1: "1", 2: "2-3", 3: "4-15", 4: "16+"}


def gpu_stage_with_reqs(pairs, cap):
    """GPU prefix cache, preserving which request each touch belongs to.

    Only GPU misses reach the offload tiers, and vLLM computes the external hit
    rate over exactly that residue (scheduler.py:782), so the tier stage must
    see the same sequence. sim_tier_bound.gpu_stage drops the request index,
    which PCR's queue simulation needs.
    """
    if cap <= 0:
        return list(pairs)
    cache: OrderedDict[str, None] = OrderedDict()
    residue = []
    for key, req in pairs:
        if key in cache:
            cache.move_to_end(key)
            continue
        residue.append((key, req))
        if len(cache) >= cap:
            cache.popitem(last=False)
        cache[key] = None
    return residue


def calibrate_reuse_by_bucket(seq, next_use):
    """P(this block is ever touched again | bucketed prior access count).

    Full hindsight over the entire trace, which no online estimator could
    match. Deliberate: it gives the Bayesian feature its ceiling.
    """
    seen: dict[str, int] = {}
    yes: dict[int, int] = {}
    tot: dict[int, int] = {}
    for i, k in enumerate(seq):
        b = bucket(seen.get(k, 0))
        tot[b] = tot.get(b, 0) + 1
        if next_use[i] != INF:
            yes[b] = yes.get(b, 0) + 1
        seen[k] = seen.get(k, 0) + 1
    return {b: yes.get(b, 0) / tot[b] for b in sorted(tot)}, tot


def run(residue, cap: int, window: int, pcr_depths, seed: int = 0) -> None:
    seq = [k for k, _ in residue]
    reqs = [r for _, r in residue]
    n = len(seq)

    # occ[key] = every position it is touched; ptr[key] walks it forward, so a
    # resident block's next use is one dict lookup rather than a scan.
    occ: dict[str, list[int]] = {}
    for i, k in enumerate(seq):
        occ.setdefault(k, []).append(i)
    ptr: dict[str, int] = {k: 0 for k in occ}

    next_use = [INF] * n
    last: dict[str, int] = {}
    for i in range(n - 1, -1, -1):
        next_use[i] = last.get(seq[i], INF)
        last[seq[i]] = i

    p_reuse, bucket_counts = calibrate_reuse_by_bucket(seq, next_use)
    print("Bayesian's feature, calibrated with hindsight over the whole trace:")
    print(f"  {'prior accesses':>15} {'P(used again)':>14} {'n':>10}")
    for b in sorted(p_reuse):
        print(f"  {BUCKET_LABEL[b]:>15} {p_reuse[b]:>14.3f} "
              f"{bucket_counts[b]:>10}")
    print()

    # Blocks each request needs, for PCR's look-ahead.
    req_blocks: dict[int, list[str]] = {}
    for k, r in residue:
        req_blocks.setdefault(r, []).append(k)
    max_req = max(reqs)

    arms = ["oracle", "lru"] + [f"pcr_queue{d}" for d in pcr_depths] + \
           ["bayes_calibrated", "lfu_fewest_hits", "random"]
    stat = {a: {"n": 0, "sum": 0.0, "never": 0, "agree": 0, "vals": []}
            for a in arms}

    rng = random.Random(seed)
    horizon = float(n)
    cache: OrderedDict[str, None] = OrderedDict()
    hits: dict[str, int] = {}

    # PCR's needed-set, rebuilt only when the current request changes.
    needed_cache: dict[int, dict[str, tuple[int, int]]] = {}
    cur_req = -1

    for i, k in enumerate(seq):
        # Advance this key's cursor past the current access.
        p = ptr[k]
        while p < len(occ[k]) and occ[k][p] <= i:
            p += 1
        ptr[k] = p
        hits[k] = hits.get(k, 0) + 1

        if k in cache:
            cache.move_to_end(k)
            continue

        if len(cache) >= cap:
            cands = list(cache)[:window]
            cand_nu = [occ[c][ptr[c]] if ptr[c] < len(occ[c]) else INF
                       for c in cands]

            if reqs[i] != cur_req:
                cur_req = reqs[i]
                needed_cache = {}
                for d in pcr_depths:
                    nd: dict[str, tuple[int, int]] = {}
                    for qpos, r in enumerate(range(cur_req + 1,
                                                  min(cur_req + 1 + d,
                                                      max_req + 1))):
                        for bidx, bh in enumerate(req_blocks.get(r, ())):
                            s = (qpos, bidx)
                            if bh not in nd or s < nd[bh]:
                                nd[bh] = s
                    needed_cache[d] = nd

            best_nu = max(cand_nu)
            picks = {
                "oracle": max(range(len(cands)), key=lambda j: cand_nu[j]),
                "lru": 0,
                # Bayesian: lowest P(reuse) first, LRU order breaking ties --
                # exactly what the stable sort in the real policy does.
                "bayes_calibrated": min(
                    range(len(cands)),
                    key=lambda j: (p_reuse[bucket(hits[cands[j]] - 1)], j)),
                "lfu_fewest_hits": min(range(len(cands)),
                                       key=lambda j: (hits[cands[j]], j)),
                "random": rng.randrange(len(cands)),
            }
            for d in pcr_depths:
                nd = needed_cache[d]
                # PCR: evict the coldest UNNEEDED block; if every candidate is
                # needed, evict the one needed latest.
                j = next((x for x in range(len(cands))
                          if cands[x] not in nd), None)
                if j is None:
                    j = max(range(len(cands)), key=lambda x: nd[cands[x]])
                picks[f"pcr_queue{d}"] = j

            for arm, j in picks.items():
                s = stat[arm]
                s["n"] += 1
                v = min(cand_nu[j], horizon)
                s["sum"] += v
                s["vals"].append(v)
                if cand_nu[j] == INF:
                    s["never"] += 1
                if cand_nu[j] == best_nu:
                    s["agree"] += 1

            del cache[cands[picks["lru"]]]
        cache[k] = None

    print(f"cap={cap} blocks, ranking window={window}, "
          f"{stat['lru']['n']} eviction decisions scored")
    print("(all arms scored at the SAME decisions; the cache itself follows "
          "LRU)\n")
    print(f"{'arm':>18} {'mean next-use':>14} {'median':>10} "
          f"{'never-again':>12} {'= oracle':>9}")
    print("-" * 68)
    for arm in arms:
        s = stat[arm]
        cnt = s["n"] or 1
        vals = sorted(s["vals"])
        med = vals[len(vals) // 2] if vals else 0
        print(f"{arm:>18} {s['sum'] / cnt:>14,.0f} {med:>10,.0f} "
              f"{s['never'] / cnt:>11.1%} {s['agree'] / cnt:>8.1%}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default=None,
                    help="engine-recorded trace (data/traces/*.jsonl)")
    ap.add_argument("--requests", default=None,
                    help="workload jsonl; block structure is re-derived by "
                         "tokenising and prefix-chaining, which needs no GPU "
                         "run. Validated: the derived touch/unique counts have "
                         "matched the engine's recorded trace EXACTLY on "
                         "short100, short200 and loaded1200.")
    ap.add_argument("--gpu-blocks", type=int, default=1755)
    ap.add_argument("--cap", type=int, default=4681)
    ap.add_argument("--cap-fraction", type=float, default=None,
                    help="set cap as a fraction of the working set instead. "
                         "Use this to compare workloads at a FIXED "
                         "tier/working-set ratio -- headroom varies strongly "
                         "with that ratio (sim_tier_bound.py), so comparing "
                         "different workloads at one absolute capacity "
                         "confounds locality with ratio.")
    ap.add_argument("--window", type=int, default=256)
    ap.add_argument("--pcr-depths", default="1,4,16",
                    help="queue depths to hand PCR's look-ahead")
    args = ap.parse_args()

    if args.requests:
        from sim_bayesian_ties import load_traces
        traces = load_traces(args.requests, None)
        source = args.requests
    else:
        traces = load_engine_trace(args.trace or "data/traces/oracle.jsonl")
        source = args.trace or "data/traces/oracle.jsonl"

    pairs = [(k, r) for r, blocks in enumerate(traces) for k in blocks]
    uniq = len(set(k for k, _ in pairs))
    if args.cap_fraction:
        args.cap = max(int(uniq * args.cap_fraction), 1)
    print(f"source: {source}")
    print(f"{len(traces)} requests, {len(pairs)} touches, {uniq} unique "
          f"(reuse {1 - uniq / len(pairs):.1%}); cap={args.cap} "
          f"({args.cap / uniq:.1%} of working set)")
    residue = gpu_stage_with_reqs(pairs, args.gpu_blocks)
    print(f"after GPU stage ({args.gpu_blocks} blocks): "
          f"{len(residue)} touches reach the tiers\n")
    run(residue, args.cap, args.window,
        [int(d) for d in args.pcr_depths.split(",")])


if __name__ == "__main__":
    main()
