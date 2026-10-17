#!/usr/bin/env python3
"""T171 and T172 -- two off-GPU readings of the waiting queue on T165's (Llama-2) and T169's (Qwen2.5) banked arms.

    tools/t171_t172_analysis.py                  (both, both models)
    tools/t171_t172_analysis.py --t171 | --t172  (one of them)

REGISTERED 2026-10-17, before any number was computed (docs/notes/t171_t172_queue_analyses_2026-10-17.md).

  Times on the client's clock: arrival a_i = started_at; admission t_i = a_i + admit_ms. The preload (T150's, one promote thread per
    worker, FIFO): enqueue e_i = a_i + rtt_i; start s_i = max(e_i, c_prev); finish c_i = s_i + d_i (d_i = RLKV-PF-W ms), per rank, the
    later rank kept. A request with no promotion line is ready from arrival if its hit sat wholly in CPU memory at admission, never
    otherwise.
  T171: at each admission of a NOT-ready request R (hS > 0), an OPPORTUNITY if a waiting request W (a_W < t_R < t_W, with a hit) was
    ready at t_R (c_W <= t_R). UB = sum over opportunities of stall_R x n_R / N (stall_R: R's load at admission, LMCache's Retrieved
    cost, ms; n_R: requests in the system at t_R; N: requests in the arm). GATE: the defer pilot (T170) is proposed on a model only
    if UB >= 300 ms in both of its sessions.
  T172: PRED_Q_i = min(T_SSD_i, max(0, c_i - t_i)) per hit token; CONFIRMS "the window is a preload queue" if the mean of SEEN -
    PRED_Q has its 95 % interval within +/- 0.10 x mean T_SSD in both sessions of a model; REFUTES if wholly outside; else
    INCONCLUSIVE. Reported: the share of slide 14's gap it explains, the preload queue ahead at arrival, the preload's own read rate.
"""
import argparse
import json
import math
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t165_analysis as T  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAR_MS, BAND = 300.0, 0.10
SESSIONS = {"llama": ("lm_a5", "lm_b5"), "qwen": ("lm_g7", "lm_h7")}
PF = re.compile(r"RLKV-PF req=\S*?(rlkv\d{6})\S* .*?hits=(\d+).*?rtt_us=(\d+)")
PFW = re.compile(r"\((Worker_TP\d+|EngineCore)[^)]*\) RLKV-PF-W req=\S*?(rlkv\d{6})\S* .*?bytes=(\d+) ms=(\d+)")


def preload_lines(arm, root=None):
    """([(rid, hits, rtt_s)] in enqueue order, {rank: [(rid, bytes, d_s)] in completion order}) from the serve log."""
    p = os.path.join(root or REPO, "logs", f"serve_lmcache_{arm}.log")
    enq, done = [], {}
    with open(p, errors="replace") as fh:
        for line in fh:
            if "RLKV-PF-W" in line:
                m = PFW.search(line)
                if m:
                    done.setdefault(m.group(1), []).append((m.group(2), int(m.group(3)), int(m.group(4)) / 1000.0))
            elif "RLKV-PF req=" in line:
                m = PF.search(line)
                if m and m.group(1) not in {r for r, _, _ in enq}:
                    enq.append((m.group(1), int(m.group(2)), int(m.group(3)) / 1e6))
    return enq, done


def client_times(arm, root=None):
    """{rid: (a_i = started_at, end_i = started_at + e2el)} from the banked arm's per-request results."""
    with open(os.path.join(root or REPO, "results", "prefetch_ceiling", arm + ".json")) as fh:
        res = json.load(fh)["results"]
    return {f"rlkv{r['index']:06d}": (r["started_at"], r["started_at"] + (r.get("e2el") or r.get("ttft") or 0.0))
            for r in res if r.get("error") is None}


def fifo_finish(enq, done, arrival):
    """{rid: c_i} -- each rank's single promote thread serves its promotions in enqueue order; the later rank is kept."""
    out = {}
    for rank, items in done.items():
        dur = {rid: d for rid, _, d in items}
        c_prev = -math.inf
        for rid, hits, rtt in enq:
            if rid not in dur or rid not in arrival:
                continue
            s = max(arrival[rid] + rtt, c_prev)
            c_prev = s + dur[rid]
            out[rid] = max(out.get(rid, -math.inf), c_prev)
    return out


def read_arm(prefix, phase, root=None):
    m = phase[0]
    lf = f"{prefix}{m}f_s8b4"
    dec = T.decisions(lf, root)
    times = client_times(lf, root)
    arrival = {rid: a for rid, (a, _) in times.items()}
    enq, done = preload_lines(lf, root)
    c = fifo_finish(enq, done, arrival)
    adm = {rid: arrival[rid] + d["wait_ms"] / 1000.0 for rid, d in dec.items() if rid in arrival and d["wait_ms"] is not None and d["wait_ms"] >= 0}
    for rid, d in dec.items():                                   # a hit with no promotion: ready from arrival iff wholly CPU-resident
        if rid not in c and rid in adm and d["hits"] > 0:
            c[rid] = arrival[rid] if d["hS"] == 0 else math.inf
    ret = T.D.retrieved(lf, root)
    rate = [b / 1e9 / d for items in done.values() for _, b, d in items if d > 0]
    ahead = []
    for i, (rid, hits, _) in enumerate(enq):
        if rid in arrival and hits > 0:
            ahead.append(sum(1 for r2, h2, _ in enq[:i] if h2 > 0 and r2 in c and c[r2] > arrival[rid]))
    return dict(lf=lf, dec=dec, times=times, arrival=arrival, adm=adm, c=c, ret=ret, rate=rate, ahead=ahead, n=len(times))


def t171(a):
    """(rows, UB ms): one row per not-ready admission (rid, has_opportunity, stall_ms, n_in_system)."""
    adm, c, dec, times = a["adm"], a["c"], a["dec"], a["times"]
    order = sorted(adm, key=adm.get)
    rows = []
    for r in order:
        if dec[r]["hS"] <= 0:
            continue
        t = adm[r]
        waiting = [w for w in adm if a["arrival"][w] < t < adm[w] and dec[w]["hits"] > 0]
        opp = any(c.get(w, math.inf) <= t for w in waiting)
        stall = a["ret"].get(r, (0, 0.0, 0))[1]
        running = sum(1 for j in adm if adm[j] <= t < times[j][1])
        rows.append((r, opp, stall, running + len(waiting)))
    ub = sum(s * n for _, o, s, n in rows if o) / max(a["n"], 1)
    return rows, ub


def t172(a, prefix, phase, root=None):
    """dict: per-request SEEN, PRED (slide 14), PRED_Q (the queue), T_SSD, us per hit token; the reconstruction's agreement."""
    out = dict(seen=[], pred=[], predq=[], tssd=[], d_q=[], d_old=[])
    for rid, tok, t_ssd, seen, wait, hs in T.rows(prefix, root, phase):
        if rid not in a["adm"] or rid not in a["c"]:
            continue
        left = max(0.0, (a["c"][rid] - a["adm"][rid]) * 1000.0)
        pq = min(t_ssd, left)
        po = max(0.0, t_ssd - wait)
        per = lambda ms: 1000.0 * ms / tok
        out["seen"].append(per(seen)); out["pred"].append(per(po)); out["predq"].append(per(pq)); out["tssd"].append(per(t_ssd))
        out["d_q"].append(per(seen) - per(pq)); out["d_old"].append(per(seen) - per(po))
    agree = [((a["c"].get(r, math.inf) <= a["adm"][r]) == (d["hS"] == 0)) for r, d in a["dec"].items() if r in a["adm"] and d["hits"] > 0]
    out["agree"] = sum(agree) / len(agree) if agree else None
    return out


def ci(v):
    m = st.mean(v); hw = 1.96 * st.stdev(v) / math.sqrt(len(v))
    return m, m - hw, m + hw


def word172(d, tssd):
    m, lo, hi = ci(d)
    band = BAND * st.mean(tssd)
    if -band <= lo and hi <= band:
        return "within"
    if hi < -band or lo > band:
        return "outside"
    return "open"


def verdict(words, yes, no):
    if len(words) < 2 or any(w is None for w in words):
        return "PENDING"
    return "CONFIRMS" if all(w == yes for w in words) else "REFUTES" if all(w == no for w in words) else "INCONCLUSIVE"


def report(which=("t171", "t172"), root=None, out=print):
    out("T171 / T172 REGISTERED " + REGISTRATION.splitlines()[0])
    for phase, prefixes in SESSIONS.items():
        ubs, words = [], []
        out(f"\n######## {phase}")
        for p in prefixes:
            a = read_arm(p, phase, root)
            out(f"== {a['lf']}: {a['n']} requests; preload read rate {st.mean(a['rate']):.2f} GB/s mean over {len(a['rate'])} promotions; "
                f"preloads still running ahead at arrival: mean {st.mean(a['ahead']):.1f}, max {max(a['ahead'])}")
            if "t171" in which:
                rows, ub = t171(a)
                opp = [x for x in rows if x[1]]
                out(f"  T171: {len(a['adm'])} admissions, {len(rows)} not ready (hit partly on the drive), {len(opp)} with a ready request "
                    f"waiting; their stall {sum(x[2] for x in opp) / 1000:.1f} s in all; UB = {ub:,.0f} ms of mean TTFT")
                ubs.append(ub)
            if "t172" in which:
                r = t172(a, p, phase, root)
                mq, loq, hiq = ci(r["d_q"]); mo = st.mean(r["d_old"])
                out(f"  T172: {len(r['seen'])} requests joined; the reconstruction agrees with the logged readiness on {r['agree']:.0%}")
                out(f"    SEEN {st.mean(r['seen']):,.1f}  T_SSD {st.mean(r['tssd']):,.1f}  PRED (slide 14) {st.mean(r['pred']):,.1f}  "
                    f"PRED_Q (queue) {st.mean(r['predq']):,.1f} us per hit token")
                out(f"    SEEN - PRED_Q {mq:+,.1f} [{loq:+,.1f}, {hiq:+,.1f}] (band +/- {BAND * st.mean(r['tssd']):,.1f}); "
                    f"SEEN - PRED {mo:+,.1f}; the queue explains {1 - mq / mo:.0%} of the old gap" if mo else "")
                words.append(word172(r["d_q"], r["tssd"]))
        if "t171" in which:
            gate = all(u >= BAR_MS for u in ubs) and len(ubs) == 2
            out(f"T171 GATE ({phase}): {'OPEN -- the defer pilot may be proposed' if gate else 'CLOSED -- reordering cannot reach the bar'} "
                f"(UB {', '.join(f'{u:,.0f}' for u in ubs)} ms against {BAR_MS:.0f})")
        if "t172" in which:
            out(f"T172 VERDICT ({phase}), the window is a preload queue: {verdict(words, 'within', 'outside')}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--t171", action="store_true"); ap.add_argument("--t172", action="store_true")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    which = tuple(k for k in ("t171", "t172") if getattr(a, k)) or ("t171", "t172")
    report(which, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
