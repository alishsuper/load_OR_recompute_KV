#!/usr/bin/env python3
"""T267 (registered 11-18 in docs/notes/no_probe_busy_drive_2026-11-18.md, before its first arm): NO PROBE WHILE THE DRIVE READS BUSY, a test
on Llama-3.1-8B. T266's setting (ten phases of 200: q s c b q c s q b q, the writer on for the whole busy phase), one session (lm_np1),
three arms: t = s + RLKV_SCHED_DEVQ_NOPROBE=1 (the fix), s decision 1 + decision 2's rate variant as it is (the control), n always recompute.

The bars (TTFT per request joined by id, +- the 25-request block standard error):
  G1, WHERE THE SSD IS BUSY (the 800 requests of the SSD-busy and both-busy phases): HELPS if t - s is more than two standard errors
      below zero; HARMS if more than two above; NO MEASURABLE GAIN otherwise.
  G2, ELSEWHERE (the 1,200 requests of the quiet and CPU-busy phases): NO COST if t - s is not more than two standard errors above
      zero; COSTS otherwise.
  NOT READ: an arm failed a check (T263's banners and schedule; the writer stopped by itself; the fix's banner missing on t or present
  on s; t sent a probe while the flag read busy).
Described, no bar: t - n and s - n per condition (is always recompute's lead gone?); the probes each arm sent per condition, the probes
t withheld and the decisions it priced at the held rate; the whole loads each sent in the busy phases; the first 25 requests after
each change against the rest; the busy phases' seconds.

    tools/analysis/analyze_no_probe_busy_drive.py [PREFIX] [--json FILE]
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

A, REPO, COND = R.A, R.REPO, R.COND
SESSION = "lm_np1"
KINDS = ("t", "s", "n")
NAMES = {"t": "decision 1 + decision 2, no probe on a busy drive (the fix)", "s": "decision 1 + decision 2 as it is (the control)", "n": "always recompute"}
NOPROBE = "SCHED NO PROBE ON A BUSY DRIVE ACTIVE"
BUSY = lambda i: R.cond_of(i) in "sb"  # noqa: E731
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ L=\d+ gpu=0 hits=(\d+) hC=(\d+) hS=(\d+) [^\n]*?class=(\w+)([^\n]*)")
_ST = lambda key, t: max([int(x) for x in re.findall(key + r"=(\d+)", t)] or [0])  # noqa: E731


def arm(prefix, k, root=REPO):
    name = A.arm_name(prefix, k)
    by = A.ttft_by_index(name, root)
    if by is None:
        return None
    serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{name}.log")) or ""
    cot = A._text(os.path.join(root, "logs", f"cotenant_{name}.log")) or ""
    want, never = R.TH.BANNERS["n"] if k == "n" else R.B.S_BANNERS
    bad = [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
    got = (int(R.FAST in serve), int(R.DEVQ in serve), int(R.QPAY in serve), int(NOPROBE in serve))
    reg = {"t": (1, 1, 1, 1), "s": (1, 1, 1, 0), "n": (0, 0, 0, 0)}[k]
    if got != reg:
        bad.append(f"switches (fast split, quiet-drive pricing, quiet-drive pay, no probe) {got}, registered {reg}")
    oj = R.other_jobs(cot, A._text(os.path.join(root, "logs", f"cpu_busy_{name}.csv")))
    bad += oj["bad"]
    if "WRITER STOPPED BY ITSELF" in cot:
        bad.append("the writer stopped by itself inside a phase (its cap)")
    rows = [(int(i), c, rest) for i, h, hc, hs, c, rest in _DEC.findall(serve) if int(h) > 0]
    pr = {c: sum(1 for i, cl, _ in rows if cl == "probe" and R.cond_of(i) == c) for c in "qscb"}
    pr_busy_flag = sum(1 for i, cl, rest in rows if cl == "probe" and " devq=0" in rest)
    if k == "t" and pr_busy_flag:
        bad.append(f"{pr_busy_flag} probe(s) sent while the drive flag read busy")
    m = lambda sel: (lambda v: statistics.mean(v) if v else None)([t for i, t in by.items() if sel(i)])  # noqa: E731
    return {"arm": name, "by": by, "n": len(by), "whole": statistics.mean(by.values()), "cond": {c: m(lambda i, c=c: R.cond_of(i) == c) for c in "qscb"},
            "busy": m(BUSY), "else": m(lambda i: not BUSY(i)), "after_change": m(lambda i: i >= R.PH and i % R.PH < 25), "settled": m(lambda i: i >= R.PH and i % R.PH >= 25),
            "bad": bad, "probes": pr, "probes_busy_flag": pr_busy_flag, "probe_withheld": _ST("sched_probe_devq_held", serve), "held": _ST("sched_devq_held", serve),
            "loads": {c: sum(1 for i, cl, _ in rows if cl == "all" and R.cond_of(i) == c) for c in "qscb"},
            "busy_s": [int(x) for x in re.findall(r"SSD OFF at feed \d+ phase \d+ after (\d+) s", cot)]}


def reading(s):
    r = {"g1": "RUNNING", "g2": "RUNNING", "pairs": {}, "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for v in s.values() if v["bad"]]}
    for a, b in (("t", "s"), ("t", "n"), ("s", "n")):
        if a in s and b in s:
            r["pairs"][a + b] = {"whole": R.paired(s[a]["by"], s[b]["by"]), "busy": R.paired(s[a]["by"], s[b]["by"], BUSY),
                                 "else": R.paired(s[a]["by"], s[b]["by"], lambda i: not BUSY(i)),
                                 **{c: R.paired(s[a]["by"], s[b]["by"], lambda i, c=c: R.cond_of(i) == c) for c in "qscb"}}
    if not all(k in s for k in KINDS):
        return r
    if r["not_read"]:
        r["g1"] = r["g2"] = "NOT READ"
        return r
    d = r["pairs"]["ts"]["busy"]
    r["g1"] = "NOT READ" if d is None else ("HELPS" if d[0] < -2 * d[1] else "HARMS" if d[0] > 2 * d[1] else "NO MEASURABLE GAIN")
    d = r["pairs"]["ts"]["else"]
    r["g2"] = "NOT READ" if d is None else ("COSTS" if d[0] > 2 * d[1] else "NO COST")
    return r


def session(prefix=SESSION, root=REPO):
    return {k: v for k, v in ((k, arm(prefix, k, root)) for k in KINDS) if v is not None}


def report(prefix=SESSION, root=REPO, out=print):
    out("T267: no probe while the drive reads busy, a test, Llama-3.1-8B (registered 11-18; TTFT per request, s; ten phases of 200: " + " ".join(R.SCHEDULE) + ")")
    f = lambda v: "--" if v is None else f"{v:.2f}"  # noqa: E731
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    s = session(prefix, root); r = reading(s)
    for k in KINDS:
        if k not in s:
            out(f"  {k} {NAMES[k]}: not run yet"); continue
        v = s[k]
        out(f"  {k} {NAMES[k]}: whole {v['whole']:.2f} ({v['n']} requests) | " + "  ".join(f"{COND[c]} {f(v['cond'][c])}" for c in "qscb")
            + f" | SSD busy or both {f(v['busy'])}, elsewhere {f(v['else'])} | first 25 after a change {f(v['after_change'])}, the rest {f(v['settled'])}")
        if k != "n":
            out("      probes sent: " + "  ".join(f"{COND[c]} {v['probes'][c]}" for c in "qscb") + f" ({v['probes_busy_flag']} while the flag read busy)"
                + f" | withheld by the flag {v['probe_withheld']}, decisions at the held rate {v['held']} | whole loads: " + "  ".join(f"{COND[c]} {v['loads'][c]}" for c in "qscb"))
        out(f"      the busy phases' seconds: {v['busy_s']}")
    for key, v in r["pairs"].items():
        out(f"  {key[0]} - {key[1]}: whole {pm(v['whole'])} | SSD busy or both {pm(v['busy'])}  elsewhere {pm(v['else'])} | " + "  ".join(f"{COND[c]} {pm(v[c])}" for c in "qscb"))
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    out(f"  G1 WHERE THE SSD IS BUSY: {r['g1']}")
    out(f"  G2 ELSEWHERE: {r['g2']}")
    return s, r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    jf = None
    if "--json" in argv:
        i = argv.index("--json"); jf = argv[i + 1]; del argv[i:i + 2]
    s, r = report(argv[0] if argv else SESSION)
    if jf:
        with open(jf, "w") as fh:
            json.dump({"arms": {k: {kk: vv for kk, vv in v.items() if kk != "by"} for k, v in s.items()}, "reading": r}, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
