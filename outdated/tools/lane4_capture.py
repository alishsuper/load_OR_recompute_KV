#!/usr/bin/env python3
"""How much of lane 4's oracle is PREDICTABLE from features available at decision time?

WHY. Lane 4 (fetch-or-recompute) has a per-request oracle ceiling of 1,769 ms over the best
constant, of which our one-line gate takes 665 ms (38%). The remaining 1,105 ms is unclaimed
by any policy, learned or otherwise. Before proposing an RL agent for it we owe the same step
that closed lanes 1-3 and 5: **price the decision before building the agent.**

THE QUESTION THIS ANSWERS. The oracle knows, per request, whether fetching or recomputing was
faster -- by looking at both outcomes. A deployable policy cannot. So: how much of that oracle
gap is recoverable from features a policy WOULD have at decision time?

  * high offline capture  => the lane is POLICY-limited, a learner has room, RL is worth proposing
  * low offline capture   => our rule is already near the information limit, and a learner
                             will not reach past it either -- same verdict as lane 1, where
                             KVP and LRU+best-signal independently plateaued at 6-7%

THE HONEST CAVEATS, because this bound is loose in BOTH directions.
  * The oracle picks per request from two SEPARATE runs, so it ignores that choosing differently
    changes queueing for every other request. The true achievable ceiling is BELOW 1,769 ms by
    an unknown amount. Same caveat Belady carries on lane 1.
  * Offline capture is an UPPER bound for a policy class: it fits and evaluates on the same
    data unless cross-validated, so we cross-validate.
  * Features are limited to what the banked rows actually carry (see FEATURES below). A richer
    instrumented run could expose more; this measures what we can see today, not what exists.

Usage:  .venv/bin/python tools/lane4_capture.py
"""
import json
import math
import os
import statistics as st

RES = "results/prefetch_ceiling"


def load(arm):
    p = os.path.join(RES, f"{arm}.json")
    if not os.path.exists(p):
        return None
    return json.load(open(p))["results"]


def build(keep_arm, byp_arm):
    """Per-request rows with (features, which_was_better, how_much)."""
    K = {r["index"]: r for r in load(keep_arm) or [] if not r.get("error")}
    B = {r["index"]: r for r in load(byp_arm) or [] if not r.get("error")}
    common = sorted(set(K) & set(B))
    seen, last_at, rows = {}, {}, []
    for i in common:
        k, b = K[i], B[i]
        if k.get("ttft") is None or b.get("ttft") is None:
            continue
        pk = k.get("prefix_key")
        t = k.get("scheduled_at") or 0.0
        rows.append({
            "index": i,
            # FEATURES a policy would actually have at decision time:
            "reuse_count": seen.get(pk, 0),          # times this prefix seen before
            "recency": t - last_at.get(pk, t),       # seconds since this prefix last appeared
            "arrival_gap": t - (rows[-1]["t"] if rows else t),
            "out_tokens": k.get("output_tokens") or 0,
            "t": t,
            # OUTCOMES (not available to a policy; used only to score it):
            "keep": k["ttft"], "byp": b["ttft"],
        })
        seen[pk] = seen.get(pk, 0) + 1
        last_at[pk] = t
    return rows


def score(rows, decide):
    """Mean TTFT if `decide(row)` picks the arm. True = fetch (keep), False = bypass."""
    return st.mean(r["keep"] if decide(r) else r["byp"] for r in rows)


def main():
    rows = build("belady_rec_v4", "bypass_v4c")
    if not rows:
        print("banked pair not found"); return
    n = len(rows)
    K = st.mean(r["keep"] for r in rows)
    B = st.mean(r["byp"] for r in rows)
    O = st.mean(min(r["keep"], r["byp"]) for r in rows)
    best_const = min(K, B)
    ceiling = best_const - O
    print(f"LANE 4 — OFFLINE CAPTURE OF THE ORACLE GAP   (n={n})\n")
    print(f"  always fetch          {K:>7.3f} s")
    print(f"  never fetch           {B:>7.3f} s   <- best constant")
    print(f"  per-request oracle    {O:>7.3f} s")
    print(f"  ceiling over constant {ceiling*1000:>7.0f} ms\n")

    # How often is fetching actually the right call? If it is almost never, the lane really is
    # a constant and our gate's 38% comes from somewhere else.
    fetch_better = sum(1 for r in rows if r["keep"] < r["byp"])
    print(f"  fetching was the better call on {fetch_better}/{n} = {fetch_better/n*100:.1f}% of requests\n")

    # 2-fold cross-validated threshold policies on each single feature.
    half = n // 2
    folds = [(rows[:half], rows[half:]), (rows[half:], rows[:half])]
    print(f"  {'feature':<16}{'best rule (cross-validated)':>34}{'capture of ceiling':>22}")
    for feat in ("reuse_count", "recency", "arrival_gap", "out_tokens"):
        vals = sorted({r[feat] for r in rows})
        if len(vals) < 2:
            continue
        cands = vals[:: max(1, len(vals) // 40)][:40]
        gains = []
        for train, test in folds:
            best, best_thr, best_dir = -1e9, None, None
            for thr in cands:
                for direction in (True, False):
                    d = (lambda r, t=thr, dd=direction: (r[feat] >= t) == dd)
                    g = min(st.mean(x["keep"] for x in train),
                            st.mean(x["byp"] for x in train)) - score(train, d)
                    if g > best:
                        best, best_thr, best_dir = g, thr, direction
            d = (lambda r, t=best_thr, dd=best_dir: (r[feat] >= t) == dd)
            bc = min(st.mean(x["keep"] for x in test), st.mean(x["byp"] for x in test))
            gains.append(bc - score(test, d))
        g = st.mean(gains)
        print(f"  {feat:<16}{'fetch if ' + feat + (' >= ' if best_dir else ' < ') + f'{best_thr:.3g}':>34}"
              f"{g*1000:>15.0f} ms  {g/ceiling*100:>4.0f}%")
    print(f"\n  our live gate (bytes in flight, fixed threshold):   665 ms   38%")
    print("""
  READ IT AGAINST LANE 1. There, a trained RL policy and a hand-picked heuristic independently
  plateaued at 6-7% of the ceiling, and that convergence was the evidence the lane is
  information-limited. If every feature here also lands near our gate's 38%, the same reading
  applies and RL is not worth proposing. If some feature reaches well past it, the lane is
  policy-limited and the residual is real.""")


if __name__ == "__main__":
    main()
