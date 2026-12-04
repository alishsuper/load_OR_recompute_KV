#!/usr/bin/env python3
"""T138 -- WHAT ONE LOAD COSTS THE OTHERS, read from the coin arms (off-engine; registered 2026-10-01 before any arm was read).

    tools/t138_externality.py lm_c1 --phase llama            (one session of T136)
    tools/t138_externality.py lm_c1 lm_c2 --phase llama      (both: the registered reading needs both)
    tools/t138_externality.py lm_d1 lm_d2 --phase qwengrid   (T137's arms, when they bank)

THE QUESTION. Proposition 3 is the engine's rule: recompute if T_rec + D_GPU < T_load + D_tier, where the two D terms are the
delay a request's choice adds to the OTHER requests. Nothing so far measures them. In a coin arm every hit is loaded or
recomputed by a coin, so for any request the number of its NEIGHBOURS that load is random. How a request's TTFT depends on that
number is the difference D_tier - D_GPU per neighbour: what it costs a request that one neighbour loaded instead of recomputing.

THE DESIGN, fixed before reading any banked arm.
  * Neighbours are set by the SCHEDULE, never by measured times. The client is closed-loop: data/sched/<name>.json gives every
    request index its in-flight level c ("workers"), so request i can share the engine with indices i-(c-1) .. i+(c-1). Arrival
    and finish times depend on the coin (a loading request finishes later), so a neighbourhood built from them would be chosen
    by the outcome; the index window is fixed before the run.
  * Exposure X_i = how many of those neighbours that had a hit were LOADED (coin heads); M_i = how many had a hit at all.
    M_i is fixed by the workload; given M_i, X_i is Binomial(M_i, 1/2) by the coin.
  * Estimate: beta = the within-stratum slope of TTFT_i on X_i, strata = (cell, the request's own side -- loaded / recomputed /
    no hit, its hit-length group, M_i). Units: ms of TTFT per neighbour that loads instead of recomputing. beta > 0: a load costs
    the others more than a recompute does (D_tier > D_GPU).
  * Null by re-randomisation: under "a neighbour's side changes nothing", TTFT is fixed, so re-drawing every hit's coin and
    recomputing X gives the distribution beta would have by chance. Reported: beta, the null's SD, the two-sided p, and THE
    INTERVAL = beta +/- 1.96 x the null's SD. On the synthetic engine (50 runs each, before any banked arm was read) this
    interval covers the truth in 94 % of runs with no spillover and 100 % with one (it is conservative when there is an
    effect), while a moving-block bootstrap covered 86 % in both and called 14 % of no-spillover runs significant. So the
    block bootstrap is printed as a SECONDARY interval and never decides the reading.
  * Sensitivity, reported and not judged: the half window, and neighbours AHEAD only (j < i).

VALID iff the neighbours' load share is inside 0.40-0.60 and at least 200 requests have a neighbour with a hit; else INVALID
(the registration's "sides not balanced" / "the set cannot be rebuilt"). A measurable externality = the interval clear of zero
in at least one (B, load) state in BOTH sessions with the same sign; that is the input T92 needs. No effect found is a finding.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

os.environ.setdefault("OMP_NUM_THREADS", "4")        # a shared box, often with an arm in flight: never fan out over 48 cores
os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")
os.environ.setdefault("MKL_NUM_THREADS", "4")

import numpy as np  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t136_analysis as A  # noqa: E402

SCHED = {"s8": "stoch_a", "s16": "stoch_a_w16", "s32": "stoch_a_w32"}
N_NULL = 2000
N_BOOT = 1000
BLOCK = 64
MIN_UNITS = 200
BALANCE = (0.40, 0.60)

REGISTRATION = """(T138) WHAT ONE LOAD COSTS THE OTHERS -- off-engine, from the coin arms (registered 10-01, data/task_queue.json T138 and this
  tool's header, before any banked arm was read). Neighbours = the indices the schedule lets share the engine with a request
  (i +/- (c - 1), c = its in-flight level); X = how many of them with a hit were LOADED by the coin; beta = the within-stratum
  slope of TTFT on X (strata: cell, own side, own hit group, the number of neighbours with a hit): ms of TTFT per neighbour that
  loads instead of recomputing, i.e. D_tier - D_GPU. Null by re-drawing the coins; interval = beta +/- 1.96 x the null's SD
  (a moving-block bootstrap undercovered on the synthetic engine and is printed as secondary only).
  VALID iff the neighbours' load share is in 0.40-0.60 and >= 200 requests have a hit neighbour. A MEASURABLE externality = the
  interval clear of zero in at least one (B, load) state in BOTH sessions with the same sign. Half-window and ahead-only
  estimates are sensitivity, reported and not judged."""


# ------------------------------------------------------------------------------------------------------- the schedule
def sched_workers(name, n, root=None):
    """The in-flight level per request index, as bench_client reads it: 1 unless a segment says otherwise."""
    with open(os.path.join(root or REPO, "data", "sched", name + ".json")) as fh:
        sj = json.load(fh)
    w = [1] * n
    for seg in sj["segments"]:
        for k in range(seg["start"], min(seg["start"] + seg["count"], n)):
            w[k] = int(seg["workers"])
    return w


# ------------------------------------------------------------------------------------------------------- units
def build_units(n, y_ms, own, group, workers, half=False, ahead_only=False):
    """Per request index: outcome, stratum parts and the neighbour matrix.

    y_ms[i]: TTFT in ms or None (no row); own[i]: 'load' / 'rec' / None (no hit -> no coin); group[i]: hit-length group or None.
    Returns (idx, y, nb) with idx the indices that have an outcome, and nb an (n x n) 0/1 matrix: nb[i, j] = 1 iff j is a
    neighbour of i that had a hit (so X = nb @ heads and M = nb.sum(1))."""
    nb = np.zeros((n, n), dtype=np.float64)
    hit = np.array([o is not None for o in own], dtype=bool)
    for i in range(n):
        c = workers[i]
        r = (c - 1 + 1) // 2 if half else c - 1
        if r <= 0:
            continue
        lo, hi = max(0, i - r), (i if ahead_only else min(n - 1, i + r))
        for j in range(lo, hi + 1):
            if j != i and hit[j]:
                nb[i, j] = 1.0
    idx = np.array([i for i in range(n) if y_ms[i] is not None], dtype=int)
    y = np.array([y_ms[i] for i in idx], dtype=np.float64)
    return idx, y, nb


def strata_of(idx, own, group, m, cell=""):
    """One label per unit: (cell, own side, own hit group, number of neighbours with a hit)."""
    return [(cell, own[i] or "nohit", group[i] or "-", int(m[k])) for k, i in enumerate(idx)]


def _codes(labels):
    """Stratum labels (any hashables) -> integer codes."""
    seen = {}
    return np.array([seen.setdefault(lab, len(seen)) for lab in labels], dtype=np.int64)


def _demean(v, labels):
    """v minus its stratum mean, column-wise; labels: one hashable (or an integer code) per row."""
    codes = labels if isinstance(labels, np.ndarray) else _codes(labels)
    v = np.asarray(v, dtype=np.float64)
    k = int(codes.max()) + 1 if len(codes) else 0
    cnt = np.maximum(np.bincount(codes, minlength=k), 1).astype(np.float64)      # a code absent from a resample divides by 1
    if v.ndim == 1:
        return v - (np.bincount(codes, weights=v, minlength=k) / cnt)[codes]
    tot = np.zeros((k, v.shape[1])); np.add.at(tot, codes, v)
    return v - (tot / cnt[:, None])[codes]


def beta_within(x, y, labels):
    """The within-stratum slope of y on x, and the residual sum of squares of x (0 = no variation to learn from)."""
    xd, yd = _demean(x, labels), _demean(y, labels)
    sxx = float((xd * xd).sum())
    return (float((xd * yd).sum()) / sxx if sxx > 0 else float("nan")), sxx


def null_betas(nb_units, y, labels, hit_idx, n, n_null=N_NULL, seed=138):
    """beta under re-drawn coins: every hit gets a fresh fair coin, X is recomputed, TTFT and the strata stay as they are."""
    rng = np.random.default_rng(seed)
    s = np.zeros((n, n_null))
    s[hit_idx, :] = rng.integers(0, 2, size=(len(hit_idx), n_null))
    xs = _demean(nb_units @ s, labels)                       # units x n_null
    yd = _demean(y, labels)
    sxx = (xs * xs).sum(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        b = (xs * yd[:, None]).sum(axis=0) / sxx
    return b[np.isfinite(b)]


def block_ci(x, y, labels, order, block=BLOCK, n_boot=N_BOOT, seed=138):
    """Moving-block bootstrap 95 % interval for beta: blocks of consecutive request indices, drawn with replacement."""
    rng = np.random.default_rng(seed)
    pos = np.argsort(order, kind="stable")
    k = len(pos)
    if k < 2 * block:
        return float("nan"), float("nan")
    starts_max = k - block
    n_blocks = int(np.ceil(k / block))
    codes = _codes(labels)
    out = []
    for _ in range(n_boot):
        st = rng.integers(0, starts_max + 1, size=n_blocks)
        rows = np.concatenate([pos[s0:s0 + block] for s0 in st])[:k]
        b, sxx = beta_within(x[rows], y[rows], codes[rows])
        if np.isfinite(b):
            out.append(b)
    if len(out) < 0.9 * n_boot:
        return float("nan"), float("nan")
    return float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def estimate(n, y_ms, own, group, workers, cell="", half=False, ahead_only=False, seed=138):
    """Everything for one arm: beta, its null, its interval, and the validity counts."""
    idx, y, nb = build_units(n, y_ms, own, group, workers, half, ahead_only)
    heads = np.array([1.0 if o == "load" else 0.0 for o in own])
    hit_idx = np.array([i for i, o in enumerate(own) if o is not None], dtype=int)
    nbu = nb[idx]
    x, m = nbu @ heads, nbu.sum(axis=1)
    labels = strata_of(idx, own, group, m, cell)
    b, sxx = beta_within(x, y, labels)
    nulls = null_betas(nbu, y, labels, hit_idx, n, seed=seed)
    sd = float(nulls.std()) if len(nulls) else float("nan")
    p = float((np.abs(nulls) >= abs(b)).mean()) if len(nulls) and np.isfinite(b) else float("nan")
    blo, bhi = block_ci(x, y, labels, idx, seed=seed)
    lo, hi = b - 1.96 * sd, b + 1.96 * sd                      # the registered interval: the re-randomisation null's width
    exposed = int((m > 0).sum())
    share = float(x.sum() / m.sum()) if m.sum() > 0 else float("nan")
    return {"beta": b, "null_sd": sd, "p": p, "lo": lo, "hi": hi, "blo": blo, "bhi": bhi, "n": int(len(idx)), "exposed": exposed, "share": share,
            "mean_m": float(m.mean()) if len(m) else 0.0, "x": x, "y": y, "labels": labels, "order": idx, "nbu": nbu,
            "hit_idx": hit_idx}


def valid(e):
    bad = []
    if e["exposed"] < MIN_UNITS:
        bad.append(f"only {e['exposed']} request(s) have a neighbour with a hit (< {MIN_UNITS})")
    if not (BALANCE[0] <= e["share"] <= BALANCE[1]):
        bad.append(f"the neighbours' load share is {e['share']:.2f}, outside {BALANCE[0]:.2f}-{BALANCE[1]:.2f}")
    return bad


# ------------------------------------------------------------------------------------------------------- reading arms
def arm_inputs(r, root=None):
    """(n, y_ms, own, group) by request index from a t136_analysis.read_arm record."""
    feed, dec = r["feed"], r["dec"]
    ids = [int(k[4:]) for k in list(feed) + list(dec)]
    n = (max(ids) + 1) if ids else 0
    y = [None] * n; own = [None] * n; group = [None] * n
    for rid, t in feed.items():
        y[int(rid[4:])] = t * 1e3
    doc = A.per_doc(r["workload"], root)
    for rid, d in dec.items():
        if d["beyond"] > 0:
            i = int(rid[4:])
            own[i] = "load" if d["heads"] else "rec"
            group[i] = "1doc" if d["beyond"] < 1.5 * doc else "2doc"
    return n, y, own, group


def report(prefix, phase, root=None, out=print):
    out(f"\n== {prefix} ({phase})")
    by_state, rows = {}, []
    for cell in A.cells(prefix, phase):
        r = A.read_arm(cell, root)
        if not r["banked"] or not r["dec"]:
            out(f"  {cell[0]:<18} not banked or no coin line -- skipped"); continue
        n, y, own, group = arm_inputs(r, root)
        w = sched_workers(SCHED[cell[3]], n)
        e = estimate(n, y, own, group, w, cell=cell[0])
        bad = valid(e)
        half = estimate(n, y, own, group, w, cell=cell[0], half=True)
        ahead = estimate(n, y, own, group, w, cell=cell[0], ahead_only=True)
        out(f"  {cell[0]:<18} B={cell[4]} {cell[3]:<4} {cell[2]:<12} units {e['n']:>4}  exposed {e['exposed']:>4}  mean hit-neighbours "
            f"{e['mean_m']:.1f}  load share {e['share']:.2f}  beta {e['beta']:+8.1f} ms/neighbour [{e['lo']:+.0f}, {e['hi']:+.0f}]  "
            f"p {e['p']:.3f}  (block bootstrap [{e['blo']:+.0f}, {e['bhi']:+.0f}])   half {half['beta']:+.1f}  ahead {ahead['beta']:+.1f}"
            + ("" if not bad else "   INVALID: " + "; ".join(bad)))
        if not bad:
            by_state.setdefault((cell[4], cell[3]), []).append(e)
        rows.append((cell, e, bad))
    table = {}
    for key, es in sorted(by_state.items()):
        x = np.concatenate([e["x"] for e in es]); y = np.concatenate([e["y"] for e in es])
        labels = [lab for e in es for lab in e["labels"]]
        order = np.concatenate([e["order"] + 100000 * k for k, e in enumerate(es)])
        b, _ = beta_within(x, y, labels)
        blo, bhi = block_ci(x, y, labels, order)
        # the pooled null: re-draw within each arm, then pool the re-drawn exposures the same way
        rng_seed = 138
        xs = []
        for k, e in enumerate(es):
            rng = np.random.default_rng(rng_seed + k)
            n_all = e["nbu"].shape[1]
            s = np.zeros((n_all, N_NULL)); s[e["hit_idx"], :] = rng.integers(0, 2, size=(len(e["hit_idx"]), N_NULL))
            xs.append(e["nbu"] @ s)
        xn = _demean(np.concatenate(xs, axis=0), labels); yd = _demean(y, labels)
        with np.errstate(divide="ignore", invalid="ignore"):
            nb = (xn * yd[:, None]).sum(axis=0) / (xn * xn).sum(axis=0)
        nb = nb[np.isfinite(nb)]
        p = float((np.abs(nb) >= abs(b)).mean()) if len(nb) else float("nan")
        sd = float(nb.std()) if len(nb) else float("nan")
        lo, hi = b - 1.96 * sd, b + 1.96 * sd
        table[key] = {"beta": b, "lo": lo, "hi": hi, "blo": blo, "bhi": bhi, "p": p, "null_sd": sd, "arms": len(es)}
        out(f"  STATE B={key[0]} {A.LOAD_NAMES[key[1]]}: beta {b:+.1f} ms per loading neighbour [{lo:+.0f}, {hi:+.0f}], p {p:.3f}  "
            f"(block bootstrap [{blo:+.0f}, {bhi:+.0f}]; {len(es)} arm(s), {len(y)} requests)")
    return table


def measurable(tables):
    """The registered reading over sessions: [(state, sign)] whose interval is clear of zero in EVERY session with one sign."""
    if not tables or any(not t for t in tables):
        return []
    out = []
    for key in tables[0]:
        signs = []
        for t in tables:
            c = t.get(key)
            if c is None or not np.isfinite(c["lo"]) or not np.isfinite(c["hi"]) or c["lo"] <= 0 <= c["hi"]:
                signs = []; break
            signs.append(1 if c["lo"] > 0 else -1)
        if signs and len(set(signs)) == 1:
            out.append((key, signs[0]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", choices=("llama", "qwengrid", "qwenshort"), default="llama")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print(REGISTRATION)
    tables = [report(p, a.phase, a.root) for p in a.prefixes]
    got = measurable(tables)
    if len(a.prefixes) < 2:
        print("\nREADING: PENDING (one session; the registered reading needs both)")
    elif got:
        print("\nREADING: A MEASURABLE EXTERNALITY in " + ", ".join(
            f"B={k[0]} {k[1]} ({'a load costs the others MORE than a recompute' if s > 0 else 'a load costs the others LESS'})" for k, s in got))
    else:
        print("\nREADING: no state has its interval clear of zero with one sign in both sessions -- no measurable externality at this size")
    return 0


if __name__ == "__main__":
    sys.exit(main())
