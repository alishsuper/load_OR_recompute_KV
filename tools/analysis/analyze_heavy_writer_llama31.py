#!/usr/bin/env python3
"""T241 -- the heavy, decoupled writer: a pilot of the setting (does it have room for the two goals?).

    tools/analysis/analyze_heavy_writer_llama31.py lm_i5            # the checks, the nine predictions, the outcome

REGISTERED 2026-11-11 (docs/notes/t241_heavy_writer_2026-11-11.md), before any arm ran. The user: "ok, let's go with option A".

  T240's runner and setting (Llama-3.1-8B TP=2, hiloc4800, up to 16 offered, 1,000 requests, B = 4, CPU tier 4 GB per rank) with ONE
  change: the other job still starts at completions 250 and 750 and still writes to a byte cap the arm cannot cut, but 430 GB a start
  and NOT paced (rate max; T238-T240: 800 MB/s to 320 GB). ONE session, five arms: n always-recompute; a always-load (LMCache as
  shipped); x decision 1 at the drive's current rate (T239's fix); q = x + the plain preload; j = x + arm d's env (the gated timing
  choice + the drive gate, as T239's j) with the plain preload's pinned share (0.25 -> 0.5, 2 GB).
  Why (the dive of 11-11): under the paced writer a preload still reads at 180-650 MB/s, so a gate has at most 0.3 s to gain over
  the plain preload; under the old unpaced writer it read at 36-48 MB/s and both goals' comparisons had one sign in ten sessions,
  but that writer ran until the arm reached a request mark (slower arms got more writes). Unpaced AND decoupled was never run.
  THE PREDICTIONS, written before the run (differences per request joined by id, s; writer phases = requests 250-499 and 750-999):
  P1 the stress is back: the median read speed of arm q's preloads started in the writer phases is under 100 MB/s.
  P2 the writer is equal for every arm: each start writes 430 GB +-2 %, twice an arm, no overlap; the seconds a start takes are
     within 15 % of each other over all starts of all arms (longest / shortest <= 1.15).
  P3 always-load is far behind: a - x over the whole run >= +5 s.
  P4 the fix un-sticks under the heavy writer: RESUME (T239's measure) <= 10 in x, q and j.
  P5 decision 1 no longer loses the writer phases to always-recompute: x - n there <= +1.0 s.
  P6 the plain preload is punished in the writer phases: q - x there >= +1.0 s.
  P7 the drive gate is not: j - x in the writer phases <= 0.0 s.
  P8 goal 1's comparison: j - q over the whole run <= -1.0 s.
  P9 goal 1's other half: j - x over the whole run between -0.9 and -0.2 s.
  One session: P8 is readable; P9 is not (its expected size is about one standard error) -- only its sign, weakly.
  THE OUTCOME: NO STRESS if P1 fails (an unpaced writer with a byte cap is not the old stress: stop, back to the logs);
     else UNEQUAL WRITES if P2 fails (equal in bytes, not in time: stop);
     else NO ROOM FOR GOAL 1 if P6 or P8 fails (the old lead over the plain preload came from the coupling, not the drive's state);
     else ROOM (P1, P2, P6 and P8 hold: size the two-model re-run in this setting).
     DECISION 1 FIRST is added if P4 or P5 fails. NOT READABLE while an arm a prediction needs is missing or did not run as registered.
  CHECKS before any prediction: n carries no rule and LMCache's min_retrieve_tokens 8192; a carries no rule, no probe, no preload and
  min_retrieve_tokens 0; x carries "SCHED RULE ACTIVE" + "SCHED CURRENT RATE ACTIVE" and no preload; q adds "PREFETCH AT ARRIVAL
  ACTIVE" and no lever, rule or gate; j carries the drive gate and the outcome gate, no rate rule, no gate v2; q and j pinned 2 GB.
  An arm that fails a check is not read.
"""
import argparse
import csv
import json
import os
import random
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_decision1_current_rate as A  # noqa: E402

REPO = A.REPO
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
KINDS = ("n", "a", "x", "q", "j")
NAMES = {"n": "always-recompute", "a": "always-load", "x": "decision 1, current rate", "q": "x + plain preload", "j": "x + drive gate, 2 GB pinned"}
PHASES = (("Q1", 0, 250), ("W1", 250, 500), ("Q2", 500, 750), ("W2", 750, 1000))
CAP_GB, CAP_TOL, SECS_SPREAD = 430, 0.02, 1.15
P1_MBPS, P3_S, P4_RESUME, P5_S, P6_S, P7_S, P8_S, P9_LO, P9_HI = 100.0, 5.0, 10, 1.0, 1.0, 0.0, -1.0, -0.9, -0.2
PINNED = {"q": 2 << 30, "j": 2 << 30}
RULE = ("SCHED RULE ACTIVE", "SCHED CURRENT RATE ACTIVE")
BANNERS = {"n": ((), ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE")),
           "a": ((), ("SCHED RULE ACTIVE", "SCHED PROBE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE")),
           "x": (RULE, ("PREFETCH AT ARRIVAL ACTIVE",)),
           "q": (RULE + ("PREFETCH AT ARRIVAL ACTIVE",), ("PREFETCH LEVERS ACTIVE", "PREFETCH RATE RULE ACTIVE", "PREFETCH WHOLE HIT ACTIVE",
                                                          "PREFETCH DRIVE GATE ACTIVE", "PREFETCH OUTCOME GATE ACTIVE")),
           "j": (RULE + ("PREFETCH DRIVE GATE ACTIVE", "PREFETCH OUTCOME GATE ACTIVE"), ("PREFETCH RATE RULE ACTIVE", "PREFETCH DRIVE GATE v2 ACTIVE"))}
MIN_RETRIEVE = {"n": 8192, "a": 0}
_PFW = re.compile(r"Worker_TP0.*RLKV-PF-W req=cmpl-rlkv(\d+)-\S+ disk_keys=\d+ promoted=\d+ pinned=\d+ bytes=(\d+) ms=(\d+)")
writer_phase = lambda i: 250 <= i < 500 or 750 <= i < 1000  # noqa: E731
_DECA = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) .*admit_ms=(\d+)")
_WON = re.compile(r"COTENANT ON at feed (\d+)")
_WOFF = re.compile(r"(?:STOPPED BY ITSELF|COTENANT OFF) at feed (\d+)")


def engine_times(serve_text, by):
    """{request index: engine seconds} for the hit requests the rule decided: client TTFT - the decision line's admission wait
    (11-11, the user: engine time beside TTFT -- the queue turns one engine-second into 4-8 s of TTFT)."""
    out = {}
    for i, hits, adm in _DECA.findall(serve_text or ""):
        i = int(i)
        if int(hits) > 0 and i in by:
            out[i] = by[i] - int(adm) / 1e3
    return out


def writer_running(cotenant_text):
    """A selector: was the other job writing when request i completed? From the driver's ON and stop feed counts."""
    on = [int(x) for x in _WON.findall(cotenant_text or "")]; off = sorted({int(x) for x in _WOFF.findall(cotenant_text or "")})
    spans = [(o, min([e for e in off if e > o] or [10 ** 9])) for o in on]
    return lambda i: any(lo <= i < hi for lo, hi in spans)


def counter(serve_text, name):
    v = [float(x) for x in re.findall(r"\b%s=([0-9.]+)" % re.escape(name), serve_text)]
    return max(v) if v else None


def preload_speeds(serve_text, sel=writer_phase):
    """MB/s of each preload rank 0 finished for a request the selector takes (bytes and ms above zero)."""
    return [int(b) / 1e6 / (int(ms) / 1e3) for i, b, ms in _PFW.findall(serve_text) if sel(int(i)) and int(b) > 0 and int(ms) > 0]


def writer(cotenant_log):
    """The writer of one arm against T241's registration: 2 starts, each 430 GB +-2 %, no overlap; its seconds a start."""
    import analyze_fixed_writer_pilot as TP
    w = TP.writer_check(cotenant_log)               # its parse; its verdict is T238's (320 GB, 421 s) and is not used here
    why = []
    if w["starts"] != 2:
        why.append(f"{w['starts']} writer starts (want 2)")
    if len(w["gb"]) != 2 or any(abs(g - CAP_GB) > CAP_TOL * CAP_GB for g in w["gb"]):
        why.append(f"bytes per start {[round(g, 1) for g in w['gb']]} GB (want 2 x {CAP_GB} +-2 %)")
    if w["overlap"]:
        why.append("writer 2 had to wait for writer 1 (OVERLAP)")
    return {"ok": not why, "why": "; ".join(why), "gb": w["gb"], "secs": w["secs"]}


def paired(a, b, sel=lambda i: True, blk=25, n=400, seed=241):
    """(mean of a - b over the requests both served and the selector takes, its block-bootstrap SE over 25-request blocks); None if < 30."""
    d = {i: a[i] - b[i] for i in a if i in b and sel(i)}
    if len(d) < 30:
        return None
    blocks = [x for x in ([i for i in range(s, s + blk) if i in d] for s in range(0, 1000, blk)) if x]
    rng = random.Random(seed)
    bs = [statistics.mean(d[i] for bl in rng.choices(blocks, k=len(blocks)) for i in bl) for _ in range(n)]
    return statistics.mean(d.values()), statistics.stdev(bs)


def window(arm, root=REPO):
    """(start, end) of the arm's client in epoch seconds, from its result file's time and its duration; None if unknown."""
    f = os.path.join(root, "results", "prefetch_ceiling", f"{arm}.json")
    try:
        dur = float(json.load(open(f))["summary"]["duration_s"]); end = os.path.getmtime(f)
    except (OSError, KeyError, ValueError, TypeError):
        return None
    return end - dur, end


def host(arm, root=REPO):
    """Per arm from logs/gpu_state.csv (since 11-11): mean GPU temperature and graphics clock, the largest CPU share of other users,
    the largest GPU memory held by a foreign process; None if the file or the arm's window is missing."""
    w = window(arm, root); f = os.path.join(root, "logs", "gpu_state.csv")
    if w is None or not os.path.exists(f):
        return None
    rows = []
    for r in csv.DictReader(l.replace("\0", "") for l in open(f, errors="ignore")):
        try:
            if w[0] <= float(r["t"]) <= w[1]:
                rows.append((float(r["temp_c"]), float(r["clock_gr_mhz"]), float(r["others_cpu_pct"]), float(r["foreign_gpu_mib"])))
        except (KeyError, ValueError, TypeError):
            continue
    if len(rows) < 10:
        return None
    return {"temp_c": statistics.mean(x[0] for x in rows), "clock_mhz": statistics.mean(x[1] for x in rows),
            "others_cpu_max": max(x[2] for x in rows), "foreign_gpu_mib_max": max(x[3] for x in rows), "samples": len(rows)}


def session(prefix, root=REPO):
    out = {}
    for k in KINDS:
        arm = A.arm_name(prefix, k)
        by = A.ttft_by_index(arm, root)
        if by is None:
            continue
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
        cot = A._text(os.path.join(root, "logs", f"cotenant_{arm}.log")) or ""
        w = writer(os.path.join(root, "logs", f"cotenant_{arm}.log"))
        bad = [] if w["ok"] else [f"the writer: {w['why']}"]
        want, never = BANNERS[k]
        bad += [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
        if k in PINNED and counter(serve, "pf_pinned_bytes") != PINNED[k]:
            bad.append(f"pinned {counter(serve, 'pf_pinned_bytes')} bytes, registered {PINNED[k]}")
        if k in MIN_RETRIEVE:
            mr = sorted({int(x) for x in re.findall(r"'min_retrieve_tokens': (\d+)", serve)})
            if mr != [MIN_RETRIEVE[k]]:
                bad.append(f"min_retrieve_tokens {mr}, registered {MIN_RETRIEVE[k]}")
        stop = A.writer_stop(cot)
        res = (None, 0) if (k in "na" or stop is None) else A.resume(A.decisions(serve), stop)
        out[k] = {"arm": arm, "by": by, "whole": statistics.mean(by.values()),
                  "phases": {nm: (statistics.mean(v) if v else None) for nm, v in ((nm, [t for i, t in by.items() if lo <= i < hi]) for nm, lo, hi in PHASES)},
                  "resume": res[0], "looked": res[1], "stop": stop, "writer": w, "bad": bad, "speeds": preload_speeds(serve),
                  "promote_gb": (counter(serve, "pf_promote_bytes") or 0) / 1e9, "skip_drive": counter(serve, "pf_skip_drive"), "host": host(arm, root),
                  "eng": engine_times(serve, by) if k not in "na" else {}, "under": writer_running(cot)}
    return out


def _state(ok):
    return "HOLDS" if ok else "FAILS"


def predictions(s):
    """{P1..P9: (state, text)}; state is HOLDS, FAILS or 'not readable' (an arm is missing or did not run as registered)."""
    good = {k: v for k, v in s.items() if not v["bad"]}
    P = {}
    nr = lambda *ks: "not readable: " + ", ".join(f"{k} " + ("did not run as registered" if k in s else "not banked") for k in ks if k not in good)  # noqa: E731
    d = lambda x, y, sel=lambda i: True: paired(good[x]["by"], good[y]["by"], sel)  # noqa: E731
    pm = lambda v: f"{v[0]:+.2f} +- {v[1]:.2f} s"  # noqa: E731
    # P1
    if "q" not in good:
        P["P1"] = ("not readable", nr("q"))
    elif len(good["q"]["speeds"]) < 5:
        P["P1"] = ("not readable", f"not readable: {len(good['q']['speeds'])} preload(s) in arm q's writer phases (need 5)")
    else:
        med = statistics.median(good["q"]["speeds"])
        P["P1"] = (_state(med < P1_MBPS), f"median preload read speed in q's writer phases {med:.0f} MB/s over {len(good['q']['speeds'])} preloads (under {P1_MBPS:.0f})")
    # P2
    if len(s) < len(KINDS):
        P["P2"] = ("not readable", "not readable: " + ", ".join(f"{k} not banked" for k in KINDS if k not in s))
    else:
        secs = [t for k in KINDS for t in s[k]["writer"]["secs"]]; gbs = [g for k in KINDS for g in s[k]["writer"]["gb"]]
        okb = all(s[k]["writer"]["ok"] for k in KINDS)
        spread = max(secs) / min(secs) if secs and min(secs) > 0 else float("inf")
        P["P2"] = (_state(okb and len(secs) == 2 * len(KINDS) and spread <= SECS_SPREAD),
                   f"GB a start {min(gbs):.0f}-{max(gbs):.0f} (want {CAP_GB} +-2 %, 2 an arm: {'yes' if okb else 'NO'}); seconds a start {min(secs)}-{max(secs)}, "
                   f"longest / shortest {spread:.2f} (at most {SECS_SPREAD})" if secs and gbs else "no writer start logged")

    def one(name, x, y, sel, test, bar):
        if x not in good or y not in good:
            P[name] = ("not readable", nr(x, y)); return
        v = d(x, y, sel)
        if v is None:
            P[name] = ("not readable", f"not readable: fewer than 30 requests shared by {x} and {y}"); return
        P[name] = (_state(test(v[0])), f"{x} - {y} {pm(v)} ({bar})")
    one("P3", "a", "x", lambda i: True, lambda v: v >= P3_S, f"whole run; at least +{P3_S:.1f}")
    need = [k for k in ("x", "q", "j")]
    if any(k not in good for k in need):
        P["P4"] = ("not readable", nr(*need))
    else:
        f = lambda k: "never" if good[k]["resume"] is None else str(good[k]["resume"])  # noqa: E731
        P["P4"] = (_state(all(good[k]["resume"] is not None and good[k]["resume"] <= P4_RESUME for k in need)),
                   "RESUME " + ", ".join(f"{k} {f(k)} of {good[k]['looked']}" for k in need) + f" (each at most {P4_RESUME})")
    one("P5", "x", "n", writer_phase, lambda v: v <= P5_S, f"writer phases; at most +{P5_S:.1f}")
    one("P6", "q", "x", writer_phase, lambda v: v >= P6_S, f"writer phases; at least +{P6_S:.1f}")
    one("P7", "j", "x", writer_phase, lambda v: v <= P7_S, f"writer phases; at most {P7_S:+.1f}")
    one("P8", "j", "q", lambda i: True, lambda v: v <= P8_S, f"whole run; at most {P8_S:+.1f}")
    one("P9", "j", "x", lambda i: True, lambda v: P9_LO <= v <= P9_HI, f"whole run; between {P9_LO:+.1f} and {P9_HI:+.1f}; one session reads its sign only")
    return P


def outcome(P):
    """The registered outcome line(s) from the predictions' states."""
    st = {k: v[0] for k, v in P.items()}
    if st["P1"] == "FAILS":
        main = "NO STRESS"
    elif st["P1"] == "not readable":
        main = "NOT READABLE"
    elif st["P2"] == "FAILS":
        main = "UNEQUAL WRITES"
    elif "FAILS" in (st["P6"], st["P8"]):
        main = "NO ROOM FOR GOAL 1"
    elif "not readable" in (st["P2"], st["P6"], st["P8"]):
        main = "NOT READABLE"
    else:
        main = "ROOM"
    return [main] + (["DECISION 1 FIRST"] if "FAILS" in (st["P4"], st["P5"]) else [])


MEANING = {"ROOM": "the setting has room and equal writes -- size the two-model re-run in it (3 sessions, random order, the sign in every session + a pooled interval)",
           "NO STRESS": "an unpaced writer with a byte cap is not the old stress -- stop, back to the logs",
           "UNEQUAL WRITES": "the writes are equal in bytes but not in time -- a rate floor is needed; stop",
           "NO ROOM FOR GOAL 1": "the old lead over the plain preload came from the coupling, not from the drive's state -- tell the user before anything else",
           "DECISION 1 FIRST": "decision 1 at the current rate does not hold under the heavy writer (P4 / P5) -- decision 1 before decision 2",
           "NOT READABLE": "an arm a prediction needs is missing or did not run as registered"}


def reading(prefix, root=REPO):
    s = session(prefix, root)
    bad = [f"{s[k]['arm']}: {'; '.join(s[k]['bad'])}" for k in s if s[k]["bad"]]
    P = predictions(s)
    return {"prefix": prefix, "session": s, "bad": bad, "predictions": P, "outcome": outcome(P)}


# ---------------------------------------------------------------- the addendum of 11-11 22:15: two more sessions (g5, h5)
REPL_PAIRS = (("j", "q"), ("j", "x"), ("q", "x"), ("x", "n"), ("x", "a"))
ENG_PAIRS = (("j", "q"), ("j", "x"), ("q", "x"))                      # engine time exists only where the rule decides
R2_S, R4_S = -0.30, -1.0


def replication(sessions, new=("lm_g5", "lm_h5")):
    """The addendum's reading over {prefix: session()}: per pair the per-session (mean, se) and the pool (each session one weight; the
    pool's se from the sessions' own); R1-R4 as HOLDS / FAILS / None (not readable yet) and the registered outcome."""
    d = {}
    for x, y in REPL_PAIRS:
        per = {}
        for p, s in sessions.items():
            if x in s and y in s and not s[x]["bad"] and not s[y]["bad"]:
                per[p] = paired(s[x]["by"], s[y]["by"])
        per = {p: v for p, v in per.items() if v is not None}
        pool = (statistics.mean(v[0] for v in per.values()), sum(v[1] ** 2 for v in per.values()) ** 0.5 / len(per)) if per else None
        d[x + y] = {"per": per, "pool": pool}
    eng = {}
    for x, y in ENG_PAIRS:
        for name, sel in (("whole", lambda s: (lambda i: True)), ("writer", lambda s: (lambda i: s[x]["under"](i) and s[y]["under"](i))),
                          ("quiet", lambda s: (lambda i: not s[x]["under"](i) and not s[y]["under"](i)))):
            per = {}
            for p, s in sessions.items():
                if x in s and y in s and not s[x]["bad"] and not s[y]["bad"] and s[x].get("eng") and s[y].get("eng"):
                    v = paired(s[x]["eng"], s[y]["eng"], sel(s))
                    if v is not None:
                        per[p] = v
            eng[f"{x}{y}_{name}"] = {"per": per, "pool": (statistics.mean(v[0] for v in per.values()), sum(v[1] ** 2 for v in per.values()) ** 0.5 / len(per)) if per else None}
    have = [p for p in new if p in d["jx"]["per"] and p in d["jq"]["per"]]
    full = len(have) == len(new)
    def st(ok):
        return "HOLDS" if ok else "FAILS"
    jx, jq = d["jx"], d["jq"]
    r1x = st(all(jx["per"][p][0] <= 0 for p in new)) if full else None
    r1q = st(all(jq["per"][p][0] <= 0 for p in new)) if full else None
    r2 = st(jx["pool"][0] <= R2_S and jx["pool"][0] < -2 * jx["pool"][1]) if full else None
    r3 = st(jq["pool"][0] < -2 * jq["pool"][1]) if full else None
    g2 = [p for p in new if p in d["xn"]["per"] and p in d["xa"]["per"]]
    r4 = st(all(d["xn"]["per"][p][0] <= R4_S and d["xa"]["per"][p][0] <= R4_S for p in new)) if len(g2) == len(new) else None
    if not full:
        out = "RUNNING"
    elif any(jx["per"][p][0] > 0 for p in new):
        out = "DOES NOT REPLICATE"
    elif r1x == r1q == r2 == r3 == "HOLDS":
        out = "REPLICATES"
    elif r1x == r2 == "HOLDS" and r3 == "FAILS":
        out = "AHEAD OF DECISION 1 ONLY"
    else:
        out = "INCONCLUSIVE"
    spread = {}
    for k in KINDS:
        w = [s[k]["whole"] for s in sessions.values() if k in s and not s[k]["bad"]]
        spread[k] = (max(w) - min(w)) if len(w) >= 2 else None
    return {"diffs": d, "R1_jx": r1x, "R1_jq": r1q, "R2": r2, "R3": r3, "R4": r4, "outcome": out, "spread": spread, "sessions_read": sorted(jx["per"]), "engine": eng}


def report(prefix, root=REPO, out=print):
    out("T241 -- the heavy, decoupled writer pilot. REGISTERED " + REGISTRATION.split("\n")[0])
    for line in REGISTRATION.split("\n")[1:]:
        out("  " + line.strip())
    r = reading(prefix, root); s = r["session"]
    out("")
    out(f"  {prefix}: arm                         whole   " + "  ".join(f"{nm:>6}" for nm, _, _ in PHASES) + "   resume   writer: GB a start; s a start   preloaded")
    for k in KINDS:
        if k not in s:
            out(f"  {k} {NAMES[k]:28}      --"); continue
        x = s[k]
        res = "      --" if k in "na" else f"{'never' if x['resume'] is None else x['resume']:>5}/{x['looked']:<3}"
        out(f"  {k} {NAMES[k]:28} {x['whole']:7.2f}   " + "  ".join("    --" if x["phases"][nm] is None else f"{x['phases'][nm]:6.2f}" for nm, _, _ in PHASES)
            + f"  {res}   {' / '.join(f'{g:.0f}' for g in x['writer']['gb'])}; {' / '.join(str(t) for t in x['writer']['secs'])}"
            + (f"   {x['promote_gb']:.0f} GB" if x["promote_gb"] else "") + (f", refused by the drive gate {x['skip_drive']:.0f}" if x["skip_drive"] else ""))
    for k in KINDS:
        h = s.get(k, {}).get("host")
        if h:
            out(f"  host during {s[k]['arm']}: GPU {h['temp_c']:.0f} C, {h['clock_mhz']:.0f} MHz; other users' CPU at most {h['others_cpu_max']:.0f} %; "
                f"foreign GPU memory at most {h['foreign_gpu_mib_max']:.0f} MiB ({h['samples']} samples)")
    if r["bad"]:
        out("NOT READ -- an arm did not run as registered:"); [out("  " + b) for b in r["bad"]]
    out("")
    for name in sorted(r["predictions"]):
        state, text = r["predictions"][name]
        out(f"{name}: {text}" if state == "not readable" else f"{name}: {state} -- {text}")
    for o in r["outcome"]:
        out(f"OUTCOME: {o} -- {MEANING[o]}")
    return r


def report_replication(prefixes=("lm_i5", "lm_g5", "lm_h5"), root=REPO, out=print):
    ss = {p: session(p, root) for p in prefixes}; ss = {p: s for p, s in ss.items() if s}
    r = replication(ss, new=tuple(prefixes[1:]))
    pm = lambda v: "     --     " if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out("T241, the addendum of 11-11: does the full system's lead of the first session replicate? (whole-run TTFT per request, s)")
    out("  pair      " + "  ".join(f"{p:>13}" for p in prefixes) + "         pooled")
    for x, y in REPL_PAIRS:
        e = r["diffs"][x + y]
        out(f"  {x} - {y}     " + "  ".join(pm(e["per"].get(p)) for p in prefixes) + "   " + pm(e["pool"]))
    out("  engine time (TTFT - admission wait, hit requests), s -- whole run / the writer running in both arms / in neither:")
    for x, y in ENG_PAIRS:
        for name in ("whole", "writer", "quiet"):
            e = r["engine"][f"{x}{y}_{name}"]
            out(f"  {x} - {y} {name:6} " + "  ".join(pm(e["per"].get(p)) for p in prefixes) + "   " + pm(e["pool"]))
    out("  whole-run spread over the sessions, s: " + ", ".join(f"{k} {'--' if v is None else format(v, '.2f')}" for k, v in r["spread"].items()))
    for name in ("R1_jx", "R1_jq", "R2", "R3", "R4"):
        out(f"{name}: {r[name] or 'not readable yet'}")
    out("OUTCOME: " + r["outcome"])
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("prefix", nargs="*", default=["lm_i5"])
    a = ap.parse_args(argv).prefix
    if len(a) > 1:
        report_replication(tuple(a)); return 0
    report(a[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
