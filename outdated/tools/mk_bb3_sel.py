"""Oracle warm selection for bb3: index-locked phases.

With RLKV_IPHASES="83:8,13:1" each 96-index cycle is 83 burst indices
then 13 trough indices, and a zero-arrival pause precedes every burst.
Burst b's first 11 indices are exactly [96b, 96b+10] -- no timing
derivation needed, so selection is a pure function of the trace: from
each cycle's first 11, the top 8 by parking-zone score.
"""
import json
import sys

ICYC = 96
RETAIN = 11
PER_BURST = 8

out = sys.argv[1] if len(sys.argv) > 1 else "logs/warm_sel_bb3.json"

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

sel = []
n = len(reqs)
for c in range(1, (n + ICYC - 1) // ICYC):
    early = [i for i in range(c * ICYC, min(c * ICYC + RETAIN, n))]
    sel += sorted(early, key=lambda i: -score[i])[:PER_BURST]
sel = sorted(sel)
json.dump(sel, open(out, "w"))

import statistics as st
print(f"bb3 selection: windows={len(sel)//PER_BURST} selected={len(sel)} "
      f"score sel={st.mean([score[i] for i in sel]):.0f} "
      f"all={st.mean(list(score.values())):.0f}")
