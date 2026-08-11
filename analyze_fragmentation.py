"""
analyze_fragmentation.py -- does contiguity explain the live regression?

THE QUESTION. CacheEnv predicted -105ms and -60ms for the two learned arms on
hiloc1200; live they were +109ms and +90ms. The 150-214ms error is not
calibration: the environment models cache MEMBERSHIP only, so it cannot see
that a fragmented residency costs more transfer round trips than a contiguous
one. Live, m_single issued +23.7% load operations for +2.3% bytes.

THE HYPOTHESIS, stated so it can fail. LRU evicts in AGE order, and blocks of
one document share an age, so LRU evicts whole prefixes and leaves survivors
CONTIGUOUS. A per-block scorer evicts on per-block features and shatters them.
If that is right, then replaying the same policies here and counting MAXIMAL
CONTIGUOUS RUNS of resident blocks per request should show the learned arms
producing materially more runs than LRU for a similar number of resident
blocks -- mirroring the live ops/bytes divergence.

This does NOT yet price the runs. It first asks whether the effect exists in
simulation at all. If runs do not diverge here, contiguity is not the missing
term and the cost model needs rethinking before anything is built on it.

Run counting is over the request's OWN block order, which is what a transfer
would walk: b0 b1 _ _ b4 b5 b6 is two runs, not five blocks in isolation.
"""
from __future__ import annotations

import argparse
import json

from rl_agent import Scorer, agent_from_scorer
from rl_env import CacheEnv, agent_belady, agent_lru


def replay(requests, agent, label, **kw):
    """Run one episode, counting resident blocks and contiguous runs per request."""
    env = CacheEnv(requests, **kw)
    tally = {"reqs": 0, "resident": 0, "runs": 0, "blocks": 0}

    def on_request(req_id, cache):
        blocks = env._blocks_of.get(req_id, ())
        if not blocks:
            return
        tally["reqs"] += 1
        tally["blocks"] += len(blocks)
        prev = False
        for b in blocks:
            here = b in cache
            if here:
                tally["resident"] += 1
                if not prev:
                    tally["runs"] += 1      # a run starts where residency does
            prev = here

    obs = env.reset()
    env.on_request = on_request
    while obs is not None:
        obs = env.step(agent(obs))

    r, runs = tally["resident"], tally["runs"]
    return {
        "label": label, "misses": env.stats.misses,
        "resident": r, "runs": runs,
        "blocks_per_run": (r / runs) if runs else 0.0,
        "runs_per_req": runs / max(tally["reqs"], 1),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", default="data/traces/derived/hiloc1200.jsonl")
    ap.add_argument("--tier-blocks", type=int, default=10672)   # 9% of 118,579
    ap.add_argument("--dram-blocks", type=int, default=5336)
    ap.add_argument("--models", nargs="*", default=[
        "models/hiloc_capture/s2/single_short100.json",
        "models/hiloc_capture/s2/loo_hiloc1200.json"])
    a = ap.parse_args()

    with open(a.trace) as f:
        reqs = [json.loads(line) for line in f]
    kw = dict(tier_blocks=a.tier_blocks, dram_blocks=a.dram_blocks, window=256)

    rows = [replay(reqs, agent_lru, "lru", **kw)]
    for m in a.models:
        rows.append(replay(reqs, agent_from_scorer(Scorer.load(m)),
                           m.split("/")[-1].replace(".json", ""), **kw))
    rows.append(replay(reqs, agent_belady, "belady", **kw))

    print(f"{'policy':<22}{'misses':>10}{'resident':>11}{'runs':>10}"
          f"{'blk/run':>9}{'runs/req':>10}")
    for r in rows:
        print(f"{r['label']:<22}{r['misses']:>10,}{r['resident']:>11,}"
              f"{r['runs']:>10,}{r['blocks_per_run']:>9.1f}{r['runs_per_req']:>10.1f}")

    base = rows[0]
    print("\nversus LRU:")
    for r in rows[1:]:
        dr = (r["runs"] / base["runs"] - 1) * 100
        db = (r["resident"] / base["resident"] - 1) * 100
        print(f"  {r['label']:<22} runs {dr:+6.1f}%   resident blocks {db:+6.1f}%")
    print("\nLive reference (m_single): load ops +23.7% for bytes +2.3%.")
    print("The hypothesis survives only if the learned arms show more runs")
    print("for a similar resident count. If runs track resident blocks")
    print("one-for-one, contiguity is NOT the missing term.")


if __name__ == "__main__":
    main()
