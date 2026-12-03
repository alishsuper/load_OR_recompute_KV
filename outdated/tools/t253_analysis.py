#!/usr/bin/env python3
"""T253 -- RV: the rate variant of decision 2 beside the heavy writer, Llama-3.1-8B: is the throughput rule (s) at least as good as the
drive gate (j) in the setting the three-model result was measured in?

    tools/t253_analysis.py                       # the three registered sessions (lm_f4 lm_u4 lm_v4)
    tools/t253_analysis.py lm_f4                 # the sessions named
    tools/t253_analysis.py --first-look lm_f4    # after session one: exit 3 if the run should stop and be reported to the user

REGISTERED 2026-11-15 (docs/notes/t253_rate_variant_2026-11-15.md), before any arm ran; HELD -- NOT RUN before the user's word (the
user, 11-15: "ok, write the registration and queue it held").

  T241's runner and setting EXACTLY (Llama-3.1-8B TP=2, hiloc4800T3L, up to 16 offered, 1,000 requests, B = 4, CPU tier 4 GB per
  rank; the other job writes 430 GB a start, not paced, at completions 250 and 750 -- fixed work) with ONE change: SEVEN arms --
  n always-recompute; a always-load; e the offline estimate (T245's constants: p 243 us, R_S 2,198 MB/s); x decision 1 at the
  current rate; q = x + the plain preload; j = x + the drive gate, 2 GB pinned; s = x + the throughput rule, 2 GB pinned (as T242
  ran it). No serving-path change. Three sessions: f4 forward, u4 reverse, v4 forward.
  Differences per request joined by id, s, +- the 25-request block standard error; a pooled difference weighs each session once.
  THE BARS (the noise is T241's / T244's / T246's in this setting and T242's for s):
  R1  s - x <= 0 in every session and the pooled difference more than two standard errors below zero.
  R2  s - q <= 0 in every session and the pooled difference more than two standard errors below zero.
  R3  s against j, the pooled s - j: LEADS if more than two standard errors below zero; LEVEL if within two standard errors of
      zero; BEHIND if more than two standard errors above zero.
  G2  as T246's: x - n < 0, x - a < 0 and x - e < 0 in every session, each pooled difference more than two standard errors below
      zero (reported beside the outcome, not part of it).
  M   the writer's seconds beside q, j and s, reported. The work is fixed, so a slower arm meets the writer longer: the setting's
      known property, not a bar.
  THE OUTCOME: RUNNING until s - x, s - q and s - j are read in three sessions (fewer sessions given: RUNNING);
     KEEP THE DRIVE GATE if R3 is BEHIND, or R1 fails;
     RATE VARIANT LEADS if R1 and R2 hold and R3 is LEADS;
     RATE VARIANT LEVEL if R1 and R2 hold and R3 is LEVEL (either variant can be decision 2; the steadier one is s, per T242);
     else INCONCLUSIVE.
  FIRST LOOK after session one (not a result): stop and report to the user if s - x is more than two standard errors ABOVE zero.
  CHECKS before any bar: T244's / T246's for n a e x q j (banners, min_retrieve_tokens, the pinned bytes read as reaching the 2 GB
  cap, the writer two starts of 430 GB +-2 % with no overlap, every decision of e priced from the constants) and T242's for s (the
  rule + the current rate + the throughput-rule banner, no drive gate, no outcome gate, pinned 2 GB) with the same writer check.
  An arm that fails a check is NOT READ.
  Expected by the author before the run: R1 about 85 %, R2 about 70 %; LEADS about 35 %, LEVEL about 50 %, BEHIND about 15 %.
"""
import argparse
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_heavy_writer_llama31 as TH  # noqa: E402
import t242_analysis as TC  # noqa: E402
import analyze_heavy_writer_mistral as TM  # noqa: E402

REPO = TH.REPO
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = "v"                                   # Llama-3.1-8B's arm letter (T231)
SESSIONS = ("lm_f4", "lm_u4", "lm_v4")
KINDS = ("n", "a", "e", "x", "q", "j", "s")
PAIRS = (("x", "n"), ("x", "a"), ("x", "e"), ("q", "x"), ("j", "x"), ("j", "q"), ("s", "x"), ("s", "q"), ("s", "j"))
OUTCOME_PAIRS, G2_PAIRS = ("sx", "sq", "sj"), ("xn", "xa", "xe")


def session(prefix, root=REPO):
    """T246's session() on Llama-3.1-8B's arm names (n a e x q j, with T244's and T246's checks), plus arm s with T242's checks (its
    banners and its pinned bytes) and T241's check of the fixed writer."""
    keep = TM.LETTER
    TM.LETTER = LETTER
    try:
        s = TM.session(prefix, root)
    finally:
        TM.LETTER = keep
    arm = f"{prefix}{LETTER}s_s16b4"
    by = TH.A.ttft_by_index(arm, root)
    if by is not None:
        serve = TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
        w = TH.writer(os.path.join(root, "logs", f"cotenant_{arm}.log"))
        bad = [] if w["ok"] else [f"the writer: {w['why']}"]
        want, never = TC.BANNERS["s"]
        bad += [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
        if TH.counter(serve, "pf_pinned_bytes") != TC.PINNED["s"]:
            bad.append(f"pinned {TH.counter(serve, 'pf_pinned_bytes')} bytes, registered {TC.PINNED['s']}")
        s["s"] = {"arm": arm, "by": by, "whole": statistics.mean(by.values()), "bad": bad, "writer": w,
                  "promote_gb": (TH.counter(serve, "pf_promote_bytes") or 0) / 1e9}
    return s


def differences(sessions):
    """T241's replication() over the nine registered pairs: {pair: {"per": {prefix: (mean, se)}, "pool": (mean, se) or None}}."""
    keep = TH.REPL_PAIRS
    TH.REPL_PAIRS = PAIRS
    try:
        return TH.replication(sessions, new=("-",))["diffs"]      # its own R1-R4 are T241's addendum and are not read here
    finally:
        TH.REPL_PAIRS = keep


def reading(sessions, want=SESSIONS):
    """The registered reading over {prefix: session()}."""
    d = differences(sessions)
    have = lambda keys: all(p in d[k]["per"] for k in keys for p in want)  # noqa: E731
    below = lambda v: v[0] < -2 * v[1]  # noqa: E731
    r = {"diffs": d, "full": len(want) >= len(SESSIONS) and have(OUTCOME_PAIRS), "R1": None, "R2": None, "R3": None, "G2": None,
         "not_read": [f"{s[k]['arm']}: {'; '.join(s[k]['bad'])}" for s in sessions.values() for k in KINDS if k in s and s[k]["bad"]],
         "writer_secs": {p: {k: sum(s[k]["writer"]["secs"]) for k in ("q", "j", "s") if k in s and not s[k]["bad"]} for p, s in sessions.items()}}
    if len(want) >= len(SESSIONS) and have(G2_PAIRS):
        r["G2"] = TM.TQ._st(all(d[k]["per"][p][0] < 0 for k in G2_PAIRS for p in want) and all(below(d[k]["pool"]) for k in G2_PAIRS))
    if not r["full"]:
        r["outcome"] = "RUNNING"
        return r
    r["R1"] = TM.TQ._st(all(d["sx"]["per"][p][0] <= 0 for p in want) and below(d["sx"]["pool"]))
    r["R2"] = TM.TQ._st(all(d["sq"]["per"][p][0] <= 0 for p in want) and below(d["sq"]["pool"]))
    sj = d["sj"]["pool"]
    r["R3"] = "LEADS" if below(sj) else "BEHIND" if sj[0] > 2 * sj[1] else "LEVEL"
    if r["R3"] == "BEHIND" or r["R1"] == "FAILS":
        r["outcome"] = "KEEP THE DRIVE GATE"
    elif r["R1"] == r["R2"] == "HOLDS":
        r["outcome"] = "RATE VARIANT " + r["R3"]
    else:
        r["outcome"] = "INCONCLUSIVE"
    return r


def first_look(s):
    """After session one (not a result): True if the throughput rule is more than two standard errors BEHIND decision 1."""
    if not s or "s" not in s or "x" not in s or s["s"]["bad"] or s["x"]["bad"]:
        return False
    v = TH.paired(s["s"]["by"], s["x"]["by"])
    return v is not None and v[0] > 2 * v[1]


def report(prefixes=SESSIONS, root=REPO, out=print):
    out("T253 -- RV: the rate variant of decision 2 beside the heavy writer. REGISTERED " + REGISTRATION.split("\n")[0])
    for line in REGISTRATION.split("\n")[1:]:
        out("  " + line.strip())
    ss = {p: session(p, root) for p in prefixes}; ss = {p: s for p, s in ss.items() if s}
    r = reading(ss, want=tuple(prefixes))
    pm = lambda v: "     --     " if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out("")
    out("whole-run TTFT per request, s:")
    for p, s in ss.items():
        out(f"  {p}: " + "  ".join(f"{k} {s[k]['whole']:.2f}" + (" (NOT READ)" if s[k]["bad"] else "") for k in KINDS if k in s))
    out("  pair      " + "  ".join(f"{p:>13}" for p in prefixes) + "         pooled")
    for x, y in PAIRS:
        e = r["diffs"][x + y]
        out(f"  {x} - {y}     " + "  ".join(pm(e["per"].get(p)) for p in prefixes) + "   " + pm(e["pool"]))
    out("  M  the writer's seconds beside q / j / s (fixed work; not a bar): "
        + (", ".join(f"{p} {v.get('q', '--')} / {v.get('j', '--')} / {v.get('s', '--')}" for p, v in r["writer_secs"].items()) or "--"))
    if r["not_read"]:
        out("NOT READ -- an arm did not run as registered:")
        for b in r["not_read"]:
            out("  " + b)
    for name in ("R1", "R2", "R3", "G2"):
        out(f"{name}: {r[name] or 'not readable yet'}")
    out("OUTCOME: " + r["outcome"])
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("prefix", nargs="*"); ap.add_argument("--first-look", "--futility", dest="first_look")
    a = ap.parse_args(argv)
    if a.first_look:
        f = first_look(session(a.first_look))
        print(f"FIRST LOOK after {a.first_look} (not a result): "
              + ("STOP AND REPORT -- the throughput rule is behind decision 1 beyond the noise" if f else "CONTINUE"))
        return 3 if f else 0
    report(tuple(a.prefix) or SESSIONS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
