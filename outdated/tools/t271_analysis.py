#!/usr/bin/env python3
"""T271 (registered 11-22 in docs/notes/t271_rate_sweep_qwen3_2026-11-22.md, before any arm): THE RATE SWEEP ON QWEN3-8B, TWO SESSIONS A
RATE, FIVE POLICIES. T270's setting (open loop: Poisson arrivals, seed 0, the same arrival times for every arm of a rate; 1,000 requests;
the heavy writer, 430 GB a start at completions 250 and 750) on Qwen3-8B, the GPU clocks locked at 1,800 MHz. Rates 0.32, 0.45, 0.59
requests/s (T248's rule on Qwen3's own sustained rates, T244); sessions qr1 (0.32 fwd), qr2 (0.45 rev), qr3 (0.59 fwd), qr4 (0.32 rev),
qr5 (0.45 fwd), qr6 (0.59 rev). Arms: n always recompute, a always load (LMCache as shipped), h always load + preload (CachedAttention-
style), x decision 1, s the full system -- x and s with every current switch (T260, T261, T267).

THE BARS (TTFT per answered request, joined by index -- the arrival times are the same; pooled over the two sessions of a rate, +- the
block-bootstrap standard error over both sessions' 25-request blocks):
  Q1, AT EVERY RATE: the full system FOLLOWS if s - (the best of n a h x by the pooled mean) is not more than two standard errors above
      zero; BEHIND at that rate otherwise.
  Q2, AT EVERY RATE: decision 1 HOLDS if x - (the better of a and n) is not more than two standard errors above zero; BEHIND otherwise.
  NOT READ: an arm failed a check (the writer's two starts to 430 GB +- 2 %, the banners of its kind, the switches registered for it, at
  least 950 of 1,000 answered at 0.32 and 0.45, the GPU clock above 1,815 MHz under load -- the lock was off). RUNNING: an arm is missing.
TWO SESSIONS A RATE, fixed before any data (the rule of 11-17): a third runs only on a TECHNICAL trigger, never on who won -- an arm NOT
READ, the drive throttled during an arm, or the two sessions of a rate differ by more than their own noise on a registered pair
(|d1 - d2| > 2 sqrt(se1^2 + se2^2) for s - the best other policy or x - the better of a and n).
Described, no bar: attainment within 2x / 4x / 6x of R = 1.81 s (Qwen3's unloaded first-token time: 6,770 tokens x the registered
267 us) over every offered request; mean, median, p95, p99; s against each policy in seconds and per cent.

    tools/t271_analysis.py [--json FILE]
"""
import csv
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t248_analysis as OLD  # noqa: E402
import analyze_busy_cpu as B  # noqa: E402
import analyze_changing_load as P  # noqa: E402
import analyze_changing_load_pilot as R  # noqa: E402
import analyze_no_probe_busy_drive as NP  # noqa: E402

REPO, TH = OLD.REPO, OLD.TH
RATES = (0.32, 0.45, 0.59)
SESSIONS = {0.32: ("lm_qr1", "lm_qr4"), 0.45: ("lm_qr2", "lm_qr5"), 0.59: ("lm_qr3", "lm_qr6")}
ORDER = (("lm_qr1", 0.32, "forward"), ("lm_qr2", 0.45, "reverse"), ("lm_qr3", 0.59, "forward"),
         ("lm_qr4", 0.32, "reverse"), ("lm_qr5", 0.45, "forward"), ("lm_qr6", 0.59, "reverse"))
KINDS = ("n", "a", "h", "x", "s")
LETTER = "w"
NAMES = {"n": "always recompute", "a": "always load (LMCache)", "h": "always load + preload (CachedAttention-style)",
         "x": "decision 1", "s": "the full system"}
REG = {"n": (0, 0, 0, 0), "a": (0, 0, 0, 0), "h": (1, 0, 0, 0), "x": (1, 1, 0, 1), "s": (1, 1, 1, 1)}   # fast split, quiet pricing, quiet pay, no probe
R_S = round(6770 * 267e-6, 2)     # 1.81 s
MS = (2, 4, 6)
D_ANSWERED = 950
CLOCK_MAX, LOAD_UTIL = 1815, 90   # the lock at 1,800 MHz (one 15 MHz step of slack); a sample counts when the GPU is >= 90 % busy


def arm_name(prefix, k):
    return f"{prefix}{LETTER}{k}_s16b4"


def _text(path):
    try:
        return open(path, errors="ignore").read()
    except OSError:
        return None


def _span(serve):
    """(first, last) epoch of the arm's requests, from LMCache's timestamped request lines; None when absent."""
    import datetime as dt
    ts = re.findall(r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+\][^\n]*Reqid: cmpl-rlkv", serve or "")
    if not ts:
        return None
    f = lambda s: dt.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").timestamp()  # noqa: E731
    return f(ts[0]), f(ts[-1])


def clock_max(span, path=None):
    """The highest graphics clock (MHz) of either GPU while >= 90 % busy within the span (logs/gpu_state.csv); None if no sample."""
    if span is None:
        return None
    path = path or os.path.join(REPO, "logs", "gpu_state.csv")
    best = None
    try:
        with open(path) as fh:
            for row in csv.DictReader(fh):
                try:
                    t = int(row["t"])
                except (TypeError, ValueError):
                    continue
                if span[0] <= t <= span[1] and float(row["util_pct"]) >= LOAD_UTIL:
                    c = float(row["clock_gr_mhz"]); best = c if best is None else max(best, c)
    except OSError:
        return None
    return best


def arm(prefix, k, rate, root=REPO, gpu_csv=None):
    name = arm_name(prefix, k)
    path = os.path.join(root, "results", "prefetch_ceiling", f"{name}.json")
    if not os.path.exists(path):
        return None
    res = json.load(open(path))["results"]
    ok = sorted(r["ttft"] for r in res if not r.get("error") and r.get("ttft") is not None)
    by = {r["index"]: r["ttft"] for r in res if not r.get("error") and r.get("ttft") is not None}
    n = len(res)
    serve = _text(os.path.join(root, "logs", f"serve_lmcache_{name}.log")) or ""
    w = TH.writer(os.path.join(root, "logs", f"cotenant_{name}.log"))
    bad = [] if w["ok"] else [f"the writer: {w['why']}"]
    want, never = B.H_BANNERS if k == "h" else B.S_BANNERS if k == "s" else TH.BANNERS[k]
    bad += [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
    got = (int(R.FAST in serve), int(R.DEVQ in serve), int(R.QPAY in serve), int(NP.NOPROBE in serve))
    if got != REG[k]:
        bad.append(f"switches (fast split, quiet-drive pricing, quiet-drive pay, no probe) {got}, registered {REG[k]}")
    if rate in (0.32, 0.45) and len(ok) < D_ANSWERED:
        bad.append(f"{len(ok)} of {n} answered, registered at least {D_ANSWERED}")
    cmax = clock_max(_span(serve), gpu_csv or os.path.join(root, "logs", "gpu_state.csv"))
    if cmax is not None and cmax > CLOCK_MAX:
        bad.append(f"GPU clock {cmax:.0f} MHz under load, the lock (1,800) was off")
    q = lambda f: ok[min(len(ok) - 1, int(f * len(ok)))] if ok else None  # noqa: E731
    return {"arm": name, "by": by, "offered": n, "answered": len(ok), "bad": bad, "clock_max": cmax,
            "att": {m: 100.0 * sum(1 for t in ok if t <= m * R_S) / max(1, n) for m in MS},
            "mean": sum(ok) / len(ok) if ok else None, "p50": q(0.5), "p95": q(0.95), "p99": q(0.99)}


def throttled(prefix, root=REPO):
    t = _text(os.path.join(root, "logs", f"t271_rate_sweep_{prefix[3:]}qwen3_chain.log")) or ""
    out = []
    for a, b1, b2, a1, a2 in re.findall(r"=== (\S+) START .*?thermal_before: t1=(\d+) t2=(\d+).*?\1 client exit .*?thermal_after: t1=(\d+) t2=(\d+)", t, re.S):
        if int(a1) > int(b1) or int(a2) > int(b2):
            out.append(f"{a}: the drive throttled ({int(a1) - int(b1)} s T1, {int(a2) - int(b2)} s T2)")
    return out


def pooled_mean(arms):
    v = [x["mean"] for x in arms if x and x["mean"] is not None]
    return statistics.mean(v) if v else None


def verdict(diff, ok_word, bad_word):
    return None if diff is None else (bad_word if diff[0] > 2 * diff[1] else ok_word)


def rate_reading(rate, sess):
    """sess: [{kind: arm-or-None} for each of the rate's two sessions]. Returns the rate's reading."""
    have = [[k for k in KINDS if s.get(k)] for s in sess]
    full = [s for s in sess if all(s.get(k) for k in KINDS)]
    means = {k: pooled_mean([s.get(k) for s in sess]) for k in KINDS}
    out = {"rate": rate, "have": have, "means": means, "q1": "RUNNING", "q2": "RUNNING", "best": None, "better": None,
           "pairs": {}, "sound": None, "why": []}
    joined = [{k: {"by": s[k]["by"]} for k in KINDS if s.get(k)} for s in sess]
    for o in ("n", "a", "h", "x"):
        out["pairs"]["s" + o] = P.pooled_pair(joined, "s", o)
    for o in ("n", "a"):
        out["pairs"]["x" + o] = P.pooled_pair(joined, "x", o)
    if len(full) < 2:
        return out
    bad = [f"{v['arm']}: {'; '.join(v['bad'])}" for s in full for v in s.values() if v and v["bad"]]
    best = min(("n", "a", "h", "x"), key=lambda k: means[k]); better = min(("n", "a"), key=lambda k: means[k])
    out["best"], out["better"] = best, better
    if bad:
        out["q1"] = out["q2"] = "NOT READ"
    else:
        out["q1"] = verdict(out["pairs"]["s" + best], "FOLLOWS", "BEHIND")
        out["q2"] = verdict(out["pairs"]["x" + better], "HOLDS", "BEHIND")
    why = list(bad)
    for a, b in (("s", best), ("x", better)):
        d = [R.paired(s[a]["by"], s[b]["by"]) for s in full[:2]]
        if None not in d and abs(d[0][0] - d[1][0]) > 2 * (d[0][1] ** 2 + d[1][1] ** 2) ** 0.5:
            why.append(f"{a} - {b} differs between the sessions by more than their noise ({d[0][0]:+.2f} +- {d[0][1]:.2f} against "
                       f"{d[1][0]:+.2f} +- {d[1][1]:.2f})")
    out["why"] = why; out["sound"] = not why
    return out


def reading(root=REPO, gpu_csv=None):
    arms = {p: {k: arm(p, k, rate, root, gpu_csv) for k in KINDS} for p, rate, _ in ORDER}
    r = {}
    for rate in RATES:
        rr = rate_reading(rate, [arms[p] for p in SESSIONS[rate]])
        rr["why"] += [t for p in SESSIONS[rate] for t in throttled(p, root)]
        if rr["sound"] is not None and rr["why"]:
            rr["sound"] = False
        r[rate] = rr
    return arms, r


def report(root=REPO, out=print):
    arms, r = reading(root)
    out(f"T271: the rate sweep on Qwen3-8B, two sessions a rate, five policies (registered 11-22; R = {R_S:.2f} s; clocks locked at 1,800 MHz)")
    f = lambda v, n=2: "    --" if v is None else f"{v:6.{n}f}"  # noqa: E731
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    for rate in RATES:
        rr = r[rate]
        out(f"  {rate:.2f} requests/s ({' + '.join(SESSIONS[rate])}):  arm                                  answered   within 2x   4x     6x  |  mean    p50    p95    p99")
        for k in KINDS:
            for p in SESSIONS[rate]:
                a = arms[p][k]
                nm = f"{NAMES[k]} ({p[3:]})"
                if not a:
                    out(f"    {nm:48}      --"); continue
                out(f"    {nm:48} {a['answered']:5d}/{a['offered']}   {a['att'][2]:5.1f}  {a['att'][4]:5.1f}  {a['att'][6]:5.1f}  | {f(a['mean'])} {f(a['p50'])} {f(a['p95'], 1)} {f(a['p99'], 1)}"
                    + ("   NOT READ: " + "; ".join(a["bad"]) if a.get("bad") else ""))
        out("    pooled means: " + "  ".join(f"{k} {rr['means'][k]:.2f}" if rr["means"][k] is not None else f"{k} --" for k in KINDS))
        out("    " + "  ".join(f"s - {o}: {pm(rr['pairs'].get('s' + o))}" for o in ("n", "a", "h", "x")) + "   " +
            "  ".join(f"x - {o}: {pm(rr['pairs'].get('x' + o))}" for o in ("n", "a")))
        out(f"    Q1 THE FULL SYSTEM AGAINST THE BEST OTHER ({rr['best'] or '--'}): {rr['q1']}   Q2 DECISION 1 AGAINST THE BETTER OF a AND n ({rr['better'] or '--'}): {rr['q2']}")
        if rr["sound"] is not None:
            out("    " + ("TWO SESSIONS STAND (no technical trigger)" if rr["sound"] else "A TECHNICAL TRIGGER (tell the user; a third session only on their word): " + "; ".join(rr["why"])))
    return arms, r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    arms, r = report()
    if "--json" in argv:
        strip = lambda v: {kk: vv for kk, vv in v.items() if kk != "by"} if v else None  # noqa: E731
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump({"reading": {str(k): v for k, v in r.items()}, "arms": {p: {k: strip(v) for k, v in d.items()} for p, d in arms.items()}},
                      fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
