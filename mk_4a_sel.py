"""4A warm-target selection for a stochastic schedule.

Targets: for every segment that begins at a pause or follows a drain
segment (the windows warming can beat), take the first RETAIN indices and
keep the top PER_BURST by parking-zone score (reuse distance 12-25, same
scorer as mk_bb3_budget.py). Selection is FIXED across all 4A arms -- gate
3 proved selection redistributes rather than creates benefit, so the only
free variable left is the policy's fire/hold timing.

Usage: mk_4a_sel.py SCHED.json TRACE OUT.json
"""
import json
import sys

RETAIN, PER_BURST = 11, 3
sched = json.load(open(sys.argv[1]))
trace = sys.argv[2]
out_path = sys.argv[3]

reqs = [json.loads(l) for l in open(f"data/traces/derived/{trace}.jsonl")]
last, score = {}, {}
for ri, blocks in enumerate(reqs):
    c = 0
    for k in set(blocks):
        if k in last and 12 <= ri - last[k] <= 25:
            c += 1
    score[ri] = c
    for k in set(blocks):
        last[k] = ri

pause_idx = {p["at_index"] for p in sched["pauses"]}
segs = sched["segments"]
sel = []
for j, seg in enumerate(segs):
    starts_at_pause = seg["start"] in pause_idx
    after_drain = j > 0 and segs[j - 1]["regime"] == "drain"
    if not (starts_at_pause or after_drain):
        continue
    head = list(range(seg["start"], min(seg["start"] + RETAIN, len(reqs))))
    sel += sorted(head, key=lambda i: -score[i])[:PER_BURST]

sel = sorted(set(sel))
json.dump(sel, open(out_path, "w"))
import statistics as st
print(f"{out_path}: {len(sel)} targets from "
      f"{sum(1 for j, s in enumerate(segs) if s['start'] in pause_idx or (j > 0 and segs[j-1]['regime'] == 'drain'))} windows, "
      f"mean score {st.mean([score[i] for i in sel]):.0f}")
