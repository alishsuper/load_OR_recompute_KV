"""Is the fetch-or-recompute decision LEARNABLE from what the gate can see before it decides?

The per-request oracle (best of fetch / recompute for each request, from a keep arm and a
bypass arm on the same request sequence) is a HINDSIGHT number: it knows the TTFT that
happened. A policy only sees the state before deciding. This tool measures the PREDICTABLE
share of that ceiling: a cross-validated model on pre-decision features chooses fetch or
recompute per request, and its realised mean TTFT is scored against the oracle, the best
constant, and (when a gated arm on the same sequence exists) our fixed 256 MB gate.

Pre-decision features, all reconstructable from the request sequence and the client rows
(nothing the serving system would not know at decision time):
  since_last_seen   requests since this prefix was last used (proxy for the tier it sits in)
  prompt_chars      size of the hit
  n_docs            documents in the prompt
  in_flight         requests in flight when this one started (keep arm)
  index             position in the sequence (the clock; ablated in one row)
  ema_prev_ttft     mean TTFT of the last 8 completed requests (the congestion signal a
                    deployed policy can keep)
Label: advantage of fetching = TTFT_bypass - TTFT_keep at the same index (> 0: fetch wins).
Policy: fetch iff the out-of-fold predicted advantage > 0.

Caveats (stated in the ledger, 2026-08-28 16:45): the counterfactual comes from two arms whose
queue dynamics diverge, and a policy acting online changes the state it observes -- this is an
OFFLINE estimate, optimistic by an unknown margin; the online test is a same-session pair.

Usage:
  gate_learnability.py KEEP BYPASS [--gated GATED] [--workload data/workload/hiloc4800L/requests.jsonl]
                       [--features all|hit|congestion|noclock] [--results results/prefetch_ceiling]
"""
from __future__ import annotations

import argparse
import json
import os
import statistics as st
import sys
import warnings

import numpy as np

FEATURES = ["since_last_seen", "prompt_chars", "n_docs", "in_flight", "index", "ema_prev_ttft"]
GROUPS = {
    "all": (0, 1, 2, 3, 4, 5),
    "hit": (0, 1, 2),
    "congestion": (3, 5),
    "noclock": (0, 1, 2, 3, 5),
}


def load_rows(path):
    return {r["index"]: r for r in json.load(open(path))["results"]
            if not r.get("error") and r.get("ttft") is not None}


def load_workload(path):
    out = {}
    if not path or not os.path.exists(path):
        return out
    for n, line in enumerate(open(path)):
        r = json.loads(line)
        out[n] = (len(r.get("prompt", "")), len(r.get("doc_ids", [])))
    return out


def build_dataset(keep_rows, byp_rows, workload=None):
    """Features from the keep arm's timeline (the system that fetches), labels from both arms."""
    workload = workload or {}
    common = sorted(set(keep_rows) & set(byp_rows))
    last, since = {}, {}
    for i in sorted(keep_rows):
        pk = keep_rows[i].get("prefix_key")
        since[i] = (i - last[pk]) if pk in last else 100000
        last[pk] = i
    ends = {i: keep_rows[i]["started_at"] + keep_rows[i]["ttft"] for i in common}
    starts = sorted(common, key=lambda i: keep_rows[i]["started_at"])
    X, y, idx = [], [], []
    for i in starts:
        t = keep_rows[i]["started_at"]
        in_flight = sum(1 for j in common if keep_rows[j]["started_at"] < t < ends[j])
        prev = sorted((ends[j], keep_rows[j]["ttft"]) for j in common if ends[j] < t)[-8:]
        ema = st.mean(v for _, v in prev) if prev else 0.0
        pc, nd = workload.get(i, (0, 0))
        X.append([since[i], pc, nd, in_flight, i, ema])
        y.append(byp_rows[i]["ttft"] - keep_rows[i]["ttft"])
        idx.append(i)
    return np.array(X, float), np.array(y, float), idx


def cross_val_policy(X, y, seed=0, folds=5):
    """Out-of-fold predicted advantage per row (no row is scored by a model that saw it)."""
    from sklearn.ensemble import GradientBoostingRegressor
    from sklearn.model_selection import KFold
    pred = np.zeros(len(y))
    for tr, te in KFold(folds, shuffle=True, random_state=seed).split(X):
        m = GradientBoostingRegressor(n_estimators=200, max_depth=3, learning_rate=0.05,
                                      subsample=0.8, random_state=seed).fit(X[tr], y[tr])
        pred[te] = m.predict(X[te])
    return pred


def evaluate(keep_rows, byp_rows, workload=None, gated_rows=None, feats=GROUPS["all"], seed=0):
    X, y, idx = build_dataset(keep_rows, byp_rows, workload)
    X = X[:, list(feats)]
    ttk = np.array([keep_rows[i]["ttft"] for i in idx])
    ttb = np.array([byp_rows[i]["ttft"] for i in idx])
    best_const = float(min(ttk.mean(), ttb.mean()))
    oracle = float(np.minimum(ttk, ttb).mean())
    pred = cross_val_policy(X, y, seed)
    policy = float(np.where(pred > 0, ttk, ttb).mean())
    out = {"n": len(idx), "best_constant_s": best_const, "oracle_s": oracle, "policy_s": policy,
           "ceiling_ms": 1000 * (best_const - oracle), "policy_gain_ms": 1000 * (best_const - policy),
           "fetch_rate": float((pred > 0).mean())}
    out["policy_share"] = out["policy_gain_ms"] / out["ceiling_ms"] if out["ceiling_ms"] > 0 else float("nan")
    if gated_rows:
        ttg = np.array([gated_rows[i]["ttft"] for i in idx if i in gated_rows])
        out["gate_gain_ms"] = 1000 * (best_const - float(ttg.mean()))
        out["gate_share"] = out["gate_gain_ms"] / out["ceiling_ms"] if out["ceiling_ms"] > 0 else float("nan")
    return out


def main(argv=None) -> int:
    warnings.filterwarnings("ignore")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("keep"); ap.add_argument("bypass"); ap.add_argument("--gated")
    ap.add_argument("--workload", default="data/workload/hiloc4800L/requests.jsonl")
    ap.add_argument("--results", default="results/prefetch_ceiling")
    ap.add_argument("--features", default="all", choices=sorted(GROUPS))
    a = ap.parse_args(argv)
    p = lambda tag: os.path.join(a.results, f"{tag}.json")
    K, B = load_rows(p(a.keep)), load_rows(p(a.bypass))
    G = load_rows(p(a.gated)) if a.gated else None
    r = evaluate(K, B, load_workload(a.workload), G, GROUPS[a.features])
    line = (f"{a.keep} vs {a.bypass} [{a.features}] n={r['n']}: ceiling {r['ceiling_ms']:.0f} ms | "
            f"learned policy {r['policy_gain_ms']:.0f} ms ({100*r['policy_share']:.0f}% of ceiling, fetches {100*r['fetch_rate']:.0f}%)")
    if G:
        line += f" | fixed gate {a.gated} {r['gate_gain_ms']:.0f} ms ({100*r['gate_share']:.0f}%)"
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
