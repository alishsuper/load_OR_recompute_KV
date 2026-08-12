"""Paired per-index analysis for bb3 (index-locked phases).

Phase is index arithmetic (pos = i % 96; < 83 burst, else trough), so
the phase->index mapping is IDENTICAL across arms by construction and
the per-index pairing cannot be contaminated by treatment-induced
timing drift -- the failure that invalidated bb2's group numbers.
Gate 2 (kill-or-live for Route 1): net > +100ms.
"""
import json
import math
import statistics as st
import sys

ICYC, BURST_N = 96, 83

cur_p = sys.argv[1] if len(sys.argv) > 1 else "results/prefetch_ceiling/bb3_oracle.json"
base_p = sys.argv[2] if len(sys.argv) > 2 else "results/prefetch_ceiling/bb3_nowarm.json"
sel_p = sys.argv[3] if len(sys.argv) > 3 else "logs/warm_sel_bb3.json"
side_p = sys.argv[4] if len(sys.argv) > 4 else "logs/warm_bb3.json"

sel = set(json.load(open(sel_p)))


def load(path):
    rows = json.load(open(path))["results"]
    return {r["index"]: r["ttft"] for r in rows
            if r.get("error") is None and r.get("ttft") is not None}


cur, base = load(cur_p), load(base_p)

wl = json.load(open(side_p))
lat = [w["done"] - w["fired"] for w in wl if w["ok"]]
print(f"warms: sent={len(wl)} ok={sum(1 for w in wl if w['ok'])}"
      + (f" p50={st.median(lat):.2f}s" if lat else ""))
for w in [w for w in wl if not w["ok"]][:5]:
    print("  FAIL:", str(w.get("err", "?"))[:120])

mv, mb = list(cur.values()), list(base.values())
print(f"run mean: {st.mean(mv):.3f} +/- {st.stdev(mv)/math.sqrt(len(mv)):.3f}"
      f"   vs no-warm {st.mean(mb):.3f} +/- "
      f"{st.stdev(mb)/math.sqrt(len(mb)):.3f}")

print("\nPAIRED per-index, phase by index arithmetic "
      "(positive = warming helped):")
groups = {
    "SELECTED (warmed)": [i for i in cur if i in sel],
    "other BURST (bystanders)": [i for i in cur if i not in sel
                                 and i % ICYC < BURST_N],
    "TROUGH arrivals": [i for i in cur if i not in sel
                        and i % ICYC >= BURST_N],
}
tot_ms, tot_n = 0.0, 0
for lbl, idxs in groups.items():
    d = [base[i] - cur[i] for i in idxs if i in base]
    if not d:
        continue
    mm, se = st.mean(d), st.stdev(d) / math.sqrt(len(d))
    print(f"  {lbl:<28} n={len(d):>4}  {mm*1000:+7.0f} ms  t={mm/se:+.2f}")
    tot_ms += mm * len(d)
    tot_n += len(d)
print(f"  {'NET (weighted)':<28}        {tot_ms/tot_n*1000:+7.0f} ms")
print("\nGATE 2: net > +100ms -> route LIVES (simple-rule arm next, then RL).")
print("net <= 0 with free compute AND intact retention -> Route 1 closes.")
