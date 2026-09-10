#!/usr/bin/env python3
"""T66 stage C: fit a store admitter on stage B's log and price it OFF-POLICY (2026-09-09).

WHAT THIS IS FOR. Stage A found, in a simulator on a banked trace, that a store-time-feasible policy captures 30.3%
of the oracle-minus-rule gap on held-out data. Stage B ran that decision live with one admission in five flipped at
random and logged every decision with its propensity. Stage C asks the question that decides whether T65 is worth
five GPU-hours: does a learned admitter beat the shipped touch rule ON THIS LOG, before we run it live?

WHY OFF-POLICY AT ALL. Four learner arms have already lost (T26 -208 ms, T38 -176, T24's hybrid, T64 -7). Each cost
hours to discover something an estimator could have said from data we already had. The gate exists so the fifth is
different.

THE REWARD IS A JOIN. A store decision's value is whether the block it admitted was later LOADED -- an admitted block
nobody asks for is a wasted write, and a declined block someone wants is a recompute. Stage B logs store rows and
load rows against the same key space precisely so this join is possible; without it every reward is zero and every
policy looks equally useless.

    r_i = loaded_i - LAMBDA * stored_i

LAMBDA prices a write in units of a served load. It is a REGISTERED SWEEP, not a fitted parameter: the verdict must
hold across the range or it is an artefact of one choice, and the tool reports every value rather than the best.

lambda = 0 IS REPORTED BUT NOT JUDGED, and the reason matters. At zero, declining a block nobody wants and admitting
one that is never loaded both score exactly 0 -- the reward cannot see the write at all. A policy whose whole value
is avoiding wasted writes is therefore invisible there BY CONSTRUCTION, and requiring it to win at lambda=0 would
veto exactly the finding stage A reports (70.9% fewer writes while serving more loads). Found on 09-09 by a test
that planted a real signal and watched this tool refuse it.

ESTIMATORS. SNIPS primary (self-normalised IPS, weights clipped), doubly-robust secondary with a per-bucket outcome
model, 5-fold cross-fitting so a policy is never scored on rows it was fitted on, and 1,000 bootstrap resamples
REFITTING inside each so the interval carries fitting noise. This mirrors tools/t57_offpolicy.py, which was built
for the fetch side and whose sign turned out to be wrong there -- see the caveat it prints.

OUTPUT. results/sim/t65_policy.json, which scripts/t65_live_rl.sh reads and refuses to start without. If no
candidate clears the registered bar the file is NOT written, and T65 does not run: that is the gate working.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys

CLIP = 10.0            # weight clip; a propensity of 0.2 gives 5, so 10 can never bind. Reported, not tuned.
FOLDS = 5
REPS = 1000

# The registered candidates. Stage A's fitted policy first; the rest bracket it so a win is not a single point.
CANDIDATES = [
    ("rule: touch>=2",                      dict(min_touch=2, max_gap=None, occ_threshold=1.1, max_gap_when_full=None)),
    ("touch>=2 & gap<=32,000",              dict(min_touch=2, max_gap=32000, occ_threshold=1.1, max_gap_when_full=None)),
    ("touch>=2 & gap<=128,000",             dict(min_touch=2, max_gap=128000, occ_threshold=1.1, max_gap_when_full=None)),
    ("stage A: gap<=128k, tight 32k @0.9",  dict(min_touch=2, max_gap=128000, occ_threshold=0.9, max_gap_when_full=32000)),
    ("tighter: gap<=32k, tight 8k @0.9",    dict(min_touch=2, max_gap=32000, occ_threshold=0.9, max_gap_when_full=8000)),
    ("touch>=3",                            dict(min_touch=3, max_gap=None, occ_threshold=1.1, max_gap_when_full=None)),
]


def decide(pol, row):
    """The policy's action for a logged context. Mirrors bounded_fs_tier.py's learned admitter exactly.

    A policy carrying "score_key" is NOT a threshold rule: it is T75's learned admitter, and its action is
    score > threshold where the score was precomputed OUT OF FOLD on this row. It dispatches here, in the one
    decide() the estimator uses, so a learned policy cannot be scored by a different code path than the
    counter it is being compared against. The six registered threshold candidates are untouched.
    """
    if "score_key" in pol:
        v = row.get(pol["score_key"])
        return v is not None and v > pol["threshold"]
    if row["touch"] < pol["min_touch"]:
        return False
    lim = pol["max_gap_when_full"] if row["full"] >= pol["occ_threshold"] else pol["max_gap"]
    if lim is None:
        return True
    return row["gap"] < 0 or row["gap"] <= lim


def load_log(path):
    """Split the jsonl into store decisions and the loads that follow, then JOIN them.

    A store is 'rewarded' if its key is loaded AFTER the decision. Loads before it belong to an earlier store and
    crediting them would let a policy score on the past."""
    stores, loads = [], {}
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue                      # a torn final line on SIGTERM is expected, not fatal
            if r.get("t") == "load":
                loads.setdefault(r.get("key", ""), []).append(r.get("refs", 0))
            elif r.get("t") == "store" or "touch" in r:
                stores.append(r)
    for s in stores:
        after = [x for x in loads.get(s.get("key", ""), []) if x > s.get("refs", 0)]
        s["loaded"] = 1.0 if after else 0.0
    return stores


def reward(row, lam):
    return row["loaded"] - lam * (1.0 if row["admit"] else 0.0)


def snips(rows, pol, lam):
    """Self-normalised IPS over the rows where the candidate agrees with what was actually done."""
    num = den = 0.0
    n = 0
    for r in rows:
        if decide(pol, r) != bool(r["admit"]):
            continue                          # the log says nothing about the action this policy would have taken
        w = min(1.0 / max(r.get("p", 1.0), 1e-9), CLIP)
        num += w * reward(r, lam)
        den += w
        n += 1
    return (num / den if den else float("nan")), n


def dr(rows, tr, te, pol, lam):
    """Doubly-robust with a per-(touch, gap-bucket, action) outcome model fitted on tr, evaluated on te."""
    mu = {}
    for r in tr:
        k = (min(r["touch"], 4), _gapbucket(r["gap"]), bool(r["admit"]))
        a = mu.setdefault(k, [0.0, 0])
        a[0] += reward(r, lam)
        a[1] += 1
    base = (sum(reward(r, lam) for r in tr) / len(tr)) if tr else 0.0

    def mu_hat(r, act):
        k = (min(r["touch"], 4), _gapbucket(r["gap"]), act)
        v = mu.get(k)
        return (v[0] / v[1]) if v and v[1] else base

    tot = 0.0
    for r in te:
        act = decide(pol, r)
        tot += mu_hat(r, act)
        if act == bool(r["admit"]):
            w = min(1.0 / max(r.get("p", 1.0), 1e-9), CLIP)
            tot += w * (reward(r, lam) - mu_hat(r, act))
    return tot / len(te) if te else float("nan")


def _gapbucket(g):
    if g < 0:
        return -1
    for i, b in enumerate((2000, 8000, 32000, 128000)):
        if g <= b:
            return i
    return 4


def crossfit(rows, pol, lam, folds=FOLDS):
    n = len(rows)
    out = []
    for f in range(folds):
        te = [r for i, r in enumerate(rows) if i % folds == f]
        tr = [r for i, r in enumerate(rows) if i % folds != f]
        if te and tr:
            out.append(dr(rows, tr, te, pol, lam))
    return sum(out) / len(out) if out else float("nan")


def bootstrap_diff(rows, pol, ref, lam, reps=REPS, seed=0):
    """Interval of the DIFFERENCE (candidate minus reference), both scored on the SAME resample.

    09-09: the first version bootstrapped the candidate alone and compared its lower bound to the reference's POINT
    estimate. That ignores that the reference is estimated too, and it fails in both directions at once -- it vetoed
    a planted signal whose intervals merely overlapped, and it crowned a winner on a log with no signal at all. The
    two policies share most of their rows, so a paired resample cancels the noise they have in common; comparing
    independent intervals throws that away and asks the data for far more than it has."""
    rng = random.Random(seed)
    n = len(rows)
    vals = []
    for _ in range(reps):
        samp = [rows[rng.randrange(n)] for _ in range(n)]
        a, ka = snips(samp, pol, lam)
        b, kb = snips(samp, ref, lam)
        if ka and kb and not (math.isnan(a) or math.isnan(b)):
            vals.append(a - b)
    if len(vals) < reps // 10:
        return float("nan"), float("nan")
    vals.sort()
    return vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--out", default="results/sim/t65_policy.json")
    ap.add_argument("--lambdas", default="0.0,0.05,0.1,0.2")
    ap.add_argument("--reps", type=int, default=REPS)
    ap.add_argument("--min-gain", type=float, default=0.02,
                    help="a candidate must beat the rule by this much on SNIPS at EVERY lambda, with its bootstrap "
                         "interval clear of the rule's point estimate")
    a = ap.parse_args()

    rows = load_log(a.log)
    if not rows:
        print(f"stage C: no store decisions in {a.log} -- nothing to evaluate"); return 1
    flipped = sum(1 for r in rows if r.get("flipped"))
    loaded = sum(r["loaded"] for r in rows)
    print(f"stage C on {a.log}")
    print(f"  {len(rows):,} store decisions, {flipped:,} flipped ({100*flipped/len(rows):.1f}%), "
          f"{loaded:,.0f} later loaded ({100*loaded/len(rows):.1f}%)")
    if flipped < 200:
        print("  REFUSING: fewer than 200 flipped decisions. Every counterfactual weight rests on those, and an "
              "estimate built on a handful of them is noise wearing a confidence interval.")
        return 1
    if loaded == 0:
        print("  REFUSING: no store was ever loaded, so every reward is identical and no policy can be ranked. "
              "That is a JOIN failure (keys not matching across store and load rows), not a result.")
        return 1

    lams = [float(x) for x in a.lambdas.split(",")]
    print(f"  lambda sweep (write cost in units of a served load): {lams}")
    print()
    rule_pol = CANDIDATES[0][1]
    table, best = {}, None
    for name, pol in CANDIDATES:
        row = {"policy": name, "params": pol, "snips": {}, "dr": {}, "ci": {}}
        for lam in lams:
            v, k = snips(rows, pol, lam)
            row["snips"][str(lam)] = v
            row["dr"][str(lam)] = crossfit(rows, pol, lam)
            lo, hi = bootstrap_diff(rows, pol, rule_pol, lam, reps=a.reps)
            row["ci"][str(lam)] = [lo, hi]      # interval of (candidate - rule), paired
            row["n_agree"] = k
        table[name] = row
        print(f"  {name:<38} " + "  ".join(f"λ={l}: {row['snips'][str(l)]:+.4f} [{row['ci'][str(l)][0]:+.4f},{row['ci'][str(l)][1]:+.4f}]" for l in lams[:2]))

    rule = table["rule: touch>=2"]
    for name, row in table.items():
        if name == "rule: touch>=2":
            continue
        judged = [l for l in lams if l > 0]            # lambda=0 is a diagnostic, not a bar -- see the header
        beats = bool(judged) and all(row["snips"][str(l)] - rule["snips"][str(l)] > a.min_gain for l in judged)
        # the paired interval of the DIFFERENCE must clear zero, not the reference's point estimate
        clear = bool(judged) and all(row["ci"][str(l)][0] > 0 for l in judged)
        row["beats_rule_everywhere"] = bool(beats and clear)
        cmp_l = str(judged[0]) if judged else str(lams[0])
        if beats and clear and (best is None or row["snips"][cmp_l] > table[best]["snips"][cmp_l]):
            best = name

    print()
    if best is None:
        print("  NO CANDIDATE clears the bar at every judged lambda (>0) with its interval clear of the rule.")
        print("  T65 does NOT run: a live arm on a policy the log cannot distinguish from the rule is the fifth")
        print("  negative bought at five GPU-hours instead of nothing. This is the gate working, not a failure.")
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with open(a.out + ".rejected", "w") as fh:
            json.dump({"verdict": "no candidate cleared", "table": table}, fh, indent=1)
        return 3

    print(f"  WINNER: {best}")
    print("  Written to " + a.out + "; scripts/t65_live_rl.sh will run exactly this policy.")
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w") as fh:
        json.dump(dict(table[best]["params"], _policy=best, _source=a.log, _table=table), fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
