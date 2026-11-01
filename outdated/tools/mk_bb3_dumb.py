"""Two dumb selection baselines for bb3's gate-3 comparison, same
96-index cycle geometry as mk_bb3_sel.py (12 windows x 8 warms from each
cycle's first 11 arrivals), but with NO reuse-distance ranking:

  first8  -- warm whoever shows up first (no scoring at all)
  rand8   -- warm a random 8 of the 11 (seeded; controls for "any 8 of 11
             in the warmable window helps", isolating whether RANKING
             within that window is where the oracle's edge comes from)

If either captures most of the oracle's +480ms, selection quality barely
matters here and RL has little room. If they capture little, the ranking
signal (parking-zone reuse distance) is doing real work -- and learning
that ranking from queue-visible features (rather than being handed the
engineered score) is exactly gate 4's job.
"""
import json
import random

ICYC = 96
RETAIN = 11
PER_BURST = 8
SEED = 20260812

reqs = [json.loads(l) for l in open("data/traces/derived/hiloc1200.jsonl")]
n = len(reqs)
rng = random.Random(SEED)

first8, rand8 = [], []
for c in range(1, (n + ICYC - 1) // ICYC):
    early = list(range(c * ICYC, min(c * ICYC + RETAIN, n)))
    first8 += early[:PER_BURST]
    rand8 += rng.sample(early, min(PER_BURST, len(early)))

json.dump(sorted(first8), open("logs/warm_sel_bb3_first8.json", "w"))
json.dump(sorted(rand8), open("logs/warm_sel_bb3_rand8.json", "w"))
print(f"first8: {len(first8)} selected (unranked, arrival order)")
print(f"rand8:  {len(rand8)} selected (seed={SEED})")
