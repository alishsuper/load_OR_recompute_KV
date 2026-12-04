#!/usr/bin/env python3
"""T245 -- the estimate in the heavy-writer setting, an add-on: does decision 1 beat the third baseline where T241 / T244 ran?

    tools/analysis/analyze_offline_estimate_heavy_writer.py                 # both sessions (Llama-3.1-8B c3, Qwen3-8B d3)

REGISTERED 2026-11-12 (docs/notes/t245_estimate_addon_2026-11-12.md), before any arm ran. The user: "ok, build the estimate add-on
for tonight".

  T241's / T244's setting and writer (not paced, 430 GB a start at completions 250 and 750, never cut). One session a model, three
  arms: n always-recompute; e the estimate (T220's env: the rule's cut from constants, no probe, no queue term); x decision 1 at the
  current rate. The estimate's constants are REFITTED in this setting by the registered rule (T225's: the medians of p and R_S over
  the quiet part of a decision-1 arm): the first 250 requests of arm x of each model's first session -- Llama-3.1-8B (i5) p 243 us,
  R_S 2,198 MB/s; Qwen3-8B (a3) p 267 us, R_S 1,376 MB/s. (The earlier sessions' constants were fitted under the earlier writer:
  250 / 2,355 and 286 / 291; with 291 MB/s the estimate recomputed every hit on Qwen3-8B.)
  Differences per request joined by id, s, +- the 25-request block standard error.
  THE BARS, per model (one session each; T241's noise on a baseline comparison is 0.6 s a session, the expected gap 3-7 s):
  E1 decision 1 beats the estimate: x - e more than two standard errors below zero.
  E2 the session is the setting: x - n within 1.0 s of the model's earlier sessions (Llama-3.1-8B -2.91, Qwen3-8B -2.88 s).
  THE OUTCOME, per model: BEATS THE ESTIMATE if E1 and E2 hold; TIES THE ESTIMATE if x - e is within two standard errors of zero;
     BEHIND THE ESTIMATE if x - e is more than two standard errors above zero; NOT THE SETTING if E2 fails (x - e is reported, not
     read); RUNNING while an arm is missing.
  REPORTED: what the estimate did (the share of hits it loaded, by quiet and writer phases) and e - n.
  CHECKS before any bar: n no rule and min_retrieve_tokens 8192; x the rule + the current rate, no preload; e "SCHED RULE ACTIVE" +
  "SCHED OFFLINE ESTIMATE ACTIVE", no current rate, no probe, no preload, and every decision priced from the constants; the writer
  two starts of 430 GB +-2 %, no overlap. An arm that fails a check is not read.
"""
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_heavy_writer_llama31 as TH  # noqa: E402

REPO = TH.REPO
SESSIONS = (("Llama-3.1-8B", "lm_c3", "v", -2.91), ("Qwen3-8B", "lm_d3", "w", -2.88))     # model, prefix, arm letter, x - n of the earlier sessions
KINDS = ("n", "e", "x")
OFFC = {"v": (243, 2198), "w": (267, 1376)}
E2_S = 1.0
BANNERS = {"n": TH.BANNERS["n"], "x": TH.BANNERS["x"],
           "e": (("SCHED RULE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE"), ("SCHED CURRENT RATE ACTIVE", "SCHED PROBE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"))}
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) .*?class=(\w+)")


def session(prefix, letter, root=REPO):
    out = {}
    keep = TH.A.LETTER
    TH.A.LETTER = letter
    try:
        for k in KINDS:
            arm = TH.A.arm_name(prefix, k)
            by = TH.A.ttft_by_index(arm, root)
            if by is None:
                continue
            serve = TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
            w = TH.writer(os.path.join(root, "logs", f"cotenant_{arm}.log"))
            bad = [] if w["ok"] else [f"the writer: {w['why']}"]
            want, never = BANNERS[k]
            bad += [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
            if k == "n":
                mr = sorted({int(x) for x in re.findall(r"'min_retrieve_tokens': (\d+)", serve)})
                if mr != [8192]:
                    bad.append(f"min_retrieve_tokens {mr}, registered 8192")
            dec = [(int(i), c) for i, h, c in _DEC.findall(serve) if int(h) > 0]
            if k == "e":
                n_dec, n_off = TH.counter(serve, "sched_decisions"), TH.counter(serve, "sched_offline_decisions")
                if not n_dec or n_dec != n_off:
                    bad.append(f"{n_off} of {n_dec} decisions priced from the constants")
                p, rs = OFFC[letter]
                if f"p_us={p}" not in serve:
                    bad.append(f"no decision line carries the registered p {p} us")
            share = {nm: (sum(1 for i, c in dec if sel(i) and c != "recompute") / max(1, sum(1 for i, c in dec if sel(i))))
                     for nm, sel in (("quiet", lambda i: not TH.writer_phase(i)), ("writer", TH.writer_phase))}
            out[k] = {"arm": arm, "by": by, "whole": statistics.mean(by.values()), "bad": bad, "writer": w, "loaded": share, "decisions": len(dec)}
    finally:
        TH.A.LETTER = keep
    return out


def reading(s, earlier_xn):
    ok = lambda k: k in s and not s[k]["bad"]  # noqa: E731
    d = {a + b: (TH.paired(s[a]["by"], s[b]["by"]) if ok(a) and ok(b) else None) for a, b in (("x", "e"), ("x", "n"), ("e", "n"))}
    if d["xe"] is None or d["xn"] is None:
        return {"diffs": d, "E1": None, "E2": None, "outcome": "RUNNING"}
    e1 = d["xe"][0] < -2 * d["xe"][1]
    e2 = abs(d["xn"][0] - earlier_xn) <= E2_S
    if not e2:
        out = "NOT THE SETTING"
    elif e1:
        out = "BEATS THE ESTIMATE"
    elif d["xe"][0] > 2 * d["xe"][1]:
        out = "BEHIND THE ESTIMATE"
    else:
        out = "TIES THE ESTIMATE"
    return {"diffs": d, "E1": "HOLDS" if e1 else "FAILS", "E2": "HOLDS" if e2 else "FAILS", "outcome": out}


def report(root=REPO, out=print):
    res = {}
    out("T245: the estimate in the heavy-writer setting (registered 11-12; whole-run TTFT per request, s)")
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    for model, prefix, letter, xn in SESSIONS:
        s = session(prefix, letter, root); r = reading(s, xn); res[model] = (s, r)
        out(f"  {model} ({prefix}): " + "  ".join(f"{k} {s[k]['whole']:.2f}" + (" (NOT READ: " + "; ".join(s[k]["bad"]) + ")" if s[k]["bad"] else "") for k in KINDS if k in s))
        if "e" in s:
            out(f"    the estimate loaded {100 * s['e']['loaded']['quiet']:.0f} % of the hits in the quiet phases, {100 * s['e']['loaded']['writer']:.0f} % in the writer phases"
                + (f"; decision 1: {100 * s['x']['loaded']['quiet']:.0f} % / {100 * s['x']['loaded']['writer']:.0f} %" if "x" in s else ""))
        out(f"    x - e {pm(r['diffs']['xe'])}   x - n {pm(r['diffs']['xn'])} (earlier sessions {xn:+.2f})   e - n {pm(r['diffs']['en'])}")
        out(f"    E1: {r['E1'] or 'not readable yet'}   E2: {r['E2'] or 'not readable yet'}   OUTCOME: {r['outcome']}")
    return res


if __name__ == "__main__":
    report()
