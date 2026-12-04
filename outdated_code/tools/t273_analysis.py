#!/usr/bin/env python3
"""T273 (registered 11-26 in docs/notes/t273_abandon_qwen3_2026-11-26.md, before any of its arms): THE BUSY-ONSET FIX ON QWEN3-8B.
T262's run whose load changes (ten phases of 200: q s c b q c s q b q; the Crucial; up to 16), three arms with the engine as shipped:
s (the full system), v (s + the busy-onset fix: while decision 1's drive flag reads busy and no SSD rate was measured since it turned
busy, the SSD part is priced out; the flag sampled every 0.2 s) and n (always recompute). Two sessions, opposite orders: lm_ab1 (forward
s v n), lm_ab2 (reverse n v s). (The first design, the abandon fix, was dropped before any arm: vLLM 0.27.1 cannot recover a stopped
load -- the registration's section 7.)

The bars, POOLED over the two sessions (TTFT per request joined by id within a session; the 25-request block standard error over all
the sessions' blocks), each fixed before any arm:
  F1, THE FIX'S JOB -- v - s over the SSD-busy and both-busy requests (800 a session): HELPS if below -2 SE, HURTS if above +2 SE,
      LEVEL otherwise.
  F2, NO HARM WHERE THE DRIVE IS QUIET -- v - s over the quiet and CPU-busy requests (1,200 a session): HOLDS unless above +2 SE
      (HURTS).
  F3, FASTEST IN EVERY COLUMN -- per condition (quiet, SSD busy, CPU busy, both busy) v has the lowest pooled mean of the three arms:
      YES in a column, or NO.
  "Qwen shows better results" (the user's test for re-running Llama-3.1 and Mistral): F1 HELPS and F2 HOLDS.
  NOT READ: an arm failed a check (T263's banners and switches, the other jobs' schedule, the writer to each busy phase's end, the
  no-probe banner on s v, the onset banner on v only, no abandon banner anywhere, 2,000 requests). RUNNING: an arm is missing.
SESSIONS: two, fixed before any data. A third runs only on a TECHNICAL trigger and the user's word: an arm NOT READ, the drive
throttled during an arm, or the two sessions' v - s over the busy requests differ by more than their own noise.
Described beside: every arm's cells, the sessions' own values, and the mechanism -- the decisions the fix priced out (onset=1) and the
loads from the SSD decided in the busy phases, by condition, in s and v.

THE CHAIN (11-27, the user, before any arm): Qwen3 first; if its fix shows better results (F1 HELPS and F2 HOLDS), the same design on
Llama-3.1-8B (lm_ab3 forward, lm_ab4 reverse); if that also does, on Mistral-7B (lm_ab5, lm_ab6). Same arms, bars and rules a model.

    tools/t273_analysis.py [--model qwen3|llama31|mistral] [--json FILE] [--better]
    --better: exit 0 if the model's fix shows better results, 1 if it does not, 2 if not complete or NOT READ (the chain's test)
"""
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_changing_load_pilot as R  # noqa: E402
import analyze_changing_load as T2  # noqa: E402

A, REPO, COND = R.A, R.REPO, R.COND
MODELS = {"qwen3": ("Qwen3-8B", "w", ("lm_ab1", "lm_ab2")),            # the arm letters as T262-1 named them
          "llama31": ("Llama-3.1-8B", "v", ("lm_ab3", "lm_ab4")),
          "mistral": ("Mistral-7B-v0.3", "m", ("lm_ab5", "lm_ab6"))}
LETTER, SESSIONS = MODELS["qwen3"][1], MODELS["qwen3"][2]            # the first model's (kept for the slide and the tests)
ORDERS = ("forward", "reverse")
KINDS = ("s", "v", "n")
NAMES = {"s": "the full system (as shipped)", "v": "the full system + the busy-onset fix", "n": "always recompute"}
ONSET_BANNER = "RLKV: SCHED DEVICE BUSY ONSET ACTIVE"
BUSY = ("s", "b")                              # SSD busy, both busy
QUIET = ("q", "c")                             # quiet, CPU busy
_DEC = re.compile(r"EngineCore pid=\d+\) RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hS=(\d+) .*?class=(\w+)(.*)")


def mechanism(serve):
    """{'onset': {cond: n}, 'ssd_loads': {cond: n}} from the scheduler's decision lines (one a request)."""
    out = {"onset": {c: 0 for c in "qscb"}, "ssd_loads": {c: 0 for c in "qscb"}}
    for m in _DEC.finditer(serve or ""):
        c = R.cond_of(int(m.group(1)))
        if " onset=1" in m.group(4):
            out["onset"][c] += 1
        if int(m.group(2)) > 0 and m.group(3) == "all":
            out["ssd_loads"][c] += 1
    return out


def one(prefix, root=REPO, letter=None):
    keep = A.LETTER
    A.LETTER = LETTER if letter is None else letter
    try:
        out = {}
        for k in KINDS:
            arm = A.arm_name(prefix, k)
            by = A.ttft_by_index(arm, root)
            if by is None:
                continue
            serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
            if k in "sv":
                want, never = list(R.B.S_BANNERS[0]), list(R.B.S_BANNERS[1])
            else:
                want, never = list(R.TH.BANNERS["n"][0]), list(R.TH.BANNERS["n"][1])
            (want if k == "v" else never).append(ONSET_BANNER)
            never.append("ABANDON ACTIVE")
            bad = [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
            got = (int(R.FAST in serve), int(R.DEVQ in serve), int(R.QPAY in serve))
            if got != R.WANT["s" if k in "sv" else "n"]:
                bad.append(f"switches (fast split, quiet-drive pricing, quiet-drive pay) {got}, registered {R.WANT['s' if k in 'sv' else 'n']}")
            np_on = "SCHED NO PROBE ON A BUSY DRIVE ACTIVE" in serve
            if np_on != (k in "sv"):
                bad.append(f"the no-probe banner {'present' if np_on else 'missing'}, registered on s v (T262-5)")
            cot = A._text(os.path.join(root, "logs", f"cotenant_{arm}.log")) or ""
            if T2.CAPPED in cot:
                bad.append("the writer stopped by itself inside a phase (its cap)")
            oj = R.other_jobs(cot, A._text(os.path.join(root, "logs", f"cpu_busy_{arm}.csv")))
            bad += oj["bad"]
            if len(by) < R.NREQ:
                bad.append(f"{len(by)} of {R.NREQ} requests")
            m = lambda sel: (lambda v: statistics.mean(v) if v else None)([t for i, t in by.items() if sel(i)])  # noqa: E731
            out[k] = {"arm": arm, "by": by, "n": len(by), "whole": statistics.mean(by.values()),
                      "cond": {c: m(lambda i, c=c: R.cond_of(i) == c) for c in "qscb"}, "bad": bad,
                      "mech": mechanism(serve) if k in "sv" else None}
        return out
    finally:
        A.LETTER = keep


def reading(root=REPO, model="qwen3"):
    name, letter, prefixes = MODELS[model]
    sessions = [one(p, root, letter) for p in prefixes]
    have = [s for s in sessions if s]
    r = {"model": model, "name": name, "sessions": list(prefixes), "have": [sorted(s) for s in sessions], "means": {}, "cond": {}, "pairs": {}, "per_session": {},
         "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for s in sessions for v in s.values() if v["bad"]],
         "f1": "RUNNING", "f2": "RUNNING", "f3": {},
         "mech": [{k: s[k]["mech"] for k in "sv" if k in s} for s in sessions]}
    for k in KINDS:
        vals = [s[k]["whole"] for s in have if k in s]
        if vals:
            r["means"][k] = (statistics.mean(vals), vals)
            r["cond"][k] = {c: statistics.mean([s[k]["cond"][c] for s in have if k in s and s[k]["cond"][c] is not None] or [float("nan")]) for c in "qscb"}
    for a, b in (("v", "s"), ("v", "n"), ("s", "n")):
        r["pairs"][a + b] = {"whole": T2.pooled_pair(have, a, b), "busy": T2.pooled_pair(have, a, b, lambda i: R.cond_of(i) in BUSY),
                             "quiet": T2.pooled_pair(have, a, b, lambda i: R.cond_of(i) in QUIET),
                             **{c: T2.pooled_pair(have, a, b, lambda i, c=c: R.cond_of(i) == c) for c in "qscb"}}
        r["per_session"][a + b] = [T2.pooled_pair([s], a, b, lambda i: R.cond_of(i) in BUSY) if a in s and b in s else None for s in sessions]
    complete = len(have) == 2 and all(all(k in s for k in KINDS) for s in have)
    if not complete:
        return r
    if r["not_read"]:
        r["f1"] = r["f2"] = "NOT READ"
        return r
    d = r["pairs"]["vs"]["busy"]
    r["f1"] = "HELPS" if d[0] < -2 * d[1] else ("HURTS" if d[0] > 2 * d[1] else "LEVEL")
    d = r["pairs"]["vs"]["quiet"]
    r["f2"] = "HURTS" if d[0] > 2 * d[1] else "HOLDS"
    r["f3"] = {c: "YES" if r["cond"]["v"][c] <= min(r["cond"]["s"][c], r["cond"]["n"][c]) else "NO" for c in "qscb"}
    r["better"] = r["f1"] == "HELPS" and r["f2"] == "HOLDS"
    d1, d2 = r["per_session"]["vs"]
    r["trigger"] = []
    if d1 and d2 and abs(d1[0] - d2[0]) > 2 * (d1[1] ** 2 + d2[1] ** 2) ** 0.5:
        r["trigger"].append(f"v - s over the busy requests differs between the sessions by more than their noise ({d1[0]:+.2f} +- {d1[1]:.2f} against {d2[0]:+.2f} +- {d2[1]:.2f})")
    return r


def report(root=REPO, out=print, model="qwen3"):
    r = reading(root, model)
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out(f"T273: the busy-onset fix on {r['name']} (registered 11-26; TTFT per request, s; ten phases of 200: " + " ".join(R.SCHEDULE) + ")")
    out(f"  sessions {' '.join(r['sessions'])} ({', '.join(ORDERS)}); arms banked a session: {[len(h) for h in r['have']]}")
    for k in KINDS:
        if k in r["means"]:
            m, v = r["means"][k]
            out(f"    {k} {NAMES[k]}: whole {m:.2f} ({', '.join('%.2f' % x for x in v)}) | " + "  ".join(f"{COND[c]} {r['cond'][k][c]:.2f}" for c in "qscb"))
    for key in ("vs", "vn", "sn"):
        p = r["pairs"][key]
        if p["whole"]:
            out(f"    {key[0]} - {key[1]}: whole {pm(p['whole'])} | busy {pm(p['busy'])} quiet {pm(p['quiet'])} | " + "  ".join(f"{COND[c]} {pm(p[c])}" for c in "qscb"))
    for i, mm in enumerate(r["mech"]):
        for k, v in mm.items():
            if v:
                out(f"    {r['sessions'][i]} {k}: decisions priced out at a busy onset " + " ".join(f"{COND[c]} {v['onset'][c]}" for c in "qscb")
                    + " | loads of every hit from the SSD " + " ".join(f"{COND[c]} {v['ssd_loads'][c]}" for c in "qscb"))
    for nr in r["not_read"]:
        out("    NOT READ " + nr)
    if "trigger" in r:
        out("    TWO SESSIONS STAND (no technical trigger)" if not r["trigger"] else "    A TECHNICAL TRIGGER (a third session is the user's call): " + "; ".join(r["trigger"]))
    out(f"    F1 THE FIX'S JOB (v - s, busy): {r['f1']}   F2 NO HARM (v - s, quiet + CPU busy): {r['f2']}   F3 FASTEST IN EVERY COLUMN: "
        + (" ".join(f"{COND[c]} {r['f3'][c]}" for c in "qscb") if r["f3"] else "RUNNING")
        + ("" if "better" not in r else f"   {r['name'].upper()} SHOWS BETTER RESULTS: {'YES' if r['better'] else 'NO'}"))
    return r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    model = argv[argv.index("--model") + 1] if "--model" in argv else "qwen3"
    if model not in MODELS:
        print(f"unknown model {model!r}; one of {', '.join(MODELS)}"); return 2
    r = report(model=model)
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump(r, fh, indent=1, default=str)
    if "--better" in argv:
        return 0 if r.get("better") is True else (1 if r.get("better") is False else 2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
