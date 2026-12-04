#!/usr/bin/env python3
"""T238 -- the fixed-writer pilot on Llama-3.1-8B: do two sessions agree when every arm faces the same writes?

    tools/analysis/analyze_fixed_writer_pilot.py lm_r8 lm_s8              # the validity checks, the two bars, the verdict
    tools/analysis/analyze_fixed_writer_pilot.py lm_r8                    # one session so far: its numbers, no verdict
    tools/analysis/analyze_fixed_writer_pilot.py --json <path> lm_r8 lm_s8

REGISTERED 2026-11-10, before any arm ran (docs/notes/t238_fixed_writer_2026-11-10.md).

  T235's runner (E2L's six arms n z p g d f; Llama-3.1-8B TP=2, up to 16 offered, 1,000 requests, B = 4, CPU tier 4 GB per rank) with
  ONE change: the other job starts at completions 250 and 750 as before, but writes PACED at 800 MB/s and stops at 320 GB (400 s) --
  never at the OFF mark (tools/cotenants/cotenant_phases.sh fixed mode) -- so every arm gets the same 640 GB. Sessions r8 (forward), s8 (reverse).
  Whole-run mean TTFT per arm = the mean over its 1,000 requests (the session deep dive's measure); gap = |r8 - s8|.
  V1 (the new kernel 7.0.0-42 / driver 595.99.02): each arm's Q1 (requests 0-249, before the writer -- the same in both designs) within
     0.30 s of its past Llama-3.1 mean in at least one session; an arm that misses in BOTH: the substrate moved -- report it, and do not
     compare old and new numbers.
  V2 (the writer did what is registered): in every arm, two starts, each to 320 GB +-2 % in at most 421 s (>= 760 MB/s, 95 % of the
     pace), no OVERLAP. An arm that fails V2 is not read. (11-10 12:15, after two arms, the user's "option 1": the driver now lets the
     writer reach its cap when the arm ends first -- r8's decision-1 arm ended 2 s early, 318.7 GB, inside the +-2 %.)
  BAR 1 (each arm agrees with itself): CONFIRMS if all six gaps <= 0.30 s; REFUTES if z, g or p is no better than its smaller past gap
     (z >= 0.48, g >= 0.49, p >= 1.36 s); else INCONCLUSIVE. Under the old design z, g and p were above 0.48 s in all six observations.
  BAR 2 (decision 2's lead over decision 1 agrees, slide P.6): the drive gate's margin over decision 1 (d - z, whole run) differs between
     the sessions by <= 0.56 s (half the 1.12 s it spanned over the four old sessions) CONFIRMS; >= 1.12 s REFUTES; else INCONCLUSIVE.
     Stated before the run: the old design's own PAIRS were already 0.28 and 0.51 s apart, so bar 2 alone cannot tell the designs apart;
     bar 1 does. Bar 2 guards against decision 2's lead turning less stable.
  VERDICT: CONFIRMS if both bars CONFIRM; REFUTES if either REFUTES; else INCONCLUSIVE.
  Reported, not a bar: the after-writer window (completions after writer 1 stopped, up to request 749) gap of z, d, f against half
  their past Q2 gap (1.02 / 0.59 / 0.98 s); the leading arm of each session; the writer's achieved rate per start.
  Expectation, stated before the run: bar 1 CONFIRMS for z and g, p the hardest (its old gaps 1.36 / 4.26 s came from 30-50 GB pushed
  into the writer by an amount that varied); fails if the drive's own recovery after equal writes still differs by session (finding 4:
  temperature and position also deepen it) -- then the remedy is mitigation 3 (randomized order, 3 sessions, drive covariates).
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
KINDS = ("n", "z", "p", "g", "d", "f")
NAMES = {"n": "always-recompute", "z": "decision 1", "p": "+ plain preload", "g": "+ the gate", "d": "+ the drive gate", "f": "+ E2"}
# the past, from the session deep dive's dataset (~/rlkv_ops/sessiondive/dataset.json, 11-09): Llama-3.1 sessions g6 h6 (T231) q7 q8 (T235)
PAST_Q1 = {"n": 18.36, "z": 14.51, "p": 14.03, "g": 14.19, "d": 14.20, "f": 14.20}             # s, mean of each arm's Q1 over its sessions
PAST_GAPS = {"n": (0.02, 0.10), "z": (0.48, 0.76), "p": (1.36, 4.26), "g": (1.97, 0.49), "d": (0.18, 0.25), "f": (0.11,)}   # |s1 - s2| whole run
PAST_Q2_GAPS = {"z": (2.04, 2.80), "d": (1.17, 1.64), "f": (1.95,)}
PAST_MARGIN = {"g6": -1.31, "h6": -1.03, "q7": -0.70, "q8": -0.19}                              # d - z, whole run, s
V1_TOL = 0.30
BAR1 = 0.30
BAR1_REFUTE = {k: min(PAST_GAPS[k]) for k in "zgp"}                                             # z 0.48, g 0.49, p 1.36
BAR2 = round((max(PAST_MARGIN.values()) - min(PAST_MARGIN.values())) / 2, 2)                    # 0.56
BAR2_REFUTE = round(max(PAST_MARGIN.values()) - min(PAST_MARGIN.values()), 2)                   # 1.12
CAP_GB, RATE_MBPS = 320, 800
V2_MAX_S = int(CAP_GB * 1e3 / (0.95 * RATE_MBPS))                                                # 421 (320 GB at 760 MB/s = 421.05 s)


def arm_name(prefix, k):
    return f"{prefix}{LETTER}{k}_{STATE}"


def ttft_by_index(arm, root=REPO):
    """{request index: ttft s} for the arm's successful requests; None if the arm is not banked."""
    try:
        res = json.load(open(os.path.join(root, "results", "prefetch_ceiling", f"{arm}.json")))["results"]
    except (FileNotFoundError, KeyError, ValueError):
        return None
    return {r["index"]: r["ttft"] for r in res if r.get("ttft") is not None and not r.get("error")}


def mean_in(by, lo, hi):
    xs = [by[i] for i in range(lo, hi) if i in by]
    return statistics.mean(xs) if xs else None


def writer_check(cotenant_log):
    """V2 from the co-tenant driver's log: {'starts', 'gb': [..], 'secs': [..], 'mbps': [..], 'overlap', 'stop_feed': [..], 'ok', 'why'}."""
    try:
        text = open(cotenant_log, errors="ignore").read()
    except FileNotFoundError:
        return {"ok": False, "why": "no co-tenant log", "starts": 0, "gb": [], "secs": [], "mbps": [], "stop_feed": [], "overlap": False}
    starts = len(re.findall(r"^\d\d:\d\d:\d\d COTENANT ON", text, re.M))
    gb = [int(b) / 1e9 for b in re.findall(r"^DONE (\d+)", text, re.M)]
    # each writer's seconds from its ON line to the next line that ends it: its own stop, or the driver's end (decision 1's arm in r8
    # reached its last request 2 s before the writer's cap, and the runner ended the driver; since 11-10 12:15 the driver waits)
    secs, cur = [], None
    for ln in text.splitlines():
        m = re.match(r"(\d\d):(\d\d):(\d\d) (COTENANT ON|WRITER STOPPED BY ITSELF|DRIVER END)", ln)
        if not m:
            continue
        t = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        if m.group(4) == "COTENANT ON":
            cur = t
        elif cur is not None:
            secs.append((t - cur) % 86400); cur = None
    stop_feed = [int(f) for f in re.findall(r"WRITER STOPPED BY ITSELF at feed (\d+)", text)]
    mbps = [g * 1e3 / s for g, s in zip(gb, secs) if s > 0]
    overlap = "OVERLAP" in text
    why = []
    if starts != 2:
        why.append(f"{starts} writer starts (want 2)")
    if len(gb) != 2 or any(abs(g - CAP_GB) > 0.02 * CAP_GB for g in gb):
        why.append(f"bytes per start {[round(g, 1) for g in gb]} GB (want 2 x {CAP_GB} +-2 %)")
    if len(secs) != 2 or any(s > V2_MAX_S for s in secs):
        why.append(f"seconds per start {secs} (want 2, each <= {V2_MAX_S})")
    if overlap:
        why.append("writer 2 had to wait for writer 1 (OVERLAP)")
    return {"ok": not why, "why": "; ".join(why), "starts": starts, "gb": gb, "secs": secs, "mbps": mbps, "stop_feed": stop_feed, "overlap": overlap}


def _validity(prefix, k, root):
    """T235's per-arm checks (banners, the 4 GB tier); [] when the arm ran as its name says."""
    try:
        import analyze_both_decisions_llama31 as T35
        a = T35._arm(prefix, k, None, root)
        return list(a.get("bad", [])) if a.get("summary") is not None else ["not banked"]
    except Exception as e:  # noqa: BLE001 -- a reader that cannot check must say so, not pass
        return [f"the validity check could not run: {e!r}"]


def session(prefix, root=REPO, validity=_validity):
    """{kind: {'whole', 'q1', 'after', 'writer', 'bad'}} for one session; kinds not banked are absent."""
    out = {}
    for k in KINDS:
        arm = arm_name(prefix, k)
        by = ttft_by_index(arm, root)
        if by is None:
            continue
        w = writer_check(os.path.join(root, "logs", f"cotenant_{arm}.log"))
        lo = w["stop_feed"][0] if w["stop_feed"] else 500
        out[k] = {"arm": arm, "whole": statistics.mean(by.values()), "q1": mean_in(by, 0, 250), "after": mean_in(by, lo, 750),
                  "writer": w, "bad": validity(prefix, k, root) + ([] if w["ok"] else [f"V2: {w['why']}"])}
    return out


def v1(sessions):
    """{kind: (ok, [q1 per session])}: ok when the arm's Q1 is within V1_TOL of its past mean in at least one session."""
    out = {}
    for k in KINDS:
        q = [s[k]["q1"] for s in sessions if k in s and s[k]["q1"] is not None]
        out[k] = (any(abs(x - PAST_Q1[k]) <= V1_TOL for x in q) if q else None, q)
    return out


def bar1(gaps):
    """gaps {kind: |r8 - s8| s} -> CONFIRMS / REFUTES / INCONCLUSIVE."""
    if any(gaps.get(k, 0) >= BAR1_REFUTE[k] for k in BAR1_REFUTE):
        return "REFUTES"
    if all(k in gaps for k in KINDS) and all(gaps[k] <= BAR1 for k in KINDS):
        return "CONFIRMS"
    return "INCONCLUSIVE"


def bar2(margin_gap):
    if margin_gap is None:
        return "INCONCLUSIVE"
    return "CONFIRMS" if margin_gap <= BAR2 else "REFUTES" if margin_gap >= BAR2_REFUTE else "INCONCLUSIVE"


def verdict(b1, b2):
    if "REFUTES" in (b1, b2):
        return "REFUTES"
    return "CONFIRMS" if b1 == b2 == "CONFIRMS" else "INCONCLUSIVE"


def reading(prefixes, root=REPO, validity=_validity):
    S = [session(p, root, validity) for p in prefixes]
    bad = [f"{s[k]['arm']}: {'; '.join(s[k]['bad'])}" for s in S for k in s if s[k]["bad"]]
    r = {"prefixes": list(prefixes), "sessions": S, "bad": bad, "v1": v1(S)}
    lead = []
    for s in S:
        have = {k: s[k]["whole"] for k in s}
        lead.append(min(have, key=have.get) if have else None)
    r["lead"] = lead
    if len(S) == 2 and all(len(s) == len(KINDS) for s in S) and not bad:
        a, b = S
        gaps = {k: abs(a[k]["whole"] - b[k]["whole"]) for k in KINDS}
        margins = [s["d"]["whole"] - s["z"]["whole"] for s in S]
        mg = abs(margins[0] - margins[1])
        after = {k: abs(a[k]["after"] - b[k]["after"]) for k in ("z", "d", "f") if a[k]["after"] is not None and b[k]["after"] is not None}
        r.update(gaps=gaps, margins=margins, margin_gap=mg, after_gaps=after, bar1=bar1(gaps), bar2=bar2(mg))
        r["verdict"] = verdict(r["bar1"], r["bar2"])
        r["substrate_moved"] = [k for k, (ok, _) in r["v1"].items() if ok is False]
    return r


def report(prefixes, root=REPO, out=print, validity=_validity):
    out("T238 -- the fixed-writer pilot. REGISTERED " + REGISTRATION.split("\n")[0])
    for line in REGISTRATION.split("\n")[1:]:
        out("  " + line.strip())
    r = reading(prefixes, root, validity)
    out("")
    hdr = "  arm                  " + "".join(f"{p:>16}" for p in prefixes) + "   gap   past gaps   bar 1"
    out("whole-run mean TTFT, s (the deep dive's measure)"); out(hdr)
    for k in KINDS:
        vals = [s[k]["whole"] if k in s else None for s in r["sessions"]]
        gap = r.get("gaps", {}).get(k)
        cells = "".join(f"{v:16.2f}" if v is not None else f"{'--':>16}" for v in vals)
        out(f"  {k} {NAMES[k]:18}{cells}  {'' if gap is None else f'{gap:5.2f}':>5}   {' / '.join(f'{x:.2f}' for x in PAST_GAPS[k]):>9}   "
            f"{'' if gap is None else ('<= 0.30' if gap <= BAR1 else ('NO BETTER' if k in BAR1_REFUTE and gap >= BAR1_REFUTE[k] else '> 0.30'))}")
    out("")
    out("V1 (the new kernel / driver): Q1 = requests 0-249, before the writer, against the past Llama-3.1 mean (tolerance 0.30 s)")
    for k in KINDS:
        ok, q = r["v1"][k]
        out(f"  {k}: past {PAST_Q1[k]:.2f}; now {' / '.join(f'{x:.2f}' for x in q) or '--'}  -> {'--' if ok is None else ('OK' if ok else 'MOVED in every session')}")
    out("V2 (the writer as registered: 2 starts, 320 GB +-2 % each, <= 421 s):")
    for p, s in zip(prefixes, r["sessions"]):
        for k in s:
            w = s[k]["writer"]
            out(f"  {s[k]['arm']}: {'OK ' if w['ok'] else 'FAIL'} GB {[round(g, 1) for g in w['gb']]} s {w['secs']} MB/s {[round(m) for m in w['mbps']]}"
                + ("" if w["ok"] else f" -- {w['why']}"))
    if r["bad"]:
        out("NOT READ -- an arm did not run as registered:"); [out("  " + b) for b in r["bad"]]
    out(f"leading arm per session: {', '.join(f'{p}: {k} ({NAMES[k]})' if k else f'{p}: --' for p, k in zip(prefixes, r['lead']))}")
    if "verdict" not in r:
        out("no verdict: the bars need both sessions, all six arms banked and every arm valid"); return r
    out("")
    out(f"BAR 1 (each arm agrees with itself, all six gaps <= {BAR1}): {r['bar1']}")
    out(f"BAR 2 (d - z margin: {r['margins'][0]:+.2f} / {r['margins'][1]:+.2f} s, gap {r['margin_gap']:.2f}; <= {BAR2} CONFIRMS, >= {BAR2_REFUTE} REFUTES): {r['bar2']}")
    out("reported: after-writer window gaps " + ", ".join(f"{k} {g:.2f} (half the past Q2 gap {min(PAST_Q2_GAPS[k]) / 2:.2f})" for k, g in r["after_gaps"].items()))
    if r["substrate_moved"]:
        out(f"V1: Q1 moved in both sessions for {', '.join(r['substrate_moved'])} -- the new kernel / driver moved the baseline; do not compare old and new numbers")
    out(f"VERDICT: {r['verdict']}")
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("prefixes", nargs="*", default=["lm_r8", "lm_s8"]); ap.add_argument("--json")
    a = ap.parse_args(argv)
    r = report(a.prefixes)
    if a.json:
        json.dump({k: v for k, v in r.items()}, open(a.json, "w"), indent=1, default=str)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
