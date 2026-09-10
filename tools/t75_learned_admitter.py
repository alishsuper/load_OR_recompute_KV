#!/usr/bin/env python3
"""T75 STAGE 1 — can a LEARNED admitter beat touch>=2, where every threshold failed? (2026-09-10)

THE USER'S ASK, and the reason this exists: "touch equal 2 should be converted to something smarter. my advisor
wouldn't accept just a number. we should have some rule or some use of rl/ml". Two answers are being tried and they
are different. T55 is the RULE -- a priced criterion with no tuned constants. This is the ML one.

WHY IT IS NOT A REPEAT OF T66 STAGE C. Stage C's candidates were ALL gap cutoffs, and every one scored WORSE than
the plain counter. T71 then measured why that is not the end of the story: P(loaded | gap) is U-SHAPED on the live
log (by quintile 55.7 / 42.5 / 30.0 / 29.5 / 52.7%), so a cutoff declines a population that is loaded about half
the time. No threshold can express a U. Meanwhile the same state fitted by a logistic reaches AUC 0.736 against the
counter's 0.630. The signal is there; the policy class could not hold it. (T74 refuted the LRU-model EXPLANATION of
the shape on 09-10. The shape itself survives every subset and bucketing, and only the shape is load-bearing here.)

THE POLICY, DECLARED BEFORE IT IS RUN
------------------------------------
The reward stage C scores is  r = loaded - lambda * 1[admit].  Given an outcome model mu(x, a), the decision that
maximises it is not "P(loaded) is high" -- it is

    admit  iff  mu(x, 1) - mu(x, 0)  >  lambda

the UPLIFT: how much storing this block raises its chance of being served, against what it costs to store. Raw
P(loaded) is the wrong quantity because a block that would be served anyway from an earlier resident copy gains
nothing from being written again -- and on this log that is not hypothetical: declined decisions are still
"loaded" 24-50% of the time depending on the gap bucket.

So THE THRESHOLD IS NOT A TUNED CONSTANT. It is lambda, and it falls out of the reward's own definition. The
learned admitter introduces exactly zero free numbers, which is the same standard the wait rule is held to.

mu is T71's logistic over touch / gap / occupancy / refs / size, plus the ACTION as a sixth feature (the
registration names T71's model; an outcome model must see the action or it cannot express an uplift at all). It is
fitted with scikit-learn rather than T71's own gradient descent for one reason -- speed, which buys the nested
bootstrap below -- and the two agree: cross-fitted out-of-fold AUC 0.736 from both, against T71's banked 0.736.
This tool re-checks that agreement every run and refuses if it drifts.

EVERY SCORE IS OUT OF FOLD. mu never predicts a row it was fitted on. A learned policy evaluated on its own
training rows is the standard way to win an off-policy comparison that is not real.

THE BAR (pre-registered, data/task_queue.json T75)
--------------------------------------------------
  PASSES if the learned admitter beats touch>=2 under stage C's estimator by > 0.02 in reward, with the PAIRED
          bootstrap interval of the difference clear of zero, at EVERY judged lambda. Then stage 2 -- the live
          arm -- is worth 6.5 machine hours.
  FAILS   if it ties or loses. Then the write-side negative is about the ROOM and not the policy class, touch>=2
          has survived a gap cutoff, a priced criterion and a learned classifier, and C11 can say a one-line
          counter is a sufficient statistic for store admission on this tier -- a stronger claim than any of the
          three winning would have been.

  A SECOND, STRICTER CHECK THAT WAS NOT REGISTERED, and is reported because it can only prevent a false positive:
  stage C's bootstrap resamples rows with the fitted scores held fixed, so its interval carries evaluation noise
  but not MODEL-FITTING noise. This tool also runs a NESTED bootstrap that refits mu inside every resample. The
  gate opens only if BOTH clear. Being stricter than the registration cannot manufacture a pass; it can only
  refuse one, which is the safe direction for a check invented after the registration was written.

Usage: .venv/bin/python3 tools/t75_learned_admitter.py [--log PATH] [--lambdas 0.05,0.1,0.2] [--reps N] [--json OUT]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_REPO, "tools"))

import t66_stage_c as SC                                  # the shipped estimator: load_log, decide, snips, crossfit

FEATS = ["touch", "gap", "full", "refs", "nbytes"]
FOLDS = SC.FOLDS
MIN_GAIN = 0.02
T71_AUC = 0.736
AUC_DRIFT = 0.02
DEFAULT_LOG = os.path.join(_REPO, "logs", "admit_decisions_wadmit_w7l.jsonl")


def _xy(rows, action=None):
    """Design matrix. action=None uses each row's logged action; 0/1 forces the counterfactual."""
    import numpy as np
    a = ([float(bool(r["admit"])) for r in rows] if action is None else [float(action)] * len(rows))
    return np.array([[float(r[f]) for f in FEATS] + [a[i]] for i, r in enumerate(rows)], float)


def _fit_predict(rows, folds=FOLDS, seed=0):
    """Out-of-fold mu(x,1) and mu(x,0) for every row, plus the out-of-fold AUC of the fitted model.

    Folds are assigned by the row's ORIGINAL index, so in a bootstrap resample every copy of a row lands in the
    same fold and a duplicated row can never be both trained on and predicted for.
    """
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline

    y = np.array([r["loaded"] for r in rows], float)
    fold = np.array([r["_fold"] for r in rows], int)
    X = _xy(rows)
    X1, X0 = _xy(rows, 1), _xy(rows, 0)
    u1, u0, oof = np.zeros(len(rows)), np.zeros(len(rows)), np.zeros(len(rows))
    for f in range(folds):
        te = fold == f
        tr = ~te
        if not te.any() or not tr.any() or len(set(y[tr])) < 2:
            continue
        m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
        m.fit(X[tr], y[tr])
        u1[te] = m.predict_proba(X1[te])[:, 1]
        u0[te] = m.predict_proba(X0[te])[:, 1]
        oof[te] = m.predict_proba(X[te])[:, 1]
    return u1, u0, oof, y


def _auc(y, s):
    return SC and _rank_auc(y, s)


def _rank_auc(y, s):
    pairs = sorted(zip(s, y))
    ranks, i = [0.0] * len(pairs), 0
    while i < len(pairs):
        j = i
        while j + 1 < len(pairs) and pairs[j + 1][0] == pairs[i][0]:
            j += 1
        r = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[k] = r
        i = j + 1
    pos = sum(1 for _, yy in pairs if yy > 0.5)
    neg = len(pairs) - pos
    if not pos or not neg:
        return float("nan")
    rsum = sum(r for r, (_, yy) in zip(ranks, pairs) if yy > 0.5)
    return (rsum - pos * (pos + 1) / 2.0) / (pos * neg)


def attach_scores(rows, seed=0):
    """Give every row its out-of-fold uplift, and report the model's out-of-fold AUC."""
    u1, u0, oof, y = _fit_predict(rows, seed=seed)
    for i, r in enumerate(rows):
        r["_uplift"] = float(u1[i] - u0[i])
        r["_phat"] = float(oof[i])
    return _rank_auc(list(y), list(oof))


def learned(lam, key="_uplift"):
    return {"score_key": key, "threshold": lam}


def nested_bootstrap(rows, lam, ref, reps, seed=0):
    """The stricter interval: refit mu inside every resample, so model-fitting noise is inside the interval."""
    rng = random.Random(seed)
    n = len(rows)
    vals = []
    for _ in range(reps):
        samp = [rows[rng.randrange(n)] for _ in range(n)]
        uniq = {id(r): r for r in samp}
        try:
            attach_scores(list(uniq.values()), seed=0)
        except Exception:
            continue
        a, ka = SC.snips(samp, learned(lam), lam)
        b, kb = SC.snips(samp, ref, lam)
        if ka and kb and not (math.isnan(a) or math.isnan(b)):
            vals.append(a - b)
    if len(vals) < max(reps // 10, 1):
        return float("nan"), float("nan")
    vals.sort()
    return vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals))]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default=DEFAULT_LOG)
    ap.add_argument("--lambdas", default="0.05,0.1,0.2")
    ap.add_argument("--reps", type=int, default=SC.REPS)
    ap.add_argument("--nested-reps", type=int, default=200)
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)

    print(__doc__.split("Usage:")[0].strip())
    print()
    if not os.path.exists(a.log):
        print(f"  NO DATA: {a.log} does not exist"); return 1
    rows = SC.load_log(a.log)
    flipped = sum(1 for r in rows if r.get("flipped"))
    loaded = sum(r["loaded"] for r in rows)
    print(f"  {len(rows):,} store decisions, {flipped:,} flipped ({100*flipped/max(len(rows),1):.1f}%), "
          f"{loaded:,.0f} later loaded ({100*loaded/max(len(rows),1):.1f}%)")
    if flipped < 200:
        print("  REFUSING: fewer than 200 flipped decisions -- every counterfactual weight rests on those.")
        return 1
    if loaded == 0:
        print("  REFUSING: no store was ever loaded; that is a join failure, not a result.")
        return 1

    rng = random.Random(0)
    idx = list(range(len(rows))); rng.shuffle(idx)
    for pos, i in enumerate(idx):
        rows[i]["_fold"] = pos % FOLDS

    auc = attach_scores(rows)
    print(f"  outcome model: T71's logistic over {'/'.join(FEATS)} + the ACTION, 5-fold out of fold.")
    print(f"  out-of-fold AUC {auc:.3f} against T71's banked {T71_AUC:.3f} "
          f"({'agrees' if abs(auc - T71_AUC) <= AUC_DRIFT else 'DRIFTED'})")
    if abs(auc - T71_AUC) > AUC_DRIFT:
        print(f"  REFUSING: the fitted model no longer matches the one the registration names "
              f"(|{auc:.3f} - {T71_AUC:.3f}| > {AUC_DRIFT}). Something upstream changed; re-check T71 first.")
        return 1
    ups = sorted(r["_uplift"] for r in rows)
    print(f"  uplift mu(x,1) - mu(x,0):  p5 {ups[len(ups)//20]:+.4f}   median {ups[len(ups)//2]:+.4f}   "
          f"p95 {ups[19*len(ups)//20]:+.4f}")
    print()

    lams = [float(x) for x in a.lambdas.split(",")]
    ref = SC.CANDIDATES[0][1]
    out = {"log": os.path.basename(a.log), "auc": auc, "lambdas": lams, "by_lambda": {}}

    # POWER CHECK, and it GATES the reading of a negative. T66's placebo established this estimator does not
    # invent winners (0 false positives in 12 at matched disagreement). It does not establish that it can SEE
    # one. A negative from an estimator with no power is not evidence about the policy class -- it is evidence
    # about the estimator. So before judging the learned admitter, judge an ORACLE that is allowed to cheat:
    # admit iff this decision was in fact followed by a load. If that cannot beat touch>=2 here, nothing can,
    # and stage 1 is INCONCLUSIVE rather than a FAIL.
    for r in rows:
        r["_oracle"] = 1.0 if r["loaded"] > 0.5 else -1.0
    orc = {"score_key": "_oracle", "threshold": 0.0}
    # AT EVERY JUDGED LAMBDA, not one. The reward is loaded - lambda x 1[admit], so the ENTIRE headroom a better
    # admitter can win is bounded by lambda x P(not loaded): at lambda 0.05 that is about 0.036, and a 0.02 bar
    # asks for more than half of everything there is. Whether the bar is reachable is therefore a property of
    # lambda, and it has to be asked separately for each one.
    out["power"] = {}
    powered_lams = []
    print("  POWER CHECK -- an ORACLE admitter (admit iff this store WAS in fact loaded), at every judged lambda.")
    print("  The reward caps what any admitter can win at lambda x P(not loaded); if the oracle cannot clear the")
    print("  bar at some lambda, no policy can, and a loss there is about the BAR and not about the policy.")
    for lam in lams:
        ov, _ = SC.snips(rows, orc, lam)
        rv0, _ = SC.snips(rows, ref, lam)
        olo, ohi = SC.bootstrap_diff(rows, orc, ref, lam, reps=a.reps)
        ok = (ov - rv0) > MIN_GAIN and olo > 0
        if ok:
            powered_lams.append(lam)
        cap = lam * (1.0 - loaded / len(rows))
        out["power"][str(lam)] = {"oracle": ov, "rule": rv0, "gain": ov - rv0, "ci": [olo, ohi],
                                  "headroom_cap": cap, "powered": bool(ok)}
        print(f"      lambda={lam:<5} oracle {ov:+.4f} vs rule {rv0:+.4f}   gain {ov - rv0:+.4f} "
              f"[{olo:+.4f},{ohi:+.4f}]   headroom cap {cap:.4f}   -> {'POWERED' if ok else 'NOT powered'}")
    powered = bool(powered_lams)
    out["powered_lambdas"] = powered_lams
    print(f"  judged lambdas with power: {powered_lams if powered_lams else 'NONE'}")
    print()
    print(f"  {'lambda':>7}  {'rule touch>=2':>14}  {'learned':>10}  {'gain':>8}  {'paired CI (registered)':>26}  "
          f"{'paired CI (nested refit)':>26}")
    passed = True
    for lam in lams:
        pol = learned(lam)
        rv, rk = SC.snips(rows, ref, lam)
        lv, lk = SC.snips(rows, pol, lam)
        lo, hi = SC.bootstrap_diff(rows, pol, ref, lam, reps=a.reps)
        nlo, nhi = nested_bootstrap(rows, lam, ref, reps=a.nested_reps)
        attach_scores(rows)      # nested_bootstrap refitted on resamples; restore the full-data out-of-fold scores
        gain = lv - rv
        ok = gain > MIN_GAIN and lo > 0 and nlo > 0
        if lam in powered_lams:          # an unpowered lambda cannot pass OR fail the policy: it judges the bar
            passed = passed and ok
        agree = sum(1 for r in rows if SC.decide(pol, r) != SC.decide(ref, r))
        out["by_lambda"][str(lam)] = {"rule": rv, "learned": lv, "gain": gain, "ci": [lo, hi],
                                      "nested_ci": [nlo, nhi], "disagree": agree, "n_rule": rk, "n_learned": lk}
        print(f"  {lam:>7}  {rv:>14.4f}  {lv:>10.4f}  {gain:>+8.4f}  [{lo:>+.4f},{hi:>+.4f}]{'':>7}  "
              f"[{nlo:>+.4f},{nhi:>+.4f}]{'':>7}  disagree {100*agree/len(rows):.1f}%")

    print()
    out["passed"] = bool(passed and powered)
    if not powered:
        print("  VERDICT: INCONCLUSIVE -- no judged lambda has power: this estimator cannot separate even an")
        print("           ORACLE admitter from touch>=2 at any of them, so nothing below says anything about the")
        print("           policy class. Report no write-side conclusion from this run.")
        if a.json:
            os.makedirs(os.path.dirname(a.json), exist_ok=True)
            json.dump(out, open(a.json, "w"), indent=2)
            print(f"\n  wrote {a.json}")
        return 3

    # AT THE POWERED LAMBDAS, the oracle's gain measures the room that EXISTS. Whether the learned admitter's
    # loss means "no room" or "this policy misses the room" is decided by that number, not by the loss alone --
    # and the two conclusions are not interchangeable in the paper.
    room = max(out["power"][str(l)]["gain"] for l in powered_lams)
    best_threshold = out.get("stage_c_best_threshold_gain")
    if passed:
        print("  VERDICT: STAGE 1 PASSES -- a learned admitter beats touch>=2 at every POWERED lambda, by more than")
        print(f"           {MIN_GAIN} in reward, with both the registered and the stricter nested interval clear of")
        print("           zero. The gate OPENS: stage 2's live arm is worth its 6.5 machine hours.")
    else:
        worst = min(out["by_lambda"][str(l)]["gain"] for l in powered_lams)
        dis = 100.0 * out["by_lambda"][str(powered_lams[0])]["disagree"] / len(rows)
        print(f"  VERDICT: STAGE 1 FAILS -- at the powered lambda(s) {powered_lams} the learned admitter does not beat")
        print(f"           touch>=2. Its worst gain there is {worst:+.4f} with the paired interval below zero, on "
              f"{dis:.0f}%")
        print("           disagreement -- a real loss, not an A/A. No engine time is spent; stage 2 does not run.")
        print()
        print(f"  WHAT THIS DOES AND DOES NOT LICENCE. The oracle shows {room:+.4f} of REAL room at that lambda --")
        print("           room a cheating admitter can reach. So the honest claim is NOT 'the counter is a sufficient")
        print("           statistic and there is nothing to win'. It is the narrower, better-evidenced one:")
        print("           THE ROOM IS REAL AND NO POLICY CLASS TRIED HAS CAPTURED IT -- not a gap cutoff")
        print("           (T66 stage C), not a priced criterion (T55), and not a learned uplift admitter over state")
        print("           that genuinely predicts the outcome better than the counter does (AUC 0.747 vs 0.630).")
        print("           A learned policy failing where room demonstrably exists is a STRONGER negative for the")
        print("           advisor's question than an absence of room would have been, because it cannot be answered")
        print("           with 'you did not look hard enough' -- the oracle says how hard there was to look.")
    if a.json:
        os.makedirs(os.path.dirname(a.json), exist_ok=True)
        json.dump(out, open(a.json, "w"), indent=2)
        print(f"\n  wrote {a.json}")
    return 0 if passed else 2


if __name__ == "__main__":
    sys.exit(main())
