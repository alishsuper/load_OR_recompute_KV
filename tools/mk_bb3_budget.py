"""Selection files for a TIGHT warm budget, replacing mk_bb3_sel.py /
mk_bb3_dumb.py's 8-of-11.

DIAGNOSIS from the 8-of-11 gate-3 result (oracle/first8/rand8 all landed
within noise, +422..480ms): within each burst's first-11 candidates,
only 2-5 carry any parking-zone score at all (~211); the rest are flat
zero. Warming a zero-score dud costs nothing in this free-compute
regime, and excluding only 3 of 11 rarely drops one of the 2-5 valuable
ones by chance -- so ranking had no chance to matter. Budget 3 (below
the typical valuable-candidate count) makes missing the needle the
DEFAULT outcome unless selection actually ranks correctly.
"""
import json
import random
import sys

ICYC, RETAIN = 96, 11
PER_BURST = int(sys.argv[1]) if len(sys.argv) > 1 else 3
TRACE = sys.argv[2] if len(sys.argv) > 2 else "hiloc1200"
OUT_TAG = sys.argv[3] if len(sys.argv) > 3 else "bb3"
SEED = 20260812

reqs = [json.loads(l) for l in open(f"data/traces/derived/{TRACE}.jsonl")]
last, score = {}, {}
for ri, blocks in enumerate(reqs):
    c = 0
    for k in set(blocks):
        if k in last and 12 <= ri - last[k] <= 25:
            c += 1
    score[ri] = c
    for k in set(blocks):
        last[k] = ri

n = len(reqs)
rng = random.Random(SEED)
oracle, first, rand = [], [], []
for c in range(1, (n + ICYC - 1) // ICYC):
    early = list(range(c * ICYC, min(c * ICYC + RETAIN, n)))
    oracle += sorted(early, key=lambda i: -score[i])[:PER_BURST]
    first += early[:PER_BURST]
    rand += rng.sample(early, min(PER_BURST, len(early)))

tag = f"b{PER_BURST}"
for name, sel in [("oracle", oracle), ("first", first), ("rand", rand)]:
    sel = sorted(sel)
    json.dump(sel, open(f"logs/warm_sel_{OUT_TAG}_{tag}_{name}.json", "w"))
    import statistics as st
    print(f"{name:<7} budget={PER_BURST}: n={len(sel)} cycles={n//ICYC} "
          f"mean_score={st.mean([score[i] for i in sel]):.0f}")
