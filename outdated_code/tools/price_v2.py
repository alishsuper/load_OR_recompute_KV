"""price_v2.py -- #42's pricing layer and exit test.

Converts v2 counts into a live-TTFT prediction:
    dTTFT = a*d_misses + b*d_load_ops + d_rank_tax
a, b fitted on TWO arms (belady, m_loo) against their live detrended TTFTs;
m_single is HELD OUT -- the exit test proper. Rank taxes are measured
(85.7us x live evict_calls x 8/1200) for the learned arms; belady's python
sort is estimated at 10ms and the sensitivity to that guess is reported.
"""
import json
import numpy as np
from rl_agent import Scorer
from rl_env2 import (BatchedCacheEnv, lru_ranker, make_belady_ranker,
                     make_scorer_ranker)

reqs = [json.loads(l) for l in open("data/traces/derived/hiloc1200.jsonl")]
env = BatchedCacheEnv(reqs, tier_blocks=10672, dram_blocks=5336)

arms = {"lru": env.run(lru_ranker)}
for name, path in (("m_single", "models/hiloc_capture/s2/single_short100.json"),
                   ("m_loo", "models/hiloc_capture/s2/loo_hiloc1200.json")):
    r = make_scorer_ranker(Scorer.load(path))
    arms[name] = env.run(r, dram_ranker=r)
arms["belady"] = env.run(make_belady_ranker(env))
from rl_env2 import make_chunk_belady_ranker
arms["b_chunk"] = env.run(make_chunk_belady_ranker(env))

LIVE = {"m_single": 108.8, "m_loo": 90.2, "belady": -268.0,
        "b_chunk": -244.7}                                  # detrended ms
TAX = {"m_single": 35.9, "m_loo": 39.4, "belady": 10.0, "b_chunk": 10.0,
       "lru": 0.0}

base = arms["lru"]
def deltas(n):
    return (arms[n]["misses"] - base["misses"],
            arms[n]["load_ops"] - base["load_ops"])

print(f"{'arm':<10}{'d_miss':>9}{'d_ops':>8}{'tax':>6}{'live ms':>9}")
for n in ("belady", "m_loo", "m_single", "b_chunk"):
    dm, do = deltas(n)
    print(f"{n:<10}{dm:>9,}{do:>8,}{TAX[n]:>6.1f}{LIVE[n]:>9.1f}")

for bel_tax in (0.0, 10.0, 20.0):
    A, y = [], []
    for n in ("belady", "m_loo"):
        dm, do = deltas(n)
        tax = bel_tax if n == "belady" else TAX[n]
        A.append([dm, do]); y.append(LIVE[n] - tax)
    a, b = np.linalg.solve(np.array(A, float), np.array(y, float))
    print(f"\nbelady_tax={bel_tax:.0f}ms:  a={a*1000:+.3f} ms/1000 misses"
          f"   b={b:+.4f} ms/op")
    for held in ("m_single", "b_chunk"):
        dm, do = deltas(held)
        pred = a * dm + b * do + TAX[held]
        print(f"  EXIT TEST {held:<9}: predicted {pred:+.1f} ms   "
              f"live {LIVE[held]:+.1f} ms   err {pred-LIVE[held]:+.1f}")
print("\nPASS requires the SIGN right and the error small against a 268ms")
print("ceiling. v1 predicted -105ms for this arm.")
