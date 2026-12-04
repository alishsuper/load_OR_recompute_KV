#!/usr/bin/env python3
"""T256 (registered 2026-11-15, docs/notes/busy_cpu_2026-11-15.md): a busy CPU in place of the busy SSD, Llama-3.1-8B -- T241's
runner, model, workload (hiloc4800T3L, 1,000 requests, up to 16 clients, B = 4) and tiers on the Crucial, with ONE change: the other
job does not write to the SSD, it loads the CPU (tools/cotenants/cpu_cotenant.py: 44 of 48 logical CPUs, each copying a 256 MB buffer back and
forth), on from completion 250 to 500 and from 750 to 1,000. The SSD stays quiet for the whole run. Seven arms, one session (lm_b1):
n always recompute, a always load, h always load + preload (CachedAttention-style: the policy in our engine, not their system),
e the offline estimate (243 us / 2,198 MB/s), x decision 1, q decision 1 + preload, j decision 1 + decision 2.

Why: decision 1 measures outcomes (how fast recent loads came back, the GPU's time per token), not causes. A busy CPU can slow both
sides: the load (the read, the copies through CPU memory, the CPU-to-GPU copy) and the recompute (the engine's own loop). Known gap:
the part of a hit already in CPU memory is priced as nearly free.

REGISTERED before the run. Whole-run TTFT per request joined by id, +- the 25-request block standard error; "busy" = the requests
with index 250-499 and 750-999 (by request index, the same requests beside every policy), "quiet" = the rest:
  DECISION 1 HOLDS: x is not behind the better of n and a by more than two standard errors, on the whole run and on the busy requests.
  DECISION 1 ADAPTS: it holds AND the share of cached prefixes it loads on the busy requests differs from the quiet requests by 20
    points or more (the prices it compared are printed beside it).
  DECISION 1 LOSES: x is behind the better fixed policy by more than two standard errors (whole run or busy requests).
  NOT READ: the CPU was not loaded as registered in n, a or x, or one of them failed a check. RUNNING: an arm of the eight is missing.
Expected: the SSD is quiet, so on the quiet requests decision 1 ties always load (as on the Crucial's quiet phases); the open question
is the busy requests. One session: differences between single runs.
AMENDED 11-15 before the start: an eighth arm s = x + decision 2's rate variant (T242's arm; a preload is gated on the preloads' own
throughput, whatever slows them), run last; described, no bar: s - x, s - q, s - j and its preloads started / done on the busy requests.
Described, no bar: x - e, q - x, j - x, j - q (decision 2's gate reads the SSD, which is quiet: expected level with q); x - h, q - h,
j - h (always load + preload: on a quiet SSD every load is cheap and hidden in the wait, so h is expected among the fastest; the
busy-SSD comparison is a later heavy-writer session, not this run); the preloads of h, q and j; from arm x's decision lines per phase the hits, loaded, recomputed, and the medians of the SSD rate, the SSD wait, the
GPU's us per token and the two prices; the other job's GB/s and the CPU utilisation per arm.
CHECKS per arm (an arm that fails one is not read): T241's banners (the estimate: T246's, priced with 243 us and 2,198 MB/s); the
other job started twice and was stopped by the driver, never by itself; every second of it shows the registered workers and copies
above zero in at least 90 % of the seconds; the CPU utilisation while it ran (logs/cpu_busy_ARM.csv, every 5 s) is at least 85 %; it
wrote nothing (no writer line in its log). h, q and j: pinned bytes above 0 and at most the 2 GB cap. h: the scheduler hook in coin
mode at P(load) = 1.00 with the preload at arrival, no probe / current rate / gate; preloads completed above 0; no hit recomputed.

    tools/analysis/analyze_busy_cpu.py [prefix] [--json FILE]
    tools/analysis/analyze_busy_cpu.py --effect ARM [--workers N]        the arm's CPU load against the registration (exit 1 if not)
    tools/analysis/analyze_busy_cpu.py --effect-live ARM [--workers N]   the same while the arm runs (passes when the other job is off)
"""
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import analyze_heavy_writer_llama31 as TH  # noqa: E402
import analyze_heavy_writer_mistral as TM  # noqa: E402
import analyze_heavy_writer_second_ssd as TK  # noqa: E402
import analyze_preload_cpu_room as TR  # noqa: E402

A = TH.A
REPO = TH.REPO
SESSION = "lm_b1"
KINDS = ("n", "a", "h", "e", "x", "q", "j", "s")   # s: amended 11-15 before the start (the rate variant of decision 2, T242's arm), run last
NAMES = {"n": "always recompute", "a": "always load", "h": "always load + preload (CachedAttention-style)", "e": "offline estimate", "x": "decision 1", "q": "decision 1 + preload", "j": "decision 1 + decision 2", "s": "decision 1 + decision 2's rate variant"}
BUSY = ((250, 500), (750, 1000))
PAIRS = (("x", "n"), ("x", "a"), ("x", "e"), ("q", "x"), ("j", "x"), ("j", "q"), ("x", "h"), ("q", "h"), ("j", "h"), ("s", "x"), ("s", "q"), ("s", "j"))
H_BANNERS = (("SCHED RULE ACTIVE", "SCHED COIN MODE ACTIVE p_load=1.00", "PREFETCH AT ARRIVAL ACTIVE"),
             ("SCHED PROBE ACTIVE", "SCHED CURRENT RATE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE", "PREFETCH LEVERS ACTIVE", "PREFETCH RATE RULE ACTIVE",
              "DRIVE GATE ACTIVE", "OUTCOME GATE ACTIVE", "PREFETCH WHOLE HIT ACTIVE"))
S_BANNERS = (TH.RULE + ("PREFETCH RATE RULE ACTIVE",), ("PREFETCH DRIVE GATE ACTIVE", "PREFETCH OUTCOME GATE ACTIVE"))   # T242's check of arm s
CPU_MIN, COPY_SHARE, SKIP_S, ADAPT_POINTS = 85.0, 0.90, 5, 20.0
P_US, RS_MBPS, PIN_CAP = 243, 2198, 2 << 30
_JOB = re.compile(r"^CPUJOB t=(\d+) workers=(\d+) gb_s=([0-9.]+)", re.M)
_START = re.compile(r"^CPUJOB START t=(\d+) workers=(\d+) buf_mb=(\d+)", re.M)
_END = re.compile(r"^CPUJOB END t=(\d+) workers=(\d+) secs=(\d+) gb=(\d+)", re.M)
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ .*?hits=(\d+) hC=(\d+) hS=(\d+) p_us=(\d+) .*?rS_mbps=(\d+) waitS_ms=(\d+) .*?class=(\w+) .*?t_load_ms=(\d+)")


def busy(i):
    return any(lo <= i < hi for lo, hi in BUSY)


def quiet(i):
    return not busy(i)


def cpu_csv(text):
    """[(epoch, busy percent)] of the runner's sampler (t,busy_pct; a header line)."""
    rows = []
    for ln in (text or "").splitlines():
        p = ln.split(",")
        try:
            rows.append((int(float(p[0])), float(p[1])))
        except (ValueError, IndexError):
            continue
    return rows


def cpu_job(cot, csv_text, workers=None, live=False):
    """The other job of one arm against the registration, from the driver's log (with the job's own lines) and the CPU sampler."""
    cot = cot or ""
    starts = [(int(t), int(w)) for t, w, _ in _START.findall(cot)]; ends = [int(t) for t, _, _, _ in _END.findall(cot)]
    job = [(int(t), int(w), float(g)) for t, w, g in _JOB.findall(cot)]
    spans = [(t, min([e for e in ends if e >= t] or [10 ** 12])) for t, _ in starts]
    rows = cpu_csv(csv_text)
    inside = [b for t, b in rows if any(lo + SKIP_S <= t <= hi for lo, hi in spans)]
    outside = [b for t, b in rows if not any(lo <= t <= hi + SKIP_S for lo, hi in spans)]
    reg = workers if workers is not None else (starts[0][1] if starts else None)
    on, off = len(re.findall(r"^\d\d:\d\d:\d\d COTENANT ON", cot, re.M)), len(re.findall(r"^\d\d:\d\d:\d\d COTENANT OFF", cot, re.M))
    r = {"starts": on, "offs": off, "by_itself": cot.count("STOPPED BY ITSELF"), "wrote": bool(re.search(r"^(W|DONE) \d", cot, re.M)),
         "workers": reg, "workers_min": min((w for _, w, _ in job), default=None), "seconds": len(job),
         "gb_s": statistics.median(g for _, _, g in job) if job else None,
         "copying_share": (sum(1 for _, _, g in job if g > 0) / len(job)) if job else None,
         "util_busy": statistics.mean(inside) if inside else None, "util_quiet": statistics.mean(outside) if outside else None,
         "util_samples": len(inside), "on_now": bool(starts) and len(ends) < len(starts)}
    bad = []
    if live and not r["on_now"]:
        r["bad"] = bad
        return r                                              # the other job is off right now: nothing to see yet
    if not live and on != 2:
        bad.append(f"the other job started {on} time(s) (want 2)")
    if r["by_itself"]:
        bad.append("the other job stopped by itself")
    if r["wrote"]:
        bad.append("a writer wrote to the SSD (the registration: no bytes)")
    if not job:
        bad.append("no line of the CPU job in the driver's log")
    else:
        tail = job[-10:] if live else job
        if reg is None or min(w for _, w, _ in tail) != reg or any(w != reg for _, w in starts):
            bad.append(f"workers {sorted({w for _, w, _ in tail})}, registered {reg}")
        share = sum(1 for _, _, g in tail if g > 0) / len(tail)
        if share < COPY_SHARE:
            bad.append(f"copies above zero in {share:.0%} of its seconds (want at least {COPY_SHARE:.0%})")
    u = (statistics.mean(inside[-4:]) if inside[-4:] else None) if live else r["util_busy"]
    if u is None or (not live and len(inside) < 5):
        if not live or len(job) > 30:
            bad.append(f"{len(inside)} CPU sample(s) while the other job ran (the sampler's file is missing or short)")
    elif u < CPU_MIN:
        bad.append(f"CPU utilisation {u:.0f} % while the other job ran (want at least {CPU_MIN:.0f} %)")
    r["bad"] = bad
    return r


def decisions(serve):
    """Per phase from decision 1's lines: hits, loaded, recomputed, and the medians it measured and priced with."""
    out = {}
    rows = [(int(i), int(h), int(hc), int(hs), int(p), int(rs), int(ws), c, int(tl)) for i, h, hc, hs, p, rs, ws, c, tl in _DEC.findall(serve or "")]
    for name, sel in (("busy", busy), ("quiet", quiet)):
        v = [r for r in rows if r[1] > 0 and sel(r[0])]
        med = lambda xs: (statistics.median(xs) if xs else None)  # noqa: E731
        rec = sum(1 for r in v if r[7] == "recompute")
        out[name] = {"hits": len(v), "loaded": len(v) - rec, "recomputed": rec, "loaded_share": (100.0 * (len(v) - rec) / len(v)) if v else None,
                     "from_ssd": sum(1 for r in v if r[7] != "recompute" and r[3] > 0),
                     "rs_mbps": med([r[5] for r in v if r[5] > 0]), "wait_ms": med([r[6] for r in v]), "p_us": med([r[4] for r in v]),
                     "load_ms": med([r[8] for r in v if r[8] > 0]), "recompute_ms": med([r[4] * r[1] / 1e3 for r in v])}
    return out


def preloads_by_phase(serve):
    """{'busy' | 'quiet': (preloads started, of which every chunk was promoted)} of one arm, by the request's index (rank 0's lines)."""
    pf = {}
    for i, dk, pr, pn, b, ms in TR._PFW.findall(serve):
        i, dk, pr = int(i), int(dk), int(pr)
        if dk > 0:
            o = pf.setdefault(i, [0, 0]); o[0] += dk; o[1] += pr
    out = {}
    for nm, sel in (("busy", busy), ("quiet", quiet)):
        v = [o for i, o in pf.items() if sel(i)]
        out[nm] = (len(v), sum(1 for dk, pr in v if pr >= dk))
    return out


def session(prefix=SESSION, root=REPO, workers=None):
    out = {}
    for k in KINDS:
        arm = A.arm_name(prefix, k)
        by = A.ttft_by_index(arm, root)
        if by is None:
            continue
        serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
        want, never = TM.EST if k == "e" else H_BANNERS if k == "h" else S_BANNERS if k == "s" else TH.BANNERS[k]
        bad = [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
        if k in TH.MIN_RETRIEVE:
            mr = sorted({int(x) for x in re.findall(r"'min_retrieve_tokens': (\d+)", serve)})
            if mr != [TH.MIN_RETRIEVE[k]]:
                bad.append(f"min_retrieve_tokens {mr}, registered {TH.MIN_RETRIEVE[k]}")
        if k in "hqjs":
            b = TR.pinned_bad(TH.counter(serve, "pf_pinned_bytes"), PIN_CAP)
            if b:
                bad.append(b)
        if k == "h":
            rec = (TH.counter(serve, "sched_coin_rec") or 0) + len(re.findall(r"RLKV-DEC .*?class=(?:recompute|coin_rec)\b", serve))
            if rec or not (TH.counter(serve, "sched_coin_load") or 0):
                bad.append(f"{TH.counter(serve, 'sched_coin_load')} hit(s) loaded and {rec} recomputed (registered: every hit loaded)")
            if not TR.cut_short(serve)["completed"]:
                bad.append("no preload completed")
        if k == "s" and not TR.cut_short(serve)["preloads"]:
            bad.append("no preload started")
        if k == "e":
            n_dec, n_off = TH.counter(serve, "sched_decisions"), TH.counter(serve, "sched_offline_decisions")
            if not n_dec or n_dec != n_off:
                bad.append(f"{n_off} of {n_dec} decisions priced from the constants")
            ps, rs = TK.priced_with(serve)
            if ps != {P_US} or rs != {RS_MBPS}:
                bad.append(f"priced with p {sorted(ps)} us, R_S {sorted(rs)} MB/s; registered {P_US} us and {RS_MBPS} MB/s")
        cpu = cpu_job(A._text(os.path.join(root, "logs", f"cotenant_{arm}.log")), A._text(os.path.join(root, "logs", f"cpu_busy_{arm}.csv")), workers)
        bad += cpu["bad"]
        mean = lambda sel: (lambda v: statistics.mean(v) if v else None)([t for i, t in by.items() if sel(i)])  # noqa: E731
        out[k] = {"arm": arm, "by": by, "whole": statistics.mean(by.values()), "busy": mean(busy), "quiet": mean(quiet), "bad": bad, "cpu": cpu,
                  "dec": decisions(serve) if k not in "nah" else None, "pre": dict(TR.cut_short(serve), by_phase=preloads_by_phase(serve)) if k in "hqjs" else None}
    return out


def reading(s):
    r = {"pairs": {}, "outcome": "RUNNING", "best": {}, "behind": {}, "shares": None,
         "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for v in s.values() if v["bad"]]}
    for a, b in PAIRS:
        if a in s and b in s and not s[a]["bad"] and not s[b]["bad"]:
            r["pairs"][a + b] = {nm: TH.paired(s[a]["by"], s[b]["by"], sel) for nm, sel in (("whole", lambda i: True), ("busy", busy), ("quiet", quiet))}
    if not all(k in s for k in KINDS):
        return r
    if any(s[k]["bad"] for k in "nax"):
        r["outcome"] = "NOT READ"
        return r
    lose = False
    for nm in ("whole", "busy"):
        best = min("na", key=lambda k: s[k][nm]); d = r["pairs"]["x" + best][nm]
        r["best"][nm] = best; r["behind"][nm] = d
        if d is None:
            r["outcome"] = "NOT READ"
            return r
        lose = lose or d[0] > 2 * d[1]
    dq, db = s["x"]["dec"]["quiet"]["loaded_share"], s["x"]["dec"]["busy"]["loaded_share"]
    r["shares"] = (dq, db)
    if lose:
        r["outcome"] = "DECISION 1 LOSES"
    elif dq is not None and db is not None and abs(dq - db) >= ADAPT_POINTS:
        r["outcome"] = "DECISION 1 ADAPTS"
    else:
        r["outcome"] = "DECISION 1 HOLDS"
    return r


def report(prefix=SESSION, root=REPO, out=print, workers=None):
    out("T256: a busy CPU in place of the busy SSD, Llama-3.1-8B (registered 11-15; TTFT per request, s; busy = requests 250-499 and 750-999)")
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    f = lambda v, d=2: "--" if v is None else f"{v:.{d}f}"  # noqa: E731
    s = session(prefix, root, workers); r = reading(s)
    for k in KINDS:
        if k not in s:
            out(f"  {k} {NAMES[k]}: not run yet"); continue
        v = s[k]; c = v["cpu"]
        out(f"  {k} {NAMES[k]}: whole {v['whole']:.2f}  busy {f(v['busy'])}  quiet {f(v['quiet'])}" + (" (NOT READ: " + "; ".join(v["bad"]) + ")" if v["bad"] else "")
            + f" | the other job: {c['starts']} start(s), {c['workers']} workers, {f(c['gb_s'], 0)} GB/s copied, CPU {f(c['util_busy'], 0)} % while it ran, {f(c['util_quiet'], 0)} % otherwise"
            + (f" | preloads {v['pre']['preloads']} (completed {v['pre']['completed']}), pf_no_room {v['pre']['no_room']}; started / done on the busy requests "
               f"{v['pre']['by_phase']['busy'][0]} / {v['pre']['by_phase']['busy'][1]}, on the quiet {v['pre']['by_phase']['quiet'][0]} / {v['pre']['by_phase']['quiet'][1]}" if v["pre"] else ""))
    if "x" in s:
        for nm in ("quiet", "busy"):
            d = s["x"]["dec"][nm]
            out(f"  decision 1, {nm} requests: hits {d['hits']}, loaded {d['loaded']} ({f(d['loaded_share'], 0)} %), recomputed {d['recomputed']}; medians: SSD {f(d['rs_mbps'], 0)} MB/s, "
                f"wait {f(d['wait_ms'], 0)} ms, p {f(d['p_us'], 0)} us; priced load {f(d['load_ms'], 0)} ms against recompute {f(d['recompute_ms'], 0)} ms")
    for key, v in r["pairs"].items():
        out(f"  {key[0]} - {key[1]}: whole {pm(v['whole'])}   busy {pm(v['busy'])}   quiet {pm(v['quiet'])}")
    for nm, d in r["behind"].items():
        out(f"  {nm}: the better fixed policy is {NAMES[r['best'][nm]]}; x - it {pm(d)}")
    out(f"  OUTCOME: {r['outcome']}" + (f" (loaded share quiet {f(r['shares'][0], 0)} %, busy {f(r['shares'][1], 0)} %)" if r["shares"] else ""))
    return s, r


def to_json(s, r):
    return {"arms": {k: {kk: vv for kk, vv in v.items() if kk != "by"} for k, v in s.items()}, "pairs": r["pairs"], "outcome": r["outcome"],
            "best": r["best"], "behind": r["behind"], "shares": r["shares"], "not_read": r["not_read"], "names": NAMES, "busy": BUSY}


def effect(arm, workers=None, live=False, root=REPO, out=print):
    c = cpu_job(A._text(os.path.join(root, "logs", f"cotenant_{arm}.log")), A._text(os.path.join(root, "logs", f"cpu_busy_{arm}.csv")), workers, live)
    f = lambda v: "--" if v is None else f"{v:.0f}"  # noqa: E731
    out(f"  T256 CPU EFFECT {arm}{' (live)' if live else ''}: starts {c['starts']}, workers {c['workers_min']} of {c['workers']}, {f(c['gb_s'])} GB/s copied, "
        f"CPU {f(c['util_busy'])} % while it ran ({c['util_samples']} samples), {f(c['util_quiet'])} % otherwise, wrote to the SSD: {'YES' if c['wrote'] else 'no'}"
        + (" -- the other job is off now" if live and not c["on_now"] else "") + (" -- FAIL: " + "; ".join(c["bad"]) if c["bad"] else " -- ok"))
    return 1 if c["bad"] else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    w = None
    if "--workers" in argv:
        i = argv.index("--workers"); w = int(argv[i + 1]); del argv[i:i + 2]
    for flag, live in (("--effect", False), ("--effect-live", True)):
        if flag in argv:
            return effect(argv[argv.index(flag) + 1], w, live)
    jf = None
    if "--json" in argv:
        i = argv.index("--json"); jf = argv[i + 1]; del argv[i:i + 2]
    s, r = report(argv[0] if argv else SESSION, workers=w)
    if jf:
        with open(jf, "w") as fh:
            json.dump(to_json(s, r), fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
