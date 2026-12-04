#!/usr/bin/env python3
"""T248 -- the offered-rate sweep on Llama-3.1-8B beside the heavy writer (registered 2026-11-13, before any arm ran:
docs/notes/t248_rate_sweep_2026-11-13.md). The user: "run the rate sweep".

SETTING. T241's (Llama-3.1-8B TP=2, hiloc4800T3L, 1,000 requests, B = 4, CPU tier 4 GB a rank, the other job writing 430 GB a start,
not paced, at completions 250 and 750) with ONE change: the load is OPEN LOOP -- Poisson arrivals at a fixed rate, the same arrival
times for every arm of a rate. Rates 0.35, 0.50, 0.65 requests/s (sessions h3, i3, j3); arms n always-recompute, a always-load,
x decision 1 at the current rate, j the full system. One session a rate: a FIRST LOOK, not a result with error bars.
MEASURES (per arm; EVERY offered request counts -- a failed or timed-out request misses every deadline):
  attainment at M = 2, 4, 6: the share of requests with TTFT <= M x R, R = 1.65 s (the unloaded first-token time of a 6,770-token
  prompt at the registered 243 us a token) -- SlackServe's deadline classes; mean, median, p95 and p99 TTFT of the answered requests.
WHY THESE RATES (the closed-loop sessions): always-recompute sustained 0.59 requests/s, always-load 0.54, decision 1 0.70, the full
system 0.72. So 0.35 is light for all, 0.50 is near always-load's limit, 0.65 is past always-recompute's and under decision 1's.
PREDICTIONS (each read at one rate; no error bar exists for one session, so the margins are wide on purpose):
A at 0.65 decision 1 keeps more requests inside the loosest deadline than both fixed policies: attainment at 6x, x - n >= +10 points
  and x - a >= +10 points.
B at 0.35 no policy is far apart on the mean: |x - n| and |x - a| in mean TTFT <= 3.0 s (a light load leaves little to decide).
C the full system is not behind decision 1: attainment at 6x, j - x >= -5 points at every rate.
D the arm ran as registered: the writer's two starts each reached 430 GB +- 2 %, the banners of its kind, and at least 950 of 1,000
  requests answered at 0.35 and 0.50.
OUTCOME: AHEAD AT THE HIGH RATE if A holds; NOT AHEAD if x - n < +10 or x - a < +10 points at 0.65. Beside it: LIGHT LOAD LEVEL (B) or
LIGHT LOAD APART; PRELOAD NOT BEHIND (C) or PRELOAD BEHIND. NOT READABLE while an arm a prediction needs is missing or fails D.
Expected by the author before the run: A about 65 %; C about 60 % (at a light load a request waits little, so a preload has less
to hide behind and its drive reads still cost).

    tools/t248_analysis.py [lm_h3 lm_i3 lm_j3]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_heavy_writer_llama31 as TH  # noqa: E402

REPO = TH.REPO
SESSIONS = (("lm_h3", 0.35), ("lm_i3", 0.50), ("lm_j3", 0.65))
KINDS = ("n", "a", "x", "j")
NAMES = {"n": "always-recompute", "a": "always-load", "x": "decision 1", "j": "the full system"}
R_S = 1.65
MS = (2, 4, 6)
A_POINTS, B_SECONDS, C_POINTS, D_ANSWERED = 10.0, 3.0, -5.0, 950


def arm(prefix, k, root=REPO):
    """One arm: every offered request (answered or not), the deadline attainment, the latency of the answered ones, and why it is not read."""
    name = TH.A.arm_name(prefix, k)
    path = os.path.join(root, "results", "prefetch_ceiling", f"{name}.json")
    if not os.path.exists(path):
        return None
    res = json.load(open(path))["results"]
    ok = sorted(r["ttft"] for r in res if not r.get("error") and r.get("ttft") is not None)
    n = len(res)
    serve = TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{name}.log")) or ""
    w = TH.writer(os.path.join(root, "logs", f"cotenant_{name}.log"))
    bad = [] if w["ok"] else [f"the writer: {w['why']}"]
    want, never = TH.BANNERS[k]
    bad += [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
    q = lambda f: ok[min(len(ok) - 1, int(f * len(ok)))] if ok else None  # noqa: E731
    return {"arm": name, "offered": n, "answered": len(ok), "bad": bad, "att": {m: 100.0 * sum(1 for t in ok if t <= m * R_S) / max(1, n) for m in MS},
            "mean": sum(ok) / len(ok) if ok else None, "p50": q(0.5), "p95": q(0.95), "p99": q(0.99)}


def reading(sessions=SESSIONS, root=REPO):
    s = {rate: {k: arm(p, k, root) for k in KINDS} for p, rate in sessions}
    def ok(rate, *ks):
        return rate in s and all(s[rate].get(k) and not s[rate][k]["bad"] and (rate == 0.65 or s[rate][k]["answered"] >= D_ANSWERED) for k in ks)
    out = []
    if ok(0.65, "n", "a", "x"):
        dn, da = (s[0.65]["x"]["att"][6] - s[0.65][b]["att"][6] for b in "na")
        out.append(("AHEAD AT THE HIGH RATE" if dn >= A_POINTS and da >= A_POINTS else "NOT AHEAD") + f" (6x attainment at 0.65: x - n {dn:+.1f}, x - a {da:+.1f} points)")
    else:
        out.append("A: NOT READABLE")
    if ok(0.35, "n", "a", "x"):
        dn, da = (s[0.35]["x"]["mean"] - s[0.35][b]["mean"] for b in "na")
        out.append(("LIGHT LOAD LEVEL" if abs(dn) <= B_SECONDS and abs(da) <= B_SECONDS else "LIGHT LOAD APART") + f" (mean TTFT at 0.35: x - n {dn:+.2f}, x - a {da:+.2f} s)")
    else:
        out.append("B: NOT READABLE")
    rates = [r for _, r in sessions]
    if all(ok(r, "x", "j") for r in rates):
        d = {r: s[r]["j"]["att"][6] - s[r]["x"]["att"][6] for r in rates}
        out.append(("PRELOAD NOT BEHIND" if all(v >= C_POINTS for v in d.values()) else "PRELOAD BEHIND") + " (6x attainment, j - x: " + ", ".join(f"{r:.2f}: {v:+.1f}" for r, v in d.items()) + " points)")
    else:
        out.append("C: NOT READABLE")
    return {"sessions": s, "outcome": out}


def report(prefixes=None, root=REPO, out=print):
    sessions = tuple((p, r) for p, r in SESSIONS if not prefixes or p in prefixes)
    r = reading(sessions, root)
    out("T248: the offered-rate sweep on Llama-3.1-8B beside the heavy writer (registered 11-13; one session a rate; R = 1.65 s)")
    f = lambda v, n=2: "    --" if v is None else f"{v:6.{n}f}"  # noqa: E731
    for p, rate in sessions:
        out(f"  {rate:.2f} requests/s ({p}):  arm                 answered   within 2x   4x     6x  |  mean    p50    p95    p99")
        for k in KINDS:
            a = r["sessions"][rate][k]
            if not a:
                out(f"    {k} {NAMES[k]:18}      --"); continue
            out(f"    {k} {NAMES[k]:18} {a['answered']:5d}/{a['offered']}   {a['att'][2]:5.1f}  {a['att'][4]:5.1f}  {a['att'][6]:5.1f}  | {f(a['mean'])} {f(a['p50'])} {f(a['p95'], 1)} {f(a['p99'], 1)}"
                + ("   NOT READ: " + "; ".join(a["bad"]) if a["bad"] else ""))
    for o in r["outcome"]:
        out("OUTCOME: " + o)
    return r


if __name__ == "__main__":
    report([a for a in sys.argv[1:] if a.startswith("lm_")] or None)
