#!/usr/bin/env python3
"""T68 stage 1 (2026-09-10): is the lane-4 headroom LEARNER-SHAPED, and can a feasible policy take it?

REGISTERED BEFORE RUNNING (nothing below was chosen after seeing an output):

  Q1  IS THE ROOM CONTEXT-DEPENDENT?  A learner needs the rule to be wrong in SOME contexts and right in
      others. If flipping beats the rule in EVERY bucket, that is not a learner's room -- it is a rule that
      is wrong everywhere, and a constant captures it. Diagnostic: the sign of gain_b across buckets.
        LEARNER-SHAPED   if both signs appear and the positive mass is >= 25% of |total mass|
        CONSTANT-SHAPED  if every bucket has the same sign

  Q2  IS IT REAL, OR INTERFERENCE?  The bound assumes flipped and followed requests in a bucket are
      EXCHANGEABLE. They share one engine: flipping a fifth of the decisions changes queueing for everyone,
      so the flipped group can gain at the followed group's expense without any context effect at all. That
      is C2's own stated gap. Diagnostic: if followed requests are systematically slower when MORE of their
      neighbours were flipped, exchangeability is violated.
        CLEAN       if |Spearman(local flip share, followed TTFT)| < 0.20
        SUSPECT     otherwise -- the headroom is not safely attributable to context

  Q3  WHAT WOULD A FEASIBLE POLICY CAPTURE?  The only policy we can actually run takes the bucket's better
      action in the lowest-margin quintiles and defers to the rule elsewhere. Bucket is computable at
      decision time from the rule's own margin, so this is implementable, unlike a per-request oracle.
        GATE OPENS for a live arm only if Q1 = LEARNER-SHAPED, Q2 = CLEAN, and the restricted capture
        exceeds 300 ms with its bootstrap interval clear of the permutation null's p95.

Anything short of all three and no arm runs. Four learners have already failed against this rule; a fifth
should cost nothing unless the evidence says it is different this time.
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
POS_MASS_MIN = 0.25
RHO_MAX = 0.20
CAPTURE_MIN_MS = 300.0
REPS = 1000


def client_id(x):
    m = _RID.search(str(x or ""))
    return m.group(0) if m else None


def load(decisions, arm):
    """Join decisions to realised TTFT exactly as tools/lane4_counterfactual.py does."""
    real = {}
    for r in json.load(open(f"results/prefetch_ceiling/{arm}.json"))["results"]:
        if r.get("ttft") is not None and not r.get("error"):
            real[f"rlkv{int(r['index']):06d}"] = float(r["ttft"])
    rows, seen = [], set()
    for line in open(decisions):
        line = line.strip()
        if not line:
            continue
        d = json.loads(line)
        rid = client_id(d.get("req_id"))
        if not rid or rid in seen or not d.get("sticky", True) or d.get("margin") is None:
            continue
        seen.add(rid)
        if rid in real:
            rows.append({"rid": rid, "t": float(d.get("t", 0.0)), "flipped": bool(d.get("flipped")),
                         "margin": float(d["margin"]), "tokens": int(d.get("tokens", 0)),
                         "real": real[rid]})
    return rows


def bucketise(rows):
    """Quintile of margin x token class at the run's median -- lane4's scheme, so the two agree.

    The boundaries are returned as well as applied: the LIVE policy has to place a decision in a bucket at
    decision time, and it must use the same cut points this analysis did or the two are not the same policy.
    """
    ms = sorted(r["margin"] for r in rows)
    qs = [ms[int(len(ms) * f)] for f in (0.2, 0.4, 0.6, 0.8)]
    split = st.median(r["tokens"] for r in rows)
    for r in rows:
        q = sum(1 for x in qs if r["margin"] >= x)
        r["bucket"] = (q, 0 if r["tokens"] < split else 1)
    return rows, qs, split


def gains(rows):
    g = {}
    for r in rows:
        g.setdefault(r["bucket"], ([], []))[1 if r["flipped"] else 0].append(r["real"])
    return {b: (st.mean(f) - st.mean(fl), len(f), len(fl))
            for b, (f, fl) in sorted(g.items()) if len(f) >= 10 and len(fl) >= 10}


def spearman(xs, ys):
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        rk = [0.0] * len(v)
        for pos, i in enumerate(order):
            rk[i] = pos
        return rk
    a, b = rank(xs), rank(ys)
    n = len(a)
    if n < 3:
        return 0.0
    ma, mb = st.mean(a), st.mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return num / den if den else 0.0


def interference(rows, window=20):
    """Followed requests' TTFT against how many of their NEIGHBOURS were flipped.

    Neighbours are the `window` decisions nearest in time, which is the population that shares the engine
    with this request while it is in flight.
    """
    rows = sorted(rows, key=lambda r: r["t"])
    share, ttft = [], []
    for i, r in enumerate(rows):
        if r["flipped"]:
            continue
        lo, hi = max(0, i - window // 2), min(len(rows), i + window // 2)
        nb = rows[lo:hi]
        if len(nb) < 5:
            continue
        share.append(sum(1 for x in nb if x["flipped"]) / len(nb))
        ttft.append(r["real"])
    return spearman(share, ttft), len(share)


def restricted_capture(rows, g, k, seed=0):
    """A policy that takes the bucket's better action in the k lowest-margin quintiles, else follows the rule."""
    act = {b for b in g if b[0] < k}
    n = len(rows)
    val = sum((g[b][1] + g[b][2]) / n * max(0.0, g[b][0]) for b in act)
    rng = random.Random(seed)
    boot = []
    by = {}
    for r in rows:
        by.setdefault(r["bucket"], []).append(r)
    for _ in range(REPS):
        tot = 0.0
        for b in act:
            s = [rng.choice(by[b]) for _ in range(len(by[b]))]
            f = [x["real"] for x in s if not x["flipped"]]
            fl = [x["real"] for x in s if x["flipped"]]
            if len(f) >= 2 and len(fl) >= 2:
                tot += len(s) / n * max(0.0, st.mean(f) - st.mean(fl))
        boot.append(tot)
    boot.sort()
    return val * 1000, boot[int(REPS * 0.025)] * 1000, boot[int(REPS * 0.975)] * 1000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="llama", choices=("llama", "qwen"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--policy", default=None, help="write the live policy file (only if the gate opens)")
    a = ap.parse_args()
    arm, dec = (("flip_w8l", "logs/wait_decisions_flip_w8l.jsonl") if a.model == "llama"
                else ("flip_w7q", "logs/wait_decisions_flip_w7q.jsonl"))
    print(__doc__.split("REGISTERED")[0].strip())
    print(f"\nT68 stage 1 on {a.model} ({arm})")
    rows, margin_q, token_split = bucketise(load(dec, arm))
    g = gains(rows)
    print(f"  {len(rows):,} joined decisions, {sum(1 for r in rows if r['flipped']):,} flipped, "
          f"{len(g)} buckets with >= 10 on each side")

    # Q1
    pos = sum(v[0] for v in g.values() if v[0] > 0)
    neg = sum(-v[0] for v in g.values() if v[0] <= 0)
    npos = sum(1 for v in g.values() if v[0] > 0)
    share = pos / (pos + neg) if (pos + neg) else 1.0
    shaped = (npos not in (0, len(g))) and (min(share, 1 - share) >= POS_MASS_MIN)
    print(f"\n  Q1 shape: {npos}/{len(g)} buckets favour flipping; positive mass {share:.0%} of total")
    print(f"     -> {'LEARNER-SHAPED' if shaped else 'CONSTANT-SHAPED (a constant captures this, not a policy)'}")

    # Q2
    rho, n_used = interference(rows)
    clean = abs(rho) < RHO_MAX
    print(f"\n  Q2 exchangeability: Spearman(local flip share, followed TTFT) = {rho:+.3f} over {n_used:,} followed")
    print(f"     -> {'CLEAN' if clean else 'SUSPECT -- the gain may be interference, not context'}")

    # Q3
    print(f"\n  Q3 what a feasible restricted policy captures (act in the k lowest-margin quintiles):")
    best = None
    for k in (1, 2, 3, 4, 5):
        v, lo, hi = restricted_capture(rows, g, k)
        print(f"     k={k}: {v:+.0f} ms  [{lo:+.0f}, {hi:+.0f}]")
        if best is None or v > best[1]:
            best = (k, v, lo, hi)
    try:
        b = json.load(open(f"results/prefetch_ceiling/lane4_{arm}.json"))
        null_p95 = b["null_p95_ms"]
    except Exception:
        null_p95 = float("nan")
    k, v, lo, hi = best
    opens = shaped and clean and v > CAPTURE_MIN_MS and lo > null_p95
    print(f"\n  best k={k}: {v:+.0f} ms [{lo:+.0f}, {hi:+.0f}] against the permutation null p95 {null_p95:.0f} ms")
    print(f"\n  GATE: {'OPEN -- a live arm is justified' if opens else 'CLOSED -- no live arm'}")
    if not opens:
        why = []
        if not shaped: why.append("the room is not context-dependent (a constant captures it)")
        if not clean: why.append("exchangeability is suspect (the gain may be interference)")
        if v <= CAPTURE_MIN_MS: why.append(f"the feasible capture is only {v:.0f} ms")
        if not (lo > null_p95): why.append("the interval is not clear of the permutation null")
        print("  because: " + "; ".join(why))
    if a.out:
        json.dump({"model": a.model, "arm": arm, "shaped": shaped, "positive_mass": share,
                   "rho": rho, "clean": clean, "best_k": k, "capture_ms": v, "ci": [lo, hi],
                   "null_p95_ms": null_p95, "gate_open": opens}, open(a.out, "w"), indent=1)
        print(f"\n  wrote {a.out}")
    if a.policy:
        if not opens:
            print(f"\n  REFUSING to write {a.policy}: the gate is CLOSED. A policy file that exists is a policy "
                  "that will be run, and T65's runner aborts on a missing one BY DESIGN -- that is the gate "
                  "holding, so nothing is written here either.")
            return 0
        # The live policy: invert the rule where the bound says the rule is wrong, follow it elsewhere.
        inv = sorted([list(b) for b in g if b[0] < k and g[b][0] > 0])
        json.dump({"fitted_from": {"arm": arm, "decisions": len(rows), "flipped":
                                   sum(1 for r in rows if r["flipped"])},
                   "margin_quintiles": margin_q, "token_split": token_split,
                   "invert_buckets": inv, "k": k,
                   "expected_capture_ms": v, "ci_ms": [lo, hi], "null_p95_ms": null_p95,
                   "note": ("Bucket = (number of margin quintile cut points at or below this decision's margin, "
                            "0 if tokens < token_split else 1). In invert_buckets the engine takes the OPPOSITE "
                            "of the wait rule's decision; everywhere else it follows the rule unchanged.")},
                  open(a.policy, "w"), indent=1)
        print(f"\n  wrote {a.policy}: invert in {len(inv)} of {len(g)} buckets (k={k})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
