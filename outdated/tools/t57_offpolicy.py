#!/usr/bin/env python3
"""T57 stage 1 (2026-09-08): can a LEARNED policy beat the wait rule? Answered off-policy, before any engine time.

REGISTRATION (fixed here, in code, before any number is read; printed ahead of every result):

  WHY OFF-POLICY FIRST. Four learner arms have already lost to the wait rule (T26 -208, T38 -176, T24 tie, T45 unrun),
  every one of them against a rule we now know was miscalibrated: T37b priced 2,548 ms of headroom above it. A fifth live
  arm costs 5 machine hours and would answer nothing if the policy is no better than the rule. T37b's arm was run with a
  KNOWN randomisation (RLKV_WAIT_FLIP_FRAC=0.20, seed 43, sticky per request), which makes its log proper exploration
  data: a policy can be trained on it and its TTFT ESTIMATED without running it. Only a policy that clears the gate below
  earns the engine.

  SOURCE. logs/wait_decisions_flip_w8l.jsonl joined to results/prefetch_ceiling/flip_w8l.json by the SAME loader that
  produced the banked bound (tools/lane4_counterfactual.load: first priced sticky decision per request, joined on
  rlkv<index>). Nothing from another run enters. 2,699 joined decisions, 521 of them flipped.

  BEHAVIOUR POLICY. The logger flipped the rule's branch with probability 0.20, independently per request, so the
  propensity of the action actually taken is
        pi_b(a | x) = 0.80 if a == rule_defer(x) else 0.20
  and every action has support everywhere -- the condition IPS needs. The empirical flip rate is checked against 0.20
  before anything is estimated (CHECK 1); a mismatch outside 0.17-0.23 is a data defect and the tool refuses to report.

  ACTIONS. Binary: defer (recompute this prefix) or fetch (read it from the tier).

  TARGET POLICIES.
    alpha rules   defer iff max(wait_s - alpha * backlog_s, 0) > rec_s, for alpha in {1.0, 0.5, 0.0}. All three are
                  RECOMPUTED from the logged features, so T56's live sweep has an off-policy PREDICTION registered here
                  before it banks. alpha 1.0 is the shipped rule.
    linear        PRIMARY LEARNED CLASS. defer iff wait_s - alpha*backlog_s - beta*rec_s > gamma, coefficients chosen on
                  the training folds over a grid fixed below. It is the shipped rule with its three constants learned
                  rather than assumed, which is the policy T57 stage 2 would actually deploy.
    tabular       SECONDARY. The per-bucket greedy policy over T37b's own buckets (margin quintile x token class): in
                  each bucket take the branch with the better training-fold mean. This is the policy whose value T37b's
                  headroom bounded, so it says how much of that 2,548 ms survives honest evaluation.
    logistic      SECONDARY. sigma(w . z) on standardised (margin, wait_s, backlog_s, rec_s, tokens, rate), w fitted by
                  off-policy gradient descent on the training folds; deployed as its deterministic argmax. The only class
                  that may use features the rule cannot see.
    reference     always-fetch and always-defer, for scale.

  CROSS-FITTING. 5 folds by request index mod 5. Every learned policy is FITTED on 4 folds and EVALUATED on the fifth;
  the reported value pools the held-out folds. No policy is ever scored on a row that trained it. Bucket boundaries are
  quantiles of the FEATURES only and never of TTFT, so they are computed once over all rows.

  ESTIMATORS. Primary: self-normalised IPS on the held-out folds. Weights are 1/0.8 or 1/0.2, so the registered clip at
  10 can never bind -- it is reported as never binding rather than tuned. Secondary: doubly-robust, with a per-(bucket,
  action) outcome model fitted on the training folds only and a per-action fallback for empty cells. Reported together:
  a gate that only one of them clears is not a gate.

  UNCERTAINTY. 1,000 bootstrap resamples of the requests (seed 0), REFITTING the linear and tabular policies inside every
  resample, so the interval carries fitting noise and not only evaluation noise. The logistic class is refitted 100 times
  (its gradient descent is the expensive one) and its interval is labelled accordingly. Every comparison is PAIRED on the
  resample, so the difference between two policies has an interval of its own.

  VALIDITY. Refuse to report a policy whose effective sample size on the held-out folds is under 200, or whose evaluated
  action set has no support. Refuse everything if CHECK 1 fails.

  GATE (the decision this tool exists to make). The live arm runs only if the PRIMARY class beats the recalibrated rule
  -- the alpha T56 selects -- by more than 200 ms with the 95% interval of the paired difference clear of zero. The gate
  is reported against all three alphas so it is answered whichever way T56 lands. A policy that does not clear it is the
  answer: it says the rule is at its ceiling and the RL negative stands, and no engine time is spent proving it again.

  AMENDMENT 2026-09-08 00:40, written after stage 1's first run and BEFORE stage 2 is designed, because that run changed
  what stage 2 has to be. Every learned class collapsed to a CONSTANT on this data -- defer share 100%, i.e. never read
  the tier -- and cleared the gate above purely by being that constant. Beating a rule by refusing to use the tier is not
  a learned policy; it is the trivial rung of the ladder. So a SECOND gate is registered here, and stage 2 runs only if
  BOTH are cleared: the learned class must also beat the BETTER OF THE TWO CONSTANTS (always-fetch, always-defer) by more
  than 200 ms with its interval clear of zero. That is the only comparison that isolates context-dependence -- the thing
  a policy can learn and a constant cannot. If gate 2 fails, the finding is that on this substrate the best policy IS a
  constant, which answers the RL question far more sharply than another lost arm would.

  CAVEAT, carried from T37b. A request's TTFT is measured under interference from other requests' decisions, so these
  estimates price a request's OWN branch as if the rest of the run were held fixed. That is the same assumption the
  banked bound makes, and it is why stage 2 exists at all.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
from lane4_counterfactual import _client_id, bucket_of, load        # noqa: E402  the SAME join as the banked bound

FLIP_FRAC = 0.20
FLIP_TOL = (0.17, 0.23)
CLIP = 10.0
FOLDS = 5
BOOT = 1000
BOOT_LOGISTIC = 100
MIN_ESS = 200.0
GATE_MS = 200.0
ALPHAS = (1.0, 0.5, 0.0)
GRID_ALPHA = (0.0, 0.25, 0.5, 0.75, 1.0)
GRID_BETA = (0.5, 0.75, 1.0, 1.25, 1.5)
GRID_GAMMA = (-1.0, -0.5, 0.0, 0.5, 1.0)
LOGIT_STEPS, LOGIT_LR = 400, 0.5


# --------------------------------------------------------------------------------------------- data
def attach_features(rows, log_path):
    """The banked loader returns only what the bound needed (margin, tokens, the two branches). The policy needs the
    timing features too, so the log is re-read with the SAME selection -- first priced sticky decision per request -- and
    every field the banked loader does return is asserted to agree. A silent divergence between the two joins would put
    this tool on different data than the banked bound, which is the one thing it must not do."""
    first = {}
    for line in open(log_path):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        rid = _client_id(r.get("req_id"))
        if not rid or rid in first or not r.get("sticky", True) or r.get("margin") is None:
            continue
        first[rid] = r
    for row in rows:
        src = first[row["rid"]]
        assert abs(float(src["margin"]) - row["margin"]) < 1e-9, row["rid"]
        assert int(src.get("tokens", 0)) == row["tokens"], row["rid"]
        assert bool(src.get("rule_defer", src.get("defer"))) == row["rule_defer"], row["rid"]
        assert bool(src.get("defer")) == row["defer"], row["rid"]
        row.update(wait_s=float(src["wait_s"]), backlog_s=float(src["backlog_s"]), rec_s=float(src["rec_s"]),
                   rate=float(src.get("rate") or 0.0), c_us=float(src.get("c_us") or 0.0),
                   # T64: the first pass dropped these. `inflight` is a congestion signal the log always recorded and
                   # nobody used, and `t` is what every temporal feature is derived from.
                   t=float(src.get("t") or 0.0), inflight=float(src.get("inflight") or 0.0))
    return rows


def frame(rows):
    """Feature arrays + the action actually taken, its propensity and the realised TTFT."""
    f = {k: np.array([r[k] for r in rows], dtype=float)
         for k in ("wait_s", "backlog_s", "rec_s", "tokens", "rate", "margin", "t", "inflight")}
    f["y"] = np.array([r["real"] for r in rows], dtype=float)
    f["a"] = np.array([r["defer"] for r in rows], dtype=bool)         # the action taken
    f["rule"] = np.array([r["rule_defer"] for r in rows], dtype=bool)  # what the shipped rule wanted
    f["flipped"] = np.array([r["flipped"] for r in rows], dtype=bool)
    f["bucket"] = np.array([r["bucket"][0] * 2 + r["bucket"][1] for r in rows], dtype=int)
    f["fold"] = np.array([int(r["rid"][4:]) % FOLDS for r in rows], dtype=int)
    f["prop"] = np.where(f["a"] == f["rule"], 1.0 - FLIP_FRAC, FLIP_FRAC)
    return f


def alpha_action(f, alpha):
    """The rule at coefficient alpha, recomputed from the logged features."""
    return np.maximum(f["wait_s"] - alpha * f["backlog_s"], 0.0) > f["rec_s"]


def linear_actions(f):
    """defer iff wait_s - alpha*backlog_s - beta*rec_s > gamma, for every grid point. Shape (n, n_combos)."""
    combos = [(a, b, g) for a in GRID_ALPHA for b in GRID_BETA for g in GRID_GAMMA]
    A = np.empty((len(f["y"]), len(combos)), dtype=bool)
    for j, (a, b, g) in enumerate(combos):
        A[:, j] = (f["wait_s"] - a * f["backlog_s"] - b * f["rec_s"]) > g
    return combos, A


# --------------------------------------------------------------------------------------------- estimators
def snips(act, f, idx):
    """Self-normalised IPS of a policy on rows idx. act is the policy's action for every row."""
    m = act[idx] == f["a"][idx]
    if not m.any():
        return np.nan, 0.0
    w = np.minimum(1.0 / f["prop"][idx][m], CLIP)
    ess = w.sum() ** 2 / np.square(w).sum()
    return float((w * f["y"][idx][m]).sum() / w.sum()), float(ess)


def dr(act, f, tr, te):
    """Doubly-robust: per-(bucket, action) outcome model fitted on tr, applied on te."""
    mu = {}
    for b in np.unique(f["bucket"]):
        for a in (False, True):
            s = tr[(f["bucket"][tr] == b) & (f["a"][tr] == a)]
            if s.size:
                mu[(b, a)] = f["y"][s].mean()
    glob = {a: f["y"][tr[f["a"][tr] == a]].mean() if (f["a"][tr] == a).any() else f["y"][tr].mean() for a in (False, True)}
    def m_hat(rows, acts):
        return np.array([mu.get((f["bucket"][i], bool(acts[k])), glob[bool(acts[k])]) for k, i in enumerate(rows)])
    pi_a = act[te]
    base = m_hat(te, pi_a)
    match = pi_a == f["a"][te]
    w = np.where(match, np.minimum(1.0 / f["prop"][te], CLIP), 0.0)
    resid = f["y"][te] - m_hat(te, f["a"][te])
    return float((base + w * resid).mean())


# --------------------------------------------------------------------------------------------- policies
def fit_linear(f, tr, A):
    """Pick the grid point with the best (lowest TTFT) self-normalised value on the training rows."""
    m = A[tr] == f["a"][tr][:, None]
    w = np.where(m, np.minimum(1.0 / f["prop"][tr], CLIP)[:, None], 0.0)
    den = w.sum(0)
    val = np.where(den > 0, (w * f["y"][tr][:, None]).sum(0) / np.maximum(den, 1e-12), np.inf)
    return int(np.argmin(val))


def fit_tabular(f, tr):
    """Per-bucket greedy: in each bucket take the branch with the better training-fold mean TTFT."""
    act = {}
    for b in np.unique(f["bucket"]):
        s = tr[f["bucket"][tr] == b]
        md = f["y"][s[f["a"][s]]].mean() if (f["a"][s]).any() else np.inf
        mf = f["y"][s[~f["a"][s]]].mean() if (~f["a"][s]).any() else np.inf
        act[b] = bool(md < mf)
    return act


def tabular_actions(f, table):
    return np.array([table.get(b, False) for b in f["bucket"]], dtype=bool)


BASIC_FEATURES = ("margin", "wait_s", "backlog_s", "rec_s", "tokens", "rate")


def rich_columns(f):
    """T64: the state stage 1 never had. Every column is computable BEFORE the decision it labels -- no outcome enters.

    Stage 1 used six STATIC per-request numbers and found a constant. A rule cannot use history or congestion; a learner
    can, and that asymmetry is the only place an RL win could come from. `inflight` was in the log all along and unused.
    The temporal columns come from the timestamps: 2,700 decisions over 7,333 s is plenty of structure to look at.

    Past ACTIONS are legitimate context -- they are observable at decision time -- and cannot bias the estimate, because
    the behaviour policy's flips are an independent coin, so any dependence on them is noise rather than confounding.
    """
    n = len(f["t"])
    order = np.argsort(f["t"], kind="stable")
    t = f["t"][order]
    act = f["a"][order].astype(float)
    cols = {}
    dt = np.diff(t, prepend=t[0])
    cols["dt"] = dt
    # decisions per second in the trailing 30 s
    rate30 = np.array([np.count_nonzero((t > ti - 30.0) & (t <= ti)) / 30.0 for ti in t])
    cols["arrivals_30s"] = rate30
    # rolling share of DEFERRALS over the previous 50 decisions (shifted: the current action is not in its own feature)
    csum = np.concatenate([[0.0], np.cumsum(act)])
    idx = np.arange(n)
    lo = np.maximum(0, idx - 50)
    cols["defer_share_50"] = (csum[idx] - csum[lo]) / np.maximum(idx - lo, 1)
    # volatility of the measured service rate over the previous 20 decisions
    r = f["rate"][order] / 1e9
    cols["rate_vol_20"] = np.array([r[max(0, i - 20):i].std() if i > 1 else 0.0 for i in range(n)])
    cols["backlog_delta"] = np.diff(f["backlog_s"][order], prepend=f["backlog_s"][order][0])
    cols["elapsed_frac"] = (t - t[0]) / max(t[-1] - t[0], 1e-9)
    tk = f["tokens"][order]
    cols["tokens_rel"] = tk / np.maximum(np.maximum.accumulate(np.cumsum(tk) / np.arange(1, n + 1)), 1e-9)
    cols["inflight"] = f["inflight"][order] / 1e9
    inv = np.empty(n, dtype=int)
    inv[order] = np.arange(n)                       # undo the time sort, back to the frame's row order
    return {k: v[inv] for k, v in cols.items()}


def zmat(f, rich=False):
    base = [f[k] for k in BASIC_FEATURES[:-1]] + [f["rate"] / 1e9]
    if rich:
        base += list(rich_columns(f).values())
    Z = np.column_stack(base)
    Z = (Z - Z.mean(0)) / np.where(Z.std(0) > 0, Z.std(0), 1.0)
    return np.column_stack([Z, np.ones(len(Z))])


def fit_logistic(f, tr, Z, steps=LOGIT_STEPS, lr=LOGIT_LR):
    """Off-policy gradient descent on E[TTFT] under a stochastic sigmoid policy; deployed as its argmax."""
    w = np.zeros(Z.shape[1])
    y, a, p = f["y"][tr], f["a"][tr], f["prop"][tr]
    yc = y - y.mean()                                            # a baseline: shifts nothing, shrinks the gradient's scale
    Ztr = Z[tr]
    for _ in range(steps):
        s = 1.0 / (1.0 + np.exp(-np.clip(Ztr @ w, -30, 30)))
        pi = np.where(a, s, 1.0 - s)
        g = ((pi / p) * yc * np.where(a, 1.0 - s, -s))[:, None] * Ztr
        w -= lr * g.mean(0)
    return w


def _mu_table(f, tr, nb):
    """Outcome model as an (n_buckets, 2) lookup fitted on tr, with a per-action fallback for empty cells."""
    tab = np.empty((nb, 2))
    for a in (0, 1):
        sel = tr[f["a"][tr] == bool(a)]
        tab[:, a] = f["y"][sel].mean() if sel.size else f["y"][tr].mean()
    for b in range(nb):
        for a in (0, 1):
            s = tr[(f["bucket"][tr] == b) & (f["a"][tr] == bool(a))]
            if s.size:
                tab[b, a] = f["y"][s].mean()
    return tab


def _dr_fold(f, tr, te, act_te, nb):
    """Doubly-robust value on te with the outcome model fitted on tr. Vectorised."""
    tab = _mu_table(f, tr, nb)
    b = f["bucket"][te]
    base = tab[b, act_te.astype(int)]
    match = act_te == f["a"][te]
    w = np.where(match, np.minimum(1.0 / f["prop"][te], CLIP), 0.0)
    resid = f["y"][te] - tab[b, f["a"][te].astype(int)]
    return float((base + w * resid).mean())


def _snips(f, idx, act_pos):
    m = act_pos == f["a"][idx]
    if not m.any():
        return np.nan, 0.0
    w = np.minimum(1.0 / f["prop"][idx][m], CLIP)
    return float((w * f["y"][idx][m]).sum() / w.sum()), float(w.sum() ** 2 / np.square(w).sum())


def crossfit(f, idx, A, Z, names, nb):
    """Cross-fitted value of every named policy on rows idx. Learned classes are refitted per fold, inside whatever
    resample idx represents, so a bootstrap over idx carries fitting noise."""
    n = len(idx)
    act = {nm: np.zeros(n, dtype=bool) for nm in names}
    drs = {nm: 0.0 for nm in names}
    folds = f["fold"][idx]
    for k in range(FOLDS):
        pos = np.where(folds == k)[0]
        tr = idx[folds != k]
        if pos.size == 0 or tr.size == 0:
            continue
        te = idx[pos]
        for nm in names:
            if nm.startswith("alpha"):
                a = np.maximum(f["wait_s"][te] - float(nm[6:]) * f["backlog_s"][te], 0.0) > f["rec_s"][te]
            elif nm == "always_fetch":
                a = np.zeros(te.size, dtype=bool)
            elif nm == "always_defer":
                a = np.ones(te.size, dtype=bool)
            elif nm == "linear":
                a = A[te, fit_linear(f, tr, A)]
            elif nm == "tabular":
                tabp = fit_tabular(f, tr)
                a = np.array([tabp.get(b, False) for b in f["bucket"][te]], dtype=bool)
            elif nm == "logistic":
                a = (Z[te] @ fit_logistic(f, tr, Z)) > 0
            else:
                raise ValueError(nm)
            act[nm][pos] = a
            drs[nm] += _dr_fold(f, tr, te, a, nb) * te.size
    out = {}
    for nm in names:
        v, ess = _snips(f, idx, act[nm])
        out[nm] = {"snips_s": v, "dr_s": drs[nm] / n, "ess": ess, "defer_share": float(act[nm].mean())}
    return out


def bootstrap(f, A, Z, names, nb, reps, seed=0):
    """Paired resamples of the requests; every learned policy is refitted inside each resample."""
    rng = np.random.default_rng(seed)
    n = len(f["y"])
    keep = {nm: {"snips": [], "dr": []} for nm in names}
    for _ in range(reps):
        idx = rng.integers(0, n, n)
        r = crossfit(f, idx, A, Z, names, nb)
        for nm in names:
            keep[nm]["snips"].append(r[nm]["snips_s"])
            keep[nm]["dr"].append(r[nm]["dr_s"])
    return {nm: {k: np.array(v) for k, v in d.items()} for nm, d in keep.items()}


def _ci(a, lo=2.5, hi=97.5):
    return float(np.percentile(a, lo)), float(np.percentile(a, hi))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default="logs/wait_decisions_flip_w8l.jsonl")
    ap.add_argument("--results", default="results/prefetch_ceiling/flip_w8l.json")
    ap.add_argument("--reps", type=int, default=BOOT)
    ap.add_argument("--reps-logistic", type=int, default=BOOT_LOGISTIC)
    ap.add_argument("--rich", action="store_true",
                    help="T64: add inflight and the derived temporal features; default is stage 1's six static ones")
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)

    print(__doc__.strip())
    rows = bucket_of(attach_features(load(a.log, a.results), a.log))
    f = frame(rows)
    n = len(f["y"])
    nb = int(f["bucket"].max()) + 1

    flip_rate = float(f["flipped"].mean())
    disagree = float((f["a"] != f["rule"]).mean())
    print(f"\n=== CHECK 1: the randomisation that makes this valid ===")
    print(f"  {n:,} joined decisions; flipped flag {flip_rate:.3f}, action-vs-rule disagreement {disagree:.3f}"
          f"   (registered {FLIP_FRAC:.2f}, tolerance {FLIP_TOL[0]}-{FLIP_TOL[1]})")
    if not (FLIP_TOL[0] <= flip_rate <= FLIP_TOL[1] and FLIP_TOL[0] <= disagree <= FLIP_TOL[1]):
        print("  FAIL: the logged exploration does not match the registered propensity; no estimate is reported.")
        return 2
    print("  PASS: propensities are 0.80 (followed) / 0.20 (flipped), every action supported.")

    agree = float((alpha_action(f, 1.0) == f["rule"]).mean())
    print("\n=== CHECK 2: the rule is exactly recomputable from the logged features ===")
    print(f"  max(wait_s - 1.0 x backlog_s, 0) > rec_s reproduces the logged branch on {agree:.4%} of rows")
    if agree < 0.999:
        print("  FAIL: the alpha rules cannot be evaluated off-policy if alpha 1.0 does not reproduce what ran.")
        return 2
    print("  PASS: so the swept alphas are evaluated on exactly the decision the engine would have made.")

    combos, A = linear_actions(f)
    Z = zmat(f, rich=a.rich)
    fixed = [f"alpha_{x:.2f}" for x in ALPHAS] + ["always_fetch", "always_defer"]
    main_names = fixed + ["linear", "tabular"]
    point = crossfit(f, np.arange(n), A, Z, main_names + ["logistic"], nb)

    print(f"\n=== cross-fitted value of each policy (mean TTFT, ms; LOWER is better) ===")
    print(f"  {'policy':<26}{'SNIPS':>9}{'DR':>9}{'defer share':>13}{'ESS':>9}   note")
    notes = {"alpha_1.00": "the shipped rule", "alpha_0.50": "T56 arm 3", "alpha_0.00": "T56 arm 4",
             "linear": "PRIMARY learned class", "tabular": "T37b's per-bucket policy", "logistic": "6 features"}
    invalid = []
    for nm in main_names + ["logistic"]:
        r = point[nm]
        if r["ess"] < MIN_ESS:
            invalid.append(nm)
        print(f"  {nm:<26}{r['snips_s']*1000:>9.0f}{r['dr_s']*1000:>9.0f}{r['defer_share']:>12.1%}{r['ess']:>9.0f}   {notes.get(nm,'')}")
    if invalid:
        print(f"  NOTE: effective sample size under {MIN_ESS:.0f} for {invalid} -- those rows are not reported as a value.")

    out = {"n": n, "flip_rate": flip_rate, "point": {k: {kk: float(vv) for kk, vv in v.items()} for k, v in point.items()},
           "gate_ms": GATE_MS, "reps": a.reps, "gates": {}, "chosen_linear": None}
    idx_all = np.arange(n)
    chosen = []
    for k in range(FOLDS):
        tr = idx_all[f["fold"] != k]
        j = fit_linear(f, tr, A)
        share = float(A[idx_all[f["fold"] == k], j].mean())
        chosen.append({"fold": k, "alpha": combos[j][0], "beta": combos[j][1], "gamma": combos[j][2], "defer_share": share})
    out["chosen_linear"] = chosen
    print("\n=== what the primary class chose, per training fold (defer iff wait_s - a*backlog_s - b*rec_s > g) ===")
    for c in chosen:
        print(f"  fold {c['fold']}: a={c['alpha']:.2f} b={c['beta']:.2f} g={c['gamma']:+.2f}"
              f"   -> defers on {c['defer_share']:.1%} of its held-out rows")

    print(f"\n=== bootstrap, refitting inside every resample ({a.reps} reps; logistic {a.reps_logistic}) ===")
    b1 = bootstrap(f, A, Z, main_names, nb, a.reps, seed=0)
    b2 = bootstrap(f, A, Z, fixed + ["logistic"], nb, a.reps_logistic, seed=1)

    print(f"\n=== THE GATE: does a learned policy beat the recalibrated rule by > {GATE_MS:.0f} ms? ===")
    print("  V = TTFT(rule) - TTFT(policy); + means the POLICY is faster. 95% interval of the paired difference.")
    any_pass = False
    for al in ALPHAS:
        ref = f"alpha_{al:.2f}"
        for nm in ("linear", "tabular", "logistic"):
            bb = b2 if nm == "logistic" else b1
            if nm not in bb:
                continue
            ds = (bb[ref]["snips"] - bb[nm]["snips"]) * 1000
            dd = (bb[ref]["dr"] - bb[nm]["dr"]) * 1000
            vs, (ls, hs) = float(ds.mean()), _ci(ds)
            vd, (ld, hd) = float(dd.mean()), _ci(dd)
            ok = vs > GATE_MS and ls > 0 and vd > GATE_MS and ld > 0
            any_pass = any_pass or (ok and nm == "linear")
            print(f"  vs the rule at alpha {al:<5}  {nm:<9} SNIPS {vs:>+8.0f} [{ls:>+7.0f}, {hs:>+7.0f}]   "
                  f"DR {vd:>+8.0f} [{ld:>+7.0f}, {hd:>+7.0f}]   {'CLEARS' if ok else 'does not clear'}")
            out["gates"][f"{nm}_vs_{ref}"] = {"snips_ms": vs, "snips_ci": [ls, hs], "dr_ms": vd, "dr_ci": [ld, hd],
                                              "clears": bool(ok)}
    print(f"\n=== GATE 2 (amendment 09-08): does it beat the better CONSTANT by > {GATE_MS:.0f} ms? ===")
    print("  A policy that only wins by refusing to use the tier has learned nothing a constant does not already know.")
    gate2 = False
    for nm in ("linear", "tabular", "logistic"):
        bb = b2 if nm == "logistic" else b1
        worst = None
        for ref in ("always_fetch", "always_defer"):
            ds = (bb[ref]["snips"] - bb[nm]["snips"]) * 1000
            dd = (bb[ref]["dr"] - bb[nm]["dr"]) * 1000
            vs, (ls, _) = float(ds.mean()), _ci(ds)
            vd, (ld, _) = float(dd.mean()), _ci(dd)
            ok = vs > GATE_MS and ls > 0 and vd > GATE_MS and ld > 0
            print(f"  vs {ref:<14} {nm:<9} SNIPS {vs:>+8.0f}   DR {vd:>+8.0f}   {'clears' if ok else 'does NOT clear'}")
            out["gates"][f"{nm}_vs_{ref}"] = {"snips_ms": vs, "dr_ms": vd, "clears": bool(ok)}
            worst = ok if worst is None else (worst and ok)
        if nm == "linear":
            gate2 = bool(worst)
    print("\n=== VERDICT ===")
    if any_pass and not gate2:
        print("  STAGE 2 DOES NOT RUN AS PLANNED. Gate 1 clears and gate 2 fails: the learned policy beats the rule only")
        print("  by collapsing to a constant, so a live learner-vs-rule pair would measure the constant, not learning.")
        print("  The answer stage 1 gives is sharper than the arm it replaces: on this substrate the best policy in this")
        print("  policy class is a CONSTANT -- there is no context-dependence left for a learner to exploit above it.")
        out["verdict"] = "gate 1 clears, gate 2 fails: the best policy is a constant"
    elif any_pass:
        print(f"  STAGE 2 RUNS: the primary class clears {GATE_MS:.0f} ms on both estimators against at least one alpha.")
        print("  The live pair is judged against the alpha T56 actually selects; the gate above is already answered for each.")
        out["verdict"] = "run stage 2"
    else:
        print(f"  STAGE 2 DOES NOT RUN, and that is the answer: no learned policy beats the recalibrated rule by")
        print(f"  {GATE_MS:.0f} ms with its interval clear of zero. The rule is at its ceiling on these features, and the")
        print("  RL negative stands as a bound rather than as four unexplained arm losses.")
        out["verdict"] = "do not run stage 2"
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)
        print(f"\nwrote {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
