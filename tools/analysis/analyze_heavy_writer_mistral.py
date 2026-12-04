#!/usr/bin/env python3
"""T246 -- the heavy writer with fixed work on Mistral-7B-v0.3: do both goals hold on a third model family with Llama-3's KV geometry?

    tools/analysis/analyze_heavy_writer_mistral.py                       # the three registered sessions (lm_f3 lm_k3 lm_m3)
    tools/analysis/analyze_heavy_writer_mistral.py lm_f3                 # the sessions named
    tools/analysis/analyze_heavy_writer_mistral.py --futility lm_f3      # after session one: exit 3 if the run should stop
    tools/analysis/analyze_heavy_writer_mistral.py --offc                # the estimate's constants from the pilot's decision-1 arm (lm_n3mx_s16b4)

REGISTERED 2026-11-12 (docs/notes/t246_heavy_writer_mistral_2026-11-12.md), before any arm ran; NOT RUN before the user's word (the
user, 11-12: "we should discuss tomorrow morning first").

  T241's / T244's setting and writer with ONE change, the model: Mistral-7B-Instruct-v0.3 (128 KB of KV a token, as Llama-3.1-8B), the
  workload hiloc4800MiL (hiloc4800L's request sequence cut by Mistral's tokenizer to the same token budget), arm letter m. SIX arms:
  n always-recompute; a always-load; e the estimate; x decision 1 at the current rate; q = x + the plain preload; j = x + the gated
  timing choice + the drive gate, 2 GB pinned. Three sessions: f3 forward, k3 reverse, m3 forward.
  THE PILOT first (one arm, decision 1, session n3): it must bank clean, its stored KV must be 128 KB a token +-10 %, and its
  recompute cost p must be within 200-300 us a token (Llama-3.1-8B: 243); the estimate's constants are fitted from its first 250
  requests by T225's rule (the medians of p and R_S).
  THE BARS are T244's (the noise is T241's), with the estimate added to goal 2:
  G2  x - n < 0, x - a < 0 and x - e < 0 in every session, each pooled difference more than two standard errors below zero.
  G1x j - x <= 0 in every session and the pooled difference more than two standard errors below zero.
  G1q j - q <= 0 in every session and the pooled difference more than two standard errors below zero.
  M1-M3 as T244's (the quiet-drive saving in engine time; the writer's seconds beside q >= 1.15 x beside j; n within 0.30 s).
  THE OUTCOME: RUNNING until three sessions are read; DECISION 1 DOES NOT CARRY if the pooled x - n is above zero; BOTH GOALS if G2,
  G1x and G1q hold; GOAL 2, AHEAD OF DECISION 1 ONLY if G2 and G1x hold and G1q does not; GOAL 2 ONLY if G2 holds and G1x does not;
  else INCONCLUSIVE. FUTILITY after session one: x - n more than two standard errors above zero.
  CHECKS before any bar: T244's (the pinned share read as reaching the 2 GB cap) + the estimate arm's (the rule + the offline-estimate
  banner, no current rate, no probe, no preload, every decision priced from the constants). An arm that fails a check is not read.
"""
import argparse
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_heavy_writer_llama31 as TH  # noqa: E402
import analyze_heavy_writer_qwen3 as TQ  # noqa: E402

REPO = TH.REPO
LETTER = "m"
SESSIONS = ("lm_f3", "lm_k3", "lm_m3")
PILOT = "lm_n3"
P_BAND = (200, 300)
EST = (("SCHED RULE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE"), ("SCHED CURRENT RATE ACTIVE", "SCHED PROBE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"))
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S* .*?p_us=(\d+) rC_mbps=\d+ rS_mbps=(\d+)")


def _with_letter(fn):
    keep = TQ.LETTER
    TQ.LETTER = LETTER
    try:
        return fn()
    finally:
        TQ.LETTER = keep


def session(prefix, root=REPO):
    """T244's session() on Mistral's arm names, plus the estimate arm (key "e") with its own checks."""
    s = _with_letter(lambda: TQ.session(prefix, root))
    arm = f"{prefix}{LETTER}e_s16b4"
    keep = TH.A.LETTER
    TH.A.LETTER = LETTER
    try:
        by = TH.A.ttft_by_index(arm, root)
    finally:
        TH.A.LETTER = keep
    if by is not None:
        serve = TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
        w = TH.writer(os.path.join(root, "logs", f"cotenant_{arm}.log"))
        bad = [] if w["ok"] else [f"the writer: {w['why']}"]
        bad += [f"{b} missing" for b in EST[0] if b not in serve] + [f"{b} present" for b in EST[1] if b in serve]
        n_dec, n_off = TH.counter(serve, "sched_decisions"), TH.counter(serve, "sched_offline_decisions")
        if not n_dec or n_dec != n_off:
            bad.append(f"{n_off} of {n_dec} decisions priced from the constants")
        s["e"] = {"arm": arm, "by": by, "whole": statistics.mean(by.values()), "bad": bad, "writer": w}
    return s


def offc(root=REPO):
    """The estimate's constants by T225's rule: the medians of p and R_S over the first 250 requests of the pilot's decision-1 arm."""
    path = os.path.join(root, "logs", f"serve_lmcache_{PILOT}{LETTER}x_s16b4.log")
    if not os.path.exists(path):
        return "NONE"
    ps, rs = [], []
    for line in open(path, errors="replace"):
        m = _DEC.search(line)
        if m and int(m.group(1)) < 250:
            ps.append(int(m.group(2)))
            if int(m.group(3)) > 0:
                rs.append(int(m.group(3)))
    if len(ps) < 30 or len(rs) < 10:
        return "NONE"
    return f"RLKV_SCHED_OFFLINE_P_US={statistics.median(ps):.0f} RLKV_SCHED_OFFLINE_RS_MBPS={statistics.median(rs):.0f}"


def reading(sessions, want=SESSIONS):
    r = TQ.reading({p: {k: v for k, v in s.items() if k != "e"} for p, s in sessions.items()}, want=tuple(want))
    per = {}
    for p, s in sessions.items():
        if "x" in s and "e" in s and not s["x"]["bad"] and not s["e"]["bad"]:
            v = TH.paired(s["x"]["by"], s["e"]["by"])
            if v is not None:
                per[p] = v
    pool = (statistics.mean(v[0] for v in per.values()), sum(v[1] ** 2 for v in per.values()) ** 0.5 / len(per)) if per else None
    r["diffs"]["xe"] = {"per": per, "pool": pool}
    full = r["full"] and all(p in per for p in want)
    r["full"] = full
    if not full:
        r["G2"] = r["G1x"] = r["G1q"] = None; r["outcome"] = "RUNNING"
        return r
    e_ok = all(per[p][0] < 0 for p in want) and pool[0] < -2 * pool[1]
    r["G2"] = "HOLDS" if r["G2"] == "HOLDS" and e_ok else "FAILS"
    if r["diffs"]["xn"]["pool"][0] > 0:
        r["outcome"] = "DECISION 1 DOES NOT CARRY"
    elif r["G2"] == r["G1x"] == r["G1q"] == "HOLDS":
        r["outcome"] = "BOTH GOALS"
    elif r["G2"] == r["G1x"] == "HOLDS":
        r["outcome"] = "GOAL 2, AHEAD OF DECISION 1 ONLY"
    elif r["G2"] == "HOLDS":
        r["outcome"] = "GOAL 2 ONLY"
    else:
        r["outcome"] = "INCONCLUSIVE"
    return r


def report(prefixes=SESSIONS, root=REPO, out=print):
    ss = {p: session(p, root) for p in prefixes}; ss = {p: s for p, s in ss.items() if s}
    r = reading(ss, want=tuple(prefixes))
    pm = lambda v: "     --     " if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out("T246: the heavy writer with fixed work on Mistral-7B-v0.3 (registered 11-12; whole-run TTFT per request, s)")
    for p, s in ss.items():
        out(f"  {p}: " + "  ".join(f"{k} {s[k]['whole']:.2f}" + (" (NOT READ: " + "; ".join(s[k]["bad"]) + ")" if s[k]["bad"] else "") for k in "naexqj" if k in s))
    out("  pair      " + "  ".join(f"{p:>13}" for p in prefixes) + "         pooled")
    for key in ("jq", "jx", "qx", "xn", "xa", "xe"):
        e = r["diffs"][key]
        out(f"  {key[0]} - {key[1]}     " + "  ".join(pm(e["per"].get(p)) for p in prefixes) + "   " + pm(e["pool"]))
    out("  the writer's seconds beside q / j: " + ", ".join(f"{p} {v.get('q', '--')} / {v.get('j', '--')}" for p, v in r["writer_secs"].items()))
    for name in ("G2", "G1x", "G1q", "M1", "M2", "M3"):
        out(f"{name}: {r[name] or 'not readable yet'}")
    out("OUTCOME: " + r["outcome"])
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("prefix", nargs="*"); ap.add_argument("--futility"); ap.add_argument("--offc", action="store_true")
    a = ap.parse_args(argv)
    if a.offc:
        print(offc()); return 0
    if a.futility:
        f = TQ.futile(session(a.futility))
        print(f"FUTILITY after {a.futility}: {'STOP -- decision 1 is behind always-recompute beyond the noise' if f else 'CONTINUE'}")
        return 3 if f else 0
    report(tuple(a.prefix) or SESSIONS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
