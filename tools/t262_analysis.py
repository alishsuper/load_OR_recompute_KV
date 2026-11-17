#!/usr/bin/env python3
"""T262 / T265 (registered 11-17 in docs/notes/t262_dynamic_per_model_2026-11-17.md, before any of their arms): ONE RUN WHOSE LOAD CHANGES, A
MODEL AT A TIME. T263's setting, schedule (ten phases of 200: q s c b q c s q b q), seven arms (s h x q e a n) and checks; three sessions
a model (forward, reverse, forward): Llama-3.1-8B = T266 (lm_dw1-3), Qwen3-8B = T262 (lm_dn4-6), Mistral-7B-v0.3 = T265 (lm_dn7-9).
THE WRITER WRITES FOR THE WHOLE BUSY PHASE (T262-4): an arm whose writer stopped by itself is NOT READ.

The bars, a model at a time, POOLED over its sessions (TTFT per request joined by id within a session; the 25-request block standard
error over all the sessions' blocks):
  D1, THE FULL SYSTEM OVER THE WHOLE RUN: FOLLOWS if s is not behind the best of n a h e q (by pooled mean) by more than two standard
      errors; BEHIND otherwise.
  D2, DECISION 1 OVER THE WHOLE RUN: HOLDS if x is not behind the better of n and a by more than two standard errors; LOSES otherwise.
  NOT READ: an arm of a session failed one of T263's checks. RUNNING: a session or an arm is missing.
SESSIONS (amended 11-17, before session 1's first arm banked): TWO sessions a model stand if they agree -- each alone reads D1 FOLLOWS and
D2 HOLDS with no arm NOT READ, and both name the same fastest policy over the whole run; otherwise the third session runs and the three
are pooled. Described beside: per condition the pooled means, s against each baseline, the sessions' own values and how many agree in sign; the
same pairs over the SETTLED requests alone (without the first 25 after each change).

    tools/t262_analysis.py [--model llama31|qwen3|mistral] [--json FILE]   every model's registered sessions, or one model's
    tools/t262_analysis.py --session PHASE PREFIX                          one session, as T263's reader prints it (the runner's end line)
"""
import json
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t263_analysis as R  # noqa: E402

A, REPO, KINDS, NAMES, COND = R.A, R.REPO, R.KINDS, R.NAMES, R.COND
MODELS = {"llama31": ("Llama-3.1-8B", "v", ("lm_dw1", "lm_dw2", "lm_dw3")),     # T266 (T263, the pilot with the capped writer, is read apart)
          "qwen3": ("Qwen3-8B", "w", ("lm_dn4", "lm_dn5", "lm_dn6")),
          "mistral": ("Mistral-7B-v0.3", "m", ("lm_dn7", "lm_dn8", "lm_dn9"))}
ORDERS = ("forward", "reverse", "forward")
CAPPED = "WRITER STOPPED BY ITSELF"
SETTLED = lambda i: i < R.PH or i % R.PH >= 25  # noqa: E731  -- not the first 25 requests after a change


def one_session(phase, prefix, root=REPO):
    """T263's reading of one session of `phase` (the model's arm letter set for the readers it shares)."""
    keep = A.LETTER
    A.LETTER = MODELS[phase][1]
    try:
        s = R.session(prefix, root)
        for v in s.values():                                  # T262-4: the writer must write to the phase's end in every busy phase
            cot = A._text(os.path.join(root, "logs", f"cotenant_{v['arm']}.log")) or ""
            if CAPPED in cot:
                v["bad"].append("the writer stopped by itself inside a phase (its cap)")
        return s
    finally:
        A.LETTER = keep


def pooled_pair(sessions, a, b, sel=lambda i: True, blk=25, n=400, seed=262):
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


def two_agree(sessions):
    """The registered rule for stopping at two sessions (11-17): every session alone reads D1 FOLLOWS and D2 HOLDS with no arm NOT READ,
    and the sessions name the same fastest policy over the whole run. Returns (agree, [each session's (d1, d2, fastest)])."""
    own = []
    for s in sessions:
        rr = R.reading(s)
        own.append((rr["d1"], rr["d2"], min(s, key=lambda k: s[k]["whole"]) if s else None))
    ok = len(own) >= 2 and all(o[0] == "FOLLOWS" and o[1] == "HOLDS" for o in own) and len({o[2] for o in own}) == 1
    return ok, own


def model_reading(phase, root=REPO):
    name, _, prefixes = MODELS[phase]
    sessions = [one_session(phase, p, root) for p in prefixes]
    # AMENDED 11-17 (the user: "let's keep two sessions per model if they are fully agree ... run the third session if the results
    # might not be that what we expected"): a third session with no arm banked is not waited for -- the first two are read.
    if len(sessions) == 3 and not sessions[2] and all(sessions[:2]):
        sessions, prefixes = sessions[:2], prefixes[:2]
    r = {"model": name, "sessions": list(prefixes), "have": [sorted(s) for s in sessions], "d1": "RUNNING", "d2": "RUNNING", "means": {}, "cond": {}, "pairs": {},
         "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for s in sessions for v in s.values() if v["bad"]]}
    for k in KINDS:
        v = [s[k]["whole"] for s in sessions if k in s]
        if v:
            r["means"][k] = (statistics.mean(v), v)
            r["cond"][k] = {c: statistics.mean([s[k]["cond"][c] for s in sessions if k in s and s[k]["cond"][c] is not None] or [float("nan")]) for c in "qscb"}
    for a in ("s", "x"):
        for b in KINDS:
            if a != b:
                r["pairs"][a + b] = {"whole": pooled_pair(sessions, a, b), **{c: pooled_pair(sessions, a, b, lambda i, c=c: R.cond_of(i) == c) for c in "qscb"},
                                     "settled": pooled_pair(sessions, a, b, SETTLED),
                                     **{c + "_settled": pooled_pair(sessions, a, b, lambda i, c=c: R.cond_of(i) == c and SETTLED(i)) for c in "qscb"}}
    if not all(all(k in s for k in KINDS) for s in sessions):
        return r
    r["agree"] = two_agree(sessions)
    if r["not_read"]:
        r["d1"] = r["d2"] = "NOT READ"
        return r
    best = min(("n", "a", "h", "e", "q"), key=lambda k: r["means"][k][0]); d = r["pairs"]["s" + best]["whole"]; r["best"] = best
    r["d1"] = "NOT READ" if d is None else ("BEHIND" if d[0] > 2 * d[1] else "FOLLOWS")
    fx = min(("n", "a"), key=lambda k: r["means"][k][0]); d = r["pairs"]["x" + fx]["whole"]; r["fixed"] = fx
    r["d2"] = "NOT READ" if d is None else ("LOSES" if d[0] > 2 * d[1] else "HOLDS")
    return r


def report(root=REPO, out=print, only=None):
    out("T262 / T265: one run whose load changes, a model at a time (registered 11-17; TTFT per request, s; ten phases of 200: " + " ".join(R.SCHEDULE) + ")")
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    res = {}
    for phase in ([only] if only else MODELS):
        r = model_reading(phase, root); res[phase] = r
        out(f"  {r['model']} (sessions {' '.join(r['sessions'])}; arms banked a session: {[len(h) for h in r['have']]})")
        for k in KINDS:
            if k in r["means"]:
                m, v = r["means"][k]
                out(f"    {k} {NAMES[k]}: whole {m:.2f} ({', '.join('%.2f' % x for x in v)}) | " + "  ".join(f"{COND[c]} {r['cond'][k][c]:.2f}" for c in "qscb"))
        for key in ("sh", "sq", "sa", "sn", "se", "sx", "xa", "xn"):
            v = r["pairs"].get(key)
            if v and v["whole"]:
                out(f"    {key[0]} - {key[1]}: whole {pm(v['whole'])} | " + "  ".join(f"{COND[c]} {pm(v[c])}" for c in "qscb"))
                out(f"        settled only: whole {pm(v['settled'])} | " + "  ".join(f"{COND[c]} {pm(v[c + '_settled'])}" for c in "qscb"))
        for nr in r["not_read"]:
            out("    NOT READ " + nr)
        if "agree" in r:
            out(f"    the sessions alone (D1, D2, fastest): {r['agree'][1]} -- " + ("THEY AGREE: two sessions stand" if r["agree"][0] and len(r["sessions"]) == 2
                else "they agree" if r["agree"][0] else "THEY DO NOT AGREE AS EXPECTED: the third session runs"))
        out(f"    D1 THE FULL SYSTEM: {r['d1']}" + (f" (the best baseline: {NAMES[r['best']]})" if "best" in r else "") + f"   D2 DECISION 1: {r['d2']}")
    return res


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--session" in argv:
        i = argv.index("--session"); phase, prefix = argv[i + 1], argv[i + 2]
        keep = A.LETTER; A.LETTER = MODELS[phase][1]
        try:
            R.report(prefix)
        finally:
            A.LETTER = keep
        return 0
    jf = None
    if "--json" in argv:
        i = argv.index("--json"); jf = argv[i + 1]
    only = argv[argv.index("--model") + 1] if "--model" in argv else None
    if only is not None and only not in MODELS:
        print("--model must be one of " + " ".join(MODELS)); return 2
    res = report(only=only)
    if jf:
        with open(jf, "w") as fh:
            json.dump(res, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
