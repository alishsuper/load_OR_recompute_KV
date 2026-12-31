#!/usr/bin/env python3
"""T263 (registered 2026-11-16, docs/notes/changing_load_pilot_2026-11-16.md): ONE RUN WHOSE LOAD CHANGES, a pilot, Llama-3.1-8B.
2,000 requests an arm; the other jobs follow ten phases of 200 completions (tools/cotenants/cotenant_schedule.sh): q s c b q c s q b q --
q quiet, s the SSD busy (T241's writer, not paced, up to 430 GB a start), c the CPU busy (T256's job, 44 workers), b both.
Seven arms, one session (lm_d1), in run order: s decision 1 + decision 2's rate variant (every fix of T260 / T261), h always load +
preload (CachedAttention-style), x decision 1, q decision 1 + the plain preload (T260's fixes), e the offline estimate, a always load,
n always recompute.

REGISTERED before the run (TTFT per request joined by id, +- the 25-request block standard error; a request's CONDITION is its
phase by request index, 200 a phase -- the driver switches on completions, so a few requests around each boundary sit on the other
side, the same beside every arm):
  D1, THE FULL SYSTEM OVER THE WHOLE RUN: FOLLOWS if s is not behind the best of the five baselines (n a h e q, by whole-run mean)
      by more than two standard errors; BEHIND otherwise.
  D2, DECISION 1 OVER THE WHOLE RUN: HOLDS if x is not behind the better of n and a by more than two standard errors; LOSES otherwise.
  NOT READ: an arm failed a check -- its banners (T241 / T246 / T256 / T260 / T261's), the switches (the fast split on s h x q e, the
      quiet-drive pricing on s x q, the quiet-drive pay on s only), or the other jobs did not follow the schedule: 4 writer starts
      (phases 1, 3, 6, 8), 3 CPU-job starts (phases 2-3, 5, 8), each writer start wrote at least 50 GB, the CPU at least 85 % busy
      while its job ran. RUNNING: an arm is missing.
Described, no bar (one session, a pilot): per condition (quiet / SSD busy / CPU busy / both) each arm's mean, s against each
baseline, the best policy of the condition; decision 1's loaded share per condition and how many decisions read the drive as quiet;
the preloads s, h and q started per condition; the first 25 requests after each change against the rest of the phase.

    tools/analysis/analyze_changing_load_pilot.py [prefix] [--json FILE]
    tools/analysis/analyze_changing_load_pilot.py --effect ARM | --effect-live ARM       the other jobs against the schedule (exit 1 if not)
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
import analyze_heavy_writer_llama31 as TH  # noqa: E402
import analyze_heavy_writer_mistral as TM  # noqa: E402
import analyze_busy_cpu as B  # noqa: E402

A, REPO = B.A, B.REPO
SESSION = "lm_d1"
KINDS = ("s", "h", "x", "q", "e", "a", "n")
NAMES = dict(B.NAMES)
SCHEDULE = ("q", "s", "c", "b", "q", "c", "s", "q", "b", "q")
PH, NREQ = 200, 2000
COND = {"q": "quiet", "s": "SSD busy", "c": "CPU busy", "b": "both busy"}
FAST, DEVQ, QPAY = "SCHED FAST SPLIT ACTIVE keep=32", "SCHED DEVICE QUIET PRICING ACTIVE", "PREFETCH RATE RULE QUIET-DRIVE PAY ACTIVE"
WANT = {"s": (1, 1, 1), "h": (1, 0, 0), "x": (1, 1, 0), "q": (1, 1, 0), "e": (1, 0, 0), "a": (0, 0, 0), "n": (0, 0, 0)}
W_STARTS, C_STARTS, W_MIN_GB, CPU_MIN = 4, 3, 50.0, 85.0
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ L=\d+ gpu=(\d+) hits=(\d+) .*?class=(\w+)([^\n]*)")


def cond_of(i, schedule=SCHEDULE):
    k = i // PH
    return schedule[k] if 0 <= k < len(schedule) else "q"


def paired(a, b, sel=lambda i: True, blk=25, n=400, seed=263):
    """(mean of a - b over the requests both served and the selector takes, its block-bootstrap SE over 25-request blocks); None if < 30."""
    d = {i: a[i] - b[i] for i in a if i in b and sel(i)}
    if len(d) < 30:
        return None
    blocks = [x for x in ([i for i in range(s, s + blk) if i in d] for s in range(0, NREQ, blk)) if x]
    rng = random.Random(seed)
    bs = [statistics.mean(d[i] for bl in rng.choices(blocks, k=len(blocks)) for i in bl) for _ in range(n)]
    return statistics.mean(d.values()), statistics.stdev(bs)


def starts(schedule=SCHEDULE):
    """(writer start phases, CPU-job start phases) the driver makes for a schedule: a job starts in a phase that wants it when the
    phase before did not (it runs on across a boundary, as tools/cotenants/cotenant_schedule.sh does). Slide 56's schedule gives
    [1, 3, 6, 8] / [2, 5, 8]; T278's q,c,q,c,... gives [] / [1, 3, 5, 7, 9] (12-05)."""
    want_w = [x in ("s", "b") for x in schedule]; want_c = [x in ("c", "b") for x in schedule]
    first = lambda w: [k for k, on in enumerate(w) if on and (k == 0 or not w[k - 1])]  # noqa: E731
    return first(want_w), first(want_c)


READ_MIN_MBPS = 3000.0          # 12-16: the reading job's rate a start; calibrated 4,859 MB/s at 128 threads beside our loads
READ_MIN_ENV = "RLKV_COTENANT_READ_MIN_MBPS"   # 01-01: a session whose reading job has fewer threads registers its own floor


def read_floor():
    """The lowest rate a start of the reading job may have: READ_MIN_MBPS, or the session's own (RLKV_COTENANT_READ_MIN_MBPS, MB/s;
    the sweep over how busy the SSD is sets it by level: beside the CPU job the reading job is slower with fewer threads).
    Anything but a positive number is the default."""
    try:
        v = float(os.environ.get(READ_MIN_ENV) or 0)
    except ValueError:
        v = 0.0
    return v if v > 0 else READ_MIN_MBPS


def ssd_job_bad(cot, want=None):
    """12-16: the SSD-busy job of the driver's log against the session's (RLKV_COTENANT_SSD_JOB: writer unless "reads"; threads
    RLKV_COTENANT_READ_THREADS, default 128), and the reading job's rate a start against read_floor(). [] when they agree."""
    want = want or os.environ.get("RLKV_COTENANT_SSD_JOB") or "writer"
    m = re.search(r"DRIVER START .*?(?: ssd_job=(\S+) read_threads=(\d+))?$", cot or "", re.M)
    if not m:
        return []
    ran, bad = m.group(1) or "writer", []
    if ran != want:
        bad.append(f"the SSD-busy job was '{ran}', the session's is '{want}'")
    if ran == "reads":
        th = os.environ.get("RLKV_COTENANT_READ_THREADS") or "128"
        if m.group(2) != th:
            bad.append(f"the reading job ran {m.group(2)} threads, the session's level is {th}")
        done = None
        for line in cot.splitlines():
            d = re.match(r"DONE (\d+) ([01]) (\d+) ", line)
            if d:
                done = d
                if d.group(2) == "1" or d.group(3) != "0":
                    bad.append(f"the reading job stopped by itself or failed a read (capped {d.group(2)}, errors {d.group(3)})")
            o = re.search(r" SSD OFF at feed \S+ phase \d+ after (\d+) s", line)
            if o and done and int(o.group(1)) >= 30:
                rate = int(done.group(1)) / 1e6 / int(o.group(1))
                if rate < read_floor():
                    bad.append(f"the reading job read {rate:.0f} MB/s in a start, registered at least {read_floor():.0f}")
    return bad


def other_jobs(cot, cpu_csv, live=False, schedule=SCHEDULE):
    """The driver's log against the schedule. Returns {'w_starts', 'c_starts', 'w_gb' [per finished start], 'util', 'bad' [...]}.
    12-05 (T278): the expected starts come from the schedule (default: slide 56's, unchanged); a schedule with no writer phase
    expects no writer start and no writer GB."""
    cot = cot or ""
    w_on = re.findall(r"SSD ON at feed (\d+) phase (\d+)", cot); c_on = re.findall(r"CPU ON at feed (\d+) phase (\d+)", cot)
    gbs = [int(x) / 1e9 for x in re.findall(r"^DONE (\d+)", cot, re.M)]
    spans = [(int(a), int(b)) for a, b in re.findall(r"CPUJOB START t=(\d+).*?CPUJOB END t=(\d+)", cot, re.S)]
    rows = []
    for line in (cpu_csv or "").splitlines()[1:]:
        try:
            t, u = line.split(","); rows.append((int(t), float(u)))
        except ValueError:
            pass
    inside = [u for t, u in rows if any(a + 10 <= t <= b - 5 for a, b in spans)]
    util = statistics.mean(inside) if inside else None
    bad = ssd_job_bad(cot)
    if "CPU JOB DIED" in cot:
        bad.append("the CPU job died inside a phase")
    ws, cs = starts(schedule)
    if not live:
        if len(w_on) != len(ws):
            bad.append(f"{len(w_on)} writer starts, registered {len(ws)}")
        if len(c_on) != len(cs):
            bad.append(f"{len(c_on)} CPU-job starts, registered {len(cs)}")
        if [int(k) for _, k in w_on] != ws[:len(w_on)] or [int(k) for _, k in c_on] != cs[:len(c_on)]:
            bad.append(f"starts in phases {[int(k) for _, k in w_on]} / {[int(k) for _, k in c_on]}, registered {ws} / {cs}")
        if ws and (len(gbs) < len(ws) or min(gbs or [0]) < W_MIN_GB):
            bad.append(f"writer GB a start {[round(g) for g in gbs]}, registered {len(ws)} of at least {W_MIN_GB:.0f}")
        if "DRIVER END" not in cot:
            bad.append("the driver did not end")
    if spans and (util is None or util < CPU_MIN):
        bad.append(f"CPU {'--' if util is None else '%.0f' % util} % busy while its job ran, registered at least {CPU_MIN:.0f} %")
    return {"w_starts": len(w_on), "c_starts": len(c_on), "w_gb": [round(g) for g in gbs], "util": util, "bad": bad}


def decisions(serve):
    """Per condition from the decision lines: hits, loaded, the share with the drive read as quiet (None when no line carries devq)."""
    out = {}
    rows = [(int(i), int(h) - int(g), c, rest) for i, g, h, c, rest in _DEC.findall(serve or "")]
    for c in "qscb":
        v = [r for r in rows if r[1] > 0 and cond_of(r[0]) == c]
        dq = [r for r in v if " devq=" in r[3]]
        loaded = sum(1 for r in v if r[2] not in ("recompute", "coin_rec"))
        out[c] = {"hits": len(v), "loaded": loaded, "loaded_share": (100.0 * loaded / len(v)) if v else None,
                  "devq_quiet": (100.0 * sum(1 for r in dq if " devq=1" in r[3]) / len(dq)) if dq else None}
    return out


def preloads(serve):
    """{condition: (preloads started, finished whole)} from rank 0's preload lines."""
    import analyze_preload_cpu_room as TR
    pf = {}
    for i, dk, pr, pn, b, ms in TR._PFW.findall(serve or ""):
        if int(dk) > 0:
            o = pf.setdefault(int(i), [0, 0]); o[0] += int(dk); o[1] += int(pr)
    return {c: (sum(1 for i in pf if cond_of(i) == c), sum(1 for i, (dk, pr) in pf.items() if cond_of(i) == c and pr >= dk)) for c in "qscb"}


def session(prefix=SESSION, root=REPO, schedule=SCHEDULE):
    """12-05 (T278): `schedule` -- another run's phases (the conditions, the phase means and the other jobs' check); default slide 56's."""
    out = {}
    for k in KINDS:
        arm = A.arm_name(prefix, k)
        by = A.ttft_by_index(arm, root)
        if by is None:
            continue
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
        want, never = TM.EST if k == "e" else B.H_BANNERS if k == "h" else B.S_BANNERS if k == "s" else TH.BANNERS[k]
        bad = [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
        got = (int(FAST in serve), int(DEVQ in serve), int(QPAY in serve))
        if got != WANT[k]:
            bad.append(f"switches (fast split, quiet-drive pricing, quiet-drive pay) {got}, registered {WANT[k]}")
        oj = other_jobs(A._text(os.path.join(root, "logs", f"cotenant_{arm}.log")), A._text(os.path.join(root, "logs", f"cpu_busy_{arm}.csv")),
                        schedule=schedule)
        bad += oj["bad"]
        m = lambda sel: (lambda v: statistics.mean(v) if v else None)([t for i, t in by.items() if sel(i)])  # noqa: E731
        out[k] = {"arm": arm, "by": by, "n": len(by), "whole": statistics.mean(by.values()),
                  "cond": {c: m(lambda i, c=c: cond_of(i, schedule) == c) for c in "qscb"},
                  "phase": [m(lambda i, p=p: i // PH == p) for p in range(len(schedule))],
                  "after_change": m(lambda i: i >= PH and i % PH < 25), "settled": m(lambda i: i >= PH and i % PH >= 25),
                  "bad": bad, "jobs": oj, "dec": decisions(serve) if k in "sxqe" else None, "pre": preloads(serve) if k in "shq" else None}
    return out


def reading(s):
    r = {"d1": "RUNNING", "d2": "RUNNING", "pairs": {}, "best": {}, "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for v in s.values() if v["bad"]]}
    for a in ("s", "x"):
        for b in KINDS:
            if a != b and a in s and b in s:
                r["pairs"][a + b] = {"whole": paired(s[a]["by"], s[b]["by"]),
                                     **{c: paired(s[a]["by"], s[b]["by"], lambda i, c=c: cond_of(i) == c) for c in "qscb"}}
    for c in "qscb":
        have = {k: v["cond"][c] for k, v in s.items() if v["cond"][c] is not None}
        if have:
            r["best"][c] = min(have, key=have.get)
    if not all(k in s for k in KINDS):
        return r
    if r["not_read"]:
        r["d1"] = r["d2"] = "NOT READ"
        return r
    best = min(("n", "a", "h", "e", "q"), key=lambda k: s[k]["whole"])
    d = r["pairs"]["s" + best]["whole"]; r["best"]["whole"] = best
    r["d1"] = "NOT READ" if d is None else ("BEHIND" if d[0] > 2 * d[1] else "FOLLOWS")
    fx = min(("n", "a"), key=lambda k: s[k]["whole"]); d = r["pairs"]["x" + fx]["whole"]; r["best"]["fixed"] = fx
    r["d2"] = "NOT READ" if d is None else ("LOSES" if d[0] > 2 * d[1] else "HOLDS")
    return r


def report(prefix=SESSION, root=REPO, out=print):
    out("T263: one run whose load changes, a pilot, Llama-3.1-8B (registered 11-16; TTFT per request, s; ten phases of 200: " + " ".join(SCHEDULE) + ")")
    f = lambda v, d=2: "--" if v is None else f"{v:.{d}f}"  # noqa: E731
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    s = session(prefix, root); r = reading(s)
    for k in KINDS:
        if k not in s:
            out(f"  {k} {NAMES[k]}: not run yet"); continue
        v = s[k]
        out(f"  {k} {NAMES[k]}: whole {v['whole']:.2f} ({v['n']} requests) | quiet {f(v['cond']['q'])}  SSD busy {f(v['cond']['s'])}  CPU busy {f(v['cond']['c'])}  both {f(v['cond']['b'])}"
            + f" | first 25 after a change {f(v['after_change'])}, the rest {f(v['settled'])}" + (" (NOT READ: " + "; ".join(v["bad"]) + ")" if v["bad"] else ""))
        out("      by phase: " + "  ".join(f"{SCHEDULE[p]}{p} {f(x)}" for p, x in enumerate(v["phase"]))
            + f" | writer GB a start {v['jobs']['w_gb']}, CPU {f(v['jobs']['util'], 0)} % while its job ran")
        if v["dec"]:
            out("      loaded share: " + "  ".join(f"{COND[c]} {f(v['dec'][c]['loaded_share'], 0)} % of {v['dec'][c]['hits']}"
                                                    + (f" (drive read quiet {f(v['dec'][c]['devq_quiet'], 0)} %)" if v['dec'][c]['devq_quiet'] is not None else "") for c in "qscb"))
        if v["pre"]:
            out("      preloads started / finished: " + "  ".join(f"{COND[c]} {v['pre'][c][0]} / {v['pre'][c][1]}" for c in "qscb"))
    for key, v in r["pairs"].items():
        out(f"  {key[0]} - {key[1]}: whole {pm(v['whole'])} | quiet {pm(v['q'])}  SSD busy {pm(v['s'])}  CPU busy {pm(v['c'])}  both {pm(v['b'])}")
    out("  the fastest policy by condition: " + "  ".join(f"{COND[c]} {r['best'][c]}" for c in "qscb" if c in r["best"]))
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    out(f"  D1 THE FULL SYSTEM OVER THE WHOLE RUN: {r['d1']}" + (f" (the best baseline: {NAMES[r['best']['whole']]})" if "whole" in r["best"] else ""))
    out(f"  D2 DECISION 1 OVER THE WHOLE RUN: {r['d2']}")
    return s, r


def effect(arm, live=False, root=REPO, out=print, schedule=SCHEDULE):
    oj = other_jobs(A._text(os.path.join(root, "logs", f"cotenant_{arm}.log")), A._text(os.path.join(root, "logs", f"cpu_busy_{arm}.csv")), live,
                    schedule)
    out(f"  T263 OTHER JOBS {arm}{' (live)' if live else ''}: writer starts {oj['w_starts']}, GB a start {oj['w_gb']}, CPU-job starts {oj['c_starts']}, "
        f"CPU {'--' if oj['util'] is None else '%.0f' % oj['util']} % while its job ran" + (" -- FAIL: " + "; ".join(oj["bad"]) if oj["bad"] else " -- ok"))
    return 1 if oj["bad"] else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    sch = SCHEDULE
    if "--schedule" in argv:                                   # 12-05 (T278): another schedule, e.g. q,c,q,c,q,c,q,c,q,c
        sch = tuple(argv[argv.index("--schedule") + 1].split(","))
    for flag, live in (("--effect", False), ("--effect-live", True)):
        if flag in argv:
            return effect(argv[argv.index(flag) + 1], live, schedule=sch)
    jf = None
    if "--json" in argv:
        i = argv.index("--json"); jf = argv[i + 1]; del argv[i:i + 2]
    s, r = report(argv[0] if argv else SESSION)
    if jf:
        with open(jf, "w") as fh:
            json.dump({"arms": {k: {kk: vv for kk, vv in v.items() if kk != "by"} for k, v in s.items()}, "reading": r, "names": NAMES,
                       "schedule": SCHEDULE, "cond": COND}, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
