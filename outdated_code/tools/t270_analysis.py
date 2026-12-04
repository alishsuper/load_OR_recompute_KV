#!/usr/bin/env python3
"""T270 (registered 11-19 in docs/notes/t270_rate_sweep_current_2026-11-19.md, before any arm): THE RATE SWEEP AGAIN FOR OUR TWO POLICIES
WITH THE CURRENT CODE, Llama-3.1-8B. T248's setting unchanged (open loop: Poisson arrivals, seed 0, the same arrival times for every arm
of a rate; 1,000 requests; the heavy writer, 430 GB a start at completions 250 and 750); rates 0.35, 0.50, 0.65 requests/s, sessions
lm_r1, lm_r2, lm_r3; arms n always recompute (the control), x decision 1 and s the full system (decision 1 + decision 2's rate
variant), x and s with every current switch (T260, T261, T267). T248's always-load row (lm_h3 / lm_i3 / lm_j3, arm a) is kept.

THE BARS (TTFT per answered request, joined by index -- the arrival times are the same; +- the 25-request block standard error):
  G1, AT 0.50 (where T248's decision 1 lost: 8.25 s against always recompute's 5.25): LEVEL OR AHEAD if x - n is not more than two
      standard errors above zero; STILL BEHIND otherwise.
  G2, AT EVERY RATE: the full system NOT BEHIND decision 1 if s - x is not more than two standard errors above zero; BEHIND at a rate otherwise.
  NOT READ: an arm failed a check (the writer's two starts to 430 GB +- 2 %, the banners of its kind, the switches registered for it,
  at least 950 of 1,000 requests answered at 0.35 and 0.50). RUNNING: an arm is missing.
THE BRIDGE to T248 (whose always-load row stands beside these arms; its code is untouched): at each rate n here against T248's n on the
mean TTFT; SOUND if they differ by at most 15 % of T248's (open-loop means near the engine's limit are noisy); else T248's always-load
row of that rate is not joined and the user is told.
Described, no bar: attainment within 2x / 4x / 6x of R = 1.65 s over every offered request, mean, median, p95, p99 (T248's measures);
x - n and s - n at every rate; T248's decision 1 and full-system rows beside the new ones.

    tools/t270_analysis.py [--json FILE]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t248_analysis as OLD  # noqa: E402
import analyze_changing_load_pilot as R  # noqa: E402
import analyze_no_probe_busy_drive as NP  # noqa: E402

REPO, TH = OLD.REPO, OLD.TH
SESSIONS = (("lm_r1", 0.35), ("lm_r2", 0.50), ("lm_r3", 0.65))
OLD_SESSIONS = dict((r, p) for p, r in OLD.SESSIONS)
KINDS = ("n", "x", "s")
NAMES = {"n": "always recompute", "x": "decision 1 (current code)", "s": "the full system (current code)", "a": "always load (T248)"}
REG = {"n": (0, 0, 0, 0), "x": (1, 1, 0, 1), "s": (1, 1, 1, 1)}   # fast split, quiet-drive pricing, quiet-drive pay, no probe
BRIDGE_FRAC = 0.15


def arm(prefix, k, rate, root=REPO):
    name = TH.A.arm_name(prefix, k)
    path = os.path.join(root, "results", "prefetch_ceiling", f"{name}.json")
    if not os.path.exists(path):
        return None
    res = json.load(open(path))["results"]
    ok = sorted(r["ttft"] for r in res if not r.get("error") and r.get("ttft") is not None)
    by = {r["index"]: r["ttft"] for r in res if not r.get("error") and r.get("ttft") is not None}
    n = len(res)
    serve = TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{name}.log")) or ""
    w = TH.writer(os.path.join(root, "logs", f"cotenant_{name}.log"))
    bad = [] if w["ok"] else [f"the writer: {w['why']}"]
    want, never = R.B.S_BANNERS if k == "s" else TH.BANNERS[k]
    bad += [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
    got = (int(R.FAST in serve), int(R.DEVQ in serve), int(R.QPAY in serve), int(NP.NOPROBE in serve))
    if got != REG[k]:
        bad.append(f"switches (fast split, quiet-drive pricing, quiet-drive pay, no probe) {got}, registered {REG[k]}")
    if rate in (0.35, 0.50) and len(ok) < OLD.D_ANSWERED:
        bad.append(f"{len(ok)} of {n} answered, registered at least {OLD.D_ANSWERED}")
    q = lambda f: ok[min(len(ok) - 1, int(f * len(ok)))] if ok else None  # noqa: E731
    return {"arm": name, "by": by, "offered": n, "answered": len(ok), "bad": bad,
            "att": {m: 100.0 * sum(1 for t in ok if t <= m * OLD.R_S) / max(1, n) for m in OLD.MS},
            "mean": sum(ok) / len(ok) if ok else None, "p50": q(0.5), "p95": q(0.95), "p99": q(0.99)}


def reading(root=REPO):
    s = {rate: {k: arm(p, k, rate, root) for k in KINDS} for p, rate in SESSIONS}
    old = {rate: {k: OLD.arm(OLD_SESSIONS[rate], k, root) for k in ("n", "a", "x", "j")} for _, rate in SESSIONS}
    r = {"g1": "RUNNING", "g2": {}, "bridge": {}, "pairs": {}, "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for d in s.values() for v in d.values() if v and v["bad"]]}
    for _, rate in SESSIONS:
        d = s[rate]
        for a, b in (("x", "n"), ("s", "n"), ("s", "x")):
            if d.get(a) and d.get(b):
                r["pairs"][f"{a}{b}@{rate:.2f}"] = R.paired(d[a]["by"], d[b]["by"])
        if d.get("n") and old[rate].get("n") and d["n"]["mean"] and old[rate]["n"]["mean"]:
            diff = d["n"]["mean"] - old[rate]["n"]["mean"]
            r["bridge"][rate] = (diff, BRIDGE_FRAC * old[rate]["n"]["mean"], abs(diff) <= BRIDGE_FRAC * old[rate]["n"]["mean"])
        if d.get("s") and d.get("x"):
            bad = d["s"]["bad"] or d["x"]["bad"]; p = r["pairs"].get(f"sx@{rate:.2f}")
            r["g2"][rate] = "NOT READ" if bad or p is None else ("BEHIND" if p[0] > 2 * p[1] else "NOT BEHIND")
    d = s[0.50]
    if d.get("x") and d.get("n"):
        p = r["pairs"].get("xn@0.50")
        r["g1"] = "NOT READ" if d["x"]["bad"] or d["n"]["bad"] or p is None else ("STILL BEHIND" if p[0] > 2 * p[1] else "LEVEL OR AHEAD")
    return s, old, r


def report(root=REPO, out=print):
    s, old, r = reading(root)
    out("T270: the rate sweep again for our two policies with the current code, Llama-3.1-8B (registered 11-19; one session a rate; R = 1.65 s)")
    f = lambda v, n=2: "    --" if v is None else f"{v:6.{n}f}"  # noqa: E731
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    for p, rate in SESSIONS:
        out(f"  {rate:.2f} requests/s ({p}; T248: {OLD_SESSIONS[rate]}):  arm                         answered   within 2x   4x     6x  |  mean    p50    p95    p99")
        rows = [(k, s[rate].get(k)) for k in KINDS] + [("a", old[rate].get("a"))] + [(f"T248 {k}", old[rate].get(k)) for k in ("x", "j")]
        for k, a in rows:
            nm = NAMES.get(k, {"T248 x": "decision 1 (11-14 code)", "T248 j": "the full system (11-14 code)"}.get(k, k))
            if not a:
                out(f"    {nm:32}      --"); continue
            out(f"    {nm:32} {a['answered']:5d}/{a['offered']}   {a['att'][2]:5.1f}  {a['att'][4]:5.1f}  {a['att'][6]:5.1f}  | {f(a['mean'])} {f(a['p50'])} {f(a['p95'], 1)} {f(a['p99'], 1)}"
                + ("   NOT READ: " + "; ".join(a["bad"]) if a.get("bad") else ""))
        out("    " + "  ".join(f"{k[0]} - {k[1]}: {pm(r['pairs'].get(f'{k}@{rate:.2f}'))}" for k in ("xn", "sn", "sx")))
        if rate in r["bridge"]:
            dlt, allow, ok = r["bridge"][rate]
            out(f"    THE BRIDGE: n here - n in T248 {dlt:+.2f} s (allowed +- {allow:.2f}): " + ("SOUND" if ok else "NOT SOUND -- T248's always-load row of this rate is not joined"))
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    out(f"  G1 AT 0.50, DECISION 1 AGAINST ALWAYS RECOMPUTE: {r['g1']}")
    out("  G2 THE FULL SYSTEM NOT BEHIND DECISION 1: " + (", ".join(f"{k:.2f} {v}" for k, v in r["g2"].items()) or "RUNNING"))
    return s, old, r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    s, old, r = report()
    if "--json" in argv:
        strip = lambda d: {k: ({kk: vv for kk, vv in v.items() if kk != "by"} if v else None) for k, v in d.items()}  # noqa: E731
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump({"reading": r, "new": {str(k): strip(v) for k, v in s.items()}, "old": {str(k): strip(v) for k, v in old.items()}}, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
