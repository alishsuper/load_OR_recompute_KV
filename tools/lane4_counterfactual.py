#!/usr/bin/env python3
"""T37b (2026-09-06): a VALID within-run bound for lane 4 (fetch-vs-recompute) from a RANDOMISED counterfactual -- no model fit.

REGISTRATION (fixed here, in code, before the arm ran; printed before any number):
  Source     : one wait-rule arm run with RLKV_WAIT_FLIP_FRAC=0.10 (seeded, sticky per request). Its decision log
               (RLKV_WAIT_DECISION_LOG) holds, per request, the FIRST priced sticky decision: the rule's branch (rule_defer),
               whether it was flipped, the margin (wait_s - backlog_s - rec_s) and the prompt tokens; joined to the request's
               REALISED TTFT from the arm's results json by req_id = rlkv<index> (vLLM wraps the client's X-Request-Id).
  Buckets    : quintiles of the rule's margin (over all joined rows) x 2 token classes (<= 4096 / > 4096 prompt tokens).
  Estimator  : within bucket b, followed requests took the rule's branch and flipped requests took the other branch; the
               flip was a fair coin independent of everything else, so the two groups are exchangeable and
                 gain_b = mean TTFT(followed) - mean TTFT(flipped)
               is an unbiased estimate of what switching branch is worth in that context (+ = the other branch was faster).
  Bound      : H = sum_b (n_b / N) x max(0, gain_b)  -- what a rule that picked the better branch per bucket would gain over
               the wait rule; an upper bound for any rule using these contexts, since it takes every positive bucket at face
               value and never pays for the negative ones. CI: 1,000 bootstrap resamples within buckets (seed 0).
  Validity   : >= 200 flipped decisions overall and >= 10 flipped AND >= 10 followed rows in every bucket; otherwise INVALID
               and no number is claimed (the arm is re-run with a larger flip fraction).
  Verdict    : PASS (lane 4 priced, the RL negative is a bound) if VALID and H <= 100 ms with the upper CI bound <= 200 ms;
               FAIL (a learner has room) if VALID and H > 300 ms with the lower CI bound > 100 ms; otherwise INCONCLUSIVE.
  Guarantee  : nothing from another run enters; no estimator is fitted; no constant above is chosen after seeing data.
"""
import json
import random
import re
import statistics as st
import sys

_RID = re.compile(r"rlkv\d{6}")
TOKEN_SPLIT = 4096
MIN_FLIPS = 200
MIN_PER_BUCKET = 10
PASS_H_MS, PASS_HI_MS = 100.0, 200.0
FAIL_H_MS, FAIL_LO_MS = 300.0, 100.0
BOOT = 1000


def _client_id(req_id):
    m = _RID.search(str(req_id or ""))
    return m.group(0) if m else None


def load(log_path, results_path):
    """First priced sticky decision per request, joined to its realised TTFT (seconds)."""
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
    realised = {}
    for row in json.load(open(results_path))["results"]:
        if row.get("error") or row.get("ttft") is None:
            continue
        realised[f"rlkv{int(row['index']):06d}"] = float(row["ttft"])
    rows = []
    for rid, r in first.items():
        if rid in realised:
            rows.append({"rid": rid, "flipped": bool(r.get("flipped")), "rule_defer": bool(r.get("rule_defer", r.get("defer"))),
                         "defer": bool(r.get("defer")), "margin": float(r["margin"]), "tokens": int(r.get("tokens", 0)), "real": realised[rid]})
    return rows


def bucket_of(rows):
    """Quintile of margin x token class, assigned once over all rows."""
    margins = sorted(r["margin"] for r in rows)
    n = len(margins)
    cuts = [margins[min(n - 1, (n * k) // 5)] for k in range(1, 5)] if n else []
    for r in rows:
        q = sum(1 for c in cuts if r["margin"] > c)
        r["bucket"] = (q, 0 if r["tokens"] <= TOKEN_SPLIT else 1)
    return rows


def _headroom(groups, rng=None):
    """groups: {bucket: (followed_ttfts, flipped_ttfts)}. Returns H in seconds (weighted positive gains)."""
    N = sum(len(a) + len(b) for a, b in groups.values())
    h = 0.0
    for a, b in groups.values():
        if rng is not None:
            a = [a[rng.randrange(len(a))] for _ in a]; b = [b[rng.randrange(len(b))] for _ in b]
        gain = st.mean(a) - st.mean(b)
        h += (len(a) + len(b)) / N * max(0.0, gain)
    return h


def bound(rows, seed=0):
    rows = bucket_of(rows)
    groups = {}
    for r in rows:
        a, b = groups.setdefault(r["bucket"], ([], []))
        (b if r["flipped"] else a).append(r["real"])
    flips = sum(len(b) for _, b in groups.values())
    thin = [k for k, (a, b) in groups.items() if len(a) < MIN_PER_BUCKET or len(b) < MIN_PER_BUCKET]
    valid = flips >= MIN_FLIPS and not thin
    out = {"n": len(rows), "flips": flips, "buckets": len(groups), "thin_buckets": [list(k) for k in thin], "valid": valid,
           "per_bucket": {f"q{k[0]}_t{k[1]}": {"followed": len(a), "flipped": len(b),
                                              "gain_ms": round((st.mean(a) - st.mean(b)) * 1000, 1) if a and b else None}
                          for k, (a, b) in sorted(groups.items())}}
    if not valid:
        out.update(headroom_ms=None, ci_ms=None, verdict="INVALID (no number claimed: %s)" % (
            f"{flips} flips < {MIN_FLIPS}" if flips < MIN_FLIPS else f"thin buckets {thin}"))
        return out
    h = _headroom(groups) * 1000
    rng = random.Random(seed)
    boots = sorted(_headroom(groups, rng) * 1000 for _ in range(BOOT))
    lo, hi = boots[int(0.025 * BOOT)], boots[int(0.975 * BOOT) - 1]
    if h <= PASS_H_MS and hi <= PASS_HI_MS:
        verdict = "PASS (lane 4 priced: no context rule gains more than noise over the wait rule; the RL negative is a bound)"
    elif h > FAIL_H_MS and lo > FAIL_LO_MS:
        verdict = "FAIL CONDITION MET (a learner has room over the wait rule)"
    else:
        verdict = "INCONCLUSIVE"
    out.update(headroom_ms=round(h, 1), ci_ms=[round(lo, 1), round(hi, 1)], verdict=verdict)
    return out


def main(argv):
    if len(argv) < 3:
        print("usage: lane4_counterfactual.py DECISION_LOG RESULTS_JSON [--json OUT]", file=sys.stderr)
        return 2
    print(__doc__.split("REGISTRATION", 1)[0].strip())
    print("REGISTRATION" + __doc__.split("REGISTRATION", 1)[1].rstrip())
    rows = load(argv[1], argv[2])
    out = bound(rows)
    print(f"(T37b) LANE-4 RANDOMISED COUNTERFACTUAL: n={out['n']} joined, flips={out['flips']}, buckets={out['buckets']}, valid={out['valid']}")
    for k, v in out["per_bucket"].items():
        print(f"  {k}: followed {v['followed']:4d} flipped {v['flipped']:4d} gain {v['gain_ms']!s:>8} ms")
    if out["valid"]:
        print(f"  HEADROOM H = {out['headroom_ms']:.0f} ms per request (95% CI {out['ci_ms'][0]:.0f}..{out['ci_ms'][1]:.0f}); "
              f"pass if H <= {PASS_H_MS:.0f} and CI-high <= {PASS_HI_MS:.0f}; fail if H > {FAIL_H_MS:.0f} and CI-low > {FAIL_LO_MS:.0f}")
    print(f"  VERDICT: {out['verdict']}")
    if "--json" in argv:
        json.dump(out, open(argv[argv.index("--json") + 1], "w"), indent=1)
    return 0 if out["valid"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
