#!/usr/bin/env python3
"""T290 (registered 2026-12-23 in docs/notes/client_count_sweep_2026-12-23.md, before any arm): THE SWEEP OVER THE NUMBER OF CLIENTS,
Llama-3.1-8B. The latest changing-load run (hiloc4800T3L, 2,000 requests, ten co-tenant phases q s c b q c s q b q, B = 4, the T500
with the reading SSD-busy job) at up to 4, 8, 16 and 32 clients -- what the two decisions do when the wait in the queue is short.
One session a level (lm_k04, lm_k08, lm_k32; the 16-client level: lm_cn1 / lm_cn2 hold arm s, lm_k16 is kept for the other four).
Five arms: s both decisions (ours), x load or recompute only (ours), e the offline estimate, a always load (LMCache as shipped),
n never load. (The repository's code and older notes call load-or-recompute "decision 1" and the preload "decision 2".)

Per level and arm (TTFT per request from the arm's result file, joined by request index):
  - mean TTFT over the run and per phase kind (quiet / SSD busy / CPU busy / both busy; a request's phase is its index, 200 a phase);
  - the mean wait in the queue and the mean time after the wait (TTFT minus wait), from the engine's own histograms in the arm's
    metrics snapshot (logs/metrics_<arm>.prom: every request, every arm); per phase kind the wait is known only for requests that
    reached a load-or-recompute decision (its line carries the wait up to the decision): arms s, x, e;
  - the preload: arrivals, lookups sent at arrival (the preload is asked), preloads started and finished whole (arm s);
  - the decisions: load the CPU part / load everything / recompute (arms s, x, e).
The differences s-n, s-a, s-e, x-n, s-x: the mean over the requests both arms served, +- the 25-request block-bootstrap standard
error (pooled over a level's sessions), whole run and per phase kind.

THE BAR of a difference: the larger of two standard errors and the run-to-run floor -- the largest difference of ONE arm between
two sessions that exists (FLOOR: lm_cn1 / lm_cn2's s and w on the T500 for pairs of s, x, n; T266's a and e, lm_dw1 / lm_dw2, for
pairs with a or e: the only repeats of those two). AHEAD below minus the bar, BEHIND above it, LEVEL inside. `--noise` prints the
measured same-arm differences the floors come from.

REGISTERED READINGS, per level (RUNNING while an arm is missing; NOT READ when an arm of the pair failed a check):
  R1  ours against the best baseline, whole run: FOLLOWS if s is not behind the fastest of n, a, e by more than the bar; BEHIND otherwise.
  R2  load or recompute, whole run: x - n. Predicted AHEAD at every level.
  R3  the preload, quiet phases: s - x. Predicted LEVEL at up to 4 clients (it is not asked: no request waits), AHEAD at 8, 16, 32.
  R4  the preload is asked: the share of arm s's arrivals sent a lookup. Predicted at most 10 % at up to 4 clients, 60-85 % at up to 8,
      at least 90 % at up to 16 and 32.
NOT READ: an arm missing its banners or switches, another quiet-drive rate than 2,733 MB/s, the other jobs off the schedule or not
the reading job, T276's CPU-live treatment present, or an offered load declared for another level.

    tools/analysis/analyze_client_count_sweep.py [--json FILE]      every level
    tools/analysis/analyze_client_count_sweep.py --level 16         one level's registered sessions
    tools/analysis/analyze_client_count_sweep.py --session PREFIX LEVEL    one session (the runner's end line; any five-arm session)
    tools/analysis/analyze_client_count_sweep.py --noise            the same-arm differences between two sessions (the floors)
"""
import json
import os
import random
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.dirname(HERE))   # tools/ (12-04: tools/ is in subfolders)
import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_changing_load_pilot as R  # noqa: E402

A, REPO, COND = R.A, R.REPO, R.COND
LETTER = "v"
LEVELS = (4, 8, 16, 32)
SESSIONS = {4: ("lm_k04",), 8: ("lm_k08",), 16: ("lm_cn1", "lm_cn2", "lm_k16"), 32: ("lm_k32",)}
KINDS = ("s", "x", "e", "a", "n")
NAMES = {"s": "both decisions (ours)", "x": "load or recompute only (ours)", "e": "the offline estimate", "a": "always load (as shipped)",
         "n": "never load"}
PAIRS = (("s", "n"), ("s", "a"), ("s", "e"), ("x", "n"), ("s", "x"))
RS_MBPS, P_US = 2733, 243                                  # the T500's quiet read rate; the estimate's prefill constant
NOPROBE, LIVE = "SCHED NO PROBE ON A BUSY DRIVE ACTIVE", "SCHED CPU LIVE ACTIVE"
SWITCHES = {"s": (1, 1, 1, 1), "x": (1, 1, 0, 1), "e": (1, 0, 0, 0), "a": (0, 0, 0, 0), "n": (0, 0, 0, 0)}   # fast split, quiet pricing, quiet pay, no probe
# The run-to-run floors, seconds (the note's section 4; `--noise` reproduces the first row from the result files):
#   ours / never load: the largest same-arm difference between lm_cn1 and lm_cn2 (s: +0.16 whole, w: -0.23), rounded up
#   pairs with a or e: T266's two sessions (lm_dw1, lm_dw2; the earlier drive, the writing job): e -0.78 whole, -2.14 / -2.17 busy
FLOOR = {"ours": {"whole": 0.25, "q": 0.10, "s": 0.40, "c": 0.30, "b": 1.30},
         "base": {"whole": 0.80, "q": 0.20, "s": 2.20, "c": 0.30, "b": 2.20}}
ASKED = {4: (0.0, 0.10), 8: (0.60, 0.85), 16: (0.90, 1.0), 32: (0.90, 1.0)}   # R4: the predicted share of arrivals sent a lookup
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ [^\n]*?class=(\w+)([^\n]*)")
_PF = re.compile(r"RLKV-PF req=cmpl-rlkv(\d+)-\S+ L=\d+ hits=\d+ ahead=(\d+) running=(\d+)/(\d+)")
_PFW = re.compile(r"Worker_TP0.*RLKV-PF-W req=cmpl-rlkv(\d+)-\S+ disk_keys=(\d+) promoted=(\d+)")


def arm_name(prefix, k, level):
    return f"{prefix}{LETTER}{k}_s{level}b4"


def _max(text, key):
    v = [int(x) for x in re.findall(r"\b%s=(\d+)" % re.escape(key), text)]
    return max(v) if v else None


def engine_times(prom):
    """(mean wait in the queue, mean TTFT, mean time after the wait), seconds, from vLLM's histograms in a metrics snapshot; None
    when the snapshot is missing or empty."""
    def tot(name):
        return sum(float(x) for x in re.findall(r"^vllm:%s\{[^}]*\} ([0-9.e+-]+)" % name, prom or "", re.M))
    n = tot("request_queue_time_seconds_count")
    if not n:
        return None
    q = tot("request_queue_time_seconds_sum") / n
    nt = tot("time_to_first_token_seconds_count")
    t = tot("time_to_first_token_seconds_sum") / nt if nt else None
    return q, t, (None if t is None else t - q)


def decisions(serve):
    """{request index: (class, wait up to the decision in s or None)} from the first decision line of each request."""
    out = {}
    for i, cls, rest in _DEC.findall(serve or ""):
        m = re.search(r" admit_ms=(-?\d+)", rest)
        w = int(m.group(1)) / 1000.0 if m and int(m.group(1)) >= 0 else None
        out.setdefault(int(i), (cls, w))
    return out


def decision_counts(dec):
    """(load the CPU part, load everything, recompute, other) over the requests that reached a decision."""
    c = {"cpu": 0, "all": 0, "recompute": 0}; other = 0
    for cls, _ in dec.values():
        if cls in c:
            c[cls] += 1
        else:
            other += 1
    return c["cpu"], c["all"], c["recompute"], other


def preload_counts(serve):
    """{'arrivals', 'asked' (lookups sent at arrival), 'no_wait' (found a free slot), 'started', 'whole'} for an arm with the preload;
    the counters are the largest over the processes, the starts are rank 0's lines with chunks on the drive."""
    pw = {}
    for i, dk, pr in _PFW.findall(serve or ""):
        if int(dk) > 0:
            o = pw.setdefault(int(i), [0, 0]); o[0] += int(dk); o[1] += int(pr)
    return {"arrivals": _max(serve, "pf_arrivals"), "asked": _max(serve, "pf_sent"), "no_wait": _max(serve, "pf_skipped_idle"),
            "started": len(pw), "whole": sum(1 for dk, pr in pw.values() if pr >= dk)}


def checks(k, name, serve, level, root):
    """Why an arm is NOT READ ([] when it is the registered arm in the registered setting)."""
    want, never = R.B.S_BANNERS if k == "s" else R.TM.EST if k == "e" else R.TH.BANNERS[k]
    bad = [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
    got = (int(R.FAST in serve), int(R.DEVQ in serve), int(R.QPAY in serve), int(NOPROBE in serve))
    if got != SWITCHES[k]:
        bad.append(f"switches (fast split, quiet-drive pricing, quiet-drive pay, no probe) {got}, registered {SWITCHES[k]}")
    if k in ("s", "x") and f"{R.DEVQ} " in serve and not re.search(r"SCHED DEVICE QUIET PRICING ACTIVE [^\n]*rS_mbps=%d " % RS_MBPS, serve):
        bad.append(f"the quiet drive is not priced at {RS_MBPS:,} MB/s (the T500's rate)")
    if k == "e" and not re.search(r"SCHED OFFLINE ESTIMATE ACTIVE p_us=%d(\.0)? rS_mbps=%d " % (P_US, RS_MBPS), serve):
        bad.append(f"the estimate's constants are not {P_US} us / {RS_MBPS:,} MB/s")
    if LIVE in serve:
        bad.append("T276's CPU-live treatment is present")
    keep = os.environ.get("RLKV_COTENANT_SSD_JOB")
    os.environ["RLKV_COTENANT_SSD_JOB"] = "reads"            # the registered SSD-busy job; the pilot's reader takes it from the environment
    try:
        bad += R.other_jobs(A._text(os.path.join(root, "logs", f"cotenant_{name}.log")), A._text(os.path.join(root, "logs", f"cpu_busy_{name}.csv")))["bad"]
    finally:
        if keep is None:
            os.environ.pop("RLKV_COTENANT_SSD_JOB", None)
        else:
            os.environ["RLKV_COTENANT_SSD_JOB"] = keep
    decl = A._text(os.path.join(root, "logs", f".offered_load_{name}"))
    m = re.search(r"\bpeak=(\d+) slots=(\d+)", decl or "")
    if m and int(m.group(1)) != level:
        bad.append(f"the runner declared at most {m.group(1)} clients, the level read is {level}")
    return bad


def arm(prefix, k, level, root=REPO):
    name = arm_name(prefix, k, level)
    by = A.ttft_by_index(name, root)
    if by is None:
        return None
    serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{name}.log")) or ""
    dec = decisions(serve) if k in ("s", "x", "e") else {}
    mean = lambda v: statistics.mean(v) if v else None  # noqa: E731
    waits = {c: mean([w for i, (_, w) in dec.items() if w is not None and R.cond_of(i) == c]) for c in "qscb"}
    return {"arm": name, "by": by, "n": len(by), "whole": statistics.mean(by.values()),
            "cond": {c: mean([t for i, t in by.items() if R.cond_of(i) == c]) for c in "qscb"},
            "engine": engine_times(A._text(os.path.join(root, "logs", f"metrics_{name}.prom"))),
            "wait_dec": {"whole": mean([w for _, w in dec.values() if w is not None]), **waits},
            "dec": decision_counts(dec) if dec else None,
            "pre": preload_counts(serve) if k == "s" else None,
            "bad": checks(k, name, serve, level, root)}


def session(prefix, level, root=REPO):
    out = {}
    for k in KINDS:
        v = arm(prefix, k, level, root)
        if v is not None:
            out[k] = v
    return out


def pooled(ss, a, b, sel=lambda i: True, blk=25, n=400, seed=290):
    """(mean of a - b over every session's joined requests the selector takes, the block-bootstrap SE over the sessions' 25-request
    blocks); None with fewer than 30 joined requests."""
    blocks, alld = [], []
    for s in ss:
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


def floor(a, b, c="whole"):
    return FLOOR["base" if (a in ("a", "e") or b in ("a", "e")) else "ours"][c]


def verdict(d, a, b, c="whole"):
    """AHEAD / LEVEL / BEHIND of a against b: the bar is the larger of two standard errors and the run-to-run floor."""
    if d is None:
        return None
    bar = max(2 * d[1], floor(a, b, c))
    return "AHEAD" if d[0] < -bar else "BEHIND" if d[0] > bar else "LEVEL"


def reading(level, prefixes=None, root=REPO):
    prefixes = list(prefixes if prefixes is not None else [p for p in SESSIONS[level] if any(A.ttft_by_index(arm_name(p, k, level), root) for k in KINDS)])
    ss = [session(p, level, root) for p in prefixes]
    have = sorted({k for s in ss for k in s}, key=KINDS.index)
    bad = {k: [f"{s[k]['arm']}: {b}" for s in ss if k in s for b in s[k]["bad"]] for k in have}
    r = {"level": level, "sessions": prefixes, "have": have, "arms": ss, "not_read": [x for k in have for x in bad[k]], "pairs": {}}
    for a, b in PAIRS:
        d = {"whole": pooled(ss, a, b), **{c: pooled(ss, a, b, lambda i, c=c: R.cond_of(i) == c) for c in "qscb"}}
        r["pairs"][a + b] = {"d": d, "v": {c: verdict(d[c], a, b, c) for c in d}}
    mean_of = lambda k: (lambda v: statistics.mean(v) if v else None)([s[k]["whole"] for s in ss if k in s])  # noqa: E731
    state = lambda *ks: "RUNNING" if any(k not in have for k in ks) else "NOT READ" if any(bad[k] for k in ks) else None  # noqa: E731
    # R1: ours against the best baseline over the whole run
    r["r1"] = state("s", "n", "a", "e")
    if r["r1"] is None:
        best = min(("n", "a", "e"), key=mean_of); r["best"] = best
        r["r1"] = "BEHIND" if r["pairs"]["s" + best]["v"]["whole"] == "BEHIND" else "FOLLOWS"
    r["r2"] = state("x", "n") or r["pairs"]["xn"]["v"]["whole"] or "NOT READ"
    r["r3"] = state("s", "x") or r["pairs"]["sx"]["v"]["q"] or "NOT READ"
    # R4: the share of arm s's arrivals that were sent a lookup (the preload is asked), against the level's predicted band
    pre = [s["s"]["pre"] for s in ss if "s" in s and s["s"]["pre"] and s["s"]["pre"]["arrivals"]]
    r["asked_share"] = (sum(p["asked"] or 0 for p in pre) / sum(p["arrivals"] for p in pre)) if pre else None
    lo, hi = ASKED[level]
    r["r4"] = state("s") or ("NOT READ" if r["asked_share"] is None else "CONFIRMS" if lo <= r["asked_share"] <= hi else "FAILS")
    return r


def report(level, prefixes=None, root=REPO, out=print):
    r = reading(level, prefixes, root)
    f = lambda v, d=2: "--" if v is None else f"{v:.{d}f}"  # noqa: E731
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out(f"up to {level} clients -- sessions {' '.join(r['sessions']) or '(none banked)'}; arms banked: {' '.join(r['have']) or '--'}")
    for s in r["arms"]:
        for k in KINDS:
            if k not in s:
                continue
            v = s[k]; e = v["engine"]
            out(f"  {k} {NAMES[k]} [{v['arm']}]: TTFT {v['whole']:.2f} s ({v['n']} requests) | quiet {f(v['cond']['q'])}  SSD busy {f(v['cond']['s'])}  "
                f"CPU busy {f(v['cond']['c'])}  both busy {f(v['cond']['b'])}" + (" (NOT READ: " + "; ".join(v["bad"]) + ")" if v["bad"] else ""))
            out(f"      wait in the queue {f(e[0]) if e else '--'} s, after the wait {f(e[2]) if e else '--'} s (the engine's histograms, every request)"
                + ("" if v["wait_dec"]["whole"] is None else f" | wait up to the decision, requests with a cached prefix: {f(v['wait_dec']['whole'])} s -- "
                   + "  ".join(f"{COND[c]} {f(v['wait_dec'][c])}" for c in "qscb")))
            if v["dec"]:
                out(f"      decisions: load the CPU part {v['dec'][0]}, load everything {v['dec'][1]}, recompute {v['dec'][2]}" + (f", other {v['dec'][3]}" if v["dec"][3] else ""))
            if v["pre"]:
                p = v["pre"]
                out(f"      the preload: {f(p['arrivals'], 0)} arrivals, asked for {f(p['asked'], 0)} (a lookup at arrival), {f(p['no_wait'], 0)} found a free slot; "
                    f"started {p['started']}, finished whole {p['whole']}")
    for a, b in PAIRS:
        p = r["pairs"][a + b]
        if p["d"]["whole"] is None:
            out(f"  {a} - {b}: --"); continue
        out(f"  {a} - {b}: whole {pm(p['d']['whole'])} {p['v']['whole']} | " + "  ".join(f"{COND[c]} {pm(p['d'][c])} {p['v'][c] or ''}".rstrip() for c in "qscb"))
    for nr in r["not_read"]:
        out("  NOT READ " + nr)
    lo, hi = ASKED[level]
    out(f"  R1 ours against the best baseline, whole run: {r['r1']}" + (f" (the fastest of n, a, e: {r['best']})" if "best" in r else ""))
    out(f"  R2 load or recompute against never load, whole run (predicted AHEAD): {r['r2']}")
    out(f"  R3 the preload in the quiet phases, s - x (predicted {'LEVEL' if level <= 4 else 'AHEAD'}): {r['r3']}")
    out(f"  R4 the preload is asked for {f(None if r['asked_share'] is None else 100 * r['asked_share'], 0)} % of arrivals "
        f"(predicted {100 * lo:.0f}-{100 * hi:.0f} %): {r['r4']}")
    return r


def noise(root=REPO, out=print):
    """The same arm in two sessions: the differences the floors are set above."""
    rows = []
    for (pa, pb, kinds, level, what) in (("lm_cn1", "lm_cn2", ("s", "w"), 16, "the T500, the reading job"),
                                         ("lm_dw1", "lm_dw2", ("n", "a", "e", "x", "s"), 16, "T266: the earlier drive, the writing job")):
        for k in kinds:
            x, y = A.ttft_by_index(arm_name(pa, k, level), root), A.ttft_by_index(arm_name(pb, k, level), root)
            if not x or not y:
                continue
            d = {"whole": R.paired(x, y), **{c: R.paired(x, y, lambda i, c=c: R.cond_of(i) == c) for c in "qscb"}}
            rows.append((k, pa, pb, what, d))
            out(f"  {k} {pa} - {pb} ({what}): whole " + ("--" if d["whole"] is None else f"{d['whole'][0]:+.2f} +- {d['whole'][1]:.2f}") + " | "
                + "  ".join(f"{COND[c]} " + ("--" if d[c] is None else f"{d[c][0]:+.2f}") for c in "qscb"))
    out(f"  floors (s): ours / never load {FLOOR['ours']}; pairs with a or e {FLOOR['base']}")
    return rows


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    print("T290: the sweep over the number of clients, Llama-3.1-8B (registered 12-23; TTFT per request, s; ten phases of 200: " + " ".join(R.SCHEDULE) + ")")
    if "--noise" in argv:
        noise(); return 0
    if "--session" in argv:
        i = argv.index("--session"); report(int(argv[i + 2]), [argv[i + 1]]); return 0
    levels = [int(argv[argv.index("--level") + 1])] if "--level" in argv else LEVELS
    rs = [report(lv) for lv in levels]
    if "--json" in argv:
        strip = lambda r: {**{k: v for k, v in r.items() if k != "arms"}, "arms": [{k: {kk: vv for kk, vv in v.items() if kk != "by"} for k, v in s.items()} for s in r["arms"]]}  # noqa: E731
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump({"levels": [strip(r) for r in rs], "names": NAMES, "floor": FLOOR}, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
