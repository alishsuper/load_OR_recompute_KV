#!/usr/bin/env python3
"""T258 (registered 2026-11-16, docs/notes/t258_load_sweep_2026-11-16.md): a load sweep on one SSD, Llama-3.1-8B on the Crucial --
T241's runner and setting (hiloc4800T3L, 1,000 requests an arm, up to 16 clients, B = 4, CPU tier 4 GB a rank, LMCache's disk 200 GB
a rank) at FOUR LOAD LEVELS: L = 0, 1, 2 and 3 other jobs on the SSD, each one T241's writer (430 GB a start, not paced, starting at
completions 250 and 750, fixed work). Four arms a level: n always recompute, a always load (LMCache as shipped), x decision 1 at the
current rate, s = x + decision 2's rate variant (the throughput rule, 2 GB pinned). One session in four level blocks: lm_ls0 (L = 0),
lm_ls1, lm_ls2, lm_ls3, each forward (n a x s), levels ascending.

Why (the user, 11-15: "if SSD is fast (like Kingston) we can always give it a lot of load to make it slow, right? so in this case our
method would pay?"; 11-16: "so we have the data to compare with when we get a new SSD"): T241 (L = 1 on the Crucial, three sessions)
put always load behind always recompute (21.70 against 18.58 s) and decision 1 ahead of both (15.68 s); T254 (the Kingston, L = 1,
one session, described) found loads still cheap beside one writer (always load 13.16 s, decision 1 13.49 s, always recompute 19.54
s). The sweep asks where, on one drive, the better fixed policy changes and whether decision 1 follows the better one at every level.

REGISTERED before any arm (one session: every difference is within a run, +- the 25-request block standard error; there is no error
bar across sessions, and a single block is the first look, not a confirmation):
  CHECKS: every arm's banners as T241 / T242 read them (n: min_retrieve_tokens 8192 and no rule; a: no rule, no probe, no preload,
  min_retrieve_tokens 0; x: the rule and the current rate, no preload; s: the rule, the current rate and the rate rule, neither the
  drive gate nor the outcome gate, pinned bytes above 0 and at most 2 GB); at L >= 1 EVERY writer of the arm ran T241's check (2
  starts, each 430 GB +-2 %, no overlap); at L = 0 no writer log exists. An arm failing a check is NOT READ.
  PER LEVEL: the whole-run mean of each arm; the means while any writer wrote and while none did (by request index, from the
  writers' own ON / stop feed counts; at L = 0 every request is quiet); x - n, x - a, s - x, s - a per request joined by id;
  decision 1's loaded share of the cached prefixes while a writer wrote and while none did; the writers' seconds a start; the drive's
  reference (T258 REF) and its throttled seconds (thermal before / after) for every arm.
  THE BETTER FIXED POLICY at a level is the one of n and a with the lower whole-run mean; "x behind it" is x - better, paired.
  OUTCOMES:
    NOT READ       -- an arm of the 16 failed a check or is missing (named); nothing below is read.
    TRACKS THE LOWER -- at every level x - better is not more than two standard errors above zero.
    DOES NOT TRACK -- at some level x - better is more than two standard errors above zero (the level is named).
  And, read with either: CROSSOVER -- the lowest level at which a is no longer the better fixed policy (n's mean below a's), with
  x - n and x - a on each side of it; "none in 0-3" if a is better at every level or n at every level.
  Decision 2's rate variant is described (s - x, s - a per level), no bar.
  Expected by the author before the run: a the better fixed policy at L = 0 and n from L = 1 (T241), so CROSSOVER at 1; TRACKS THE
  LOWER about 70 % (x was ahead of both at L = 1 in all of T241's sessions; at L = 0 it should load everything and tie a; at L = 2
  and 3 recompute gets no cheaper and loads only dearer, so x should recompute more and stay near n or ahead of it).

usage: tools/t258_analysis.py [--json PATH]
"""
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_heavy_writer_llama31 as TH  # noqa: E402
import analyze_heavy_writer_second_ssd as TK  # noqa: E402

A = TH.A
REPO = TH.REPO
REGISTRATION = __doc__.split("REGISTERED", 1)[1].split("usage:", 1)[0].strip()
LEVELS = ((0, "lm_ls0"), (1, "lm_ls1"), (2, "lm_ls2"), (3, "lm_ls3"))
KINDS = ("n", "a", "x", "s")
NAMES = {"n": "always recompute", "a": "always load", "x": "decision 1", "s": "decision 1 + rate variant"}
LETTER, STATE = "v", "s16b4"
PIN_CAP = 2 << 30
BANNERS = {"n": TH.BANNERS["n"], "a": TH.BANNERS["a"], "x": TH.BANNERS["x"],
           "s": (TH.RULE + ("PREFETCH RATE RULE ACTIVE",), ("PREFETCH DRIVE GATE ACTIVE", "PREFETCH OUTCOME GATE ACTIVE"))}
MIN_RETRIEVE = dict(TH.MIN_RETRIEVE)
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) .*?class=(\w+)")
_REF = re.compile(r"T258 REF (\S+): write_mbps=(\d+) read_mbps=(\d+)")
_TH0 = re.compile(r"=== (\S+) START .*?thermal_before: t1=(\d+) t2=(\d+)")
_TH1 = re.compile(r"(\S+) client exit .*?thermal_after: t1=(\d+) t2=(\d+)")


def arm_name(prefix, k):
    return f"{prefix}{LETTER}{k}_{STATE}"


def writer_logs(arm, level, root=REPO):
    """The L writer logs of an arm: job 1 keeps T241's name, jobs 2 and 3 carry their number."""
    return [os.path.join(root, "logs", f"cotenant_{arm}.log" if k == 1 else f"cotenant_{arm}_{k}.log") for k in range(1, level + 1)]


def any_writer(texts):
    """A selector: was ANY writer of the arm writing when request i completed? The union of the writers' spans (T241's per writer)."""
    sels = [TH.writer_running(t) for t in texts]
    return lambda i: any(f(i) for f in sels)


def decisions(serve, sel):
    """Decision 1's cached prefixes while sel(i) holds and while it does not: (hits, loaded, loaded share %)."""
    rows = [(int(i), int(h), c) for i, h, c in _DEC.findall(serve or "")]
    out = {}
    for name, f in (("writing", sel), ("quiet", lambda i: not sel(i))):
        v = [r for r in rows if r[1] > 0 and f(r[0])]
        loaded = sum(1 for r in v if r[2] != "recompute")
        out[name] = (len(v), loaded, (100.0 * loaded / len(v)) if v else None)
    return out


def chain_text(prefix, root=REPO):
    return A._text(os.path.join(root, "logs", f"t258_load_sweep_{prefix[3:]}llama31_chain.log")) or ""


def reference(prefix, root=REPO):
    """{arm: (write MB/s, read MB/s)} from the runner's T258 REF lines."""
    return {m.group(1): (int(m.group(2)), int(m.group(3))) for m in _REF.finditer(chain_text(prefix, root))}


def throttling(prefix, root=REPO):
    """{arm: (T1 seconds, T2 seconds) during the arm} from T241's thermal stamps."""
    text = chain_text(prefix, root)
    b = {m.group(1): (int(m.group(2)), int(m.group(3))) for m in _TH0.finditer(text)}
    a = {m.group(1): (int(m.group(2)), int(m.group(3))) for m in _TH1.finditer(text)}
    return {k: (a[k][0] - b[k][0], a[k][1] - b[k][1]) for k in b if k in a}


def session(prefix, level, root=REPO):
    """{kind: {...}} for the arms of one level block that have a result file."""
    out = {}
    for k in KINDS:
        arm = arm_name(prefix, k)
        by = A.ttft_by_index(arm, root)
        if by is None:
            continue
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
        logs = writer_logs(arm, level, root)
        texts = [A._text(p) or "" for p in logs]
        bad, writers = [], []
        for n_, p in enumerate(logs, 1):
            w = TH.writer(p)
            writers.append(w)
            if not w["ok"]:
                bad.append(f"writer {n_}: {w['why']}")
        if level == 0 and os.path.exists(os.path.join(root, "logs", f"cotenant_{arm}.log")):
            bad.append("a writer log exists at level 0")
        want, never = BANNERS[k]
        bad += [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
        if k == "s":
            pb = TK.pinned_bad(TH.counter(serve, "pf_pinned_bytes"), PIN_CAP)
            if pb:
                bad.append(pb)
        if k in MIN_RETRIEVE:
            mr = sorted({int(x) for x in re.findall(r"'min_retrieve_tokens': (\d+)", serve)})
            if mr != [MIN_RETRIEVE[k]]:
                bad.append(f"min_retrieve_tokens {mr}, registered {MIN_RETRIEVE[k]}")
        sel = any_writer(texts) if level else (lambda i: False)
        on = [t for i, t in by.items() if sel(i)]; off = [t for i, t in by.items() if not sel(i)]
        out[k] = {"arm": arm, "by": by, "whole": statistics.mean(by.values()),
                  "writing": statistics.mean(on) if on else None, "quiet": statistics.mean(off) if off else None,
                  "bad": bad, "secs": [w["secs"] for w in writers], "dec": decisions(serve, sel) if k in "xs" else None}
    return out


def reading(sessions):
    """The registered reading over {level: session()}."""
    r = {"levels": {}, "not_read": [], "outcome": "RUNNING", "crossover": None, "behind": {}}
    for level, s in sessions.items():
        for k, v in s.items():
            if v["bad"]:
                r["not_read"].append(f"{v['arm']}: {'; '.join(v['bad'])}")
        row = {"means": {k: s[k]["whole"] for k in s}}
        if "n" in s and "a" in s:
            better = "n" if s["n"]["whole"] < s["a"]["whole"] else "a"
            row["better"] = better
            if "x" in s:
                row["x_better"] = TH.paired(s["x"]["by"], s[better]["by"])
        for a, b in (("x", "n"), ("x", "a"), ("s", "x"), ("s", "a")):
            if a in s and b in s:
                row[a + b] = TH.paired(s[a]["by"], s[b]["by"])
        r["levels"][level] = row
    full = all(level in sessions and all(k in sessions[level] for k in KINDS) for level, _ in LEVELS)
    if not full:
        return r
    if r["not_read"]:
        r["outcome"] = "NOT READ"
        return r
    behind = {lv: row["x_better"] for lv, row in r["levels"].items() if row.get("x_better") and row["x_better"][0] > 2 * row["x_better"][1]}
    r["behind"] = behind
    r["outcome"] = "DOES NOT TRACK" if behind else "TRACKS THE LOWER"
    lv_n = [lv for lv, _ in LEVELS if r["levels"][lv]["better"] == "n"]
    if lv_n and len(lv_n) < len(LEVELS):
        r["crossover"] = min(lv_n)
    return r


def report(root=REPO, out=print):
    out("T258: the load sweep on one SSD, Llama-3.1-8B on the Crucial (registered 11-16; whole-run TTFT per request, s)")
    out("  " + REGISTRATION.replace("\n", "\n  "))
    sessions = {}
    for level, prefix in LEVELS:
        s = session(prefix, level, root)
        if s:
            sessions[level] = s
    r = reading(sessions)
    fmt = lambda v: "--" if v is None else f"{v:.2f}"  # noqa: E731
    pfmt = lambda d: "--" if not d else f"{d[0]:+.2f} +- {d[1]:.2f}"  # noqa: E731
    for level, prefix in LEVELS:
        s = sessions.get(level)
        if not s:
            out(f"  level {level} ({prefix}): no arm yet"); continue
        ref, th = reference(prefix, root), throttling(prefix, root)
        out(f"  level {level} ({prefix}): " + "  ".join(f"{k} {fmt(s[k]['whole'])}" for k in KINDS if k in s))
        for k in KINDS:
            if k not in s:
                continue
            v = s[k]; d = v["dec"]
            out(f"    {k} {NAMES[k]}: writing {fmt(v['writing'])}  quiet {fmt(v['quiet'])}  writers' s a start {v['secs']}  "
                f"reference {ref.get(v['arm'], '--')}  throttled (T1, T2) {th.get(v['arm'], '--')}"
                + (f"  loaded writing {d['writing'][1]} of {d['writing'][0]}, quiet {d['quiet'][1]} of {d['quiet'][0]}" if d else ""))
        row = r["levels"][level]
        out(f"    better fixed: {row.get('better', '--')}   x - better {pfmt(row.get('x_better'))}   x - n {pfmt(row.get('xn'))}   "
            f"x - a {pfmt(row.get('xa'))}   s - x {pfmt(row.get('sx'))}   s - a {pfmt(row.get('sa'))}")
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    if r["outcome"] in ("TRACKS THE LOWER", "DOES NOT TRACK"):
        out("  CROSSOVER: " + (f"at level {r['crossover']}" if r["crossover"] is not None else "none in 0-3"))
        if r["behind"]:
            out("  behind the better fixed policy at level(s): " + ", ".join(str(lv) for lv in sorted(r["behind"])))
    out(f"OUTCOME: {r['outcome']}   (ONE SESSION: within-run differences, no error bar across sessions)")
    return sessions, r


def to_json(sessions, r):
    lv = {str(level): {k: {kk: vv for kk, vv in v.items() if kk != "by"} for k, v in s.items()} for level, s in sessions.items()}
    return {"levels": lv, "reading": {"levels": {str(k): v for k, v in r["levels"].items()}, "not_read": r["not_read"], "outcome": r["outcome"],
                                      "crossover": r["crossover"], "behind": {str(k): v for k, v in r["behind"].items()}},
            "names": NAMES, "sessions": dict((str(lv_), p) for lv_, p in LEVELS)}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    path = None
    if "--json" in argv:
        i = argv.index("--json"); path = argv[i + 1]
    sessions, r = report()
    if path:
        with open(path, "w") as fh:
            json.dump(to_json(sessions, r), fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
