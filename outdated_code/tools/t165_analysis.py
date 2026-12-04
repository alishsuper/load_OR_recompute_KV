#!/usr/bin/env python3
"""T165 -- T_SSD seen, measured: what a load started at arrival still costs at admission, against slide 12's model.

    tools/t165_analysis.py lm_a5 [lm_b5 ...]

REGISTERED 2026-10-15, before any arm ran (docs/notes/t165_ssd_seen_2026-10-15.md).

  Arms per session <prefix>: <prefix>la_s8b4 (every hit loaded at admission, no prefetch) and <prefix>lf_s8b4 (the same + T150's
    prefetch at arrival); Llama-2, the busy load, the fixed copy, every load read from the device. The two arms serve the same
    workload in the same order, so a request id names the same request and the same hit in both.
  Per request (loaded hits with an SSD part in the no-prefetch arm): T_SSD = LMCache's "Retrieved ... cost" at admission in la
    (the whole load); SEEN = the same in lf (what is left at admission: a CPU hop for the prefetched chunks, the SSD read for the
    rest); W_q = the wait in line to admission in lf (the decision line's admit_ms, or wait_ms); PREDICTED = max(0, T_SSD - W_q)
    (slide 12). Per hit token, us.
  VERDICTS (per session, then over the two):
    (1) the wait hides the SSD load -- CONFIRMS if lf's mean SEEN per token is at most 0.25 x la's mean T_SSD per token in both
        sessions; REFUTES if at least 0.75 x in both; INCONCLUSIVE otherwise.
    (2) the model predicts the seen time -- d = SEEN - PREDICTED per request (us per hit token), 95 % interval of its mean;
        CONFIRMS if the interval lies within +/- 0.10 x la's mean T_SSD per token in both sessions; REFUTES ("the model is
        optimistic") if it lies wholly above + 0.10 x in both; INCONCLUSIVE otherwise.
  Reported: SEEN and T_SSD as mean / P90 / max; the share of lf's hits wholly in the CPU tier at admission; W_q in both arms.
"""
import argparse
import math
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t143_analysis as D    # noqa: E402  (retrieved: LMCache's own per-request load lines, the slowest rank)

DEC = re.compile(r"RLKV-DEC req=\S*?(rlkv\d{6})\S* L=(\d+) gpu=(\d+) hits=(\d+) hC=(\d+) hS=(\d+) .*?class=(\w+)")
WAIT = re.compile(r"(?:admit_ms|wait_ms)=(-?\d+)")
HIDES, SHOWS, BAND = 0.25, 0.75, 0.10
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def decisions(arm, root=None):
    """{rid: dict(hits, hC, hS, cls, wait_ms)} -- the request's LAST decision line (its admission)."""
    p = os.path.join(root or REPO, "logs", f"serve_lmcache_{arm}.log")
    out = {}
    if not os.path.exists(p):
        return out
    with open(p, errors="replace") as fh:
        for line in fh:
            if "RLKV-DEC " not in line:
                continue
            m = DEC.search(line)
            if not m:
                continue
            w = WAIT.search(line)
            out[m.group(1)] = dict(hits=int(m.group(4)), hC=int(m.group(5)), hS=int(m.group(6)), cls=m.group(7),
                                   wait_ms=int(w.group(1)) if w else None)
    return out


def rows(prefix, root=None, phase="llama"):
    """[(rid, hit_tokens, t_ssd_ms, seen_ms, wait_ms, lf_hS)] for requests loaded in both arms with an SSD part in la.
    phase (T169, 10-17): the arm letter -- la / lf on Llama-2 (T165), qa / qf on Qwen2.5 (T169)."""
    m = phase[0]
    la, lf = f"{prefix}{m}a_s8b4", f"{prefix}{m}f_s8b4"
    da, df = decisions(la, root), decisions(lf, root)
    ra, rf = D.retrieved(la, root), D.retrieved(lf, root)
    out = []
    for rid, a in da.items():
        f = df.get(rid)
        if not f or a["hS"] <= 0 or rid not in ra or rid not in rf or f["wait_ms"] is None or f["wait_ms"] < 0:
            continue
        tok = ra[rid][2]
        if tok <= 0:
            continue
        out.append((rid, tok, ra[rid][1], rf[rid][1], f["wait_ms"], f["hS"]))
    return out


def summ(v):
    if not v:
        return None
    s = sorted(v)
    return st.mean(v), s[min(len(s) - 1, int(0.9 * len(s)))], max(v), len(v)


def ci(v):
    if len(v) < 2:
        return None
    m = st.mean(v)
    hw = 1.96 * st.stdev(v) / math.sqrt(len(v))
    return m, m - hw, m + hw


def session(prefix, root=None, phase="llama"):
    r = rows(prefix, root, phase)
    if len(r) < 15:
        return None
    per_tok = lambda ms, tok: 1000.0 * ms / tok
    t_ssd = [per_tok(x[2], x[1]) for x in r]
    seen = [per_tok(x[3], x[1]) for x in r]
    pred = [per_tok(max(0.0, x[2] - x[4]), x[1]) for x in r]
    d = [s - p for s, p in zip(seen, pred)]
    hidden = sum(1 for x in r if x[5] == 0) / len(r)
    return dict(n=len(r), t_ssd=summ(t_ssd), seen=summ(seen), pred=summ(pred), d=ci(d), hidden=hidden,
                wait=summ([x[4] for x in r]))


def w1(s):
    ratio = s["seen"][0] / s["t_ssd"][0]
    return "hides" if ratio <= HIDES else "shows" if ratio >= SHOWS else "open"


def w2(s):
    band = BAND * s["t_ssd"][0]
    lo, hi = s["d"][1], s["d"][2]
    return "holds" if (lo >= -band and hi <= band) else "optimistic" if lo > band else "open"


def verdict(words, yes, no):
    if len(words) < 2 or any(w is None for w in words):
        return "PENDING"
    if all(w == yes for w in words):
        return "CONFIRMS"
    if all(w == no for w in words):
        return "REFUTES"
    return "INCONCLUSIVE"


def report(prefixes, root=None, out=print, phase="llama", registration=None):
    out(f"{'T165 REGISTRATION: ' + REGISTRATION.splitlines()[0] if registration is None else registration}")
    v1, v2 = [], []
    for p in prefixes:
        s = session(p, root, phase)
        if s is None:
            out(f"\n== {p}: fewer than 15 requests loaded in both arms with an SSD part -- not read"); v1.append(None); v2.append(None)
            continue
        f = lambda t: f"{t[0]:,.0f} / {t[1]:,.0f}, max {t[2]:,.0f}"
        out(f"\n== {p} ({s['n']} requests): us per hit token, mean / P90, max")
        out(f"  T_SSD (no prefetch, the whole load at admission)  {f(s['t_ssd'])}")
        out(f"  SEEN  (prefetch at arrival, left at admission)    {f(s['seen'])}   ratio {s['seen'][0] / s['t_ssd'][0]:.2f}")
        out(f"  PREDICTED max(0, T_SSD - W_q)                     {f(s['pred'])}")
        out(f"  SEEN - PREDICTED, per request: {s['d'][0]:+,.0f} [{s['d'][1]:+,.0f}, {s['d'][2]:+,.0f}]")
        out(f"  wholly in the CPU tier at admission: {s['hidden']:.0%}; W_q (ms) {f(s['wait'])}")
        v1.append(w1(s)); v2.append(w2(s))
    out(f"\nVERDICT (1) the wait hides the SSD load: {verdict(v1, 'hides', 'shows')}")
    out(f"VERDICT (2) the model predicts the seen time: {verdict(v2, 'holds', 'optimistic')}")
    return v1, v2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    ap.add_argument("--phase", choices=("llama", "qwen"), default="llama")       # T169: qwen reads qa / qf
    a = ap.parse_args(argv)
    report(a.prefixes, a.root, phase=a.phase)
    return 0


if __name__ == "__main__":
    sys.exit(main())
