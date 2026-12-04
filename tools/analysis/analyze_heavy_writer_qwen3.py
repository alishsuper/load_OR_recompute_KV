#!/usr/bin/env python3
"""T244 -- the heavy writer with fixed work on Qwen3-8B: does T241's result carry to the second model?

    tools/analysis/analyze_heavy_writer_qwen3.py                       # the three registered sessions (lm_a3 lm_b3 lm_e3)
    tools/analysis/analyze_heavy_writer_qwen3.py lm_a3                 # the sessions named
    tools/analysis/analyze_heavy_writer_qwen3.py --futility lm_a3      # after session one: exit 3 if the run should stop

REGISTERED 2026-11-12 (docs/notes/t244_heavy_writer_qwen3_2026-11-12.md), before any arm ran. The user: "prepare the Qwen3-8B runner".

  T241's runner, setting and five arms (n always-recompute; a always-load; x decision 1 at the current rate; q = x + the plain
  preload; j = x + the gated timing choice + the drive gate, 2 GB pinned) with ONE change: the model, Qwen3-8B (T229's phase, workload
  hiloc4800, arm letter w). The writer is T241's: not paced, 430 GB a start at completions 250 and 750, never cut by the arm.
  Three sessions: a3 forward, b3 reverse, e3 forward. Differences per request joined by id, s, +- the 25-request block standard
  error; a pooled difference weighs each session once.
  THE BARS (T241's three sessions give the noise: per session 0.33-0.47 s on j - x, 0.62 s on x - n; pooled 0.23 / 0.36 s):
  G2  goal 2: x - n < 0 and x - a < 0 in every session, and each pooled difference more than two standard errors below zero.
  G1x goal 1 against decision 1 alone: j - x <= 0 in every session and the pooled difference more than two standard errors below zero.
  G1q goal 1 against the plain preload: j - q <= 0 in every session and the pooled difference more than two standard errors below zero.
  THE MECHANISM T241's dive found, as predictions (reported, not part of the outcome):
  M1 the full system's saving is earned on the quiet drive: j - x in engine time (TTFT - admission wait, hit requests) with the writer
     running in neither arm, pooled, more than two standard errors below zero.
  M2 the plain preload lengthens the other job's work: the writer's seconds beside q >= 1.15 x its seconds beside j, in every session.
  M3 the host repeats: always-recompute's whole-run mean within 0.30 s over the sessions.
  THE OUTCOME: RUNNING until three sessions are read;
     DECISION 1 DOES NOT CARRY if the pooled x - n is above zero (goal 2 lost on this model: back to the logs, decision 2 is not read);
     CARRIES OVER if G2, G1x and G1q hold;
     AHEAD OF DECISION 1 ONLY if G2 and G1x hold and G1q does not;
     DOES NOT CARRY if j - x is above zero in two or more sessions;
     else INCONCLUSIVE.
  FUTILITY after session one (the launcher stops the run): x - n more than two standard errors ABOVE zero.
  CHECKS before any bar: T241's -- n no rule and min_retrieve_tokens 8192; a no rule, probe or preload and min_retrieve_tokens 0;
  x the rule + the current rate; q the plain preload alone; j the drive gate + the outcome gate; q and j pinned 2 GB; the writer two
  starts of 430 GB +-2 %, no overlap. An arm that fails a check is not read.
  AMENDED 11-12 13:20, after the first preload arm banked and before any difference with it was read: "pinned 2 GB" is checked as
  "the pinned bytes peaked within 64 MB below the 2 GB cap and never above it" (the banner states the cap; Qwen3-8B's chunks do not
  fill it exactly: 2,132,803,584 of 2,147,483,648 bytes). No bar, prediction or outcome changes.
"""
import argparse
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_heavy_writer_llama31 as TH  # noqa: E402

REPO = TH.REPO
LETTER = "w"                                  # Qwen3-8B's arm letter (T229)
SESSIONS = ("lm_a3", "lm_b3", "lm_e3")
M2_RATIO, M3_S = 1.15, 0.30
PIN_SLACK = 64 << 20                           # one 256-token chunk of Qwen3-8B is 36.9 MB: the cap is reached when less than a chunk is left


def session(prefix, root=REPO):
    """T241's session() on Qwen3-8B's arm names. The pinned-share check is T244's own (11-12, found on the first preload arm): T241's
    reader wants the pinned bytes' peak to EQUAL the 2 GB cap, which Llama-3.1's chunks fill exactly and Qwen3-8B's do not (peak
    2,132,803,584 bytes: the next chunk does not fit). Here the arm is the treatment if its peak is within PIN_SLACK below the cap
    and never above it."""
    keep, pin = TH.A.LETTER, TH.PINNED
    TH.A.LETTER = LETTER; TH.PINNED = {}
    try:
        s = TH.session(prefix, root)
        for k, cap in pin.items():
            if k in s:
                peak = TH.counter(TH.A._text(os.path.join(root, "logs", f"serve_lmcache_{s[k]['arm']}.log")) or "", "pf_pinned_bytes")
                if peak is None or not cap - PIN_SLACK <= peak <= cap:
                    s[k]["bad"].append(f"pinned at most {peak} bytes, registered within {PIN_SLACK >> 20} MB below {cap}")
        return s
    finally:
        TH.A.LETTER = keep; TH.PINNED = pin


def _st(ok):
    return "HOLDS" if ok else "FAILS"


def reading(sessions, want=SESSIONS):
    """The registered reading over {prefix: session()}."""
    r = TH.replication(sessions, new=tuple(want))
    d, e = r["diffs"], r["engine"]
    full = all(all(p in d[k]["per"] for p in want) for k in ("jx", "jq", "xn", "xa"))
    below = lambda v: v is not None and v[0] < -2 * v[1]  # noqa: E731
    out = {"diffs": d, "engine": e, "spread": r["spread"], "sessions_read": sorted(d["xn"]["per"]), "full": full}
    if full:
        out["G2"] = _st(all(d[k]["per"][p][0] < 0 for k in ("xn", "xa") for p in want) and below(d["xn"]["pool"]) and below(d["xa"]["pool"]))
        out["G1x"] = _st(all(d["jx"]["per"][p][0] <= 0 for p in want) and below(d["jx"]["pool"]))
        out["G1q"] = _st(all(d["jq"]["per"][p][0] <= 0 for p in want) and below(d["jq"]["pool"]))
    else:
        out["G2"] = out["G1x"] = out["G1q"] = None
    m1 = e["jx_quiet"]["pool"]
    out["M1"] = _st(below(m1)) if full and m1 is not None else None
    secs = {p: {k: sum(s[k]["writer"]["secs"]) for k in ("q", "j") if k in s and not s[k]["bad"]} for p, s in sessions.items()}
    out["writer_secs"] = secs
    have = [p for p in want if len(secs.get(p, {})) == 2]
    out["M2"] = _st(all(secs[p]["q"] >= M2_RATIO * secs[p]["j"] for p in want)) if len(have) == len(want) else None
    out["M3"] = _st(r["spread"]["n"] <= M3_S) if full and r["spread"]["n"] is not None else None
    if not full:
        out["outcome"] = "RUNNING"
    elif d["xn"]["pool"][0] > 0:
        out["outcome"] = "DECISION 1 DOES NOT CARRY"
    elif out["G2"] == out["G1x"] == out["G1q"] == "HOLDS":
        out["outcome"] = "CARRIES OVER"
    elif out["G2"] == out["G1x"] == "HOLDS":
        out["outcome"] = "AHEAD OF DECISION 1 ONLY"
    elif sum(1 for p in want if d["jx"]["per"][p][0] > 0) >= 2:
        out["outcome"] = "DOES NOT CARRY"
    else:
        out["outcome"] = "INCONCLUSIVE"
    return out


def futile(s):
    """After session one: True if decision 1 is more than two standard errors BEHIND always-recompute."""
    if not s or "x" not in s or "n" not in s or s["x"]["bad"] or s["n"]["bad"]:
        return False
    v = TH.paired(s["x"]["by"], s["n"]["by"])
    return v is not None and v[0] > 2 * v[1]


def report(prefixes=SESSIONS, root=REPO, out=print):
    ss = {p: session(p, root) for p in prefixes}; ss = {p: s for p, s in ss.items() if s}
    r = reading(ss, want=tuple(prefixes))
    pm = lambda v: "     --     " if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out("T244: the heavy writer with fixed work on Qwen3-8B (registered 11-12; whole-run TTFT per request, s)")
    for p, s in ss.items():
        out(f"  {p}: " + "  ".join(f"{k} {s[k]['whole']:.2f}" + (" (NOT READ: " + "; ".join(s[k]["bad"]) + ")" if s[k]["bad"] else "") for k in TH.KINDS if k in s))
    out("  pair      " + "  ".join(f"{p:>13}" for p in prefixes) + "         pooled")
    for x, y in TH.REPL_PAIRS:
        e = r["diffs"][x + y]
        out(f"  {x} - {y}     " + "  ".join(pm(e["per"].get(p)) for p in prefixes) + "   " + pm(e["pool"]))
    out("  engine time (TTFT - admission wait, hit requests), s -- whole run / the writer running in both arms / in neither:")
    for x, y in TH.ENG_PAIRS:
        for name in ("whole", "writer", "quiet"):
            e = r["engine"][f"{x}{y}_{name}"]
            out(f"  {x} - {y} {name:6} " + "  ".join(pm(e["per"].get(p)) for p in prefixes) + "   " + pm(e["pool"]))
    out("  the writer's seconds beside q / j: " + ", ".join(f"{p} {v.get('q', '--')} / {v.get('j', '--')}" for p, v in r["writer_secs"].items()))
    out("  whole-run spread over the sessions, s: " + ", ".join(f"{k} {'--' if v is None else format(v, '.2f')}" for k, v in r["spread"].items()))
    for name in ("G2", "G1x", "G1q", "M1", "M2", "M3"):
        out(f"{name}: {r[name] or 'not readable yet'}")
    out("OUTCOME: " + r["outcome"])
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("prefix", nargs="*"); ap.add_argument("--futility")
    a = ap.parse_args(argv)
    if a.futility:
        f = futile(session(a.futility))
        print(f"FUTILITY after {a.futility}: {'STOP -- decision 1 is behind always-recompute beyond the noise' if f else 'CONTINUE'}")
        return 3 if f else 0
    report(tuple(a.prefix) or SESSIONS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
