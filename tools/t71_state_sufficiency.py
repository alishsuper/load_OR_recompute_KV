#!/usr/bin/env python3
"""T71 (2026-09-10): WHY does a learner have room on the fetch decision and none on the write decision?

THE FACT TO EXPLAIN. T37b (Llama, H_adj 2,548 ms) and T61 (Qwen, 1,601 ms) both measure real headroom over the
wait rule on the FETCH decision, and T66's stage C finds nothing that beats `touch>=2` on the WRITE decision --
every gap-based candidate significantly worse. That asymmetry is currently an empirical fact with no mechanism.

THE HYPOTHESIS. The touch counter is very nearly a SUFFICIENT STATISTIC for the write decision: once you know how
many times a block has been asked for, the rest of the observable state tells you little more about whether it
will be read again. The fetch decision has no such summary -- it turns on queue depth, in-flight bytes and the
rule's own margin, and no single counter captures them.

TWO TESTS, and the distinction matters:

  REGISTERED (data/task_queue.json T71, written 09-10 before any of this ran):
      "the available state predicts the WRITE outcome substantially better than the FETCH outcome ... AUC
       difference >= 0.10", failing under 0.10.
      This is an ABSOLUTE comparison of how predictable the two outcomes are. It is the pass/fail bar and it is
      honoured here unchanged.

  SUFFICIENCY (added 09-10, BEFORE running either, and said so rather than slipped in):
      The registered test does not actually measure sufficiency. "Touch is nearly sufficient" is an INCREMENTAL
      claim -- adding state beyond the counter buys little -- and two outcomes can be equally predictable while
      one is summarised by a counter and the other is not. So this also reports, for each decision:
          AUC(the counter alone)   vs   AUC(the counter + everything else observable)
      A small increment on the write side and a large one on the fetch side is what the hypothesis predicts, and
      it is the quantity the mechanism sentence in the paper would actually rest on.

  Both are reported. The registered bar decides pass/fail; the increment is the mechanism, and if the two
  disagree that disagreement is the finding and gets written down as one.

NO MODEL FITTING BEYOND A LOGISTIC on standardised features, 5-fold cross-fitted, so an AUC of 0.5 means "this
state says nothing" rather than "my model was too small".

Usage: .venv/bin/python3 tools/t71_state_sufficiency.py [--json OUT]
"""
import argparse
import json
import math
import os
import random
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_RID = re.compile(r"rlkv\d{6}")
FOLDS = 5
GAP = 0.10


def auc(y, s):
    """Rank-based AUC; ties get half credit."""
    pairs = sorted(zip(s, y))
    pos = sum(y); neg = len(y) - pos
    if pos == 0 or neg == 0:
        return float("nan")
    rank, i, tot = 0.0, 0, 0.0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg = (i + j - 1) / 2.0 + 1.0
        for k in range(i, j):
            if pairs[k][1]:
                tot += avg
        i = j
    return (tot - pos * (pos + 1) / 2.0) / (pos * neg)


def logistic_cv(X, y, folds=FOLDS, iters=300, lr=0.3, seed=0):
    """Cross-fitted logistic AUC. Standardised features; no regularisation tuning, no peeking."""
    n, d = len(X), len(X[0])
    mu = [st.mean(col) for col in zip(*X)]
    sd = [(st.pstdev(col) or 1.0) for col in zip(*X)]
    Z = [[(v - mu[k]) / sd[k] for k, v in enumerate(row)] for row in X]
    rng = random.Random(seed)
    idx = list(range(n)); rng.shuffle(idx)
    scores = [0.0] * n
    for f in range(folds):
        te = set(idx[f::folds]); tr = [i for i in idx if i not in te]
        w = [0.0] * d; b = 0.0
        for _ in range(iters):
            gw = [0.0] * d; gb = 0.0
            for i in tr:
                z = b + sum(w[k] * Z[i][k] for k in range(d))
                p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))
                e = p - y[i]
                gb += e
                for k in range(d):
                    gw[k] += e * Z[i][k]
            m = max(len(tr), 1)
            b -= lr * gb / m
            for k in range(d):
                w[k] -= lr * gw[k] / m
        for i in te:
            scores[i] = b + sum(w[k] * Z[i][k] for k in range(d))
    return auc(y, scores)


def write_rows():
    """T66's admission log: state at STORE time, outcome = was the block later loaded."""
    path = os.path.join(REPO, "logs", "admit_decisions_wadmit_w7l.jsonl")
    st_rows, loaded = [], set()
    for line in open(path):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        if r.get("t") == "load":
            if r.get("key"):
                loaded.add(r["key"])
        elif r.get("key"):
            st_rows.append(r)
    out = []
    for r in st_rows:
        out.append({"touch": float(r.get("touch", 0)),
                    "gap": float(r.get("gap", -1)),
                    "full": float(r.get("full", 0.0)),
                    "refs": float(r.get("refs", 0)),
                    "nbytes": float(r.get("nbytes", 0)),
                    "y": 1 if r["key"] in loaded else 0})
    return out


def fetch_rows():
    """T37b's wait log joined to realised TTFT: state at DECISION time, outcome = slower than the run's median."""
    dec = os.path.join(REPO, "logs", "wait_decisions_flip_w8l.jsonl")
    arm = os.path.join(REPO, "results", "prefetch_ceiling", "flip_w8l.json")
    real = {}
    for r in json.load(open(arm))["results"]:
        if r.get("ttft") is not None and not r.get("error"):
            real[f"rlkv{int(r['index']):06d}"] = float(r["ttft"])
    rows, seen = [], set()
    for line in open(dec):
        line = line.strip()
        if not line:
            continue
        d = json.loads(line)
        m = _RID.search(str(d.get("req_id") or ""))
        if not m or m.group(0) in seen or d.get("margin") is None:
            continue
        seen.add(m.group(0))
        if m.group(0) in real:
            rows.append({"margin": float(d["margin"]), "tokens": float(d.get("tokens", 0)),
                         "inflight": float(d.get("inflight", 0)), "backlog": float(d.get("backlog", 0)),
                         "rate": float(d.get("rate", 0)), "ttft": real[m.group(0)]})
    med = st.median(r["ttft"] for r in rows)
    for r in rows:
        r["y"] = 1 if r["ttft"] > med else 0
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    print(__doc__.split("Usage:")[0].strip())

    W = write_rows(); F = fetch_rows()
    print(f"\n  WRITE: {len(W):,} store decisions, {sum(r['y'] for r in W):,} later loaded "
          f"({100*sum(r['y'] for r in W)/len(W):.1f}%)")
    print(f"  FETCH: {len(F):,} joined decisions, outcome = TTFT above the run's median")

    wc = [[r["touch"]] for r in W]
    wa = [[r["touch"], r["gap"], r["full"], r["refs"], r["nbytes"]] for r in W]
    wy = [r["y"] for r in W]
    fc = [[r["margin"]] for r in F]
    fa = [[r["margin"], r["tokens"], r["inflight"], r["backlog"], r["rate"]] for r in F]
    fy = [r["y"] for r in F]

    w_one, w_all = logistic_cv(wc, wy), logistic_cv(wa, wy)
    f_one, f_all = logistic_cv(fc, fy), logistic_cv(fa, fy)

    print("\n  === REGISTERED TEST: how predictable is each outcome from all available state? ===")
    print(f"    WRITE  AUC(all state) = {w_all:.3f}")
    print(f"    FETCH  AUC(all state) = {f_all:.3f}")
    d = w_all - f_all
    reg = d >= GAP
    print(f"    difference = {d:+.3f}  (registered bar: WRITE - FETCH >= {GAP:.2f})")
    print(f"    -> {'PASSES' if reg else 'FAILS'} the registered bar")

    print("\n  === SUFFICIENCY: what does state BEYOND the headline counter buy? ===")
    print(f"    WRITE  touch alone {w_one:.3f}  ->  + gap/occupancy/refs/size {w_all:.3f}   increment {w_all-w_one:+.3f}")
    print(f"    FETCH  margin alone {f_one:.3f}  ->  + tokens/inflight/backlog/rate {f_all:.3f}   increment {f_all-f_one:+.3f}")
    suff = (w_all - w_one) < (f_all - f_one)
    print(f"    -> extra state buys {'LESS on the write side' if suff else 'MORE on the write side'}, "
          f"which {'SUPPORTS' if suff else 'CONTRADICTS'} 'the counter is nearly sufficient for the write decision'")

    print("\n  === READING ===")
    if reg and suff:
        print("    Both agree: the write outcome is more predictable AND its counter already captures most of what")
        print("    is predictable, while the fetch decision gains from state no counter summarises. That is the")
        print("    mechanism behind the asymmetry, and the paper can state it.")
    elif suff and not reg:
        print("    They disagree, and the DISAGREEMENT is the finding. The registered absolute bar fails, so the two")
        print("    outcomes are comparably predictable -- but the increment says the counter already captures the")
        print("    write side while the fetch side needs more. Sufficiency, not predictability, is what separates")
        print("    them. Report the registered result as failed and this as the mechanism, both.")
    elif reg and not suff:
        print("    The write outcome is more predictable, but extra state helps it MORE than the fetch side -- so")
        print("    'the counter is sufficient' is not why stage C found no room. The mechanism is elsewhere.")
    else:
        print("    Neither holds. The asymmetry is not explained by state sufficiency and must be reported as an")
        print("    unexplained empirical fact rather than dressed in a mechanism it does not have.")

    if a.json:
        json.dump({"write_auc_counter": w_one, "write_auc_all": w_all,
                   "fetch_auc_counter": f_one, "fetch_auc_all": f_all,
                   "registered_gap": d, "registered_pass": reg, "sufficiency_supported": suff,
                   "n_write": len(W), "n_fetch": len(F)}, open(a.json, "w"), indent=1)
        print(f"\n  wrote {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
