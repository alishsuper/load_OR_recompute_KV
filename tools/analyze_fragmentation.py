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
    tally = {"reqs": 0, "resident": 0, "runs": 0, "blocks": 0,
             "dram_resident": 0, "dram_runs": 0, "union_runs": 0}

    def on_request(req_id, cache, dram):
        blocks = env._blocks_of.get(req_id, ())
        if not blocks:
            return
        tally["reqs"] += 1
        tally["blocks"] += len(blocks)
        # Runs counted THREE ways. Counting over SSD alone said m_loo fragments
        # hardest (+60%) while live it did not fragment at all -- and a live
        # load is served from DRAM or SSD at very different cost, so which tier
        # holds the contiguity decides whether it is ever paid for. Whichever
        # of these tracks live load ops across all four arms is the right
        # abstraction; if none do, contiguity is not the missing term.
        prev_s = prev_d = prev_u = False
        for b in blocks:
            in_s = b in cache
            in_d = b in dram
            in_u = in_s or in_d
            if in_s:
                tally["resident"] += 1
                if not prev_s:
                    tally["runs"] += 1          # a run starts where residency does
            if in_d:
                tally["dram_resident"] += 1
                if not prev_d:
                    tally["dram_runs"] += 1
            if in_u and not prev_u:
                tally["union_runs"] += 1
            prev_s, prev_d, prev_u = in_s, in_d, in_u

    obs = env.reset()
    env.on_request = on_request
    while obs is not None:
        obs = env.step(agent(obs))

    r, runs = tally["resident"], tally["runs"]
    return {"label": label, "misses": env.stats.misses, "resident": r,
            "runs": runs, "dram_runs": tally["dram_runs"],
            "union_runs": tally["union_runs"],
            "dram_resident": tally["dram_resident"]}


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

    print(f"{'policy':<22}{'misses':>10}{'ssd_runs':>10}{'dram_runs':>11}{'union_runs':>12}")
    for r in rows:
        print(f"{r['label']:<22}{r['misses']:>10,}{r['runs']:>10,}"
              f"{r['dram_runs']:>11,}{r['union_runs']:>12,}")

    base = rows[0]
    LIVE = {"single_short100": +23.7, "loo_hiloc1200": -1.6, "belady": +23.7}
    print(f"\n{'arm':<22}{'LIVE ops':>10}{'ssd':>9}{'dram':>9}{'union':>9}")
    for r in rows[1:]:
        d = lambda k: (r[k] / base[k] - 1) * 100
        lv = LIVE.get(r["label"])
        print(f"  {r['label']:<20}{lv:>+9.1f}%{d('runs'):>+8.1f}%"
              f"{d('dram_runs'):>+8.1f}%{d('union_runs'):>+8.1f}%")
    print("\nWhichever column tracks LIVE across ALL THREE arms is the right")
    print("abstraction. m_loo is the discriminator: live -1.6%, SSD said +60%.")


if __name__ == "__main__":
    main()
