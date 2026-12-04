#!/usr/bin/env python3
"""T274 (registered 11-28 in docs/notes/t274_every_rank_qwen3_2026-11-28.md, before any of its arms): DECISION 1 SEES EACH RANK'S
CHUNKS, ON QWEN3-8B. T273's run (T262's run whose load changes: ten phases of 200, q s c b q c s q b q; the Crucial; up to 16), three
arms with the engine as shipped: s (the full system), y (s + RLKV_SCHED_CPU_BEYOND_GPU=1: the chunks vLLM's GPU prefix holds are no
CPU part (T194) + RLKV_SCHED_CPU_EVERY_RANK=1: a chunk counts as in CPU memory only if every rank holds it there) and n (always
recompute). Two sessions, opposite orders: lm_ec1 (forward s y n), lm_ec2 (reverse n y s).

The bars, POOLED over the two sessions (TTFT per request joined by id within a session; the 25-request block standard error over all
the sessions' blocks), each fixed before any arm:
  G1, THE FIX'S JOB -- y - s over the SSD-busy and both-busy requests (800 a session): HELPS if below -2 SE, HURTS if above +2 SE,
      LEVEL otherwise.
  G2, NO HARM WHERE THE DRIVE IS QUIET -- y - s over the quiet and CPU-busy requests (1,200 a session): HOLDS unless above +2 SE
      (HURTS).
  G3, FASTEST IN EVERY COLUMN -- per condition (quiet, SSD busy, CPU busy, both busy) y has the lowest pooled mean of the three arms:
      YES in a column, or NO.
  Better = G1 HELPS and G2 HOLDS.
  NOT READ: an arm failed a check (T263's banners and switches, the other jobs' schedule, the writer to each busy phase's end, the
  no-probe banner on s y, y's two banners and neither on s n, no onset or abandon banner anywhere, 2,000 requests). RUNNING: an arm
  is missing.
SESSIONS: two, fixed before any data. A third runs only on a TECHNICAL trigger and the user's word: an arm NOT READ, the drive
throttled during an arm, or the two sessions' y - s over the busy requests differ by more than their own noise.
Described beside (the mechanism), per condition in s and y: the loads of the "CPU part" that took over 1 s on the slower rank (count,
seconds), the loads of a whole hit from the SSD, and in y the decisions whose CPU count another rank lowered (hCe < hC) or the GPU
prefix moved (hCb).

Llama-3.1-8B (lm_ec3 / lm_ec4) and Mistral-7B (lm_ec5 / lm_ec6): after the 11-30 meeting, on the user's word; the same arms and bars.

    tools/t274_analysis.py [--model qwen3|llama31|mistral] [--json FILE]
"""
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_changing_load_pilot as R  # noqa: E402
import analyze_changing_load as T2  # noqa: E402

A, REPO, COND = R.A, R.REPO, R.COND
MODELS = {"qwen3": ("Qwen3-8B", "w", ("lm_ec1", "lm_ec2")),            # the arm letters as T262-1 named them
          "llama31": ("Llama-3.1-8B", "v", ("lm_ec3", "lm_ec4")),
          "mistral": ("Mistral-7B-v0.3", "m", ("lm_ec5", "lm_ec6"))}
LETTER, SESSIONS = MODELS["qwen3"][1], MODELS["qwen3"][2]
ORDERS = ("forward", "reverse")
KINDS = ("s", "y", "n")
NAMES = {"s": "the full system (as shipped)", "y": "the full system + each rank's chunks", "n": "always recompute"}
Y_BANNERS = ("RLKV: SCHED CPU PART COUNTED BEYOND THE GPU PREFIX", "RLKV: SCHED CPU PART COUNTED ON EVERY RANK")
NEVER = ("BUSY ONSET", "ABANDON ACTIVE")
BUSY = ("s", "b")                              # SSD busy, both busy
QUIET = ("q", "c")                             # quiet, CPU busy
_DEC = re.compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S+ L=\d+ gpu=(\d+) hits=\d+ hC=(\d+) hS=(\d+) .*?class=(\w+)([^\n]*)")
_RET = re.compile(r"\[req_id=cmpl-rlkv(\d+)-\S+\] Retrieved \d+ out of [^\n]*?cost ([\d.]+) ms")


def mechanism(serve):
    """Per condition, from the scheduler's decision lines (the last a request) and the workers' Retrieved lines (the slower rank):
    ssd_loads -- loads of a whole hit with an SSD part (class all, hS > 0); slow_cpu / slow_cpu_s -- loads of the CPU part (class cpu)
    that took over 1 s on the slower rank, and their seconds; rank_lowered -- lines whose CPU count another rank lowered (hCe < hC);
    gpu_moved -- lines whose counts the GPU prefix moved (hCb / hSb against the counts before it)."""
    out = {k: {c: 0 for c in "qscb"} for k in ("ssd_loads", "slow_cpu", "rank_lowered", "gpu_moved")}
    out["slow_cpu_s"] = {c: 0.0 for c in "qscb"}
    slow = {}
    for m in _RET.finditer(serve or ""):
        i = int(m.group(1)); slow[i] = max(slow.get(i, 0.0), float(m.group(2)) / 1e3)
    last = {}
    for m in _DEC.finditer(serve or ""):
        last[int(m.group(1))] = m
    for i, m in last.items():
        c = R.cond_of(i)
        hc, hs, cls, rest = int(m.group(3)), int(m.group(4)), m.group(5), m.group(6)
        if hs > 0 and cls == "all":
            out["ssd_loads"][c] += 1
        if cls == "cpu" and slow.get(i, 0.0) > 1.0:
            out["slow_cpu"][c] += 1; out["slow_cpu_s"][c] += slow[i]
        e = re.search(r" hCe=(\d+) hSe=(\d+)", rest)
        if e and int(e.group(1)) < hc:
            out["rank_lowered"][c] += 1
        b = re.search(r" hCb=(\d+) hSb=(\d+)", rest)
        if b:
            base = (int(e.group(1)), int(e.group(2))) if e else (hc, hs)
            if (int(b.group(1)), int(b.group(2))) != base:
                out["gpu_moved"][c] += 1
    return out


def one(prefix, root=REPO, letter=None):
    keep = A.LETTER
    A.LETTER = LETTER if letter is None else letter
    try:
        out = {}
        for k in KINDS:
            arm = A.arm_name(prefix, k)
            by = A.ttft_by_index(arm, root)
            if by is None:
                continue
            serve = A._text(os.path.join(root, "logs", f"serve_lmcache_{arm}.log")) or ""
            if k in "sy":
                want, never = list(R.B.S_BANNERS[0]), list(R.B.S_BANNERS[1])
            else:
                want, never = list(R.TH.BANNERS["n"][0]), list(R.TH.BANNERS["n"][1])
            (want if k == "y" else never).extend(Y_BANNERS)
            never.extend(NEVER)
            bad = [f"{b} missing" for b in want if b not in serve] + [f"{b} present" for b in never if b in serve]
            got = (int(R.FAST in serve), int(R.DEVQ in serve), int(R.QPAY in serve))
            if got != R.WANT["s" if k in "sy" else "n"]:
                bad.append(f"switches (fast split, quiet-drive pricing, quiet-drive pay) {got}, registered {R.WANT['s' if k in 'sy' else 'n']}")
            np_on = "SCHED NO PROBE ON A BUSY DRIVE ACTIVE" in serve
            if np_on != (k in "sy"):
                bad.append(f"the no-probe banner {'present' if np_on else 'missing'}, registered on s y (T262-5)")
            cot = A._text(os.path.join(root, "logs", f"cotenant_{arm}.log")) or ""
            if T2.CAPPED in cot:
                bad.append("the writer stopped by itself inside a phase (its cap)")
            oj = R.other_jobs(cot, A._text(os.path.join(root, "logs", f"cpu_busy_{arm}.csv")))
            bad += oj["bad"]
            if len(by) < R.NREQ:
                bad.append(f"{len(by)} of {R.NREQ} requests")
            m = lambda sel: (lambda v: statistics.mean(v) if v else None)([t for i, t in by.items() if sel(i)])  # noqa: E731
            out[k] = {"arm": arm, "by": by, "n": len(by), "whole": statistics.mean(by.values()),
                      "cond": {c: m(lambda i, c=c: R.cond_of(i) == c) for c in "qscb"}, "bad": bad,
                      "mech": mechanism(serve) if k in "sy" else None}
        return out
    finally:
        A.LETTER = keep


def reading(root=REPO, model="qwen3"):
    name, letter, prefixes = MODELS[model]
    sessions = [one(p, root, letter) for p in prefixes]
    have = [s for s in sessions if s]
    r = {"model": model, "name": name, "sessions": list(prefixes), "have": [sorted(s) for s in sessions], "means": {}, "cond": {}, "pairs": {},
         "per_session": {}, "not_read": [f"{v['arm']}: {'; '.join(v['bad'])}" for s in sessions for v in s.values() if v["bad"]],
         "g1": "RUNNING", "g2": "RUNNING", "g3": {},
         "mech": [{k: s[k]["mech"] for k in "sy" if k in s} for s in sessions]}
    for k in KINDS:
        vals = [s[k]["whole"] for s in have if k in s]
        if vals:
            r["means"][k] = (statistics.mean(vals), vals)
            r["cond"][k] = {c: statistics.mean([s[k]["cond"][c] for s in have if k in s and s[k]["cond"][c] is not None] or [float("nan")]) for c in "qscb"}
    for a, b in (("y", "s"), ("y", "n"), ("s", "n")):
        r["pairs"][a + b] = {"whole": T2.pooled_pair(have, a, b), "busy": T2.pooled_pair(have, a, b, lambda i: R.cond_of(i) in BUSY),
                             "quiet": T2.pooled_pair(have, a, b, lambda i: R.cond_of(i) in QUIET),
                             **{c: T2.pooled_pair(have, a, b, lambda i, c=c: R.cond_of(i) == c) for c in "qscb"}}
        r["per_session"][a + b] = [T2.pooled_pair([s], a, b, lambda i: R.cond_of(i) in BUSY) if a in s and b in s else None for s in sessions]
    complete = len(have) == 2 and all(all(k in s for k in KINDS) for s in have)
    if not complete:
        return r
    if r["not_read"]:
        r["g1"] = r["g2"] = "NOT READ"
        return r
    d = r["pairs"]["ys"]["busy"]
    r["g1"] = "HELPS" if d[0] < -2 * d[1] else ("HURTS" if d[0] > 2 * d[1] else "LEVEL")
    d = r["pairs"]["ys"]["quiet"]
    r["g2"] = "HURTS" if d[0] > 2 * d[1] else "HOLDS"
    r["g3"] = {c: "YES" if r["cond"]["y"][c] <= min(r["cond"]["s"][c], r["cond"]["n"][c]) else "NO" for c in "qscb"}
    r["better"] = r["g1"] == "HELPS" and r["g2"] == "HOLDS"
    d1, d2 = r["per_session"]["ys"]
    r["trigger"] = []
    if d1 and d2 and abs(d1[0] - d2[0]) > 2 * (d1[1] ** 2 + d2[1] ** 2) ** 0.5:
        r["trigger"].append(f"y - s over the busy requests differs between the sessions by more than their noise ({d1[0]:+.2f} +- {d1[1]:.2f} against {d2[0]:+.2f} +- {d2[1]:.2f})")
    return r


def report(root=REPO, out=print, model="qwen3"):
    r = reading(root, model)
    pm = lambda v: "--" if v is None else f"{v[0]:+.2f} +- {v[1]:.2f}"  # noqa: E731
    out(f"T274: each rank's chunks on {r['name']} (registered 11-28; TTFT per request, s; ten phases of 200: " + " ".join(R.SCHEDULE) + ")")
    out(f"  sessions {' '.join(r['sessions'])} ({', '.join(ORDERS)}); arms banked a session: {[len(h) for h in r['have']]}")
    for k in KINDS:
        if k in r["means"]:
            m, v = r["means"][k]
            out(f"    {k} {NAMES[k]}: whole {m:.2f} ({', '.join('%.2f' % x for x in v)}) | " + "  ".join(f"{COND[c]} {r['cond'][k][c]:.2f}" for c in "qscb"))
    for key in ("ys", "yn", "sn"):
        p = r["pairs"][key]
        if p["whole"]:
            out(f"    {key[0]} - {key[1]}: whole {pm(p['whole'])} | busy {pm(p['busy'])} quiet {pm(p['quiet'])} | " + "  ".join(f"{COND[c]} {pm(p[c])}" for c in "qscb"))
    for i, mm in enumerate(r["mech"]):
        for k, v in mm.items():
            if v:
                out(f"    {r['sessions'][i]} {k}: CPU-part loads over 1 s " + " ".join(f"{COND[c]} {v['slow_cpu'][c]} ({v['slow_cpu_s'][c]:.1f} s)" for c in "qscb")
                    + " | whole-hit SSD loads " + " ".join(f"{COND[c]} {v['ssd_loads'][c]}" for c in "qscb")
                    + ("" if k != "y" else " | lowered by another rank " + " ".join(f"{COND[c]} {v['rank_lowered'][c]}" for c in "qscb")
                       + " | moved by the GPU prefix " + " ".join(f"{COND[c]} {v['gpu_moved'][c]}" for c in "qscb")))
    for nr in r["not_read"]:
        out("    NOT READ " + nr)
    if "trigger" in r:
        out("    TWO SESSIONS STAND (no technical trigger)" if not r["trigger"] else "    A TECHNICAL TRIGGER (a third session is the user's call): " + "; ".join(r["trigger"]))
    out(f"    G1 THE FIX'S JOB (y - s, busy): {r['g1']}   G2 NO HARM (y - s, quiet + CPU busy): {r['g2']}   G3 FASTEST IN EVERY COLUMN: "
        + (" ".join(f"{COND[c]} {r['g3'][c]}" for c in "qscb") if r["g3"] else "RUNNING")
        + ("" if "better" not in r else f"   BETTER: {'YES' if r['better'] else 'NO'}"))
    return r


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    model = argv[argv.index("--model") + 1] if "--model" in argv else "qwen3"
    if model not in MODELS:
        print(f"unknown model {model!r}; one of {', '.join(MODELS)}"); return 2
    r = report(model=model)
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w") as fh:
            json.dump(r, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
