"""Paired per-index analysis for the bb2 dead-window warming arm.

Groups: SELECTED (warmed targets), other BURST arrivals (spillover /
bystanders), TROUGH+drain arrivals (the group bb1 hurt at -1288ms; the
dead window must take this to ~0 for the design to have worked).
Gate 2 (kill-or-live for Route 1): net > +100ms.
"""
import json
import math
import statistics as st

CYC, BURST_END = 135.0, 90.0

sel = set(json.load(open("logs/warm_sel_bb2.json")))


def load(path):
    rows = json.load(open(path))["results"]
    return {r["index"]: r for r in rows
            if r.get("error") is None and r.get("ttft") is not None}


cur = load("results/prefetch_ceiling/bb2_oracle.json")
base = load("results/prefetch_ceiling/bb2_nowarm.json")

wl = json.load(open("logs/warm_bb2.json"))
lat = [w["done"] - w["fired"] for w in wl if w["ok"]]
print(f"warms: sent={len(wl)} ok={len(lat)}"
      + (f" p50={st.median(lat):.2f}s" if lat else ""))
for w in [w for w in wl if not w["ok"]][:5]:
    print("  FAIL:", str(w.get("err", "?"))[:120])

mv = [r["ttft"] for r in cur.values()]
mb = [r["ttft"] for r in base.values()]
print(f"run mean: {st.mean(mv):.3f} +/- {st.stdev(mv)/math.sqrt(len(mv)):.3f}"
      f"   vs bb2 no-warm {st.mean(mb):.3f} +/- "
      f"{st.stdev(mb)/math.sqrt(len(mb)):.3f}")


def phase(t):
    return "burst" if t % CYC < BURST_END else "offpeak"


print("\nPAIRED vs bb2 no-warm per-index (positive = warming helped):")
groups = {
    "SELECTED (warmed)": [i for i in cur if i in sel],
    "other BURST (bystanders)": [
        i for i in cur if i not in sel and i in base
        and phase(base[i]["scheduled_at"]) == "burst"],
    "OFF-PEAK arrivals": [
        i for i in cur if i not in sel and i in base
        and phase(base[i]["scheduled_at"]) == "offpeak"],
}
tot_ms, tot_n = 0.0, 0
for lbl, idxs in groups.items():
    d = [base[i]["ttft"] - cur[i]["ttft"] for i in idxs if i in base]
    if not d:
        continue
    mm, se = st.mean(d), st.stdev(d) / math.sqrt(len(d))
    print(f"  {lbl:<28} n={len(d):>4}  {mm*1000:+7.0f} ms  t={mm/se:+.2f}")
    tot_ms += mm * len(d)
    tot_n += len(d)
print(f"  {'NET (weighted)':<28}        {tot_ms/tot_n*1000:+7.0f} ms")
print("\nGATE 2: net > +100ms -> route LIVES (simple-rule arm next, then RL).")
print("net <= 0 with free compute AND intact retention -> Route 1 closes.")
