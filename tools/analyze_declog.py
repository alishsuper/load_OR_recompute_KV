"""
analyze_declog.py -- diff the engine's logged decisions against the simulator's.

WHY. Offline capture of 38-55% became ~11% live, and the simulator predicted
the wrong SIGN for both learned arms. The decision log measured what the live
evictor saw and chose; this replays the same checkpoint in CacheEnv and diffs.

WHAT THE LIVE LOG ALREADY SETTLED, before any diffing:
  * pinning: 0 pinned blocks in the eviction window across all 2,417 calls.
    The simulator's lack of pin modelling explains nothing.
  * batch semantics: the live SSD tier evicts ~130 blocks PER RANKING CALL
    (need p50=127, stable across the run). The simulator evicts 1 per decision
    with fresh features. Sim capture therefore measures top-1 quality; live
    performance depends on top-130-as-a-set quality.
  * tier split: 97% of the policy's ranking calls are DRAM (1,423 of 1,471
    sampled), the tier CacheEnv modelled as plain LRU until the two-tier fix.

THE DEPTH TEST (the point of this script). For sampled simulated decisions we
know the true next-use of every candidate, so we can measure precision@k: how
much of the policy's top-k eviction set belongs to the TRUE best-k eviction
set (the k candidates with the furthest next use). If the learned policy beats
LRU at k=1 but not at k=130, then batch eviction converts a sim winner into a
live loser, and the sim/live divergence has its mechanism.

Ties are handled by threshold: a chosen candidate counts as correct if its
next-use is >= the k-th furthest, so equally-good victims are never penalised.
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from rl_agent import Scorer
from rl_env import CacheEnv, extract_features_np

K_LIST = (1, 8, 32, 130)


def precision_at_k(order: np.ndarray, next_use: np.ndarray, k: int) -> float:
    """Fraction of `order[:k]` whose next-use meets the true k-th-furthest."""
    k = min(k, len(order))
    thresh = np.partition(next_use, -k)[-k]
    return float((next_use[order[:k]] >= thresh).mean())


def replay(trace: str, model: str, tier: int, dram: int, window: int,
           sample_every: int):
    with open(trace) as f:
        reqs = [json.loads(line) for line in f]
    sc = Scorer.load(model)

    dram_victims: list[str] = []

    def dram_ranker(cands, tracker, needed, qd):
        X = extract_features_np(cands, tracker, needed, 0, qd)
        v = cands[int(np.argmax(sc(X)))]
        dram_victims.append(v[:16])
        return v

    env = CacheEnv(reqs, tier_blocks=tier, dram_blocks=dram, window=window)
    obs = env.reset()
    env.dram_ranker = dram_ranker

    ssd_victims: list[str] = []
    samples = []            # (order, next_use) at sampled SSD decisions
    feat_sum = np.zeros(8); feat_n = 0
    step = 0
    while obs is not None:
        X = np.asarray(obs.features, dtype=np.float32)
        scores = sc(X)
        a = int(np.argmax(scores))
        ssd_victims.append(obs.candidates[a][:16])
        if step % sample_every == 0:
            order = np.argsort(-scores, kind="stable")
            samples.append((order, np.asarray(obs.next_use, dtype=np.float64)))
            feat_sum += X.mean(0); feat_n += 1
        step += 1
        obs = env.step(a)
    return {"ssd_victims": ssd_victims, "dram_victims": dram_victims,
            "samples": samples, "sim_feat_mean": feat_sum / max(feat_n, 1),
            "misses": env.stats.misses}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--declog", default="logs/declog_mloo.jsonl")
    ap.add_argument("--model", default="models/hiloc_capture/s2/loo_hiloc1200.json")
    ap.add_argument("--trace", default="data/traces/derived/hiloc1200.jsonl")
    ap.add_argument("--tier-blocks", type=int, default=10672)
    ap.add_argument("--dram-blocks", type=int, default=5336)
    ap.add_argument("--window", type=int, default=256)
    ap.add_argument("--sample-every", type=int, default=100)
    a = ap.parse_args()

    live = [json.loads(l) for l in open(a.declog)]
    live_victims = [v for r in live for v in r["victims"]]
    live_feats = [json.loads(l) for l in open(a.declog + ".feats")]

    print("replaying simulator (one arm, 2-tier)...", flush=True)
    sim = replay(a.trace, a.model, a.tier_blocks, a.dram_blocks, a.window,
                 a.sample_every)

    print(f"\nsim misses={sim['misses']:,}  "
          f"sim ssd evictions={len(sim['ssd_victims']):,}  "
          f"live ssd victims={len(live_victims):,}")

    # -- 1. victim-set overlap ------------------------------------------
    ls, ss = set(live_victims), set(sim["ssd_victims"])
    inter = len(ls & ss)
    print(f"\n1. SSD VICTIM OVERLAP (whole run)")
    print(f"   live unique={len(ls):,}  sim unique={len(ss):,}  "
          f"intersection={inter:,}")
    print(f"   Jaccard={inter / max(len(ls | ss), 1):.3f}   "
          f"(1.0 = same blocks die; low = genuinely different decisions)")

    # -- 2. the depth test ----------------------------------------------
    print(f"\n2. RANKING QUALITY BY EVICTION DEPTH "
          f"({len(sim['samples'])} sampled decisions)")
    print(f"   {'k':>5} {'policy P@k':>11} {'LRU P@k':>9}   verdict")
    for k in K_LIST:
        pol = np.mean([precision_at_k(o, nu, k) for o, nu in sim["samples"]])
        lru = np.mean([precision_at_k(np.arange(len(nu)), nu, k)
                       for _, nu in sim["samples"]])
        verdict = ("policy wins" if pol > lru + 0.02 else
                   "LRU wins" if lru > pol + 0.02 else "tie")
        print(f"   {k:>5} {pol:>11.3f} {lru:>9.3f}   {verdict}")
    print("   Live evicts ~130 per ranking; sim scores are top-1-refreshed.")
    print("   If the policy's edge at k=1 is gone by k=130, batch eviction")
    print("   is the mechanism that turns a sim winner into a live loser.")

    # -- 3. live-vs-sim feature means (SSD rankings) --------------------
    ssd_recs = [r for r in live_feats if r["tier"] == "SSD"]
    if ssd_recs:
        lf = np.mean([np.asarray(r["feats"]).mean(0) for r in ssd_recs], 0)
        names = ("lru_rank", "hits", "hits_rel", "interval_rel",
                 "block_pos", "req_len_rel", "queued", "queue_pos")
        print(f"\n3. FEATURE MEANS, SSD rankings (live n={len(ssd_recs)})")
        print(f"   {'feature':<14}{'live':>8}{'sim':>8}{'delta':>8}")
        for i, n in enumerate(names):
            print(f"   {n:<14}{lf[i]:>8.3f}{sim['sim_feat_mean'][i]:>8.3f}"
                  f"{lf[i] - sim['sim_feat_mean'][i]:>+8.3f}")


if __name__ == "__main__":
    main()
