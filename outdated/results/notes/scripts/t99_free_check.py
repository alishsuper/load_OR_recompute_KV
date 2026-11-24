"""T99's free check (registered 10-01, the user's agreement): does the drive's START temperature predict the result of
IDENTICAL arms across sessions? Off-engine, banked arms only. No relation -> the tier_temp WARN is documented as immaterial and
T99 closes without a run; a relation worth >= 100 ms over the 5-7 C the pairs carry -> T99 runs.

Per banked arm: the drive temperature in its START line (the runner's `nvme=<ts>,a,b,c,d`: field 4 is what cool_down.sh reads)
and its mean / P50 TTFT. Identical arms = the same cell (workload, treatment, load, B) in different sessions. Two readings:
  (1) within a cell, TTFT deviation from the cell mean on start-temperature deviation from the cell mean, pooled over cells;
  (2) within a session, the rule-minus-K (and shipped-minus-K) difference on the start-temperature difference of the two arms.
"""
import glob
import json
import os
import re
import statistics as st

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
START = re.compile(r"=== (lm_\w+) START \(.*?nvme=(\d+),(\d+),(\d+),(\d+),(\d+)")
# session families: prefix -> (family, workload); the cell is the arm name without the session prefix
FAMILIES = [
    (r"^lm_z([0-9]?)l([0kz])_(s\d+b\d+)$", "T118-family rule/K/shipped, hiloc4800L (Llama)"),
    (r"^lm_v([0-9])l([0kz])_(s\d+b\d+)$", "T139 conversation workload (Llama)"),
    (r"^lm_p([0-9])l([0kz])_(s\d+b\d+)$", "T97 production trace (Llama)"),
    (r"^lm_c([0-9])(xs|s|l|l8)_(s\d+b\d+)$", "T136 coin sweep (Llama)"),
    (r"^lm_d([0-9])q(xs|s|l|l8)_(s\d+b\d+)$", "T137 coin sweep (Qwen)"),
    (r"^lm_e([0-9])(q11)_(s\d+b\d+)$", "T140 short hits (Qwen)"),
]


def starts():
    out = {}
    for f in glob.glob(f"{REPO}/logs/*_chain.log"):
        for l in open(f, errors="replace"):
            m = START.search(l)
            if m:
                out[m.group(1)] = int(m.group(5))          # the last START of an arm wins (a retry restarts it)
    return out


def ttft(arm):
    p = f"{REPO}/results/prefetch_ceiling/{arm}.json"
    if not os.path.exists(p):
        return None
    s = json.load(open(p))["summary"]
    return 1000 * s["ttft_mean"], 1000 * s["ttft_p50"]


def main():
    temp = starts()
    rows = []
    for arm, t in temp.items():
        y = ttft(arm)
        if y is None:
            continue
        for pat, fam in FAMILIES:
            m = re.match(pat, arm)
            if m:
                rows.append(dict(arm=arm, fam=fam, session=m.group(1) or "1", treat=m.group(2), cell=(fam, m.group(2), m.group(3)),
                                 temp=t, mean=y[0], p50=y[1]))
                break
    print(f"{len(rows)} banked arms with a START temperature; temperature range {min(r['temp'] for r in rows)}-{max(r['temp'] for r in rows)} C")
    # (1) identical arms across sessions
    cells = {}
    for r in rows:
        cells.setdefault(r["cell"], []).append(r)
    print("\n(1) identical arms across sessions: TTFT deviation on start-temperature deviation, within the cell")
    for fam in sorted({c[0] for c in cells}):
        dx, dy, dp, n_cells = [], [], [], 0
        for c, rs in cells.items():
            if c[0] != fam or len(rs) < 2:
                continue
            n_cells += 1
            mt, mm, mp = st.mean(r["temp"] for r in rs), st.mean(r["mean"] for r in rs), st.mean(r["p50"] for r in rs)
            for r in rs:
                dx.append(r["temp"] - mt); dy.append(r["mean"] - mm); dp.append(r["p50"] - mp)
        if len(dx) < 6 or sum(x * x for x in dx) == 0:
            print(f"   {fam}: too few arms or no temperature spread"); continue
        sxx = sum(x * x for x in dx)
        for name, yy in (("mean", dy), ("P50", dp)):
            b = sum(x * y for x, y in zip(dx, yy)) / sxx
            resid = [y - b * x for x, y in zip(dx, yy)]
            dof = max(1, len(dx) - n_cells - 1)
            se = (sum(e * e for e in resid) / dof / sxx) ** 0.5
            print(f"   {fam}: {name:4s} slope {b:+7.1f} ms per C (se {se:5.1f}; {len(dx)} arms in {n_cells} cells; temp sd {((sxx / len(dx)) ** 0.5):.1f} C)"
                  f"  -> 6 C is worth {6 * b:+6.0f} ms (95 % {6 * (b - 1.96 * se):+6.0f} .. {6 * (b + 1.96 * se):+6.0f})")
    # (2) within-session pair differences
    print("\n(2) within a session: (treatment - K) on the start-temperature difference of the two arms")
    by = {}
    for r in rows:
        if r["treat"] in ("0", "k", "z"):
            by[(r["fam"], r["session"], r["cell"][2])] = {**by.get((r["fam"], r["session"], r["cell"][2]), {}), r["treat"]: r}
    for treat, label in (("z", "rule - K"), ("0", "shipped - K")):
        pts = [(v[treat]["temp"] - v["k"]["temp"], v[treat]["mean"] - v["k"]["mean"], k) for k, v in by.items() if treat in v and "k" in v]
        if len(pts) < 5:
            print(f"   {label}: {len(pts)} pairs"); continue
        # remove the pair's own level: deviations within (family, load)
        grp = {}
        for dT, dY, k in pts:
            grp.setdefault((k[0], k[2]), []).append((dT, dY))
        dx, dy = [], []
        for g in grp.values():
            if len(g) < 2:
                continue
            mx, my = st.mean(a for a, _ in g), st.mean(b for _, b in g)
            dx += [a - mx for a, _ in g]; dy += [b - my for _, b in g]
        sxx = sum(x * x for x in dx)
        if not sxx:
            print(f"   {label}: no spread"); continue
        b = sum(x * y for x, y in zip(dx, dy)) / sxx
        resid = [y - b * x for x, y in zip(dx, dy)]
        se = (sum(e * e for e in resid) / max(1, len(dx) - len(grp) - 1) / sxx) ** 0.5
        dts = [p[0] for p in pts]
        print(f"   {label}: {len(pts)} pairs; start-temp difference mean {st.mean(dts):+.1f} C (range {min(dts):+d}..{max(dts):+d});"
              f" slope {b:+6.1f} ms per C of difference (se {se:.1f}) -> a 6 C difference is worth {6 * b:+5.0f} ms (95 % {6 * (b - 1.96 * se):+5.0f} .. {6 * (b + 1.96 * se):+5.0f})")


if __name__ == "__main__":
    main()
