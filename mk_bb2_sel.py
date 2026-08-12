"""Oracle warm selection for bb2: dead-window warming.

bb1 taught us two things the hard way: (1) a 1-worker closed loop never
idles the engine, so trough-fired warms taxed trough arrivals -1288ms
each; (2) warms fired early in the trough had their prefixes evicted by
trough churn before the burst arrived (selected benefit t=0.71, ~nothing).

bb2's phase spec (90:8,25:1,20:0) adds a ZERO-ARRIVAL window before each
burst: the engine fully drains, warm compute is genuinely free, and
nothing churns the GPU cache between warm and target. Selection is
therefore: from each burst's first 11 arrivals (intra-burst churn is now
the only retention pressure), the top 8 by parking-zone score.
"""
import json
import sys

CYC = 135.0
BURST_END = 90.0
PER_BURST = 8
RETAIN = 11

nowarm = sys.argv[1] if len(sys.argv) > 1 else "results/prefetch_ceiling/bb2_nowarm.json"
out = sys.argv[2] if len(sys.argv) > 2 else "logs/warm_sel_bb2.json"

reqs = [json.loads(l) for l in open("data/traces/derived/hiloc1200.jsonl")]
last, score = {}, {}
for ri, blocks in enumerate(reqs):
    c = 0
    for k in set(blocks):
        if k in last and 12 <= ri - last[k] <= 25:
            c += 1
    score[ri] = c
    for k in set(blocks):
        last[k] = ri

rows = json.load(open(nowarm))["results"]
bursts = {}
for r in rows:
    if r.get("error") is None and r.get("ttft") is not None:
        t = r["scheduled_at"]
        if t % CYC < BURST_END:
            bursts.setdefault(int(t // CYC), []).append((t, r["index"]))

sel = []
for b in sorted(bursts):
    if b == 0:
        continue  # no dead window precedes the first burst
    arrivals = sorted(bursts[b])
    early = [i for _, i in arrivals[:RETAIN]]
    sel += sorted(early, key=lambda i: -score[i])[:PER_BURST]
sel = sorted(sel)
json.dump(sel, open(out, "w"))

import statistics as st
allb = [i for g in bursts.values() for _, i in g]
print(f"bb2 selection: bursts={len(bursts)} selected={len(sel)} "
      f"score sel={st.mean([score[i] for i in sel]):.0f} "
      f"all-burst={st.mean([score[i] for i in allb]):.0f}")
