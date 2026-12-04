#!/usr/bin/env python3
"""T240 -- the plain preload against the throughput rule, both on decision 1 at the drive's current rate.

    tools/analysis/analyze_plain_preload_vs_rate_rule.py lm_z8 lm_l8            # the checks, the three bars, the verdict

REGISTERED 2026-11-10 (docs/notes/t240_preload_vs_rule_2026-11-10.md), before any arm ran.

  T239's runner, setting and writer (Llama-3.1-8B TP=2, up to 16 offered, 1,000 requests, B = 4, CPU tier 4 GB per rank; the other job
  starting at completions 250 and 750, 800 MB/s to 320 GB each time) with four arms, all on decision 1 at the current rate (T239's x):
  x the control; q = x + the plain preload (arm p's env: at arrival, pinned share 0.5, no fit, no gate); r = x + the throughput rule as
  T239 ran it (pinned share 0.25, whole hits only); s = r with the plain preload's pinned share (0.25 -> 0.5), nothing else changed.
  Sessions forward, then reverse.
  Why: in T238 decision 1 + the plain preload led both sessions (14.09 / 14.17 s) and every gated version lost 0.2-0.8 s to it; the
  gated versions preloaded 49-78 GB against 145 GB and had 149-234 hits fully in memory at admission against ~350 -- part refused by
  their gates, part by their settings (1 GB pinned against 2 GB: "no room" 241-369 against ~190).
  BAR 1 (goal 1 on the fixed decision 1): q - x over the whole run, per request joined by id, <= -0.30 s in both sessions CONFIRMS;
     >= 0 in both REFUTES; else INCONCLUSIVE.
  BAR 2 (the rule with the same memory keeps up with the plain preload): s - q <= +0.30 s in both sessions CONFIRMS; > +0.30 s in
     both REFUTES; else INCONCLUSIVE.
  BAR 3 (the sessions agree): each of the four arms' whole-run gap between the sessions <= 0.30 s CONFIRMS; else INCONCLUSIVE.
  VERDICT: CONFIRMS if 1, 2 and 3 CONFIRM; REFUTES if 1 or 2 REFUTES; else INCONCLUSIVE.
  REPORTED, no bar: s - r (what the pinned share alone is worth to the rule); each arm's bytes preloaded, hits fully in memory at
     admission, refusals by reason; RESUME (T239's measure) in all four arms; the leading arm of each session.
  CHECKS before any bar: all four carry "SCHED CURRENT RATE ACTIVE"; x has no preload; q carries "PREFETCH AT ARRIVAL ACTIVE" and no
  lever, rule or gate; r and s carry "PREFETCH RATE RULE ACTIVE" and no wait-based gate; r pinned 1 GB and s 2 GB (pf_pinned_bytes);
  the writer as registered (T238's V2). An arm that fails a check is not read.
  Fails if the plain preload's lead in T238 came from sidestepping decision 1's sticking (then on the fixed decision 1 q's margin over
  x shrinks under 0.30 s), or if the rule's refusals, not its memory, are what cost it (then s stays behind q as r does).
"""
import argparse
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_decision1_current_rate as A  # noqa: E402

REPO = A.REPO
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
KINDS = ("x", "q", "r", "s")
NAMES = {"x": "decision 1, current rate", "q": "x + plain preload", "r": "x + the rule, 1 GB pinned", "s": "x + the rule, 2 GB pinned"}
WIN_BAR, KEEP_BAR, GAP_BAR = -0.30, 0.30, 0.30
GATES = ("PREFETCH DRIVE GATE ACTIVE", "PREFETCH OUTCOME GATE ACTIVE")
BANNERS = {"x": (("SCHED RULE ACTIVE", "SCHED CURRENT RATE ACTIVE"), ("PREFETCH AT ARRIVAL ACTIVE",)),
           "q": (("SCHED CURRENT RATE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"), ("PREFETCH LEVERS ACTIVE", "PREFETCH RATE RULE ACTIVE", "PREFETCH WHOLE HIT ACTIVE") + GATES),
           "r": (("SCHED CURRENT RATE ACTIVE", "PREFETCH RATE RULE ACTIVE"), GATES),
           "s": (("SCHED CURRENT RATE ACTIVE", "PREFETCH RATE RULE ACTIVE"), GATES)}
PINNED = {"r": 1 << 30, "s": 2 << 30}          # 4 GB CPU tier a rank: the pinned share 0.25 / 0.5
COUNTERS = ("pf_promote_bytes", "pf_admit_cpu_only", "pf_no_room", "pf_skip_partial", "pf_rr_started", "pf_rr_skip_pay", "pf_rr_skip_fit",
            "pf_rr_skip_headroom", "pf_rr_abandon", "pf_stale")


def counter(serve_text, name):
    """The largest value a counter reached in the serve log (the stats lines of every rank); None if it never appears."""
    v = [float(x) for x in re.findall(r"\b%s=([0-9.]+)" % re.escape(name), serve_text)]
    return max(v) if v else None


def session(prefix, root=REPO):
    import analyze_fixed_writer_pilot as TP
    out = {}
    for k in KINDS:
        arm = A.arm_name(prefix, k)
        by = A.ttft_by_index(arm, root)
        if by is None:
            continue
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
        cot = A._text(os.path.join(root, "logs", f"cotenant_{arm}.log")) or ""
        w = TP.writer_check(os.path.join(root, "logs", f"cotenant_{arm}.log"))
        bad = [] if w["ok"] else [f"the writer: {w['why']}"]
        want, never = BANNERS[k]
        bad += [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
        if k in PINNED and counter(serve, "pf_pinned_bytes") != PINNED[k]:
            bad.append(f"pinned {counter(serve, 'pf_pinned_bytes')} bytes, registered {PINNED[k]}")
        stop = A.writer_stop(cot)
        res = (None, 0) if stop is None else A.resume(A.decisions(serve), stop)
        out[k] = {"arm": arm, "by": by, "whole": statistics.mean(by.values()), "resume": res[0], "looked": res[1], "bad": bad,
                  "counters": {c: counter(serve, c) for c in COUNTERS}}
    return out


def bar_1(d):
    """d: [q - x per session, s]."""
    if len(d) == 2 and all(v is not None and v <= WIN_BAR for v in d):
        return "CONFIRMS"
    if len(d) == 2 and all(v is not None and v >= 0 for v in d):
        return "REFUTES"
    return "INCONCLUSIVE"


def bar_2(d):
    """d: [s - q per session, s]."""
    if len(d) == 2 and all(v is not None and v <= KEEP_BAR for v in d):
        return "CONFIRMS"
    if len(d) == 2 and all(v is not None and v > KEEP_BAR for v in d):
        return "REFUTES"
    return "INCONCLUSIVE"


def bar_3(gaps):
    return "CONFIRMS" if all(k in gaps for k in KINDS) and all(gaps[k] <= GAP_BAR for k in KINDS) else "INCONCLUSIVE"


def verdict(b1, b2, b3):
    if "REFUTES" in (b1, b2):
        return "REFUTES"
    return "CONFIRMS" if b1 == b2 == b3 == "CONFIRMS" else "INCONCLUSIVE"


def reading(prefixes, root=REPO):
    S = [session(p, root) for p in prefixes]
    bad = [f"{s[k]['arm']}: {'; '.join(s[k]['bad'])}" for s in S for k in s if s[k]["bad"]]
    r = {"prefixes": list(prefixes), "sessions": S, "bad": bad}
    if len(S) == 2 and all(len(s) == len(KINDS) for s in S) and not bad:
        win = [A.paired(s["q"]["by"], s["x"]["by"]) for s in S]
        keep = [A.paired(s["s"]["by"], s["q"]["by"]) for s in S]
        mem = [A.paired(s["s"]["by"], s["r"]["by"]) for s in S]
        gaps = {k: abs(S[0][k]["whole"] - S[1][k]["whole"]) for k in KINDS}
        r.update(win=win, keep=keep, mem=mem, gaps=gaps, bar_1=bar_1(win), bar_2=bar_2(keep), bar_3=bar_3(gaps))
        r["verdict"] = verdict(r["bar_1"], r["bar_2"], r["bar_3"])
    return r


def report(prefixes, root=REPO, out=print):
    out("T240 -- the plain preload against the throughput rule. REGISTERED " + REGISTRATION.split("\n")[0])
    for line in REGISTRATION.split("\n")[1:]:
        out("  " + line.strip())
    r = reading(prefixes, root)
    out("")
    out("  arm                            " + "".join(f"{p:>24}" for p in prefixes))
    for k in KINDS:
        cells = []
        for s in r["sessions"]:
            if k not in s:
                cells.append(f"{'--':>24}"); continue
            x = s[k]
            cells.append(f"{x['whole']:8.2f} s  resume {x['resume'] if x['resume'] is not None else 'never':>5}")
        out(f"  {k} {NAMES[k]:28}" + "".join(cells))
    for s in r["sessions"]:
        for k in s:
            c = s[k]["counters"]
            if c.get("pf_promote_bytes"):
                out(f"  {s[k]['arm']}: preloaded {c['pf_promote_bytes'] / 1e9:.0f} GB; fully in memory at admission {c['pf_admit_cpu_only'] or 0:.0f}; "
                    + ", ".join(f"{n[3:]} {v:.0f}" for n, v in c.items() if v and n not in ("pf_promote_bytes", "pf_admit_cpu_only")))
    lead = [min(s, key=lambda k: s[k]["whole"]) for s in r["sessions"] if s]
    if lead:
        out("leading arm per session: " + ", ".join(f"{p}: {k} ({NAMES[k]})" for p, k in zip(prefixes, lead)))
    if r["bad"]:
        out("NOT READ -- an arm did not run as registered:"); [out("  " + b) for b in r["bad"]]
    if "verdict" not in r:
        out("no verdict: the bars need both sessions, all four arms banked and every arm valid"); return r
    out("")
    out(f"BAR 1 (q - x, whole run, per request; at most {WIN_BAR:+.2f} s): {r['win'][0]:+.2f} / {r['win'][1]:+.2f} s -> {r['bar_1']}")
    out(f"BAR 2 (s - q; at most {KEEP_BAR:+.2f} s): {r['keep'][0]:+.2f} / {r['keep'][1]:+.2f} s -> {r['bar_2']}")
    out(f"BAR 3 (each arm's gap between the sessions <= {GAP_BAR:.2f} s): " + ", ".join(f"{k} {g:.2f}" for k, g in r["gaps"].items()) + f" -> {r['bar_3']}")
    out(f"reported: s - r (the pinned share alone) {r['mem'][0]:+.2f} / {r['mem'][1]:+.2f} s")
    out(f"VERDICT: {r['verdict']}")
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("prefixes", nargs="*", default=["lm_z8", "lm_l8"])
    report(ap.parse_args(argv).prefixes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
