#!/usr/bin/env python3
"""T262 / T265 (registered 11-17 in docs/notes/changing_load_three_models_2026-11-17.md, before any of their arms): ONE RUN WHOSE LOAD CHANGES, A
MODEL AT A TIME. T263's setting, schedule (ten phases of 200: q s c b q c s q b q), seven arms (s h x q e a n) and checks; three sessions
a model (forward, reverse, forward): Llama-3.1-8B = T266 (lm_dw1-3), Qwen3-8B = T262 (lm_dn4-6), Mistral-7B-v0.3 = T265 (lm_dn7-9).
THE WRITER WRITES FOR THE WHOLE BUSY PHASE (T262-4): an arm whose writer stopped by itself is NOT READ.

The bars, a model at a time, POOLED over its sessions (TTFT per request joined by id within a session; the 25-request block standard
error over all the sessions' blocks):
  D1, THE FULL SYSTEM OVER THE WHOLE RUN: FOLLOWS if s is not behind the best of n a h e q (by pooled mean) by more than two standard
      errors; BEHIND otherwise.
  D2, DECISION 1 OVER THE WHOLE RUN: HOLDS if x is not behind the better of n and a by more than two standard errors; LOSES otherwise.
  NOT READ: an arm of a session failed one of T263's checks. RUNNING: a session or an arm is missing.
SESSIONS (amended 11-17, before session 1's first arm banked): TWO sessions a model (forward, reverse), fixed before any data. A third
runs only on a TECHNICAL trigger, never on who won: an arm NOT READ, the drive throttled during an arm, or the two sessions differ by
more than their own noise on a registered pair. Then the three are pooled. Described beside: per condition the pooled means, s against each baseline, the sessions' own values and how many agree in sign; the
same pairs over the SETTLED requests alone (without the first 25 after each change).

    tools/analysis/analyze_changing_load.py [--model llama31|qwen3|mistral] [--json FILE]   every model's registered sessions, or one model's
    tools/analysis/analyze_changing_load.py --session PHASE PREFIX                          one session, as T263's reader prints it (the runner's end line)
"""
import json
import os
import random
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_changing_load_pilot as R  # noqa: E402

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
            if phase != "llama31":                            # T262-5: T267's fix on x q s (Llama-3.1-8B's T266 ran without it)
                serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{v['arm']}.log")) or ""
                np_on = "SCHED NO PROBE ON A BUSY DRIVE ACTIVE" in serve
                if np_on != (v["arm"].split("_")[1][-1] in "xqs"):
                    v["bad"].append(f"the no-probe banner {'present' if np_on else 'missing'}, registered on x q s only (T262-5)")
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


def throttled(prefix, phase, root=REPO):
    """Arms of a session during which the drive's thermal-throttle seconds grew (the chain log's thermal_before / thermal_after)."""
    t = A._text(os.path.join(root, "logs", f"t262_dynamic_{prefix[3:]}{phase}_chain.log")) or ""
    out = []
    for arm, b1, b2, a1, a2 in re.findall(r"=== (\S+) START .*?thermal_before: t1=(\d+) t2=(\d+).*?\1 client exit .*?thermal_after: t1=(\d+) t2=(\d+)", t, re.S):
        if int(a1) > int(b1) or int(a2) > int(b2):
            out.append(f"{arm}: the drive throttled ({int(a1) - int(b1)} s T1, {int(a2) - int(b2)} s T2)")
    return out


def two_sound(sessions, extra=()):
    """The registered rule (11-17, the user: "I like this rule"): TWO sessions a model, fixed before any data. A third runs only on a
    TECHNICAL trigger, never on who won: an arm NOT READ, the drive throttled during an arm, or the two sessions differ by more than
    their own noise on a registered pair (|d1 - d2| > 2 sqrt(se1^2 + se2^2) for s - the best baseline or x - the better fixed policy,
    both named by the pooled means). Returns (sound, [reasons])."""
    why = [f"{v['arm']}: {'; '.join(v['bad'])}" for s in sessions for v in s.values() if v["bad"]] + list(extra)
    if len(sessions) >= 2 and all(all(k in s for k in KINDS) for s in sessions):
        mean = lambda k: statistics.mean(s[k]["whole"] for s in sessions)  # noqa: E731
        best = min(("n", "a", "h", "e", "q"), key=mean); fx = min(("n", "a"), key=mean)
        for a, b in (("s", best), ("x", fx)):
            d = [R.paired(s[a]["by"], s[b]["by"]) for s in sessions[:2]]
            if None not in d and abs(d[0][0] - d[1][0]) > 2 * (d[0][1] ** 2 + d[1][1] ** 2) ** 0.5:
                why.append(f"{a} - {b} differs between the sessions by more than their noise ({d[0][0]:+.2f} +- {d[0][1]:.2f} against {d[1][0]:+.2f} +- {d[1][1]:.2f})")
    return (not why and len(sessions) >= 2), why


def model_reading(phase, root=REPO):
    name, _, prefixes = MODELS[phase]
    sessions = [one_session(phase, p, root) for p in prefixes]
    # AMENDED 11-17 (the user: two sessions a model, a third only on a technical trigger -- two_sound): a third session with no arm
    # banked is not waited for -- the first two are read.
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
    r["sound"] = two_sound(sessions, [x for p in prefixes for x in throttled(p, phase, root)])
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
        if "sound" in r:
            out("    TWO SESSIONS STAND (no technical trigger)" if r["sound"][0] else "    A THIRD SESSION RUNS -- " + "; ".join(r["sound"][1]))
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
