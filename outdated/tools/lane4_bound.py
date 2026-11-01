#!/usr/bin/env python3
"""T37 (2026-09-05): a VALID within-run bound for lane 4 (fetch-vs-recompute) -- computed from ONE run, never min() across runs.

REGISTRATION (printed before any number is computed; the estimator is fixed here, in code, not chosen after seeing data):
  Source     : one wait-rule arm's decision log (RLKV_WAIT_DECISION_LOG): per request its FIRST priced decision -- tokens,
               in-flight bytes, measured capacity, GPU backlog tokens, measured prefill s/token, the branch taken -- joined to
               that request's REALISED TTFT from the arm's results json by req_id = rlkv<index> (the client's X-Request-Id).
  Model      : the rule's own pricing, all quantities measured in this run:
                 fetch(i)     = max(wait_i, backlog_i)            recompute(i) = backlog_i + tokens_i x c_i
               fitted to the realised TTFT of the branch each request actually took: realised = a + b * model_chosen (OLS).
  Oracle     : oracle_i = min(realised_i, a + b * model_other_i)  -- the counterfactual branch priced by the same fitted model.
  Headroom   : raw = mean(realised) - mean(oracle). Because the rule already picks the model's argmin, raw headroom is fed
               only by the model's residual noise; so it is corrected by a permutation baseline (the counterfactual price
               drawn for a random other request of the same branch): headroom = raw - baseline. Reported with n and the fit.
  Guarantee  : nothing from another run enters; the counterfactual is never a second measurement. The bound is VALID only if
               the fit explains the realised branch: R^2 >= 0.5 and MAPE <= 35%; otherwise INVALID and no headroom is claimed.
  Fails if   : the estimator needs a post-hoc choice (there is none: every constant above is fixed) or the fit is INVALID.
"""
import json
import math
import random
import re
import sys


_RID = re.compile(r"rlkv\d{6}")


def _client_id(req_id):
    """vLLM wraps the client's X-Request-Id: 'cmpl-rlkv000034-0-bccdcd1b' -> 'rlkv000034' (09-06: the first T37 run joined 0 rows)."""
    m = _RID.search(str(req_id or ""))
    return m.group(0) if m else None


def load(log_path, results_path):
    first = {}
    for line in open(log_path):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        rid = _client_id(r.get("req_id"))
        if rid and rid not in first and r.get("c_us") and r.get("rate"):
            first[rid] = r
    res = json.load(open(results_path))["results"]
    realised = {}
    for row in res:
        if row.get("error") or row.get("ttft") is None:
            continue
        realised[f"rlkv{int(row['index']):06d}"] = float(row["ttft"])
    rows = []
    for rid, r in first.items():
        if rid not in realised:
            continue
        fetch = max(r["wait_s"], r["backlog_s"])
        rec = r["backlog_s"] + r["tokens"] * (r["c_us"] / 1e6)
        chosen, other = (rec, fetch) if r["defer"] else (fetch, rec)
        rows.append({"rid": rid, "defer": bool(r["defer"]), "chosen": chosen, "other": other, "real": realised[rid]})
    return rows


def ols(xs, ys):
    n = len(xs); mx = sum(xs) / n; my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs); sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    b = sxy / sxx if sxx > 0 else 0.0; a = my - b * mx
    ss_res = sum((y - (a + b * x)) ** 2 for x, y in zip(xs, ys)); ss_tot = sum((y - my) ** 2 for y in ys)
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    mape = sum(abs(y - (a + b * x)) / y for x, y in zip(xs, ys) if y > 0) / n
    return a, b, r2, mape


def bound(rows, seed=0):
    a, b, r2, mape = ols([r["chosen"] for r in rows], [r["real"] for r in rows])
    valid = r2 >= 0.5 and mape <= 0.35 and b > 0
    real = [r["real"] for r in rows]
    oracle = [min(r["real"], a + b * r["other"]) for r in rows]
    raw = sum(real) / len(real) - sum(oracle) / len(oracle)
    rng = random.Random(seed)
    by_branch = {True: [r["other"] for r in rows if r["defer"]], False: [r["other"] for r in rows if not r["defer"]]}
    base = []
    for _ in range(20):
        perm = [min(r["real"], a + b * rng.choice(by_branch[r["defer"]])) for r in rows]
        base.append(sum(real) / len(real) - sum(perm) / len(perm))
    baseline = sum(base) / len(base)
    n_def = sum(1 for r in rows if r["defer"])
    return {"n": len(rows), "deferred": n_def, "a_ms": a * 1000, "b": b, "r2": r2, "mape": mape, "valid": valid,
            "mean_real_ms": 1000 * sum(real) / len(real), "raw_headroom_ms": raw * 1000, "baseline_ms": baseline * 1000,
            "headroom_ms": (raw - baseline) * 1000}


def main(argv):
    print(__doc__.strip())
    if len(argv) < 3:
        print("usage: lane4_bound.py <wait_decisions.jsonl> <results.json>"); return 2
    rows = load(argv[1], argv[2])
    if len(rows) < 100:
        print(f"INVALID: only {len(rows)} joined decisions (need >= 100)"); return 1
    out = bound(rows)
    print(f"(T37) LANE-4 WITHIN-RUN BOUND on {argv[2]}: n={out['n']} decisions joined ({out['deferred']} deferred), realised mean TTFT {out['mean_real_ms']:.0f} ms")
    print(f"  fit realised = {out['a_ms']:.0f} ms + {out['b']:.2f} x model(chosen): R^2 {out['r2']:.2f}, MAPE {100*out['mape']:.0f}%  -> {'VALID' if out['valid'] else 'INVALID'} (needs R^2 >= 0.5 and MAPE <= 35%)")
    print(f"  raw headroom {out['raw_headroom_ms']:.0f} ms, permutation baseline {out['baseline_ms']:.0f} ms, HEADROOM beyond noise {out['headroom_ms']:+.0f} ms per request")
    if out["valid"]:
        print(f"  VERDICT: VALID -- a per-request clairvoyant priced within this run could gain at most {max(out['headroom_ms'], 0):.0f} ms over the rule (this run, this drive, this model)")
        return 0
    print("  VERDICT: INVALID -- the model does not explain the realised branch; no headroom is claimed")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
