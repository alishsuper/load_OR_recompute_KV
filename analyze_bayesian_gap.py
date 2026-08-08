"""
analyze_bayesian_gap.py -- why does the real Bayesian predictor fall short of
its own feature's ceiling?

CONTEXT. analyze_policy_signal.py showed that Bayesian's feature, calibrated
with hindsight, picks a never-again victim on 83.2% of decisions against LRU's
70.3%. Yet the live `bayesian_reuse` arm LOST to LRU by 29.7ms (t=-2.07). The
signal is there and our implementation is not getting it. This localises where
it goes.

THREE CANDIDATE CAUSES, separated by ablation:
  (a) ONLINE LEARNING -- Beta posteriors updated from the eviction stream may
      not converge to the hindsight probabilities, or may converge to a
      different ORDER, which is all that matters for ranking.
  (b) CLASS FRAGMENTATION BY TIER -- `_class_of` keys on
      `(fastest_tier, bucket(hits))`. Caching is inclusive, so a block resident
      in both tiers reads DRAM while an SSD-only copy of a statistically
      identical block reads SSD, splitting one class's evidence in two.
  (c) TIES -- if most candidates in the cold window share a class they share a
      score, and the stable sort silently returns LRU order.

Arms `bayes_real_1tier` and `bayes_real_2tier` differ ONLY in whether the
tracker exposes a DRAM tier, so the gap between them is (b) alone. The gap
from `bayes_real_1tier` to `bayes_calibrated` is (a). `distinct scores` counts
(c) directly.

FIDELITY. This drives the REAL `BayesianReusePredictor` against a REAL
`TierTracker` over the REAL engine-recorded trace, with the same hook sequence
the adapter uses (`on_hit` on a cache hit, `on_evicted` on eviction; note the
adapter never calls `on_miss`, so this does not either). Every arm is scored
at the SAME LRU-driven decisions, which isolates ranking quality but does mean
each policy's posteriors are trained on LRU's eviction stream rather than its
own. Good enough to localise the fault; not a substitute for a live run.

Usage: PYTHONPATH=. .venv/bin/python3 analyze_bayesian_gap.py
"""
from __future__ import annotations

import argparse
from collections import Counter, OrderedDict

from analyze_policy_signal import (BUCKET_LABEL, bucket,
                                   calibrate_reuse_by_bucket)
from baselines import BayesianReusePredictor
from sim_tier_bound import INF, gpu_stage, load_engine_trace
from tier_tracker import Tier, TierTracker

BLOCK_BYTES = 1


class BayesArm:
    """Real predictor + real tracker, with or without a DRAM tier."""

    def __init__(self, name: str, dram_cap: int, ssd_cap: int):
        self.name = name
        caps = {Tier.SSD: ssd_cap}
        if dram_cap:
            caps[Tier.DRAM] = dram_cap
        self.tracker = TierTracker(caps)
        self.policy = BayesianReusePredictor(self.tracker)
        self.dram_cap = dram_cap
        self.dram: OrderedDict[str, None] = OrderedDict()
        self.distinct = Counter()

    def on_access(self, key: str, resident: bool) -> None:
        if resident:
            self.tracker.lookup(key, record=True)
            self.policy.on_hit(key)
            if self.dram_cap:
                if key in self.dram:
                    self.dram.move_to_end(key)
                else:
                    self._dram_admit(key)
            return
        # Miss: stored into DRAM and cascaded to SSD (inclusive caching).
        if self.dram_cap:
            self._dram_admit(key)
        self.tracker.on_store(key, Tier.SSD, BLOCK_BYTES)

    def _dram_admit(self, key: str) -> None:
        self.dram[key] = None
        self.tracker.on_store(key, Tier.DRAM, BLOCK_BYTES)
        while len(self.dram) > self.dram_cap:
            victim, _ = self.dram.popitem(last=False)
            self.policy.on_evicted(victim, Tier.DRAM)
            self.tracker.on_evict(victim, Tier.DRAM)

    def pick(self, cands: list[str]) -> int:
        scores = [self.policy.reuse_probability(c) for c in cands]
        self.distinct[len(set(scores))] += 1
        # min with the index as a secondary key reproduces exactly what the
        # policy's stable `sorted` returns first: lowest score, LRU order on
        # ties.
        return min(range(len(cands)), key=lambda j: (scores[j], j))

    def on_ssd_evict(self, key: str) -> None:
        self.policy.on_evicted(key, Tier.SSD)
        self.tracker.on_evict(key, Tier.SSD)
        self.dram.pop(key, None)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/oracle.jsonl")
    ap.add_argument("--gpu-blocks", type=int, default=1755)
    ap.add_argument("--cap", type=int, default=4681)
    ap.add_argument("--dram-cap", type=int, default=2340)
    ap.add_argument("--window", type=int, default=256)
    args = ap.parse_args()

    traces = load_engine_trace(args.trace)
    seq_all = [k for t in traces for k in t]
    seq, _ = gpu_stage(seq_all, args.gpu_blocks)
    n = len(seq)
    print(f"trace: {len(traces)} requests; {n} touches reach the tiers\n")

    occ: dict[str, list[int]] = {}
    for i, k in enumerate(seq):
        occ.setdefault(k, []).append(i)
    ptr = {k: 0 for k in occ}

    next_use = [INF] * n
    last: dict[str, int] = {}
    for i in range(n - 1, -1, -1):
        next_use[i] = last.get(seq[i], INF)
        last[seq[i]] = i
    p_reuse, _ = calibrate_reuse_by_bucket(seq, next_use)

    one = BayesArm("bayes_real_1tier", 0, args.cap)
    two = BayesArm("bayes_real_2tier", args.dram_cap, args.cap)
    arms = ["oracle", "bayes_calibrated", "bayes_real_1tier",
            "bayes_real_2tier", "lru"]
    stat = {a: {"n": 0, "never": 0, "sum": 0.0} for a in arms}

    cache: OrderedDict[str, None] = OrderedDict()
    hits: dict[str, int] = {}
    horizon = float(n)

    for i, k in enumerate(seq):
        p = ptr[k]
        while p < len(occ[k]) and occ[k][p] <= i:
            p += 1
        ptr[k] = p
        hits[k] = hits.get(k, 0) + 1

        resident = k in cache
        one.on_access(k, resident)
        two.on_access(k, resident)
        if resident:
            cache.move_to_end(k)
            continue

        if len(cache) >= args.cap:
            cands = list(cache)[:args.window]
            cand_nu = [occ[c][ptr[c]] if ptr[c] < len(occ[c]) else INF
                       for c in cands]
            picks = {
                "oracle": max(range(len(cands)), key=lambda j: cand_nu[j]),
                "lru": 0,
                "bayes_calibrated": min(
                    range(len(cands)),
                    key=lambda j: (p_reuse[bucket(hits[cands[j]] - 1)], j)),
                "bayes_real_1tier": one.pick(cands),
                "bayes_real_2tier": two.pick(cands),
            }
            for arm, j in picks.items():
                s = stat[arm]
                s["n"] += 1
                s["sum"] += min(cand_nu[j], horizon)
                if cand_nu[j] == INF:
                    s["never"] += 1
            victim = cands[0]                     # trajectory follows LRU
            del cache[victim]
            one.on_ssd_evict(victim)
            two.on_ssd_evict(victim)
        cache[k] = None

    print(f"{stat['lru']['n']} eviction decisions, window={args.window}\n")
    print(f"{'arm':>20} {'mean next-use':>14} {'never-again':>12}")
    print("-" * 50)
    for arm in arms:
        s = stat[arm]
        c = s["n"] or 1
        print(f"{arm:>20} {s['sum'] / c:>14,.0f} {s['never'] / c:>11.1%}")

    print("\n(a) ONLINE LEARNING -- posteriors the real policy ended with,")
    print("    against the hindsight probabilities it is trying to estimate:")
    print(f"    {'class':>18} {'posterior':>10} {'hindsight':>10} {'obs':>8}")
    for arm in (one, two):
        print(f"  [{arm.name}]")
        for cls, prior in sorted(arm.policy._classes.items(),
                                 key=lambda kv: (kv[0][0].value, kv[0][1])):
            tier, b = cls
            obs = prior.alpha + prior.beta - 2
            print(f"    {tier.name + '/' + BUCKET_LABEL[b]:>18} "
                  f"{prior.mean:>10.3f} {p_reuse.get(b, float('nan')):>10.3f} "
                  f"{obs:>8.0f}")

    print("\n(c) TIES -- distinct scores among the 256 candidates per call:")
    for arm in (one, two):
        tot = sum(arm.distinct.values()) or 1
        top = ", ".join(f"{k}:{v / tot:.1%}"
                        for k, v in sorted(arm.distinct.items())[:6])
        print(f"  [{arm.name}] {top}")


if __name__ == "__main__":
    main()
