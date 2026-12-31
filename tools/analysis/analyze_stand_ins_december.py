#!/usr/bin/env python3
"""T293 (registered 2026-12-31 in docs/notes/closest_policies_stand_ins_2026-12-31.md, before any arm): STAND-INS FOR THE TWO CLOSEST
POLICIES, IN THE DECEMBER SETTING, Llama-3.1-8B. The main run (hiloc4800T3L, 2,000 requests, ten co-tenant phases q s c b q c s q b q,
up to 16 clients, B = 4, the T500 with the reading SSD-busy job, CPU tier 4 GB a worker, half of it for prefetched chunks) with
three arms in ONE session, lm_si1 (forward: s h q):
  s  both decisions (ours): the sweep's arm s, unchanged -- the SAME-DAY CONTROL;
  h  always load + prefetch: every hit is loaded at admission and a waiting request's chunks are prefetched at arrival with no
     check (the stand-in for a policy that always fetches ahead);
  q  load or recompute (ours) + prefetch without checks (the stand-in for a policy that prices the load at admission but starts
     every prefetch).
Never load, always load and the offline estimate are NOT re-run: they are read from the 12-25 session of the same setting (lm_k16),
and only when today's s lies within the day-to-day range of s on that day.

Per arm (TTFT per request from the arm's result file, joined by request index): mean TTFT over the run and per phase kind (quiet /
SSD busy / CPU busy / both busy; a request's phase is its index, 200 a phase); the engine's mean wait in the queue and mean time
after it; what was decided at admission; the prefetch (arrivals, lookups at arrival, started, whole).
The differences h - s and q - s: the mean over the requests both arms served, +- the 25-request block-bootstrap standard error,
whole run and per phase kind. A difference is AHEAD / LEVEL / BEHIND of the first arm against the second; the bar is the larger of
two standard errors and the run-to-run floor of that arm (FLOOR: the larger of the sweep's floor and the arm's own difference
between its two November sessions, lm_dw1 and lm_dw2; `--noise` reprints them from the result files).

REGISTERED READINGS (RUNNING while an arm is missing; NOT READ when an arm of the pair failed a check):
  S0  the control: s today - s of 12-25 (lm_k16), paired by request. WITHIN the day-to-day range (DAY: the largest difference
      between two of the five December sessions of s, rounded up) or THE DAY DIFFERS. If the whole-run difference is outside,
      the three baselines of 12-25 are not compared with today's arms (the same-session readings S1-S4 stand).
  S1  over the whole run, ours is not behind always load + prefetch: h - s. fails if h is AHEAD.
  S2  over the whole run, ours is not behind load or recompute + prefetch without checks: q - s. fails if q is AHEAD.
  S3  where both other jobs are busy, always load + prefetch leads ours (as always load did on 12-25: -2.90 +- 0.57 s): h - s in
      the both-busy phases. SEEN if h is AHEAD; fails if (NOT SEEN) h is LEVEL or BEHIND.
  S4  where both other jobs are busy, q - s: described (no prediction: q's unchecked prefetch keeps reading the drive, which may
      keep the rule's reading of it fresh).
"""
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.dirname(HERE))   # tools/
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_client_count_sweep as C  # noqa: E402 -- the main run's per-arm pieces, its checks of s and the pooled block bootstrap

R, A, REPO, COND = C.R, C.A, C.REPO, C.COND
LEVEL = 16
SESSIONS = ("lm_si1",)
REFERENCE = "lm_k16"                                       # the 12-25 session of the same setting: s x e a n
KINDS = ("s", "h", "q")
NAMES = {"s": "both decisions (ours)", "h": "always load + prefetch", "q": "load or recompute (ours) + prefetch without checks"}
REF_KINDS = ("n", "a", "e")
REF_NAMES = {"n": "never load", "a": "always load (as shipped)", "e": "the offline estimate"}
PAIRS = (("h", "s"), ("q", "s"))
BANNERS = {"h": R.B.H_BANNERS, "q": R.TH.BANNERS["q"]}      # (must be present, must be absent); s is checked as the sweep's s
SWITCHES = {"h": (1, 0, 0, 0), "q": (1, 1, 0, 1)}          # fast split, quiet-drive pricing, quiet-drive pay, no probe on a busy drive
PINNED = "pinned at most 2.0 GB of the 4 GB tier"
# The run-to-run floors, seconds (the note's section 4; `--noise` reprints what they are set above):
#   h: the sweep's floor for a pair with always load (C.FLOOR["base"]), but CPU busy 0.75 (h lm_dw1 - lm_dw2: -0.71)
#   q: the sweep's floor for ours (C.FLOOR["ours"]), but quiet 0.25, SSD busy 0.60, both busy 1.60 (q lm_dw1 - lm_dw2: -0.22, -0.60, +1.56)
FLOOR = {"h": {"whole": 0.80, "q": 0.20, "s": 2.20, "c": 0.75, "b": 2.20},
         "q": {"whole": 0.25, "q": 0.25, "s": 0.60, "c": 0.30, "b": 1.60}}
# s on two December days: the largest of the ten differences between lm_cn1, lm_cn2, lm_k16, lm_jr1, lm_jr2, rounded up
DAY = {"whole": 0.65, "q": 0.30, "s": 0.60, "c": 0.40, "b": 2.60}
DAY_SESSIONS = ("lm_cn1", "lm_cn2", "lm_k16", "lm_jr1", "lm_jr2")
_CLS = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ [^\n]*?class=(\w+)")


def arm_name(prefix, k):
    return f"{prefix}{C.LETTER}{k}_s{LEVEL}b4"


def classes(serve):
    """{class: requests} over each request's FIRST decision line."""
    first = {}
    for i, cls in _CLS.findall(serve or ""):
        first.setdefault(int(i), cls)
    out = {}
    for cls in first.values():
        out[cls] = out.get(cls, 0) + 1
    return out


def checks(k, name, serve, root):
    """Why an arm is NOT READ ([] when it is the registered arm in the registered setting). s: the sweep's own check of its arm s."""
    if k == "s":
        return C.checks("s", name, serve, LEVEL, root)
    want, never = BANNERS[k]
    bad = [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
    got = (int(R.FAST in serve), int(R.DEVQ in serve), int(R.QPAY in serve), int(C.NOPROBE in serve))
    if got != SWITCHES[k]:
        bad.append(f"switches (fast split, quiet-drive pricing, quiet-drive pay, no probe) {got}, registered {SWITCHES[k]}")
    if PINNED not in serve:
        bad.append("the prefetch is not announced with half of the 4 GB tier")
    if k == "q" and f"{R.DEVQ} " in serve and not re.search(r"SCHED DEVICE QUIET PRICING ACTIVE [^\n]*rS_mbps=%d " % C.RS_MBPS, serve):
        bad.append(f"the quiet drive is not priced at {C.RS_MBPS:,} MB/s (the T500's rate)")
    if k == "h":
        cl = classes(serve)
        other = sum(n for c, n in cl.items() if c != "coin_load")
        if other or re.search(r" sched_coin_rec=[1-9]", serve):
            bad.append(f"always load + prefetch did not load every hit (decisions by class {cl})")
    if C.LIVE in serve or "PREFETCH JUST IN TIME ACTIVE" in serve or "PINNED MEMORY ACCOUNTING ACTIVE" in serve:
        bad.append("a switch of another task is present (CPU live, just in time or the accounting)")
    keep = os.environ.get("RLKV_COTENANT_SSD_JOB")
    os.environ["RLKV_COTENANT_SSD_JOB"] = "reads"            # the registered SSD-busy job; the pilot's reader takes it from the environment
    try:
        bad += R.other_jobs(A._text(os.path.join(root, "logs", f"cotenant_{name}.log")), A._text(os.path.join(root, "logs", f"cpu_busy_{name}.csv")))["bad"]
    finally:
        if keep is None:
            os.environ.pop("RLKV_COTENANT_SSD_JOB", None)
        else:
            os.environ["RLKV_COTENANT_SSD_JOB"] = keep
    m = re.search(r"\bpeak=(\d+) slots=(\d+)", A._text(os.path.join(root, "logs", f".offered_load_{name}")) or "")
    if m and int(m.group(1)) != LEVEL:
        bad.append(f"the runner declared at most {m.group(1)} clients, the level read is {LEVEL}")
    return bad


def _means(by):
    mean = lambda v: statistics.mean(v) if v else None  # noqa: E731
    return {"whole": statistics.mean(by.values()), "cond": {c: mean([t for i, t in by.items() if R.cond_of(i) == c]) for c in "qscb"}}


def arm(prefix, k, root=REPO):
    name = arm_name(prefix, k)
    by = A.ttft_by_index(name, root)
    if by is None:
        return None
    serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{name}.log")) or ""
    return {"arm": name, "by": by, "n": len(by), **_means(by),
            "engine": C.engine_times(A._text(os.path.join(root, "logs", f"metrics_{name}.prom"))),
            "classes": classes(serve), "pre": C.preload_counts(serve), "bad": checks(k, name, serve, root)}


def session(prefix, root=REPO):
    out = {}
    for k in KINDS:
        v = arm(prefix, k, root)
        if v is not None:
            out[k] = v
    return out


def reference(root=REPO):
    """The 12-25 session's arms (s and the three baselines), by request; {} for an arm that is not on the tree."""
    out = {}
    for k in ("s",) + REF_KINDS:
        by = A.ttft_by_index(arm_name(REFERENCE, k), root)
        if by:
            out[k] = {"arm": arm_name(REFERENCE, k), "by": by, "n": len(by), **_means(by)}
    return out


def verdict(d, k, c="whole"):
    """AHEAD / LEVEL / BEHIND of arm k against s: the bar is the larger of two standard errors and k's run-to-run floor."""
    if d is None:
        return None
    bar = max(2 * d[1], FLOOR[k][c])
    return "AHEAD" if d[0] < -bar else "BEHIND" if d[0] > bar else "LEVEL"


def by_cond(x, y, seed=293):
    """x - y paired by request: whole run and per phase kind; None where fewer than 30 requests join."""
    if not x or not y:
        return {c: None for c in ("whole",) + tuple("qscb")}
    return {"whole": R.paired(x, y, seed=seed), **{c: R.paired(x, y, lambda i, c=c: R.cond_of(i) == c, seed=seed) for c in "qscb"}}


def reading(prefix=None, root=REPO):
    prefix = prefix or SESSIONS[0]
    s = session(prefix, root)
    ref = reference(root)
    bad = {k: [f"{s[k]['arm']}: {b}" for b in s[k]["bad"]] if k in s else [] for k in KINDS}
    r = {"session": prefix, "have": [k for k in KINDS if k in s], "arms": s, "ref": ref, "not_read": [x for k in KINDS for x in bad[k]], "pairs": {}, "words": {}}
    state = lambda *ks: "RUNNING" if any(k not in s for k in ks) else "NOT READ" if any(bad[k] for k in ks) else None  # noqa: E731
    for a, b in PAIRS:
        d = {"whole": C.pooled([s], a, b, seed=293), **{c: C.pooled([s], a, b, lambda i, c=c: R.cond_of(i) == c, seed=293) for c in "qscb"}}
        r["pairs"][a + b] = d
        r["words"][a + b] = {c: verdict(d[c], a, c) for c in d}
    # S0: today's s against s of 12-25
    d0 = by_cond(s["s"]["by"] if "s" in s else None, ref["s"]["by"] if "s" in ref else None)
    r["control"] = d0
    r["control_words"] = {c: None if d0[c] is None else "WITHIN" if abs(d0[c][0]) <= DAY[c] else "OUTSIDE" for c in d0}
    r["s0"] = state("s") or ("NOT READ" if d0["whole"] is None else "WITHIN" if r["control_words"]["whole"] == "WITHIN" else "THE DAY DIFFERS")
    w = r["words"]
    r["s1"] = state("s", "h") or ("NOT READ" if w["hs"]["whole"] is None else "FAILS" if w["hs"]["whole"] == "AHEAD" else "HOLDS")
    r["s2"] = state("s", "q") or ("NOT READ" if w["qs"]["whole"] is None else "FAILS" if w["qs"]["whole"] == "AHEAD" else "HOLDS")
    r["s3"] = state("s", "h") or ("NOT READ" if w["hs"]["b"] is None else "SEEN" if w["hs"]["b"] == "AHEAD" else "NOT SEEN")
    r["s4"] = state("s", "q") or (w["qs"]["b"] or "NOT READ")
    # the three baselines of 12-25 against today's arms: only when the control lies within the day-to-day range
    r["cross"] = {}
    if r["s0"] == "WITHIN":
        for k in r["have"]:
            if not bad[k]:
                r["cross"][k] = {b: by_cond(s[k]["by"], ref[b]["by"], seed=293) for b in REF_KINDS if b in ref}
    return r


def report(prefix=None, root=REPO, out=print):
    r = reading(prefix, root)
    f = lambda v, d=2: "--" if v is None else f"{v:.{d}f}"  # noqa: E731
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out(f"session {r['session']}; arms banked: {' '.join(r['have']) or '--'}")
    for k in KINDS:
        if k not in r["arms"]:
            continue
        v = r["arms"][k]; e = v["engine"]; p = v["pre"]
        out(f"  {k} {NAMES[k]} [{v['arm']}]: TTFT {v['whole']:.2f} s ({v['n']} requests) | quiet {f(v['cond']['q'])}  SSD busy {f(v['cond']['s'])}  "
            f"CPU busy {f(v['cond']['c'])}  both busy {f(v['cond']['b'])}" + (" (NOT READ: " + "; ".join(v["bad"]) + ")" if v["bad"] else ""))
        out(f"      wait in the queue {f(e[0]) if e else '--'} s, after the wait {f(e[2]) if e else '--'} s (the engine's histograms, every request)")
        out("      at admission, by class of the first decision: " + (", ".join(f"{c} {n}" for c, n in sorted(v["classes"].items())) or "--"))
        if p:
            out(f"      the prefetch: {f(p['arrivals'], 0)} arrivals, asked for {f(p['asked'], 0)} (a lookup at arrival), started {p['started']} (rank 0), whole {p['whole']}")
    for k in ("s",) + REF_KINDS:
        if k in r["ref"]:
            v = r["ref"][k]
            out(f"  12-25 {k} {REF_NAMES.get(k, NAMES.get(k))} [{v['arm']}]: TTFT {v['whole']:.2f} s | quiet {f(v['cond']['q'])}  SSD busy {f(v['cond']['s'])}  "
                f"CPU busy {f(v['cond']['c'])}  both busy {f(v['cond']['b'])}")
    for a, b in PAIRS:
        d, w = r["pairs"][a + b], r["words"][a + b]
        if d["whole"] is None:
            out(f"  {a} - {b}: --"); continue
        out(f"  {a} - {b}: whole {pm(d['whole'])} {w['whole']} | " + "  ".join(f"{COND[c]} {pm(d[c])} {w[c] or ''}".rstrip() for c in "qscb"))
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    d0, w0 = r["control"], r["control_words"]
    out(f"  S0 the control, s today - s of 12-25 (whole {pm(d0['whole'])}, range {DAY['whole']:.2f}; "
        + "; ".join(f"{COND[c]} {pm(d0[c])} {w0[c] or ''}".rstrip() for c in "qscb") + f"): {r['s0']}")
    out(f"  S1 the whole run, h - s ({pm(r['pairs']['hs']['whole'])}; fails if h is AHEAD): {r['s1']}")
    out(f"  S2 the whole run, q - s ({pm(r['pairs']['qs']['whole'])}; fails if q is AHEAD): {r['s2']}")
    out(f"  S3 both busy, h - s ({pm(r['pairs']['hs']['b'])}; predicted: h AHEAD, as always load on 12-25; fails if not): {r['s3']}")
    out(f"  S4 both busy, q - s ({pm(r['pairs']['qs']['b'])}; described): {r['s4']}")
    if r["s0"] == "WITHIN":
        for k, row in r["cross"].items():
            out(f"  {k} today against 12-25's baselines (another day; described): "
                + "; ".join(f"{k} - {b} whole {pm(d['whole'])}, both busy {pm(d['b'])}" for b, d in row.items()))
    elif r["s0"] == "THE DAY DIFFERS":
        out("  the baselines of 12-25 are not compared with today's arms: the control lies outside the day-to-day range")
    return r


def noise(root=REPO, out=print):
    """What the floors are set above: the same arm in two sessions."""
    rows = []
    for k in ("h", "q"):
        d = by_cond(A.ttft_by_index(arm_name("lm_dw1", k), root), A.ttft_by_index(arm_name("lm_dw2", k), root), seed=263)
        rows.append((k, "lm_dw1", "lm_dw2", d))
        out(f"  {k} lm_dw1 - lm_dw2 (November: the earlier drive, the writing job): whole " + ("--" if d["whole"] is None else f"{d['whole'][0]:+.2f} +- {d['whole'][1]:.2f}")
            + " | " + "  ".join(f"{COND[c]} " + ("--" if d[c] is None else f"{d[c][0]:+.2f}") for c in "qscb"))
    big = {c: 0.0 for c in ("whole",) + tuple("qscb")}
    for i, pa in enumerate(DAY_SESSIONS):
        for pb in DAY_SESSIONS[i + 1:]:
            d = by_cond(A.ttft_by_index(arm_name(pa, "s"), root), A.ttft_by_index(arm_name(pb, "s"), root), seed=263)
            if d["whole"] is None:
                continue
            rows.append(("s", pa, pb, d))
            for c in big:
                if d[c] is not None:
                    big[c] = max(big[c], abs(d[c][0]))
    out("  s in two December sessions, the largest difference of the pairs on the tree: whole "
        + f"{big['whole']:.2f} | " + "  ".join(f"{COND[c]} {big[c]:.2f}" for c in "qscb"))
    out(f"  floors (s): h {FLOOR['h']}; q {FLOOR['q']}; the day-to-day range of s {DAY}")
    return rows


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    print("T293: stand-ins for the two closest policies, in the December setting, Llama-3.1-8B (registered 12-31 in "
          "docs/notes/closest_policies_stand_ins_2026-12-31.md; TTFT per request, s; ten phases of 200: " + " ".join(R.SCHEDULE) + ")")
    if "--noise" in argv:
        noise()
        return 0
    r = report(argv[argv.index("--session") + 1]) if "--session" in argv else report()
    if "--json" in argv:
        strip = lambda v: {kk: vv for kk, vv in v.items() if kk != "by"}  # noqa: E731
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump({"reading": {**{k: v for k, v in r.items() if k not in ("arms", "ref")}, "arms": {k: strip(v) for k, v in r["arms"].items()},
                                   "ref": {k: strip(v) for k, v in r["ref"].items()}}, "names": NAMES}, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
