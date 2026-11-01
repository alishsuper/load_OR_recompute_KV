"""Free look (10-03): does vLLM's WAITING queue vary within a banked arm, and does TTFT follow it?

Joins each arm's per-request rows (client-relative seconds) to the serve log's 10 s stats lines
('Running: N reqs, Waiting: M reqs') by wall clock; the client's t=0 is the first stats line with
Running >= 1 after 'engine up' (±10 s), cross-checked against the arm's duration.
"""
import glob, json, os, re, statistics as st, sys
from datetime import datetime

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
STATS = re.compile(r"INFO (\d\d-\d\d \d\d:\d\d:\d\d) .*Running: (\d+) reqs, Waiting: (\d+) reqs")

def wall(s):
    return datetime.strptime("2026-" + s, "%Y-%m-%d %H:%M:%S").timestamp()

def stats_lines(path):
    out = []
    for l in open(path, errors="replace"):
        m = STATS.search(l)
        if m:
            out.append((wall(m.group(1)), int(m.group(2)), int(m.group(3))))
    return out

def look(arm, chainlog):
    res = glob.glob(f"{REPO}/results/**/{arm}.json", recursive=True)
    res = [r for r in res if ".partial" not in r]
    if not res:
        return None
    d = json.load(open(res[0])); rows = [r for r in d["results"] if r.get("ttft") is not None and not r.get("error")]
    dur = d["summary"]["duration_s"]
    sl = stats_lines(f"{REPO}/logs/serve_lmcache_{arm}.log")
    if not sl:
        return None
    active = [t for t, r, w in sl if r >= 1]
    t0 = active[0] - 5.0                       # the line is printed at the END of its 10 s window
    t_end = active[-1]
    # alignment cross-check: the last active line should sit at t0 + duration (±15 s)
    drift = (t_end - t0) - dur
    series = [(t - t0, r, w) for t, r, w in sl if t0 - 1 <= t <= t0 + dur + 15]
    qs = [w for _, _, w in series]
    # per-request q: the stats line whose window contains started_at
    def q_at(ts):
        best = None
        for rel, r, w in series:
            if rel - 10 <= ts <= rel:
                best = (r, w)
        return best
    joined = []
    for r in rows:
        q = q_at(r["started_at"])
        if q:
            joined.append((q[1], q[0], r["ttft"] * 1000.0))
    # bins of q
    bins = [(0, 0), (1, 4), (5, 12), (13, 24), (25, 10**6)]
    table = []
    for lo, hi in bins:
        tt = [t for q, b, t in joined if lo <= q <= hi]
        if tt:
            table.append((f"{lo}-{hi if hi < 10**6 else '+'}", len(tt), st.mean(tt), st.median(tt), sorted(tt)[int(0.95 * (len(tt) - 1))]))
    # a within-arm slope of TTFT on q (least squares), and q's own drift (first vs last third)
    n = len(joined)
    if n > 20:
        xs = [q for q, _, _ in joined]; ys = [t for _, _, t in joined]
        mx, my = st.mean(xs), st.mean(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else float("nan")
    else:
        slope = float("nan")
    third = max(1, len(qs) // 3)
    return dict(arm=arm, n=n, dur=dur, drift=drift, q_mean=st.mean(qs), q_sd=st.pstdev(qs), q_min=min(qs), q_max=max(qs),
                q_first=st.mean(qs[:third]), q_last=st.mean(qs[-third:]), slope=slope, table=table,
                running_mean=st.mean([r for _, r, _ in series]))

def main():
    arms = sys.argv[1:] or [f"lm_v2{a}_{l}b4" for l in ("s8", "s32") for a in ("l0", "lk", "lz")]
    for arm in arms:
        o = look(arm, None)
        if not o:
            print(arm, "no data"); continue
        print(f"\n== {arm}: {o['n']} requests joined, duration {o['dur']:.0f} s, alignment drift {o['drift']:+.0f} s, running mean {o['running_mean']:.1f}")
        print(f"   waiting q: mean {o['q_mean']:.1f}  sd {o['q_sd']:.1f}  min {o['q_min']}  max {o['q_max']}  first-third {o['q_first']:.1f} -> last-third {o['q_last']:.1f}")
        print(f"   TTFT slope on q: {o['slope']:+.0f} ms per waiting request")
        for name, n, mean, med, p95 in o["table"]:
            print(f"   q {name:>6}: n={n:4d}  mean {mean:7.0f}  p50 {med:7.0f}  p95 {p95:7.0f} ms")

if __name__ == "__main__":
    main()
