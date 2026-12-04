#!/usr/bin/env python3
"""T269 (registered 11-18 in docs/notes/changing_load_our_arms_llama31_2026-11-18.md, before T267's result and before any of its arms): THE DYNAMIC RUN
WITH THE FIX, the decision-1 arms again, Llama-3.1-8B. T266's setting (ten phases of 200: q s c b q c s q b q, the writer on for the
whole busy phase); two sessions, lm_dx1 (forward) and lm_dx2 (reverse); four arms: s decision 1 + decision 2's rate variant, x
decision 1, q decision 1 + the plain preload -- each with RLKV_SCHED_DEVQ_NOPROBE=1 (T267) -- and n always recompute, the control.

The bars, POOLED over the two sessions (TTFT per request joined by id within a session; the 25-request block standard error):
  F1, THE FULL SYSTEM OVER THE WHOLE RUN: FOLLOWS if s is not behind the better of n and q (by pooled mean) by more than two standard
      errors; BEHIND otherwise.
  F2, DECISION 1 OVER THE WHOLE RUN: HOLDS if x is not behind n by more than two standard errors; LOSES otherwise.
  F3, WHERE THE SSD IS BUSY (the 800 requests a session of the SSD-busy and both-busy phases): LEVEL if s is not behind n by more than
      two standard errors; STILL BEHIND otherwise.
  NOT READ: an arm failed a check (T263's banners and schedule, the writer stopped by itself, the fix's banner missing on s x q or
  present on n, a probe sent while the flag read busy). RUNNING: an arm is missing.
THE BRIDGE to T266 (h, a, e were not run again -- their code is untouched by the fix): n here against n in T266 (lm_dw1, lm_dw2), whole
run and per condition. SOUND if the two differ by no more than two standard errors of n's own session-to-session spread in T266 plus
0.5 s; else the seven-policy table is NOT joined and the user is told. Described: per condition every pair; s, x, q here against
T266's; the probes sent and withheld.

    tools/analysis/analyze_changing_load_our_arms_llama31.py [--json FILE]
"""
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_changing_load_pilot as R  # noqa: E402
import analyze_changing_load as P  # noqa: E402
import analyze_no_probe_busy_drive as T  # noqa: E402

A, REPO, COND = R.A, R.REPO, R.COND
SESSIONS = ("lm_dx1", "lm_dx2"); ORDERS = ("forward", "reverse")
OLD = ("lm_dw1", "lm_dw2")
KINDS = ("s", "x", "q", "n")
NAMES = {"s": "decision 1 + decision 2 (rate variant), with the fix", "x": "decision 1, with the fix", "q": "decision 1 + preload, with the fix", "n": "always recompute"}
BRIDGE_S = 0.5


def arm(prefix, k, root=REPO):
    name = A.arm_name(prefix, k)
    by = A.ttft_by_index(name, root)
    if by is None:
        return None
    serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{name}.log")) or ""
    cot = A._text(os.path.join(root, "logs", f"cotenant_{name}.log")) or ""
    want, never = R.B.S_BANNERS if k == "s" else R.TH.BANNERS[k]
    bad = [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
    got = (int(R.FAST in serve), int(R.DEVQ in serve), int(R.QPAY in serve), int(T.NOPROBE in serve))
    reg = {"s": (1, 1, 1, 1), "x": (1, 1, 0, 1), "q": (1, 1, 0, 1), "n": (0, 0, 0, 0)}[k]
    if got != reg:
        bad.append(f"switches (fast split, quiet-drive pricing, quiet-drive pay, no probe) {got}, registered {reg}")
    bad += R.other_jobs(cot, A._text(os.path.join(root, "logs", f"cpu_busy_{name}.csv")))["bad"]
    if "WRITER STOPPED BY ITSELF" in cot:
        bad.append("the writer stopped by itself inside a phase (its cap)")
    rows = [(int(i), c, rest) for i, h, hc, hs, c, rest in T._DEC.findall(serve) if int(h) > 0]
    pb = sum(1 for i, cl, rest in rows if cl == "probe" and " devq=0" in rest)
    if k != "n" and pb:
        bad.append(f"{pb} probe(s) sent while the drive flag read busy")
    m = lambda sel: (lambda v: statistics.mean(v) if v else None)([t for i, t in by.items() if sel(i)])  # noqa: E731
    return {"arm": name, "by": by, "n": len(by), "whole": statistics.mean(by.values()), "cond": {c: m(lambda i, c=c: R.cond_of(i) == c) for c in "qscb"},
            "busy": m(T.BUSY), "bad": bad, "probes": sum(1 for _, cl, _r in rows if cl == "probe"), "probe_withheld": T._ST("sched_probe_devq_held", serve),
            "held": T._ST("sched_devq_held", serve)}


def session(prefix, root=REPO):
    return {k: v for k, v in ((k, arm(prefix, k, root)) for k in KINDS) if v is not None}


def bridge(new, old):
    """n here against n in T266: (difference of the session means, the allowance, sound?) for the whole run; None without two of each."""
    a = [s["n"]["whole"] for s in new if "n" in s]; b = [s["n"]["whole"] for s in old if "n" in s]
    if len(a) < 2 or len(b) < 2:
        return None
    d = statistics.mean(a) - statistics.mean(b); allow = 2 * abs(b[0] - b[1]) + BRIDGE_S
    return d, allow, abs(d) <= allow


def reading(new, old=()):
    r = {"f1": "RUNNING", "f2": "RUNNING", "f3": "RUNNING", "bridge": None, "means": {}, "cond": {}, "pairs": {},
         "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for s in new for v in s.values() if v["bad"]]}
    for k in KINDS:
        v = [s[k]["whole"] for s in new if k in s]
        if v:
            r["means"][k] = (statistics.mean(v), v)
            r["cond"][k] = {c: (lambda x: statistics.mean(x) if x else None)([s[k]["cond"][c] for s in new if k in s and s[k]["cond"][c] is not None]) for c in "qscb"}
    for a, b in (("s", "n"), ("s", "q"), ("s", "x"), ("x", "n"), ("q", "n")):
        r["pairs"][a + b] = {"whole": P.pooled_pair(new, a, b), "busy": P.pooled_pair(new, a, b, T.BUSY), **{c: P.pooled_pair(new, a, b, lambda i, c=c: R.cond_of(i) == c) for c in "qscb"}}
    if len(new) < 2 or not all(all(k in s for k in KINDS) for s in new):
        return r
    r["bridge"] = bridge(new, list(old))
    if r["not_read"]:
        r["f1"] = r["f2"] = r["f3"] = "NOT READ"
        return r
    best = min(("n", "q"), key=lambda k: r["means"][k][0]); d = r["pairs"]["s" + best]["whole"]; r["best"] = best
    r["f1"] = "NOT READ" if d is None else ("BEHIND" if d[0] > 2 * d[1] else "FOLLOWS")
    d = r["pairs"]["xn"]["whole"]; r["f2"] = "NOT READ" if d is None else ("LOSES" if d[0] > 2 * d[1] else "HOLDS")
    d = r["pairs"]["sn"]["busy"]; r["f3"] = "NOT READ" if d is None else ("STILL BEHIND" if d[0] > 2 * d[1] else "LEVEL")
    return r


def report(root=REPO, out=print):
    out("T269: the dynamic run with the fix, the decision-1 arms again, Llama-3.1-8B (registered 11-18; TTFT per request, s; two sessions pooled)")
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    f = lambda v: "--" if v is None else f"{v:.2f}"  # noqa: E731
    new = [session(p, root) for p in SESSIONS]
    old = [P.one_session("llama31", p, root) for p in OLD]
    r = reading(new, old)
    out(f"  sessions {' '.join(f'{p} ({o})' for p, o in zip(SESSIONS, ORDERS))}; arms banked a session: {[len(s) for s in new]}")
    for k in KINDS:
        if k in r["means"]:
            m, v = r["means"][k]
            was = [s[k]["whole"] for s in old if k in s]
            out(f"  {k} {NAMES[k]}: whole {m:.2f} ({', '.join('%.2f' % x for x in v)}) | " + "  ".join(f"{COND[c]} {f(r['cond'][k][c])}" for c in "qscb")
                + (f" | in T266: {statistics.mean(was):.2f} ({', '.join('%.2f' % x for x in was)})" if was else ""))
    for key, v in r["pairs"].items():
        if v["whole"]:
            out(f"  {key[0]} - {key[1]}: whole {pm(v['whole'])} | SSD busy or both {pm(v['busy'])} | " + "  ".join(f"{COND[c]} {pm(v[c])}" for c in "qscb"))
    for s in new:
        for k in ("s", "x", "q"):
            if k in s:
                out(f"      {s[k]['arm']}: probes sent {s[k]['probes']}, withheld by the flag {s[k]['probe_withheld']}, decisions at the held rate {s[k]['held']}")
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    if r["bridge"]:
        d, allow, ok = r["bridge"]
        out(f"  THE BRIDGE: n here - n in T266 {d:+.2f} s (allowed +- {allow:.2f}): " + ("SOUND -- h, a, e of T266 stand beside these arms" if ok else "NOT SOUND -- the seven-policy table is not joined"))
    out(f"  F1 THE FULL SYSTEM OVER THE WHOLE RUN: {r['f1']}" + (f" (the better of n and q: {NAMES[r['best']]})" if "best" in r else ""))
    out(f"  F2 DECISION 1 OVER THE WHOLE RUN: {r['f2']}")
    out(f"  F3 WHERE THE SSD IS BUSY: {r['f3']}")
    return new, r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    jf = argv[argv.index("--json") + 1] if "--json" in argv else None
    new, r = report()
    if jf:
        with open(jf, "w") as fh:
            json.dump({"reading": r, "sessions": [{k: {kk: vv for kk, vv in v.items() if kk != "by"} for k, v in s.items()} for s in new]}, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
