"""Rung 2 (2026-10-04, off-GPU, exploratory -- NOT a registered reading): T138's externality estimator, stratified by the
waiting queue. Question: does what one neighbour's LOAD costs a request (beta, ms per loading neighbour) depend on how many
requests are waiting (q)? The engine-wide term lambda(q) = q x (e_load - e_rec) needs beta to be stable in q (then the TOTAL
grows with q) or to grow with it.

Per arm: T138's units and neighbour matrix (schedule index window), plus q_i = vLLM's 'Waiting: N reqs' at the request's start
(10 s stats lines joined by wall clock, as in the queue look). Estimates: (1) beta with q-bin ADDED to T138's strata (the drift
controlled); (2) beta separately inside each q-bin. Interval = beta +/- 1.96 x the re-randomisation null's SD (T138's)."""
import glob
import json
import os
import re
import sys
from datetime import datetime

os.environ.setdefault("OMP_NUM_THREADS", "4"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "4"); os.environ.setdefault("MKL_NUM_THREADS", "4")
import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t136_analysis as A      # noqa: E402
import t138_externality as X   # noqa: E402

STATS = re.compile(r"INFO (\d\d-\d\d \d\d:\d\d:\d\d) .*Running: (\d+) reqs, Waiting: (\d+) reqs")
BINS = ((0, 12, "q<=12"), (13, 24, "q 13-24"), (25, 10 ** 6, "q>=25"))


def q_series(arm):
    sl = []
    for l in open(f"{REPO}/logs/serve_lmcache_{arm}.log", errors="replace"):
        m = STATS.search(l)
        if m:
            sl.append((datetime.strptime("2026-" + m.group(1), "%Y-%m-%d %H:%M:%S").timestamp(), int(m.group(2)), int(m.group(3))))
    active = [t for t, r, w in sl if r >= 1]
    t0 = active[0] - 5.0
    return [(t - t0, w) for t, r, w in sl]


def q_by_index(arm, n):
    res = [r for r in glob.glob(f"{REPO}/results/**/{arm}.json", recursive=True) if ".partial" not in r and "/invalid/" not in r][0]
    rows = {r["index"]: r for r in json.load(open(res))["results"]}
    ser = q_series(arm)
    q = [None] * n
    for i in range(n):
        r = rows.get(i)
        if not r:
            continue
        ts = r["started_at"]; best = None
        for rel, w in ser:
            if rel - 10 <= ts <= rel:
                best = w
        q[i] = best
    return q


def qbin(v):
    for lo, hi, name in BINS:
        if v is not None and lo <= v <= hi:
            return name
    return None


def arm_units(cell):
    r = A.read_arm(cell, None)
    if not r["banked"]:
        return None
    n, y, own, group = X.arm_inputs(r)
    workers = X.sched_workers(X.SCHED[cell[3]], n)
    idx, yv, nb = X.build_units(n, y, own, group, workers)
    heads = np.array([1.0 if o == "load" else 0.0 for o in own])
    hit_idx = np.array([i for i, o in enumerate(own) if o is not None], dtype=int)
    nbu = nb[idx]
    x, m = nbu @ heads, nbu.sum(axis=1)
    q = q_by_index(cell[0], n)
    qb = [qbin(q[i]) for i in idx]
    base = X.strata_of(idx, own, group, m, cell[0])
    rng = np.random.default_rng(138)
    s = np.zeros((n, X.N_NULL)); s[hit_idx, :] = rng.integers(0, 2, size=(len(hit_idx), X.N_NULL))
    return dict(x=x, y=yv, m=m, qb=qb, base=base, xnull=nbu @ s, qraw=[q[i] for i in idx])


def pooled(units, mask_fn=None, with_q=True):
    xs, ys, labs, nulls = [], [], [], []
    for u in units:
        keep = [k for k in range(len(u["y"])) if u["qb"][k] is not None and (mask_fn is None or mask_fn(u["qb"][k]))]
        if not keep:
            continue
        keep = np.array(keep)
        xs.append(u["x"][keep]); ys.append(u["y"][keep]); nulls.append(u["xnull"][keep])
        labs += [(u["base"][k] + ((u["qb"][k],) if with_q else ())) for k in keep]
    if not xs:
        return None
    x = np.concatenate(xs); y = np.concatenate(ys); xn = np.vstack(nulls)
    codes = X._codes(labs)
    b, sxx = X.beta_within(x, y, codes)
    xd = X._demean(xn, codes); yd = X._demean(y, codes)
    with np.errstate(divide="ignore", invalid="ignore"):
        bn = (xd * yd[:, None]).sum(axis=0) / (xd * xd).sum(axis=0)
    bn = bn[np.isfinite(bn)]
    sd = float(bn.std()) if len(bn) else float("nan")
    return b, sd, len(y)


def show(title, units):
    if not units:
        print(f"{title}: no arms"); return
    qall = [v for u in units for v in u["qraw"] if v is not None]
    print(f"\n{title}  ({len(units)} arm(s), {sum(len(u['y']) for u in units)} requests; q mean {np.mean(qall):.1f}, "
          f"share q>=25 {100 * np.mean([v >= 25 for v in qall]):.0f}%)")
    for name, fn, wq in (("T138 strata (no q)", None, False), ("+ q-bin in the strata", None, True)) + tuple((nm, (lambda b, nm=nm: b == nm), True) for _, _, nm in BINS):
        r = pooled(units, fn, wq)
        if r is None or not np.isfinite(r[0]):
            print(f"   {name:24s}: -"); continue
        b, sd, k = r
        print(f"   {name:24s}: beta {b:+7.0f} ms per loading neighbour  (interval {b - 1.96 * sd:+7.0f} .. {b + 1.96 * sd:+7.0f}; n {k})"
              + ("   *" if abs(b) > 1.96 * sd else ""))


def main():
    for model, phase, prefixes in (("Llama-2 (T136)", "llama", ("lm_c1", "lm_c2")), ("Qwen2.5 (T137)", "qwengrid", ("lm_d1", "lm_d2")),
                                   ("Qwen2.5 short hits (T140 q11)", "qwenshort", ("lm_e1", "lm_e2"))):
        for load in ("s32", "s16", "s8"):
            for b in A.BATCHES:
                units = []
                for p in prefixes:
                    for cell in A.cells(p, phase):
                        if cell[3] == load and cell[4] == b and "q6" not in cell[0]:
                            try:
                                u = arm_units(cell)
                            except (FileNotFoundError, IndexError):
                                u = None
                            if u:
                                units.append(u)
                if units:
                    show(f"== {model}, load {load}, B={b}", units)


if __name__ == "__main__":
    main()
