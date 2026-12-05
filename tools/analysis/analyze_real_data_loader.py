#!/usr/bin/env python3
"""T278 (registered 12-05 in docs/notes/real_data_loader_2026-12-05.md, before any arm): A REAL DATA LOADER AS THE CPU CO-TENANT,
Llama-3.1-8B. Slide 56's comparison with one change of co-tenant: the busy phases run tools/cotenants/data_loader_cotenant.py (44
processes tokenizing text with Llama-3.1's tokenizer) instead of the memory-copy job; the schedule is q,c,q,c,q,c,q,c,q,c (ten phases of
200 completions: quiet / the data loader; no SSD-busy phase). Four arms: s (the full system), e (the offline estimate), a (always
load), n (always recompute). Two sessions (lm_dl1 forward, lm_dl2 reverse); a third only on a technical trigger.

The bars, POOLED over the sessions (TTFT per request joined by index within a session; the 25-request block bootstrap SE over all the
sessions' blocks), for the WHOLE run, the QUIET phases and the DATA-LOADER phases, each against the best of n, a, e there (by pooled mean):
  LEADS    if s - best < -2 SE
  FOLLOWS  if |s - best| <= 2 SE
  BEHIND   if s - best > +2 SE
  NOT READ: an arm failed a check (its banners, its switches, the other job against the schedule, the CPU >= 85 % busy while the
            data loader ran). RUNNING: a session or an arm is missing.
Described beside, no bar: per condition the pooled means; the same pairs over the settled requests (not the first 25 after a change);
slide 56's synthetic CPU-busy cells for Llama-3.1-8B (s from lm_dx1 / lm_dx2, n a e from lm_dw1 / lm_dw2), the data loader's token rate.

    tools/analysis/analyze_real_data_loader.py [--json FILE]          the registered sessions
    tools/analysis/analyze_real_data_loader.py --session PREFIX       one session (the runner's end line)
"""
import json
import os
import random
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_changing_load_pilot as R  # noqa: E402

A, REPO = R.A, R.REPO
SCHEDULE = tuple("qcqcqcqcqc")
SESSIONS = ("lm_dl1", "lm_dl2", "lm_dl3")
KINDS = ("s", "e", "a", "n")
BASE = ("n", "a", "e")
COND = {"q": "quiet", "c": "data loader"}
SLIDE56 = {"s": ("lm_dx1", "lm_dx2"), "n": ("lm_dw1", "lm_dw2"), "a": ("lm_dw1", "lm_dw2"), "e": ("lm_dw1", "lm_dw2")}
SETTLED = lambda i: i < R.PH or i % R.PH >= 25  # noqa: E731


def cond(i):
    return R.cond_of(i, SCHEDULE)


def one_session(prefix, root=REPO, schedule=SCHEDULE):
    keep = A.LETTER
    A.LETTER = "v"
    try:
        s = R.session(prefix, root, schedule=schedule)
        return {k: v for k, v in s.items() if k in KINDS}
    finally:
        A.LETTER = keep


def pooled_pair(sessions, a, b, sel=lambda i: True, blk=25, n=400, seed=278):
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


def verdict(d):
    if d is None:
        return "NOT READ"
    return "LEADS" if d[0] < -2 * d[1] else ("BEHIND" if d[0] > 2 * d[1] else "FOLLOWS")


def mean_of(sessions, k, sel):
    v = [t for s in sessions if k in s for i, t in s[k]["by"].items() if sel(i)]
    return statistics.mean(v) if v else None


def token_rate(sessions, root=REPO):
    """The data loader's median tokens a second while it ran (its CPUJOB lines in the arms' driver logs)."""
    v = []
    for s in sessions:
        for x in s.values():
            cot = A._text(os.path.join(root, "logs", f"cotenant_{x['arm']}.log")) or ""
            v += [int(m) for m in re.findall(r"^CPUJOB t=\d+ workers=\d+ gb_s=[0-9.]+ tok_s=(\d+)", cot, re.M) if int(m) > 0]
    return statistics.median(v) if v else None


def slide56_cpu_busy(root=REPO):
    """Slide 56's Llama-3.1-8B means in its CPU-busy phases (the synthetic memory-copy job), per arm, pooled over its two sessions."""
    out = {}
    keep = A.LETTER
    A.LETTER = "v"
    try:
        for k, prefixes in SLIDE56.items():
            v = []
            for p in prefixes:
                by = A.ttft_by_index(A.arm_name(p, k), root)
                if by:
                    v += [t for i, t in by.items() if R.cond_of(i) == "c"]
            out[k] = statistics.mean(v) if v else None
    finally:
        A.LETTER = keep
    return out


def reading(root=REPO, prefixes=None):
    prefixes = list(prefixes or SESSIONS)
    sessions = [one_session(p, root) for p in prefixes]
    if len(sessions) == 3 and not sessions[2] and all(sessions[:2]):   # the third runs only on a technical trigger
        sessions, prefixes = sessions[:2], prefixes[:2]
    r = {"sessions": prefixes, "have": [sorted(s) for s in sessions], "schedule": "".join(SCHEDULE),
         "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for s in sessions for v in s.values() if v["bad"]],
         "means": {}, "pairs": {}, "best": {}, "verdict": {"whole": "RUNNING", "q": "RUNNING", "c": "RUNNING"},
         "token_rate": token_rate(sessions, root), "slide56_cpu_busy": slide56_cpu_busy(root)}
    sel = {"whole": lambda i: True, "q": lambda i: cond(i) == "q", "c": lambda i: cond(i) == "c"}
    for k in KINDS:
        r["means"][k] = {w: mean_of(sessions, k, f) for w, f in sel.items()}
    for b in BASE:
        r["pairs"]["s" + b] = {w: pooled_pair(sessions, "s", b, f) for w, f in sel.items()}
        r["pairs"]["s" + b].update({w + "_settled": pooled_pair(sessions, "s", b, lambda i, f=f: f(i) and SETTLED(i)) for w, f in sel.items()})
    if len(sessions) < 2 or not all(all(k in s for k in KINDS) for s in sessions):
        return r
    if r["not_read"]:
        r["verdict"] = {w: "NOT READ" for w in sel}
        return r
    for w in sel:
        have = {b: r["means"][b][w] for b in BASE if r["means"][b][w] is not None}
        best = min(have, key=have.get); r["best"][w] = best
        r["verdict"][w] = verdict(r["pairs"]["s" + best][w])
    return r


def report(root=REPO, out=print, prefixes=None):
    r = reading(root, prefixes)
    f = lambda v: "--" if v is None else f"{v:.2f}"  # noqa: E731
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out("T278 a real data loader as the CPU co-tenant, Llama-3.1-8B (registered 12-05; TTFT per request, s; ten phases of 200: "
        + " ".join(SCHEDULE) + "; q quiet, c the data loader)")
    out(f"  sessions {' '.join(r['sessions'])}; arms a session: {r['have']}")
    for k in KINDS:
        m = r["means"][k]
        out(f"    {k}: whole {f(m['whole'])} | quiet {f(m['q'])}  data loader {f(m['c'])}")
    for b in BASE:
        p = r["pairs"]["s" + b]
        out(f"    s - {b}: whole {pm(p['whole'])} | quiet {pm(p['q'])}  data loader {pm(p['c'])} | settled {pm(p['whole_settled'])}")
    s56 = r["slide56_cpu_busy"]
    out("  described: slide 56's synthetic CPU-busy phases (Llama-3.1-8B): " + "  ".join(f"{k} {f(s56[k])}" for k in KINDS)
        + f"; the data loader's median rate {r['token_rate'] or '--'} tokens/s")
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    for w, name in (("whole", "THE WHOLE RUN"), ("q", "THE QUIET PHASES"), ("c", "THE DATA-LOADER PHASES")):
        b = r["best"].get(w)
        out(f"  {name}: the full system {r['verdict'][w]}" + (f" (the best baseline there: {b})" if b else ""))
    return r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    pre = [argv[argv.index("--session") + 1]] if "--session" in argv else None
    r = report(prefixes=pre)
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump(r, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
