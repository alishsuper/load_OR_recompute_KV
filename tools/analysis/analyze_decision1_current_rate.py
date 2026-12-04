#!/usr/bin/env python3
"""T239 -- decision 1 priced at the drive's current rate: does the rule stop sticking in "recompute" after the other job's writes?

    tools/analysis/analyze_decision1_current_rate.py lm_t8 lm_u8            # the checks, the three bars, the verdict
    tools/analysis/analyze_decision1_current_rate.py --resume <arm> [...]   # "decisions until loading resumes" for any banked rule arm

REGISTERED 2026-11-10 (docs/notes/t239_rate_now_2026-11-10.md), before any arm ran.

  T238's runner and writer (Llama-3.1-8B TP=2, up to 16 offered, 1,000 requests, B = 4, CPU tier 4 GB per rank; the other job starting
  at completions 250 and 750, 800 MB/s to 320 GB each time) with six arms: n always-recompute; z decision 1 as it is; x decision 1 with
  RLKV_SCHED_RATE_NOW=1 and RLKV_SCHED_PROBE_BUDGET_MS=150 (the disk rate = bytes / seconds of all the worker's drive reads in the last
  20 s, the preloads' included; the probe reads as many chunks as fit 150 ms at that rate); j = x + the drive gate (arm d's env);
  k = x + E2 (arm f's env); r = x + the decision-2 throughput rule (RLKV_PREFETCH_RATE_RULE=1, read batches of 4). Sessions forward,
  then reverse.
  RESUME(arm) = the number of decisions on hits with chunks still on disk, from the first writer's stop to request 749, before the
  first three consecutive "load all" decisions (None: it never resumed). Before: Llama-3.1 old writer z 97 / 31, d 115 / 60, E2 never
  / 80; T238's r8 z 16, d 44, g 51; Qwen3-8B z 63 / 67, E2 19 / never.
  BAR A (the fix acts): RESUME <= 10 in x, j, k and r in both sessions CONFIRMS; x above 10 (or never) in either session REFUTES;
     else INCONCLUSIVE.
  BAR B (it costs nothing): x - z over the whole run, per request joined by id, <= +0.10 s in both sessions CONFIRMS; > +0.10 s in
     both REFUTES; else INCONCLUSIVE. Expected, not required: x ahead of z by 0.1-0.4 s.
  BAR C (the sessions agree): each of the six arms' whole-run gap between the sessions <= 0.30 s CONFIRMS; else INCONCLUSIVE
     (C cannot REFUTE the fix).
  VERDICT: CONFIRMS if A, B and C CONFIRM; REFUTES if A or B REFUTES; else INCONCLUSIVE.
  CHECKS before any bar: x j k r carry "SCHED CURRENT RATE ACTIVE" and z does not; r carries "PREFETCH RATE RULE ACTIVE" and no drive
  gate; j k carry the drive gate; every probe sent while the writer ran read one chunk on average <= 1.5; the writer as registered
  (T238's V2). An arm that fails a check is not read.
  Fails if the estimate is not what holds the rule in "recompute" on this setting (then x's RESUME stays where z's is), or if the
  growing probe costs more under the writer than the earlier loads return (then B).
"""
import argparse
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER, STATE = "v", "s16b4"
KINDS = ("n", "z", "x", "j", "k", "r")
NAMES = {"n": "always-recompute", "z": "decision 1", "x": "decision 1, current rate", "j": "x + drive gate", "k": "x + E2", "r": "x + throughput rule"}
FIXED = ("x", "j", "k", "r")
RESUME_BAR, COST_BAR, GAP_BAR = 10, 0.10, 0.30
BANNERS = {"n": ((), ("SCHED RULE ACTIVE",)),
           "z": (("SCHED RULE ACTIVE", "SCHED PROBE ACTIVE"), ("SCHED CURRENT RATE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE")),
           "x": (("SCHED RULE ACTIVE", "SCHED CURRENT RATE ACTIVE"), ("PREFETCH AT ARRIVAL ACTIVE",)),
           "j": (("SCHED CURRENT RATE ACTIVE", "PREFETCH DRIVE GATE ACTIVE"), ("PREFETCH DRIVE GATE v2 ACTIVE", "PREFETCH RATE RULE ACTIVE")),
           "k": (("SCHED CURRENT RATE ACTIVE", "PREFETCH DRIVE GATE v2 ACTIVE"), ("PREFETCH RATE RULE ACTIVE",)),
           "r": (("SCHED CURRENT RATE ACTIVE", "PREFETCH RATE RULE ACTIVE"), ("PREFETCH DRIVE GATE ACTIVE", "PREFETCH OUTCOME GATE ACTIVE"))}
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-.* hC=(\d+) hS=(\d+) .*? class=(\w+)")


def arm_name(prefix, k):
    return f"{prefix}{LETTER}{k}_{STATE}"


def decisions(serve_text):
    """[(request index, disk chunks of the hit, class)] in request order, from the rule's decision lines."""
    out = [(int(m.group(1)), int(m.group(3)), m.group(4)) for m in _DEC.finditer(serve_text)]
    return sorted(out)


def writer_stop(cotenant_text):
    """The request count at which the first writer stopped (its COTENANT OFF line); None if there is none."""
    m = re.search(r"COTENANT OFF at feed (\d+)", cotenant_text)
    return int(m.group(1)) if m else None


def resume(dec, stop, end=750, run=3):
    """RESUME: among the decisions on hits with disk chunks from request `stop` to `end`, the index of the first of `run` consecutive
    'all' decisions; None if loading never resumed; (None, 0) semantics kept simple: returns (count or None, decisions looked at)."""
    q = [c for i, hs, c in dec if stop <= i < end and hs > 0]
    for i in range(len(q) - run + 1):
        if all(c == "all" for c in q[i:i + run]):
            return i, len(q)
    return None, len(q)


def probe_chunks_per_probe(serve_text):
    """(probes, chunks) from the scheduler's running counters; chunks is None for an arm without the growing probe."""
    p = [int(x) for x in re.findall(r"\bsched_probe=(\d+)", serve_text)]
    c = [int(x) for x in re.findall(r"\bsched_probe_chunks=(\d+)", serve_text)]
    return (max(p) if p else 0), (max(c) if c else None)


def ttft_by_index(arm, root=REPO):
    try:
        res = json.load(open(os.path.join(root, "results", "prefetch_ceiling", f"{arm}.json")))["results"]
    except (FileNotFoundError, KeyError, ValueError):
        return None
    return {r["index"]: r["ttft"] for r in res if r.get("ttft") is not None and not r.get("error")}


def paired(a, b):
    """Mean of a - b over the requests both arms served (s); None with fewer than 30."""
    ids = [i for i in a if i in b]
    return statistics.mean(a[i] - b[i] for i in ids) if len(ids) >= 30 else None


def _text(path):
    try:
        return open(path, errors="ignore").read()
    except FileNotFoundError:
        return None


def session(prefix, root=REPO):
    import analyze_fixed_writer_pilot as TP
    out = {}
    for k in KINDS:
        arm = arm_name(prefix, k)
        by = ttft_by_index(arm, root)
        if by is None:
            continue
        serve = _text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
        cot = _text(os.path.join(root, "logs", f"cotenant_{arm}.log")) or ""
        w = TP.writer_check(os.path.join(root, "logs", f"cotenant_{arm}.log"))
        bad = [] if w["ok"] else [f"the writer: {w['why']}"]
        want, never = BANNERS[k]
        bad += [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
        stop = writer_stop(cot)
        res = (None, 0) if (k == "n" or stop is None) else resume(decisions(serve), stop)
        probes, chunks = probe_chunks_per_probe(serve)
        out[k] = {"arm": arm, "by": by, "whole": statistics.mean(by.values()), "resume": res[0], "looked": res[1], "stop": stop,
                  "probes": probes, "probe_chunks": chunks, "bad": bad}
    return out


def bar_a(resumes):
    """resumes: {kind: [per session RESUME or None]} for the fixed arms."""
    ok = lambda v: v is not None and v <= RESUME_BAR  # noqa: E731
    if any(not ok(v) for v in resumes.get("x", [])):
        return "REFUTES"
    if all(k in resumes and len(resumes[k]) == 2 and all(ok(v) for v in resumes[k]) for k in FIXED):
        return "CONFIRMS"
    return "INCONCLUSIVE"


def bar_b(costs):
    """costs: [x - z per session, s]."""
    if len(costs) == 2 and all(c is not None and c <= COST_BAR for c in costs):
        return "CONFIRMS"
    if len(costs) == 2 and all(c is not None and c > COST_BAR for c in costs):
        return "REFUTES"
    return "INCONCLUSIVE"


def bar_c(gaps):
    return "CONFIRMS" if all(k in gaps for k in KINDS) and all(gaps[k] <= GAP_BAR for k in KINDS) else "INCONCLUSIVE"


def verdict(a, b, c):
    if "REFUTES" in (a, b):
        return "REFUTES"
    return "CONFIRMS" if a == b == c == "CONFIRMS" else "INCONCLUSIVE"


def reading(prefixes, root=REPO):
    S = [session(p, root) for p in prefixes]
    bad = [f"{s[k]['arm']}: {'; '.join(s[k]['bad'])}" for s in S for k in s if s[k]["bad"]]
    r = {"prefixes": list(prefixes), "sessions": S, "bad": bad}
    if len(S) == 2 and all(len(s) == len(KINDS) for s in S) and not bad:
        resumes = {k: [s[k]["resume"] for s in S] for k in FIXED + ("z",)}
        costs = [paired(s["x"]["by"], s["z"]["by"]) for s in S]
        gaps = {k: abs(S[0][k]["whole"] - S[1][k]["whole"]) for k in KINDS}
        r.update(resumes=resumes, costs=costs, gaps=gaps, bar_a=bar_a(resumes), bar_b=bar_b(costs), bar_c=bar_c(gaps))
        r["verdict"] = verdict(r["bar_a"], r["bar_b"], r["bar_c"])
    return r


def report(prefixes, root=REPO, out=print):
    out("T239 -- decision 1 at the drive's current rate. REGISTERED " + REGISTRATION.split("\n")[0])
    for line in REGISTRATION.split("\n")[1:]:
        out("  " + line.strip())
    r = reading(prefixes, root)
    out("")
    out("  arm                          " + "".join(f"{p:>22}" for p in prefixes))
    for k in KINDS:
        cells = []
        for s in r["sessions"]:
            if k not in s:
                cells.append(f"{'--':>22}"); continue
            x = s[k]
            res = "" if k == "n" else (f" resume {x['resume'] if x['resume'] is not None else 'never'}/{x['looked']}")
            cells.append(f"{x['whole']:8.2f} s{res:>12}")
        out(f"  {k} {NAMES[k]:26}" + "".join(cells))
    for p, s in zip(prefixes, r["sessions"]):
        for k in s:
            if s[k]["probe_chunks"] is not None:
                out(f"  {s[k]['arm']}: {s[k]['probes']} probe(s), {s[k]['probe_chunks']} chunk(s) read by them")
    if r["bad"]:
        out("NOT READ -- an arm did not run as registered:"); [out("  " + b) for b in r["bad"]]
    if "verdict" not in r:
        out("no verdict: the bars need both sessions, all six arms banked and every arm valid"); return r
    f = lambda v: "never" if v is None else str(v)  # noqa: E731
    out("")
    out(f"BAR A (loading resumes within {RESUME_BAR} decisions of the writer's stop): " + "; ".join(f"{k} {f(v[0])} / {f(v[1])}" for k, v in r["resumes"].items()) + f" -> {r['bar_a']}")
    out(f"BAR B (x - z, whole run, per request): {r['costs'][0]:+.2f} / {r['costs'][1]:+.2f} s (at most +{COST_BAR:.2f}) -> {r['bar_b']}")
    out(f"BAR C (each arm's gap between the sessions <= {GAP_BAR:.2f} s): " + ", ".join(f"{k} {g:.2f}" for k, g in r["gaps"].items()) + f" -> {r['bar_c']}")
    out(f"VERDICT: {r['verdict']}")
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("prefixes", nargs="*", default=["lm_t8", "lm_u8"]); ap.add_argument("--resume", action="store_true")
    a = ap.parse_args(argv)
    if a.resume:
        for arm in a.prefixes:
            serve = _text(os.path.join(REPO, "logs", f"serve_lmcache_{arm}.log")) or ""
            stop = writer_stop(_text(os.path.join(REPO, "logs", f"cotenant_{arm}.log")) or "")
            n, looked = resume(decisions(serve), stop if stop is not None else 500)
            print(f"{arm}: writer off at {stop}; loading resumes after {'never' if n is None else n} of {looked} disk-hit decisions")
        return 0
    report(a.prefixes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
