#!/usr/bin/env python3
"""T292 -- Kimi's Mooncake traces (multi-turn chat and tool-agent) on Qwen3-8B and Mistral-7B (Llama-3.1-8B selectable), in the
current setting: the T500, the reading SSD-busy job, up to 16 clients, ten phases of 200 (q s c b q c s q b q). Registered in
docs/notes/mooncake_traces_two_models_2026-12-27.md (a DRAFT until the pilot and the user's decisions; no session is registered
here before it reads BINDING). The runner: experiments/mooncake_traces_chat_and_agents/run_mooncake_traces_two_models.sh.

Arms, whichever a session ran (n always): s both decisions with the preload at arrival, b = s + the two fixes of the fix test
(the GPU's own prefix is no CPU part; a declined request stays declined), e the offline estimate, a always load, n never load.

The readings, a model and a trace at a time, POOLED over its sessions (TTFT per request joined by index within a session; +- the
25-request block standard error over all the sessions' blocks; a bar is two standard errors):
  T1  OURS OVER THE WHOLE RUN, for each of s and b that ran, against the best baseline that ran (by pooled mean):
      LEADS if ours - best < 0 beyond the bar, FOLLOWS within it, BEHIND beyond it the other way. FAILS IF BEHIND.
  T2  THE TWO FIXES WHERE THE SSD IS BUSY (only with s and b): b - s over the SSD-busy and both-busy phases < 0 beyond the bar ->
      MET; NOT MET otherwise.
  T3  THE TWO FIXES WHERE IT IS CALM (only with s and b): b - s over the quiet and CPU-busy phases not above the bar -> MET;
      NOT MET (worse) otherwise. FAILS IF worse.
  NOT READ: an arm failed one of the main run's checks (banners, switches, the other jobs against the schedule, the SSD-busy job
      not the reading one), ours lacks the no-probe banner, a fix banner on an arm other than b (or missing on b), or the arms
      of a session ran at different windows. RUNNING: an arm missing.
  A FURTHER SESSION (technical trigger only, never who won): an arm NOT READ, or two sessions whose ours - best differ by more
      than two of their combined standard errors.
Described beside: per condition the pooled means, ours against each baseline, the settled requests alone.

    tools/analysis/analyze_mooncake_traces_two_models.py --session MODEL conv|tool PREFIX [PREFIX ...]   the readings of these sessions
    tools/analysis/analyze_mooncake_traces_two_models.py --pilot MODEL conv|tool PREFIX                   a pilot (s, n; q s q): NOT A RESULT
    tools/analysis/analyze_mooncake_traces_two_models.py --rate ARM                                       the measuring step's two medians
    tools/analysis/analyze_mooncake_traces_two_models.py [--json FILE]                                    every registered session
"""
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_changing_load as T  # noqa: E402
import analyze_mooncake_traces as M  # noqa: E402
import analyze_heavy_writer_second_ssd as S2  # noqa: E402
import analyze_mooncake_traces_fix as F  # noqa: E402

R, A, REPO, COND = T.R, T.A, T.REPO, T.COND
MODELS = {"llama31": ("Llama-3.1-8B", "v"), "qwen3": ("Qwen3-8B", "w"), "mistral": ("Mistral-7B", "m")}
TRACES = {"conv": "the Mooncake conversation trace (multi-turn chat)", "tool": "the Mooncake tool-agent trace"}
ARMS = ("s", "b", "e", "a", "n")
OURS, BASES = ("s", "b"), ("e", "a", "n")
NAMES = {"s": "both decisions, the preload at arrival", "b": "s + the two fixes", "e": "the offline estimate", "a": "always load",
         "n": "never load"}
SESSIONS = {("qwen3", "conv"): ["lm_tcq1"], ("qwen3", "tool"): ["lm_ttq1"],   # (model, trace) -> prefixes; registered 12-28 (BINDING)
            ("mistral", "conv"): ["lm_tcm1"], ("mistral", "tool"): ["lm_ttm2"]}   # 01-01: lm_ttm1 saved no arm; the session runs again as lm_ttm2 (the note's amendment)
PILOT_SCHEDULE = ("q", "s", "q")
BUSY, CALM = F.BUSY, F.CALM


def one_session(model, prefix, root=REPO, schedule=R.SCHEDULE):
    """The main run's per-arm reading of the arms that ran (b checked as s plus the two fix banners), under the reading SSD-busy
    job, with the window, no-probe and fix-banner checks."""
    keep = (A.LETTER, R.KINDS, dict(R.WANT), dict(R.TH.BANNERS), os.environ.get("RLKV_COTENANT_SSD_JOB"))
    want_s, never_s = R.B.S_BANNERS
    A.LETTER = MODELS[model][1]; R.KINDS = ARMS; R.WANT["b"] = R.WANT["s"]
    R.TH.BANNERS["b"] = (tuple(want_s) + F.FIX_BANNERS, tuple(x for x in never_s if x not in F.FIX_BANNERS))
    os.environ["RLKV_COTENANT_SSD_JOB"] = "reads"
    try:
        s = {k: v for k, v in R.session(prefix, root, schedule).items() if k in ARMS}
    finally:
        A.LETTER, R.KINDS = keep[0], keep[1]
        R.WANT.clear(); R.WANT.update(keep[2]); R.TH.BANNERS.clear(); R.TH.BANNERS.update(keep[3])
        if keep[4] is None:
            os.environ.pop("RLKV_COTENANT_SSD_JOB", None)
        else:
            os.environ["RLKV_COTENANT_SSD_JOB"] = keep[4]
    wins = {k: M.window_of(v["arm"], root) for k, v in s.items()}
    for k, v in s.items():
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{v['arm']}.log")) or ""
        if k in OURS and M.NOPROBE not in serve:
            v["bad"].append(f"the no-probe banner is missing on {k}")
        if k != "b" and any(x in serve for x in F.FIX_BANNERS):
            v["bad"].append(f"a fix banner on {k}")
        if len(set(wins.values())) > 1:
            v["bad"].append(f"the session's arms ran at different windows {sorted(set(map(str, wins.values())))}")
        v["window"] = wins[k]
    return s


def t1(d):
    """T1 on (mean, SE) of ours - the best baseline."""
    return "NOT READ" if d is None else ("LEADS" if d[0] < -2 * d[1] else ("FOLLOWS" if d[0] <= 2 * d[1] else "BEHIND"))


def further_session(sessions, ours, best):
    """The technical trigger between two sessions: ours - best differing by more than two combined standard errors."""
    d = [R.paired(s[ours]["by"], s[best]["by"]) for s in sessions[:2] if ours in s and best in s]
    if len(d) == 2 and None not in d and abs(d[0][0] - d[1][0]) > 2 * (d[0][1] ** 2 + d[1][1] ** 2) ** 0.5:
        return f"{ours} - {best} differs between the sessions by more than their noise ({d[0][0]:+.2f} +- {d[0][1]:.2f} against {d[1][0]:+.2f} +- {d[1][1]:.2f})"
    return None


def reading(model, trace, prefixes, root=REPO, schedule=R.SCHEDULE):
    ss = [one_session(model, p, root, schedule) for p in prefixes]
    ran = [k for k in ARMS if any(k in s for s in ss)]
    r = {"model": MODELS[model][0], "trace": TRACES[trace], "sessions": list(prefixes), "have": [sorted(s) for s in ss], "arms": ran,
         "means": {}, "cond": {}, "pairs": {}, "T1": {}, "T2": None, "T3": None, "further": [],
         "windows": sorted({v.get("window") for s in ss for v in s.values()} - {None}),
         "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for s in ss for v in s.values() if v["bad"]]}
    for k in ran:
        v = [s[k]["whole"] for s in ss if k in s]
        r["means"][k] = (statistics.mean(v), v)
        r["cond"][k] = {c: (lambda x: statistics.mean(x) if x else None)([s[k]["cond"][c] for s in ss if k in s and s[k]["cond"][c] is not None])
                        for c in "qscb"}
    for o in OURS:
        for b in BASES:
            if o in ran and b in ran:
                r["pairs"][o + b] = {"whole": T.pooled_pair(ss, o, b),
                                     **{c: T.pooled_pair(ss, o, b, lambda i, c=c: R.cond_of(i, schedule) == c) for c in "qscb"},
                                     "settled": T.pooled_pair(ss, o, b, T.SETTLED)}
    both = "s" in ran and "b" in ran
    if both:
        r["pairs"]["bs"] = {"whole": T.pooled_pair(ss, "b", "s"), "busy": T.pooled_pair(ss, "b", "s", lambda i: R.cond_of(i, schedule) in BUSY),
                            "calm": T.pooled_pair(ss, "b", "s", lambda i: R.cond_of(i, schedule) in CALM),
                            **{c: T.pooled_pair(ss, "b", "s", lambda i, c=c: R.cond_of(i, schedule) == c) for c in "qscb"}}
    complete = bool(ss) and "n" in ran and any(o in ran for o in OURS) and all(sorted(s) == sorted(ran) for s in ss)
    state = "RUNNING" if not complete else ("NOT READ" if r["not_read"] else None)
    bases = [b for b in BASES if b in ran]
    if bases:
        r["best"] = min(bases, key=lambda k: r["means"][k][0])
    for o in OURS:
        if o in ran:
            r["T1"][o] = state or t1(r["pairs"][o + r["best"]]["whole"])
            if complete and len(ss) >= 2:
                w = further_session(ss, o, r["best"])
                if w:
                    r["further"].append(w)
    if both:
        v = F.verdicts(r["pairs"]["bs"]["busy"], r["pairs"]["bs"]["calm"], None)
        r["T2"], r["T3"] = state or v["B1"], state or v["B2"]
    if complete and r["not_read"]:
        r["further"] = ["an arm is NOT READ"] + r["further"]
    return r


def report(model, trace, prefixes, root=REPO, out=print, pilot=False):
    schedule = PILOT_SCHEDULE if pilot else R.SCHEDULE
    r = reading(model, trace, prefixes, root, schedule)
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    cm = lambda v: "--" if v is None else f"{v:.2f}"  # noqa: E731
    conds = [c for c in "qscb" if c in schedule]
    out(f"T292 {r['trace']} on {r['model']} (registration docs/notes/mooncake_traces_two_models_2026-12-27.md; TTFT per request, s; "
        f"phases of 200: {' '.join(schedule)}; sessions {' '.join(r['sessions'])}; window {r['windows'] or '--'}; arms banked a session: {r['have']})")
    if pilot:
        out("  A PILOT, NOT A RESULT: it shows that the model serves the trace at this window and that the checks pass; no reading is made")
    for k in r["arms"]:
        m, v = r["means"][k]
        out(f"    {k} {NAMES[k]}: whole {m:.2f} ({', '.join('%.2f' % x for x in v)}) | " + "  ".join(f"{COND[c]} {cm(r['cond'][k][c])}" for c in conds))
    for key, v in r["pairs"].items():
        if key == "bs":
            out(f"    b - s: whole {pm(v['whole'])} | busy (SSD + both) {pm(v['busy'])} | calm (quiet + CPU) {pm(v['calm'])} | " + "  ".join(f"{COND[c]} {pm(v[c])}" for c in conds))
        else:
            out(f"    {key[0]} - {key[1]}: whole {pm(v['whole'])} | " + "  ".join(f"{COND[c]} {pm(v[c])}" for c in conds) + f" | settled {pm(v['settled'])}")
    for nr in r["not_read"]:
        out("    NOT READ " + nr)
    if pilot:
        return r
    for o, v in r["T1"].items():
        out(f"    T1 OURS OVER THE WHOLE RUN, arm {o}: {v}" + (f" (the best baseline: {NAMES[r['best']]})" if "best" in r else ""))
    if r["T2"] is not None:
        out(f"    T2 THE TWO FIXES WHERE THE SSD IS BUSY: {r['T2']}")
        out(f"    T3 THE TWO FIXES WHERE IT IS CALM: {r['T3']}")
    for w in r["further"]:
        out("    A FURTHER SESSION (technical trigger): " + w)
    return r


def rate(arm, root=REPO):
    """The measuring step's reading: the medians over the arm's first 250 requests (analyze_heavy_writer_second_ssd.offc, the procedure that gave Llama-3.1 its values)."""
    c = S2.offc(arm, root)
    if c is None:
        return "NONE (fewer than 30 decisions or 10 measured reads in the arm's first 250 requests)"
    return f"T292_P_US={c[0]} T292_RS={c[1]}  (us a token; MB/s -- the runner's table)"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--rate"]:
        if len(argv) != 2:
            print("usage: --rate ARM"); return 2
        print(rate(argv[1])); return 0
    if argv[:1] in (["--session"], ["--pilot"]):
        if len(argv) < 4 or argv[1] not in MODELS or argv[2] not in TRACES or (argv[0] == "--pilot" and len(argv) != 4):
            print(f"usage: {argv[0]} qwen3|mistral|llama31 conv|tool PREFIX" + (" [PREFIX ...]" if argv[0] == "--session" else "")); return 2
        report(argv[1], argv[2], argv[3:], pilot=argv[0] == "--pilot")
        return 0
    jf = argv[argv.index("--json") + 1] if "--json" in argv else None
    if not SESSIONS:
        print("T292: no session is registered yet (the registration is a DRAFT); use --session MODEL TRACE PREFIX"); return 0
    res = {f"{m}_{t}": report(m, t, p) for (m, t), p in SESSIONS.items()}
    if jf:
        with open(jf, "w") as fh:
            json.dump(res, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
