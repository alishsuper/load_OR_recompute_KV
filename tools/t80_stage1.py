#!/usr/bin/env python3
"""T80 stage 1 (2026-09-11): can a learner that sees ONLY its own randomised outcomes reach the lane-4 room inside one arm?

T68 fitted a policy offline and lost 1,008 ms live; T79 still carries a fitted k. T80 fits nothing: it ranks each
margin into a live quintile, randomises a share of its decisions, and inverts the rule in a quintile iff the mean
TTFT of its own inverted decisions there beats its followed ones. Before an arm, this replays that learner over the
randomised-flip logs (T37b flip_w8l on Llama, T61 flip_w7q on Qwen) PREQUENTIALLY: at each decision it may use only
the rows before it, and it is scored on the row itself by inverse-propensity weighting against the logging policy
(the rule, flipped at random with a known share) -- unbiased for any policy that depends only on the stratum.

REGISTERED BEFORE RUNNING (nothing below was chosen after seeing an output):
  G1  the greedy learner's prequential gain over the rule >= the lane-4 permutation null p95 for that model
      (results/prefetch_ceiling/lane4_<arm>.json: Llama 452 ms, Qwen 214 ms)
  G2  it converges INSIDE the arm: after the last change of its inverting set at least half the decisions remain,
      and that final set agrees with the sign of the whole-run quintile gains wherever both actions have >= nmin rows
  G3  net of exploration: the eps-mixture learner (the arm's own policy, coin included) still gains > 0
  GATE OPEN for the model iff G1, G2 and G3 hold. The arm targets Llama; Qwen is reported for its shape.

What this does NOT show: the queueing state the learner creates when it inverts 60% of decisions instead of 20% at
random. T68 lost on exactly that. T80's answer is that it keeps estimating under its own regime and forgets; only
the arm says whether that is enough.
"""
import argparse
import json
import math
import os
import re
import statistics as st
import sys
from collections import deque

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
from t68_stage1 import client_id                       # noqa: E402  the same rid parsing as lane 4

NULL_FALLBACK = {"llama": 452.3, "qwen": 214.0}
ARMS = {"llama": "flip_w8l", "qwen": "flip_w7q"}


def load_rows(results_path, decisions_path):
    """The lane-4 join (t68_stage1.load) with explicit paths, so a test can hand it a synthetic pair."""
    real = {}
    for r in json.load(open(results_path))["results"]:
        if r.get("ttft") is not None and not r.get("error"):
            real[f"rlkv{int(r['index']):06d}"] = float(r["ttft"])
    rows, seen = [], set()
    with open(decisions_path) as fh:
        for line in fh:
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
                             "margin": float(d["margin"]), "real": real[rid]})
    rows.sort(key=lambda r: r["t"])
    return rows


def estimate(row, nmin):
    nf, sf, qf, ni, si, qi = row
    if nf < nmin or ni < nmin:
        return None
    return sf / nf - si / ni


def replay(rows, flip_frac=0.2, eps=0.2, nmin=10, window=500, warmup=100, forget=0):
    """The learner, decision by decision. Returns per-decision IPS contributions and the inverting-set history."""
    win = deque(maxlen=window)
    stats = {}
    out = {"n": 0, "rule": 0.0, "greedy": 0.0, "mix": 0.0, "changes": [], "curve": []}
    inverting = set()
    for i, r in enumerate(rows):
        m = r["margin"]
        if len(win) >= warmup:
            rank = sum(1 for x in win if x <= m)
            q = min(4, (5 * rank) // len(win))
            e = estimate(stats.get(q, [0.0] * 6), nmin)
            greedy = e is not None and e > 0.0
            now = {qq for qq in range(5) if (estimate(stats.get(qq, [0.0] * 6), nmin) or 0.0) > 0.0}
            if now != inverting:
                out["changes"].append(i); inverting = now
            # IPS against the logging policy: the rule, flipped with probability flip_frac
            p_log = flip_frac if r["flipped"] else 1.0 - flip_frac
            w = r["real"] / p_log
            out["rule"] += w if not r["flipped"] else 0.0
            out["greedy"] += w if r["flipped"] == greedy else 0.0
            p_mix_flip = (1.0 - eps) if greedy else eps
            out["mix"] += w * (p_mix_flip if r["flipped"] else 1.0 - p_mix_flip)
            out["n"] += 1
            # learn from this row: in the log every row is a randomised draw, so it is a valid exploration sample
            row = stats.setdefault(q, [0.0] * 6)
            o = 3 if r["flipped"] else 0
            if forget:
                d = 1.0 - 1.0 / forget
                row[o] *= d; row[o + 1] *= d; row[o + 2] *= d
            row[o] += 1; row[o + 1] += r["real"]; row[o + 2] += r["real"] ** 2
            if out["n"] % max(1, len(rows) // 4) == 0:
                out["curve"].append((i, (out["rule"] - out["greedy"]) / out["n"] * 1000))
        win.append(m)
    out["final_inverting"] = sorted(inverting)
    out["final_stats"] = {q: (estimate(v, nmin), v[0], v[3]) for q, v in sorted(stats.items())}
    return out


def whole_run_signs(rows, nmin=10):
    """Offline reference: whole-run quintile of margin, sign of mean(followed) - mean(flipped)."""
    ms = sorted(r["margin"] for r in rows)
    cuts = [ms[int(len(ms) * f)] for f in (0.2, 0.4, 0.6, 0.8)]
    by = {}
    for r in rows:
        q = sum(1 for c in cuts if r["margin"] >= c)
        by.setdefault(q, ([], []))[1 if r["flipped"] else 0].append(r["real"])
    return {q: (st.mean(f) - st.mean(fl)) for q, (f, fl) in sorted(by.items()) if len(f) >= nmin and len(fl) >= nmin}


def judge(rows, null_p95_ms, **kw):
    res = replay(rows, **kw)
    n = res["n"] or 1
    g_greedy = (res["rule"] - res["greedy"]) / n * 1000
    g_mix = (res["rule"] - res["mix"]) / n * 1000
    last_change = res["changes"][-1] if res["changes"] else 0
    remaining = 1.0 - last_change / max(1, len(rows))
    signs = whole_run_signs(rows, kw.get("nmin", 10))
    disagree = [q for q, g in signs.items() if (g > 0) != (q in res["final_inverting"])]
    g1 = g_greedy >= null_p95_ms
    g2 = remaining >= 0.5 and not disagree
    g3 = g_mix > 0
    return {"scored": n, "rule_ms": res["rule"] / n * 1000, "greedy_ms": res["greedy"] / n * 1000,
            "mix_ms": res["mix"] / n * 1000, "gain_greedy_ms": g_greedy, "gain_mix_ms": g_mix,
            "last_change_at": last_change, "remaining_after_lock_in": remaining,
            "final_inverting": res["final_inverting"], "offline_signs": {str(q): g * 1000 for q, g in signs.items()},
            "disagree": disagree, "curve_ms": res["curve"], "null_p95_ms": null_p95_ms,
            "G1": g1, "G2": g2, "G3": g3, "gate_open": g1 and g2 and g3}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=("llama", "qwen"), default="llama")
    ap.add_argument("--results", default=None); ap.add_argument("--decisions", default=None)
    ap.add_argument("--null-p95-ms", type=float, default=None)
    ap.add_argument("--flip-frac", type=float, default=0.2, help="the logging arm's registered flip share (T37b/T61: 0.2)")
    ap.add_argument("--eps", type=float, default=0.2); ap.add_argument("--nmin", type=int, default=10)
    ap.add_argument("--window", type=int, default=500); ap.add_argument("--warmup", type=int, default=100)
    ap.add_argument("--forget", type=int, default=0)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    arm = ARMS[a.model]
    results = a.results or os.path.join(REPO, "results", "prefetch_ceiling", f"{arm}.json")
    decisions = a.decisions or os.path.join(REPO, "logs", f"wait_decisions_{arm}.jsonl")
    null = a.null_p95_ms
    if null is None:
        try:
            null = float(json.load(open(os.path.join(REPO, "results", "prefetch_ceiling", f"lane4_{arm}.json")))["null_p95_ms"])
        except Exception:
            null = NULL_FALLBACK[a.model]
    print(__doc__.split("What this does NOT show")[0].strip())   # the registered gates print before any number
    rows = load_rows(results, decisions)
    v = judge(rows, null, flip_frac=a.flip_frac, eps=a.eps, nmin=a.nmin, window=a.window, warmup=a.warmup, forget=a.forget)
    print(f"\nT80 stage 1 on {a.model} ({os.path.basename(decisions)}): {len(rows):,} joined decisions, "
          f"{sum(1 for r in rows if r['flipped']):,} flipped; eps={a.eps} nmin={a.nmin} window={a.window} "
          f"warmup={a.warmup} forget={a.forget or 'none'}")
    print(f"  scored prequentially on {v['scored']:,} decisions after warm-up (IPS against the logging policy, flip share {a.flip_frac})")
    print(f"    rule                 mean TTFT {v['rule_ms']:8.0f} ms")
    print(f"    greedy learner       mean TTFT {v['greedy_ms']:8.0f} ms   gain {v['gain_greedy_ms']:+6.0f} ms/decision   [G1: >= null p95 {null:.0f}]  {'PASS' if v['G1'] else 'FAIL'}")
    print(f"    eps-mixture learner  mean TTFT {v['mix_ms']:8.0f} ms   gain {v['gain_mix_ms']:+6.0f} ms/decision   [G3: > 0]  {'PASS' if v['G3'] else 'FAIL'}")
    print(f"  learning curve (cumulative greedy gain, ms/decision): " + ", ".join(f"@{i}: {g:+.0f}" for i, g in v["curve_ms"]))
    print(f"  inverting set: final {v['final_inverting']}; last change at decision {v['last_change_at']:,} "
          f"({v['remaining_after_lock_in']:.0%} of the arm remained)   [G2: >= 50% and agrees with the offline signs]  {'PASS' if v['G2'] else 'FAIL'}")
    print("  offline whole-run quintile gains (followed - flipped, ms): " + ", ".join(f"q{q}: {g:+.0f}" for q, g in v["offline_signs"].items())
          + (f"   DISAGREE on {v['disagree']}" if v["disagree"] else ""))
    print(f"\n  GATE: {'OPEN -- a live arm is justified' if v['gate_open'] else 'CLOSED -- do not spend the arm'}")
    if a.out:
        json.dump({"model": a.model, "decisions": len(rows), "params": vars(a), **v}, open(a.out, "w"), indent=1)
        print(f"  wrote {a.out}")
    return 0 if v["gate_open"] else 1


if __name__ == "__main__":
    sys.exit(main())
