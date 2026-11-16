#!/usr/bin/env python3
"""T261 (registered 2026-11-16, docs/notes/t261_d2_quiet_pay_2026-11-16.md): the busy CPU again with decision 2's pay test fixed,
Llama-3.1-8B. T260's setting, other job and checks unchanged; four arms, one session (lm_b3): a always load, h always load + preload
(CachedAttention-style), x decision 1, s decision 1 + decision 2's rate variant. The fixes: T260's on h x s (the fast split) and x s
(the quiet-drive pricing), and T261's on s only (RLKV_PREFETCH_RR_DEVQ: with the drive quiet, the PAY test prices a preload at the
quiet drive's rate; fit and headroom keep D).

REGISTERED before the run (TTFT per request joined by id, +- the 25-request block standard error; busy = requests 250-499 and 750-999):
  R2, THE RATE VARIANT AGAINST CACHEDATTENTION-STYLE (T260's bar, unchanged): BEHIND if s - h is more than two standard errors above
     zero on the whole run or on the busy requests; AHEAD if more than two below zero on the whole run (and not BEHIND); LEVEL otherwise.
  R1, DECISION 1 (T260's bar with a as the better fixed policy -- T260: a 19.79 s, n 25.57 s): HOLDS if x - a is not more than two
     standard errors above zero on the whole run and on the busy requests; LOSES otherwise.
  NOT READ: T256's / T260's checks; the switches not as registered (the fast split on h x s, the quiet-drive pricing on x s, the
     quiet-drive pay on s only); in s, fewer than 80 % of the busy requests' decisions with the drive read as quiet, or no preload
     repriced (the fix did not act).
Described beside: the preloads s and h started and finished on the busy requests (T260: 233 / 425); s's pay refusals (T260: 190);
s - h against T260's +0.76 +- 0.25 s; x - a against T260's +0.07 +- 0.19 s; n and e from T260 (the same code), beside, not read.

    tools/t261_analysis.py [prefix] [--json FILE] [--workers N]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t260_analysis as C  # noqa: E402

B, TH, A, REPO = C.B, C.TH, C.A, C.REPO
SESSION = "lm_b3"
KINDS = ("a", "h", "x", "s")
PAIRS = (("x", "a"), ("s", "h"), ("s", "x"), ("s", "a"), ("h", "a"), ("x", "h"))
NAMES = B.NAMES
QPAY = "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE"
T260 = {"sh": (0.76, 0.25), "xa": (0.07, 0.19), "s_busy_started": 233, "h_busy_started": 425, "s_skip_pay": 190, "n": 25.57, "e": 19.90}


def session(prefix=SESSION, root=REPO, workers=None):
    B.KINDS = KINDS; B.PAIRS = PAIRS
    C.KINDS = KINDS
    s = C.session(prefix, root, workers)
    for k, v in s.items():
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{v['arm']}.log")) or ""
        qp = QPAY in serve
        if qp != (k == "s"):
            v["bad"].append(f"quiet-drive pay {'on' if qp else 'off'}; registered {'on' if k == 's' else 'off'}")
        if k == "s":
            v["repriced_pay"] = TH.counter(serve, "pf_rr_pay_repriced")
            v["skip_pay"] = TH.counter(serve, "pf_rr_skip_pay")
            if not v["repriced_pay"]:
                v["bad"].append("no preload repriced by the quiet-drive pay (the fix did not act)")
    return s


def reading(s):
    r = {"pairs": {}, "r1": "RUNNING", "r2": "RUNNING", "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for v in s.values() if v["bad"]]}
    for a, b in PAIRS:
        if a in s and b in s and not s[a]["bad"] and not s[b]["bad"]:
            r["pairs"][a + b] = {nm: TH.paired(s[a]["by"], s[b]["by"], sel) for nm, sel in (("whole", lambda i: True), ("busy", B.busy), ("quiet", B.quiet))}
    if all(k in s for k in KINDS):
        if s["x"]["bad"] or s["a"]["bad"]:
            r["r1"] = "NOT READ"
        else:
            d = r["pairs"]["xa"]
            r["r1"] = "DECISION 1 LOSES" if (d["whole"][0] > 2 * d["whole"][1] or d["busy"][0] > 2 * d["busy"][1]) else "DECISION 1 HOLDS"
        r["r2"] = "NOT READ" if (s["s"]["bad"] or s["h"]["bad"]) else C.r2(r["pairs"]["sh"]["whole"], r["pairs"]["sh"]["busy"])
    return r


def report(prefix=SESSION, root=REPO, out=print, workers=None):
    out("T261: the busy CPU with decision 2's pay test fixed, Llama-3.1-8B (registered 11-16; TTFT per request, s; busy = requests 250-499 and 750-999)")
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    f = lambda v, d=2: "--" if v is None else f"{v:.{d}f}"  # noqa: E731
    s = session(prefix, root, workers); r = reading(s)
    for k in KINDS:
        if k not in s:
            out(f"  {k} {NAMES[k]}: not run yet"); continue
        v = s[k]
        out(f"  {k} {NAMES[k]}: whole {v['whole']:.2f}  busy {f(v['busy'])}  quiet {f(v['quiet'])}" + (" (NOT READ: " + "; ".join(v["bad"]) + ")" if v["bad"] else "")
            + (f" | preloads {v['pre']['preloads']} (completed {v['pre']['completed']}), started / done on the busy requests "
               f"{v['pre']['by_phase']['busy'][0]} / {v['pre']['by_phase']['busy'][1]}" if v.get("pre") else "")
            + (f" | pay refusals {v.get('skip_pay')}, repriced by the quiet-drive pay {v.get('repriced_pay')}" if k == "s" else ""))
    for key, v in r["pairs"].items():
        out(f"  {key[0]} - {key[1]}: whole {pm(v['whole'])}   busy {pm(v['busy'])}   quiet {pm(v['quiet'])}")
    for key in ("sh", "xa"):
        if key in r["pairs"]:
            out(f"  {key[0]} - {key[1]} beside T260: whole now {pm(r['pairs'][key]['whole'])}, then {T260[key][0]:+.2f} +- {T260[key][1]:.2f}")
    out(f"  beside, from T260 (the same code, another session; not read): n always recompute {T260['n']:.2f}, e offline estimate {T260['e']:.2f}")
    out(f"  R1 DECISION 1: {r['r1']}")
    out(f"  R2 THE RATE VARIANT AGAINST CACHEDATTENTION-STYLE: {r['r2']}")
    return s, r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    w = None
    if "--workers" in argv:
        i = argv.index("--workers"); w = int(argv[i + 1]); del argv[i:i + 2]
    jf = None
    if "--json" in argv:
        i = argv.index("--json"); jf = argv[i + 1]; del argv[i:i + 2]
    s, r = report(argv[0] if argv else SESSION, workers=w)
    if jf:
        with open(jf, "w") as fh:
            json.dump({"arms": {k: {kk: vv for kk, vv in v.items() if kk != "by"} for k, v in s.items()}, "pairs": r["pairs"],
                       "r1": r["r1"], "r2": r["r2"], "not_read": r["not_read"], "t260": T260}, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
