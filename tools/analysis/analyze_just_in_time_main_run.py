#!/usr/bin/env python3
"""T291 (registered 2026-12-26 in docs/notes/just_in_time_main_run_2026-12-26.md, before any arm): THE PRELOAD STARTED JUST IN TIME,
IN THE MAIN RUN, Llama-3.1-8B. The main run (hiloc4800T3L, 2,000 requests, ten co-tenant phases q s c b q c s q b q, up to 16
clients, B = 4, the T500 with the reading SSD-busy job, CPU tier 4 GB a worker, half of it for preloads) with three arms:
  s  both decisions, the preload started at arrival (the sweep's arm s + the pinned-memory accounting, which decides nothing);
  j  the same with the preload started just in time (its read planned to end 4 s before the request's predicted admission);
  n  never load.
Sessions lm_jr1 (forward: s j n) and lm_jr2 (reverse).

Per arm (TTFT per request from the arm's result file, joined by request index):
  - mean TTFT over the run and per phase kind (quiet / SSD busy / CPU busy / both busy; a request's phase is its index, 200 a phase);
  - the mean wait in the queue and the mean time after the wait, from the engine's histograms in the arm's metrics snapshot;
  - the preloads of ONE worker (rank 0; the other is printed beside it), from each request's last `RLKV-PF-W` line -- the
    classification of the 12-18 write-up (its table "what happened to a started preload"):
        complete            pinned == disk_keys      every chunk on the drive is in CPU memory, pinned, when the read ends
        cut short           0 < promoted < disk_keys the pinned-memory limit let only the first chunks in
        empty               promoted == 0            the limit left no room: nothing arrived
        admitted meanwhile  promoted == disk_keys, pinned < disk_keys   the request was admitted while the preload read
    started = the requests with such a line; never started = the worker's pf_jit_never (a just-in-time preload whose request was
    admitted before its start; 0 at arrival); accepted = started + never started;
  - refusals for no room (pf_no_room), the pinned memory (pinned MB x s a request; mean and peak pinned bytes), and on j the
    just-in-time counters (held, started at once, never started, done / not done at admission) -- a worker's, averaged.
The differences j - s, s - n, j - n: the mean over the requests both arms served, +- the 25-request block-bootstrap standard error
(pooled over the sessions), whole run and per phase kind.

REGISTERED READINGS (RUNNING while an arm is missing; NOT READ when an arm of the pair failed a check):
  J1  more preloads complete: the complete preloads as a share of the ACCEPTED ones (rank 0), j above s in every session.
      fails if j's share is not above s's in a session. (The share of the STARTED ones is printed beside it: it rises by
      construction when preloads never start.)
  J2  TTFT over the whole run, j - s pooled: HELPS below -2 SE, HURTS above +2 SE, else LEVEL. fails if HURTS.
  J3  the SSD-busy parts (a late start meets a busy SSD): j - s in the SSD-busy and in the both-busy phases. fails if either is
      above +2 SE.
  J4  the memory held: pinned MB x s a request, j / s, by session -- described, no bar.
  s - n and j - n are described (they tie these sessions to the sweep's 16-client level: s 20.70 s, n 24.88 s).
NOT READ: an arm missing its banners or switches, another pinned budget than 2 GiB, the just-in-time banner on s or n or missing on
j, no preload held or none done at admission on j, the other jobs off the schedule, fewer than 98 % of 2,000 requests served.

    tools/analysis/analyze_just_in_time_main_run.py [--json FILE]     the registered sessions that are banked
    tools/analysis/analyze_just_in_time_main_run.py --session PREFIX  one session (the runner's end line)
"""
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.dirname(HERE))   # tools/ (12-04: tools/ is in subfolders)
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_client_count_sweep as C  # noqa: E402 -- the main run's per-arm table, its checks and the pooled block bootstrap
import analyze_just_in_time_preload as J  # noqa: E402 -- the pinned-memory accounting and the just-in-time counters

A, R, REPO, COND = C.A, C.R, C.REPO, C.COND
LEVEL, NREQ, TIER_GB = 16, 2000, 4
BUDGET = TIER_GB * 1024 ** 3 // 2
SESSIONS = ("lm_jr1", "lm_jr2")
KINDS = ("s", "j", "n")
NAMES = {"s": "both decisions, the preload at arrival", "j": "both decisions, the preload just in time (margin 4 s)", "n": "never load"}
PAIRS = (("j", "s"), ("s", "n"), ("j", "n"))
OUTCOMES = ("complete", "cut short", "empty", "admitted meanwhile")
_PFW = re.compile(r"Worker_TP(\d)[^\n]*RLKV-PF-W req=(\S+) disk_keys=(\d+) promoted=(\d+) pinned=(\d+)")


def arm_name(prefix, k):
    return f"{prefix}v{k}_s{LEVEL}b4"


def outcome(disk_keys, promoted, pinned):
    """The write-up's four ends of a started preload (one worker's last RLKV-PF-W line of a request)."""
    if pinned == disk_keys:
        return "complete"
    if promoted == 0:
        return "empty"
    return "admitted meanwhile" if promoted == disk_keys else "cut short"


def outcomes(serve):
    """{rank: {'started': n, 'complete': n, 'cut short': n, 'empty': n, 'admitted meanwhile': n}} from each request's LAST
    RLKV-PF-W line on that rank."""
    last = {}
    for w, req, dk, pr, pin in _PFW.findall(serve or ""):
        last.setdefault(int(w), {})[req] = (int(dk), int(pr), int(pin))
    out = {}
    for w, reqs in last.items():
        c = {o: 0 for o in OUTCOMES}
        for v in reqs.values():
            c[outcome(*v)] += 1
        out[w] = {"started": len(reqs), **c}
    return out


def never_started(serve, rank=0):
    """pf_jit_never of one rank's last stats line (0 when the rank prints none: the preload at arrival)."""
    v = [st.get("pf_jit_never", 0) for (who, _pid), st in J.last_stats(serve).items() if who == f"Worker_TP{rank}"]
    return max(v) if v else 0


def preloads(serve):
    """Rank 0's preloads: the outcomes, the never-started ones, the accepted ones and the two shares of J1; None with no line."""
    oc = outcomes(serve)
    if 0 not in oc:
        return None
    p = dict(oc[0]); p["never"] = never_started(serve, 0); p["accepted"] = p["started"] + p["never"]
    p["complete_of_accepted"] = p["complete"] / p["accepted"] if p["accepted"] else None
    p["complete_of_started"] = p["complete"] / p["started"] if p["started"] else None
    p["limit_of_started"] = (p["cut short"] + p["empty"]) / p["started"] if p["started"] else None
    p["other_rank"] = oc.get(1)
    return p


def checks(k, name, serve, mem, n, root):
    """Why an arm is NOT READ ([] when it is the registered arm in the registered setting)."""
    bad = C.checks("n" if k == "n" else "s", name, serve, LEVEL, root)
    acct, jit = (J.ACCT_BANNER % BUDGET) in serve, J.JIT_BANNER in serve
    if k == "n":
        if "PINNED MEMORY ACCOUNTING" in serve or "JUST IN TIME" in serve:
            bad.append("never load carries the accounting or the just-in-time banner")
    else:
        if not acct:
            bad.append(f"no accounting banner with the budget {BUDGET} (half of the {TIER_GB} GB tier)")
        if jit != (k == "j"):
            bad.append("the just-in-time banner (margin 4 s) is " + ("missing" if k == "j" else "present on the arrival-time arm"))
        if "JUST IN TIME NOT ACTIVE" in serve:
            bad.append("the just-in-time start printed its not-active warning")
        if mem["budgets"] and mem["budgets"] != [BUDGET]:
            bad.append(f"the stats lines carry the pinned budget {mem['budgets']}, registered {BUDGET}")
        if not mem["workers"]:
            bad.append("no worker printed the pinned-memory accounting")
        if k == "j" and mem["workers"] and not (mem["jit"].get("delayed", 0) > 0 and mem["jit"].get("done_at_adm", 0) > 0):
            bad.append("no preload was held, or none was done at its admission")
        if k == "s" and mem["jit"]:
            bad.append("the arrival-time arm prints just-in-time counters")
    if n < 0.98 * NREQ:
        bad.append(f"{n} requests served without error, registered {NREQ}")
    return bad


def arm(prefix, k, root=REPO):
    name = arm_name(prefix, k)
    by = A.ttft_by_index(name, root)
    if by is None:
        return None
    serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{name}.log")) or ""
    mean = lambda v: statistics.mean(v) if v else None  # noqa: E731
    mem = J.memory(serve, len(by)) if k != "n" else None
    return {"arm": name, "by": by, "n": len(by), "whole": statistics.mean(by.values()),
            "cond": {c: mean([t for i, t in by.items() if R.cond_of(i) == c]) for c in "qscb"},
            "engine": C.engine_times(A._text(os.path.join(root, "logs", f"metrics_{name}.prom"))),
            "dec": C.decision_counts(C.decisions(serve)) if k != "n" else None,
            "asked": C.preload_counts(serve) if k != "n" else None,
            "pre": preloads(serve) if k != "n" else None, "mem": mem,
            "bad": checks(k, name, serve, mem, len(by), root)}


def session(prefix, root=REPO):
    out = {}
    for k in KINDS:
        v = arm(prefix, k, root)
        if v is not None:
            out[k] = v
    return out


def word(d):
    """j - s in TTFT: HELPS / LEVEL / HURTS at two standard errors."""
    if d is None:
        return None
    return "HELPS" if d[0] < -2 * d[1] else "HURTS" if d[0] > 2 * d[1] else "LEVEL"


def reading(prefixes=None, root=REPO):
    prefixes = list(prefixes if prefixes is not None else [p for p in SESSIONS if any(A.ttft_by_index(arm_name(p, k), root) for k in KINDS)])
    ss = [session(p, root) for p in prefixes]
    have = [k for k in KINDS if ss and all(k in s for s in ss)]
    bad = {k: [f"{s[k]['arm']}: {b}" for s in ss if k in s for b in s[k]["bad"]] for k in KINDS}
    r = {"sessions": prefixes, "have": have, "arms": ss, "not_read": [x for k in KINDS for x in bad[k]], "pairs": {}}
    for a, b in PAIRS:
        r["pairs"][a + b] = {"whole": C.pooled(ss, a, b, seed=291), **{c: C.pooled(ss, a, b, lambda i, c=c: R.cond_of(i) == c, seed=291) for c in "qscb"}}
    state = lambda *ks: "RUNNING" if any(k not in have for k in ks) else "NOT READ" if any(bad[k] for k in ks) else None  # noqa: E731
    js = r["pairs"]["js"]
    # J1: the complete preloads as a share of the accepted ones, j above s in every session
    shares = [(s["s"]["pre"]["complete_of_accepted"], s["j"]["pre"]["complete_of_accepted"]) for s in ss
              if "s" in s and "j" in s and s["s"]["pre"] and s["j"]["pre"]]
    r["j1_shares"] = shares
    r["j1"] = state("s", "j") or ("NOT READ" if len(shares) < len(ss) or any(x is None or y is None for x, y in shares)
                                  else "CONFIRMS" if all(y > x for x, y in shares) else "FAILS")
    r["j2"] = state("s", "j") or word(js["whole"]) or "NOT READ"
    busy = {c: word(js[c]) for c in "sb"}
    r["j3"] = state("s", "j") or ("NOT READ" if None in busy.values() else "FAILS" if "HURTS" in busy.values() else "HOLDS")
    r["j3_words"] = busy
    r["j4"] = [(s["s"]["mem"]["pin_mbs_req"], s["j"]["mem"]["pin_mbs_req"]) for s in ss if "s" in s and "j" in s]
    return r


def report(prefixes=None, root=REPO, out=print):
    r = reading(prefixes, root)
    f = lambda v, d=2: "--" if v is None else f"{v:.{d}f}"  # noqa: E731
    pc = lambda v: "--" if v is None else f"{100 * v:.1f} %"  # noqa: E731
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    gib = lambda v: "--" if v is None else f"{v / 2 ** 30:.2f} GiB"  # noqa: E731
    out(f"sessions {' '.join(r['sessions']) or '(none banked)'}; arms banked in every session: {' '.join(r['have']) or '--'}")
    for s in r["arms"]:
        for k in KINDS:
            if k not in s:
                continue
            v = s[k]; e = v["engine"]
            out(f"  {k} {NAMES[k]} [{v['arm']}]: TTFT {v['whole']:.2f} s ({v['n']} requests) | quiet {f(v['cond']['q'])}  SSD busy {f(v['cond']['s'])}  "
                f"CPU busy {f(v['cond']['c'])}  both busy {f(v['cond']['b'])}" + (" (NOT READ: " + "; ".join(v["bad"]) + ")" if v["bad"] else ""))
            out(f"      wait in the queue {f(e[0]) if e else '--'} s, after the wait {f(e[2]) if e else '--'} s (the engine's histograms, every request)")
            if v["dec"]:
                out(f"      at admission: load the CPU part {v['dec'][0]}, load everything {v['dec'][1]}, recompute {v['dec'][2]}" + (f", other {v['dec'][3]}" if v["dec"][3] else ""))
            p, m, a = v["pre"], v["mem"], v["asked"]
            if a:
                out(f"      the preload: {f(a['arrivals'], 0)} arrivals, asked for {f(a['asked'], 0)} (a lookup at arrival)")
            if p:
                o = p["other_rank"]
                out(f"      preloads of one worker (rank 0): accepted {p['accepted']} = started {p['started']} + never started {p['never']} | complete {p['complete']}, "
                    f"cut short {p['cut short']}, empty {p['empty']}, admitted meanwhile {p['admitted meanwhile']} | complete: {pc(p['complete_of_accepted'])} of the accepted, "
                    f"{pc(p['complete_of_started'])} of the started; cut short or empty: {pc(p['limit_of_started'])} of the started"
                    + ("" if not o else f" | rank 1: started {o['started']}, complete {o['complete']}, cut short {o['cut short']}, empty {o['empty']}, admitted meanwhile {o['admitted meanwhile']}"))
            if m and m["workers"]:
                out(f"      memory (a worker): refused for no room {f(m['no_room'], 0)}; pinned {f(m['pin_mbs_req'], 0)} MB x s a request, mean {gib(m['mean_pinned_bytes'])}, "
                    f"peak {gib(m['peak_pinned_bytes'])} of the budget {gib(m['budget_bytes'])}; the store path's waits for room {m['room_waits']}")
                if m["jit"]:
                    j = m["jit"]
                    out(f"      just in time (a worker): held {f(j['delayed'], 0)}, started at once {f(j['at_once'], 0)}, never started {f(j['never'], 0)}, "
                        f"done / not done at admission {f(j['done_at_adm'], 0)} / {f(j['late_at_adm'], 0)}; mean delay {f(j['delay_ms_sum'] / max(1.0, j['delayed']) / 1000.0, 1)} s")
    for a, b in PAIRS:
        d = r["pairs"][a + b]
        if d["whole"] is None:
            out(f"  {a} - {b}: --"); continue
        out(f"  {a} - {b}: whole {pm(d['whole'])}" + (f" {word(d['whole'])}" if (a, b) == ("j", "s") else "") + " | "
            + "  ".join(f"{COND[c]} {pm(d[c])}" + (f" {word(d[c]) or ''}" if (a, b) == ("j", "s") else "") for c in "qscb").rstrip())
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    out("  J1 more preloads complete (complete / accepted, rank 0; s -> j by session: "
        + (", ".join(f"{pc(x)} -> {pc(y)}" for x, y in r["j1_shares"]) or "--") + f"): {r['j1']}")
    out(f"  J2 TTFT over the whole run, j - s ({pm(r['pairs']['js']['whole'])}; fails if HURTS): {r['j2']}")
    out(f"  J3 the SSD-busy parts, j - s (SSD busy {pm(r['pairs']['js']['s'])} {r['j3_words']['s'] or ''}; both busy {pm(r['pairs']['js']['b'])} {r['j3_words']['b'] or ''}; "
        f"fails if either HURTS): {r['j3']}")
    out("  J4 the memory held, pinned MB x s a request, j / s by session (described): "
        + (", ".join("--" if (x is None or y is None or not x) else f"{y:.0f} / {x:.0f} ({100 * y / x:.0f} %)" for x, y in r["j4"]) or "--"))
    return r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    print("T291: the preload started just in time, in the main run, Llama-3.1-8B (registered 12-26 in docs/notes/just_in_time_main_run_2026-12-26.md; "
          "TTFT per request, s; ten phases of 200: " + " ".join(R.SCHEDULE) + ")")
    r = report([argv[argv.index("--session") + 1]]) if "--session" in argv else report()
    if "--json" in argv:
        strip = {**{k: v for k, v in r.items() if k != "arms"},
                 "arms": [{k: {kk: vv for kk, vv in v.items() if kk != "by"} for k, v in s.items()} for s in r["arms"]]}
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump({"reading": strip, "names": NAMES}, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
