#!/usr/bin/env python3
"""T264 (registered 11-17 in docs/notes/t264_dynamic_two_more_2026-11-17.md, before its first arm): ONE RUN WHOSE LOAD CHANGES,
LLAMA-3.1-8B, THREE SESSIONS -- T263's pilot session (lm_d1, forward) and two more of the same design (lm_dy2 reverse, lm_dy3 forward).
T263's setting, schedule (ten phases of 200: q s c b q c s q b q), seven arms (s h x q e a n) and checks, unchanged.

The bars, POOLED over the three sessions (TTFT per request joined by id within a session; the 25-request block standard error over all
the sessions' blocks):
  D1, THE FULL SYSTEM OVER THE WHOLE RUN: FOLLOWS if s is not behind the best of n a h e q (by pooled mean) by more than two standard
      errors; BEHIND otherwise.
  D2, DECISION 1 OVER THE WHOLE RUN: HOLDS if x is not behind the better of n and a by more than two standard errors; LOSES otherwise.
  NOT READ: an arm of a session failed one of T263's checks. RUNNING: a session or an arm is missing.
Described beside, no bar: whether s is AHEAD of the best baseline by more than two standard errors; the same two comparisons over the
TWO NEW sessions alone (the pilot's first arms were seen before this registration); per condition the pooled means and s against each
baseline; each session's own values and how many sessions agree in sign.

    tools/t264_analysis.py [--json FILE]
"""
import json
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_changing_load_pilot as R  # noqa: E402

REPO, KINDS, NAMES, COND = R.REPO, R.KINDS, R.NAMES, R.COND
SESSIONS = ("lm_d1", "lm_dy2", "lm_dy3")
ORDERS = ("forward", "reverse", "forward")
NEW = ("lm_dy2", "lm_dy3")


def pooled_pair(sessions, a, b, sel=lambda i: True, blk=25, n=400, seed=264):
    """(mean of a - b over every session's joined requests, block-bootstrap SE over all the sessions' 25-request blocks); None if < 30."""
    blocks, alld = [], []
    for s in sessions:
        if a not in s or b not in s:
            continue
        d = {i: s[a]["by"][i] - s[b]["by"][i] for i in s[a]["by"] if i in s[b]["by"] and sel(i)}
        alld += list(d.values())
        blocks += [x for x in ([d[i] for i in range(st, st + blk) if i in d] for st in range(0, R.NREQ, blk)) if x]
    if len(alld) < 30:
        return None
    rng = random.Random(seed)
    bs = [statistics.mean(v for bl in rng.choices(blocks, k=len(blocks)) for v in bl) for _ in range(n)]
    return statistics.mean(alld), statistics.stdev(bs)


def reading(sessions, names=SESSIONS):
    """`sessions`: T263's session dicts, in the order of `names`."""
    r = {"sessions": list(names), "have": [sorted(s) for s in sessions], "d1": "RUNNING", "d2": "RUNNING", "means": {}, "cond": {}, "pairs": {}, "new": {},
         "agree": {}, "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for s in sessions for v in s.values() if v["bad"]]}
    for k in KINDS:
        v = [s[k]["whole"] for s in sessions if k in s]
        if v:
            r["means"][k] = (statistics.mean(v), v)
            r["cond"][k] = {c: (lambda x: statistics.mean(x) if x else None)([s[k]["cond"][c] for s in sessions if k in s and s[k]["cond"][c] is not None]) for c in "qscb"}
    for a in ("s", "x"):
        for b in KINDS:
            if a != b:
                r["pairs"][a + b] = {"whole": pooled_pair(sessions, a, b), **{c: pooled_pair(sessions, a, b, lambda i, c=c: R.cond_of(i) == c) for c in "qscb"}}
                own = [s[a]["whole"] - s[b]["whole"] for s in sessions if a in s and b in s]
                r["agree"][a + b] = (sum(1 for d in own if d < 0), len(own), own)
    if not sessions or not all(all(k in s for k in KINDS) for s in sessions):
        return r
    if r["not_read"]:
        r["d1"] = r["d2"] = "NOT READ"
        return r
    best = min(("n", "a", "h", "e", "q"), key=lambda k: r["means"][k][0]); d = r["pairs"]["s" + best]["whole"]; r["best"] = best
    r["d1"] = "NOT READ" if d is None else ("BEHIND" if d[0] > 2 * d[1] else "FOLLOWS")
    r["ahead"] = bool(d is not None and d[0] < -2 * d[1])
    fx = min(("n", "a"), key=lambda k: r["means"][k][0]); d = r["pairs"]["x" + fx]["whole"]; r["fixed"] = fx
    r["d2"] = "NOT READ" if d is None else ("LOSES" if d[0] > 2 * d[1] else "HOLDS")
    new = [s for s, nm in zip(sessions, names) if nm in NEW]
    r["new"] = {"s_best": pooled_pair(new, "s", best), "x_fixed": pooled_pair(new, "x", fx)}
    return r


def report(root=REPO, out=print):
    out("T264: one run whose load changes, Llama-3.1-8B, three sessions pooled (registered 11-17; TTFT per request, s; ten phases of 200: " + " ".join(R.SCHEDULE) + ")")
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    f = lambda v: "--" if v is None else f"{v:.2f}"  # noqa: E731
    sessions = [R.session(p, root) for p in SESSIONS]; r = reading(sessions)
    out(f"  sessions {' '.join(f'{p} ({o})' for p, o in zip(SESSIONS, ORDERS))}; arms banked a session: {[len(h) for h in r['have']]}")
    for k in KINDS:
        if k in r["means"]:
            m, v = r["means"][k]
            out(f"  {k} {NAMES[k]}: whole {m:.2f} ({', '.join('%.2f' % x for x in v)}) | " + "  ".join(f"{COND[c]} {f(r['cond'][k][c])}" for c in "qscb"))
    for key in ("sh", "sq", "sa", "sn", "se", "sx", "xa", "xn", "xh"):
        v = r["pairs"].get(key)
        if v and v["whole"]:
            ag = r["agree"][key]
            out(f"  {key[0]} - {key[1]}: whole {pm(v['whole'])} ({ag[0]} of {ag[1]} sessions faster) | " + "  ".join(f"{COND[c]} {pm(v[c])}" for c in "qscb"))
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    out(f"  D1 THE FULL SYSTEM OVER THE WHOLE RUN: {r['d1']}" + (f" (the best baseline: {NAMES[r['best']]}; ahead by more than two standard errors: {'yes' if r['ahead'] else 'no'})" if "best" in r else ""))
    out(f"  D2 DECISION 1 OVER THE WHOLE RUN: {r['d2']}" + (f" (the better fixed policy: {NAMES[r['fixed']]})" if "fixed" in r else ""))
    if r["new"]:
        out(f"  the two new sessions alone: s - the best baseline {pm(r['new']['s_best'])}; x - the better fixed policy {pm(r['new']['x_fixed'])}")
    return sessions, r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    jf = argv[argv.index("--json") + 1] if "--json" in argv else None
    sessions, r = report()
    if jf:
        slim = [{k: {kk: vv for kk, vv in v.items() if kk != "by"} for k, v in s.items()} for s in sessions]
        with open(jf, "w") as fh:
            json.dump({"reading": r, "sessions": slim}, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
