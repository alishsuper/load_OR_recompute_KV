#!/usr/bin/env python3
"""T275 -- step 23 (registered 2026-11-30 in docs/notes/mooncake_traces_chat_and_agents_2026-11-30.md, before any arm): KIMI'S MOONCAKE TRACES on
Llama-3.1-8B. The multi-turn chat (conversation) and the tool-agent traces, served in the spread order inside a 32k window (16k if
the pilot refused 32k), under slide 56's load (T262's runner: ten co-tenant phases of 200, q s c b q c s q b q). Four arms a
session: s the full system (exactly slide 56's s), e the offline estimate after Mooncake (the Llama-3.1 RAG constants), a always
load (LMCache as shipped), n always recompute. TWO sessions a trace (forward, reverse), fixed before any data; a third only on a
technical trigger (an arm NOT READ, the drive throttled during an arm, or the two sessions' s - best baseline differ by more than
their own noise), never on who won.

The bar, a trace at a time, POOLED over its sessions (TTFT per request joined by index within a session; the 25-request block
standard error over all the sessions' blocks):
  D1-T, THE FULL SYSTEM OVER THE WHOLE RUN: FOLLOWS if s is not behind the best of e a n (by pooled mean) by more than two
       standard errors; BEHIND otherwise.
  NOT READ: an arm failed one of T263's checks (banners, switches, the other jobs against the schedule), its writer stopped by
       itself inside a phase, s lacks the no-probe banner, or the arms of a session ran at different windows. RUNNING: missing.
Described beside: per condition the pooled means and the fastest policy, s against each baseline, the settled requests alone.

    tools/analysis/analyze_mooncake_traces.py [--trace conv|tool] [--json FILE]      every registered session, or one trace's
    tools/analysis/analyze_mooncake_traces.py --session conv|tool PREFIX              one session (the runner's end line; a pilot prefix too)
"""
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_changing_load as T  # noqa: E402

R, A, REPO, NAMES, COND = T.R, T.A, T.REPO, T.NAMES, T.COND
LETTER = "v"                                   # Llama-3.1-8B (T231)
KINDS = ("s", "e", "a", "n")
BASES = ("e", "a", "n")
TRACES = {"conv": ("the Mooncake conversation trace (multi-turn chat)", ("lm_tc1", "lm_tc2", "lm_tc3")),
          "tool": ("the Mooncake tool-agent trace", ("lm_tt1", "lm_tt2", "lm_tt3"))}
NOPROBE = "SCHED NO PROBE ON A BUSY DRIVE ACTIVE"
_WIN = re.compile(r"max_seq_len=(\d+)")


def window_of(arm, root=REPO):
    m = _WIN.search(A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or "")
    return int(m.group(1)) if m else None


def one_session(prefix, root=REPO):
    """T263's reading of one session, the four T275 arms only, with T262-4's writer check and T275's window and no-probe checks."""
    keep = A.LETTER
    A.LETTER = LETTER
    try:
        s = {k: v for k, v in R.session(prefix, root).items() if k in KINDS}
    finally:
        A.LETTER = keep
    wins = {k: window_of(v["arm"], root) for k, v in s.items()}
    for k, v in s.items():
        cot = A._text(os.path.join(root, "logs", f"cotenant_{v['arm']}.log")) or ""
        if T.CAPPED in cot:
            v["bad"].append("the writer stopped by itself inside a phase (its cap)")
        if k == "s" and NOPROBE not in (A._text(os.path.join(root, "logs", f"serve_lmcache_{v['arm']}.log")) or ""):
            v["bad"].append("the no-probe banner is missing on s (slide 56's s carries it)")
        if len(set(wins.values())) > 1:
            v["bad"].append(f"the session's arms ran at different windows {sorted(set(map(str, wins.values())))}")
        v["window"] = wins[k]
    return s


def throttled(prefix, trace, root=REPO):
    t = A._text(os.path.join(root, "logs", f"t275_traces_{prefix[3:]}{trace}_chain.log")) or ""
    out = []
    for arm, b1, b2, a1, a2 in re.findall(r"=== (\S+) START .*?thermal_before: t1=(\d+) t2=(\d+).*?\1 client exit .*?thermal_after: t1=(\d+) t2=(\d+)", t, re.S):
        if int(a1) > int(b1) or int(a2) > int(b2):
            out.append(f"{arm}: the drive throttled ({int(a1) - int(b1)} s T1, {int(a2) - int(b2)} s T2)")
    return out


def two_sound(sessions, extra=()):
    """TWO sessions a trace; a third only on a technical trigger (see the module text). Returns (sound, [reasons])."""
    why = [f"{v['arm']}: {'; '.join(v['bad'])}" for s in sessions for v in s.values() if v["bad"]] + list(extra)
    if len(sessions) >= 2 and all(all(k in s for k in KINDS) for s in sessions):
        best = min(BASES, key=lambda k: statistics.mean(s[k]["whole"] for s in sessions))
        d = [R.paired(s["s"]["by"], s[best]["by"]) for s in sessions[:2]]
        if None not in d and abs(d[0][0] - d[1][0]) > 2 * (d[0][1] ** 2 + d[1][1] ** 2) ** 0.5:
            why.append(f"s - {best} differs between the sessions by more than their noise ({d[0][0]:+.2f} +- {d[0][1]:.2f} against {d[1][0]:+.2f} +- {d[1][1]:.2f})")
    return (not why and len(sessions) >= 2), why


def trace_reading(trace, root=REPO, prefixes=None):
    name, regs = TRACES[trace]
    prefixes = list(prefixes or regs)
    sessions = [one_session(p, root) for p in prefixes]
    if len(sessions) == 3 and not sessions[2] and all(sessions[:2]):
        sessions, prefixes = sessions[:2], prefixes[:2]
    r = {"trace": name, "sessions": prefixes, "have": [sorted(s) for s in sessions], "d1": "RUNNING", "means": {}, "cond": {}, "pairs": {},
         "fastest": {}, "windows": sorted({v.get("window") for s in sessions for v in s.values()} - {None}),
         "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for s in sessions for v in s.values() if v["bad"]]}
    for k in KINDS:
        v = [s[k]["whole"] for s in sessions if k in s]
        if v:
            r["means"][k] = (statistics.mean(v), v)
            r["cond"][k] = {c: statistics.mean([s[k]["cond"][c] for s in sessions if k in s and s[k]["cond"][c] is not None] or [float("nan")]) for c in "qscb"}
    for c in "qscb":
        have = {k: r["cond"][k][c] for k in r["cond"] if r["cond"][k][c] == r["cond"][k][c]}
        if have:
            r["fastest"][c] = min(have, key=have.get)
    for b in BASES:
        r["pairs"]["s" + b] = {"whole": T.pooled_pair(sessions, "s", b), **{c: T.pooled_pair(sessions, "s", b, lambda i, c=c: R.cond_of(i) == c) for c in "qscb"},
                               "settled": T.pooled_pair(sessions, "s", b, T.SETTLED)}
    if not sessions or not all(all(k in s for k in KINDS) for s in sessions):
        return r
    r["sound"] = two_sound(sessions, [x for p in prefixes for x in throttled(p, trace, root)])
    if r["not_read"]:
        r["d1"] = "NOT READ"
        return r
    best = min(BASES, key=lambda k: r["means"][k][0]); d = r["pairs"]["s" + best]["whole"]; r["best"] = best
    r["d1"] = "NOT READ" if d is None else ("BEHIND" if d[0] > 2 * d[1] else "FOLLOWS")
    return r


def report(root=REPO, out=print, only=None, prefixes=None):
    out("T275 step 23: Kimi's Mooncake traces on Llama-3.1-8B (registered 11-30; TTFT per request, s; ten phases of 200: " + " ".join(R.SCHEDULE) + ")")
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    res = {}
    for trace in ([only] if only else TRACES):
        r = trace_reading(trace, root, prefixes); res[trace] = r
        out(f"  {r['trace']} (sessions {' '.join(r['sessions'])}; window {r['windows'] or '--'}; arms banked a session: {[len(h) for h in r['have']]})")
        for k in KINDS:
            if k in r["means"]:
                m, v = r["means"][k]
                out(f"    {k} {NAMES[k]}: whole {m:.2f} ({', '.join('%.2f' % x for x in v)}) | " + "  ".join(f"{COND[c]} {r['cond'][k][c]:.2f}" for c in "qscb"))
        for b in BASES:
            v = r["pairs"]["s" + b]
            if v["whole"]:
                out(f"    s - {b}: whole {pm(v['whole'])} | " + "  ".join(f"{COND[c]} {pm(v[c])}" for c in "qscb") + f" | settled {pm(v['settled'])}")
        if r["fastest"]:
            out("    the fastest policy by condition: " + "  ".join(f"{COND[c]} {r['fastest'][c]}" for c in "qscb" if c in r["fastest"]))
        for nr in r["not_read"]:
            out("    NOT READ " + nr)
        if "sound" in r:
            out("    TWO SESSIONS STAND (no technical trigger)" if r["sound"][0] else "    A THIRD SESSION RUNS -- " + "; ".join(r["sound"][1]))
        out(f"    D1-T THE FULL SYSTEM: {r['d1']}" + (f" (the best baseline: {NAMES[r['best']]})" if "best" in r else ""))
    return res


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--session" in argv:
        i = argv.index("--session"); trace, prefix = argv[i + 1], argv[i + 2]
        if trace not in TRACES:
            print("--session needs conv or tool"); return 2
        report(only=trace, prefixes=[prefix])
        return 0
    jf = None
    if "--json" in argv:
        i = argv.index("--json"); jf = argv[i + 1]
    only = argv[argv.index("--trace") + 1] if "--trace" in argv else None
    if only is not None and only not in TRACES:
        print("--trace must be conv or tool"); return 2
    res = report(only=only)
    if jf:
        with open(jf, "w") as fh:
            json.dump(res, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
