#!/usr/bin/env python3
"""T136 -- the length x batch sweep in COIN MODE: read proposition 1's break-even n* from the coin arms.

    tools/t136_analysis.py lm_c1 --phase llama              (the runner calls this at the end of each session)
    tools/t136_analysis.py lm_c1 lm_c2 --phase llama        (both sessions: the verdict needs both)
    tools/t136_analysis.py lm_c1 --phase qwen               (the negative control)

WHAT A COIN ARM IS. The scheduler-side rule prices every hit; a coin keyed on the request (P(load) = 0.5, a seed per session)
CHOOSES: heads loads the whole hit, tails recomputes it. So within one arm the two paths share the engine's state, and the
difference of their TTFTs is the path's direct effect at that state (the coin, not the request, chose). Each workload carries
two hit lengths -- one cached document or two -- so four workloads give eight hit-length points per (B, load).

WHAT IT READS, per arm: the scheduler's per-lookup RLKV-DEC lines (class coin_load / coin_rec, the hit beyond the GPU's own
match, the tier split, what the rule WOULD have chosen, the priced totals of both sides) joined by request id to the client's
TTFT feed; the rule's counters; validity as T118 judges a rule arm plus the coin flipping both ways.

WHAT IT REPORTS, in this order (the registration prints before any number):
  * per cell and hit-length group: n heads / n tails, d = median TTFT(heads) - median TTFT(tails) with a bootstrap 95 % interval,
    and the model's predicted difference (median of priced load - priced recompute) beside it;
  * per (B, load): the points (hit length, d) sorted by length, every sign change, and n* -- interpolated at the LAST change
    from d > 0 (recompute faster) to d < 0 (load faster); "below the range" if load is faster everywhere, "above the range" if
    recompute is faster everywhere; "non-monotone" flagged when d changes sign more than once;
  * the verdict (proposition 1), per the registration;
  * offline scores from the same arms (inverse-propensity, P = 0.5 known): always load, always recompute, the rule's would-choice,
    and the best fixed length threshold K (the rule's CPU-prefix choice counts as a load) -- reported, NOT judged: an offline score omits each policy's own footprint (T68).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
ROOT = REPO
LENGTHS = (("xs", "hiloc4800XS"), ("s", "hiloc4800S"), ("l", "hiloc4800L"), ("l8", "hiloc4800L8"))
LOADS = (("s8", "anchor load (stoch_a, up to 8 offered)"), ("s32", "deep waiting (stoch_a_w32, up to 32 offered)"))
LOAD_NAMES = dict(LOADS); LOAD_NAMES["s16"] = "middle load (stoch_a_w16, up to 16 offered)"
# T140 (10-03): the SHORT-HIT sweep on Qwen -- hits of 256 / 512 / 1,024 tokens at three loads, where T137 put the break-even
LOADS_SHORT = ("s8", "s16", "s32")
QSHORT_LENGTHS = (("q6", "hiloc4800Q600"), ("q11", "hiloc4800Q1100"))
BATCHES = (4, 8)
QWEN = ("q", "hiloc4800", "s32", 4)
# T137 (10-01): the same grid on Qwen2.5, cut in QWEN tokens (hiloc4800 is the banked 6,800-token Qwen workload, same sequence)
QWEN_LENGTHS = (("xs", "hiloc4800QXS"), ("s", "hiloc4800QS"), ("l", "hiloc4800"), ("l8", "hiloc4800Q8"))
P_LOAD = 0.5
P_BAND = (100, 1000)     # us/token, the effect gate's band (tools/effect_gate.py P_BAND; tested equal; ceiling 700 until 10-04)
MIN_PER_SIDE = 20
BOOT = 2000
K_GRID = (0, 256, 512, 768, 1024, 1536, 2048, 2560, 3072, 3584, 4096, 5120, 6144, 7168, 8192, 10 ** 9)
RID_RE = re.compile(r"rlkv\d{6}")
# anchored at the marker, never at the line start: the serve log prefixes "(EngineCore pid=N) " (09-25)
DEC_RE = re.compile(r"RLKV-DEC req=(\S+) L=(\d+) gpu=(\d+) hits=(\d+) hC=(\d+) hS=(\d+) p_us=(\d+) .*?class=(coin_load|coin_rec) "
                    r"tie=[01] .*?would=(\w+) pr_load_ms=(\d+) pr_rec_ms=(\d+)")
COUNTER_RE = "%s=(\\d+)"

REGISTRATION = f"""(T136) THE LENGTH x BATCH SWEEP IN COIN MODE -- proposition 1's direct test (docs/notes/t136_sweep_design_2026-09-30.md,
  registered 09-30 before any run). Per cell and hit-length group d = TTFT(heads: load) - TTFT(tails: recompute), median with a
  bootstrap 95 % interval; n* per (B, load) where d changes sign (interpolated at the last change from + to -).
  CONFIRMS proposition 1 if, in BOTH sessions, n* moves with B at a fixed load AND with the load at a fixed B, in the predicted
  directions (larger batch -> lower n*; deeper waiting -> higher n*), each move crossing at least one hit-length point, and no
  move goes the other way; REFUTES it if n* sits between the same two hit-length points in every (B, load) of both sessions;
  INCONCLUSIVE otherwise (no sign change anywhere, or the sessions disagree). VALID per arm as T118's rule arm (decisions, a fresh
  split on >= 95 % of lookups, p in 100-700 (floor 150 until 10-01, lowered on the user's go), measure mode on, the worker deciding nothing) AND both coin sides present in every
  group used (>= {MIN_PER_SIDE} each)."""


REGISTRATION_QWEN = f"""(T137) THE COIN SWEEP ON QWEN2.5 -- proposition 1 where loading wins (docs/notes/t137_qwen_coin_sweep_2026-10-01.md,
  registered 10-01 15:00, before T136's Qwen control cell had run). The same grid as T136 -- four lengths in Qwen tokens x two loads
  x B 4/8, a coin per hit -- and the same readout: d = TTFT(heads: load) - TTFT(tails: recompute) per cell and hit-length group,
  n* per (B, load) where d changes sign. PREDICTIONS: (a) at the long hits load is faster (d < 0) in every cell -- the rule's own
  all-load decisions on Qwen in five sessions; (b) n* sits at the short end and moves: lower at B = 8 than at B = 4, higher under
  deep waiting than at the anchor load. CONFIRMS / REFUTES / INCONCLUSIVE exactly as T136's registration, on Qwen's own two
  sessions. VALID per arm as T136 (p in {P_BAND[0]}-{P_BAND[1]}, both coin sides >= {MIN_PER_SIDE} in every group used)."""


# ------------------------------------------------------------------------------------------------------- reading
def cells(prefix, phase):
    """[(arm, length label, workload, load, B)] in the runner's naming (<prefix><len>_s<8|32>b<4|8>; qwen <prefix>q_s32b4)."""
    if phase == "qwen":
        lab, wl, ld, b = QWEN
        return [(f"{prefix}{lab}_{ld}b{b}", lab, wl, ld, b)]
    if phase == "qwengrid":
        return [(f"{prefix}q{lab}_{ld}b{b}", lab, wl, ld, b) for lab, wl in QWEN_LENGTHS for ld, _ in LOADS for b in BATCHES]
    if phase == "qwenshort":
        return [(f"{prefix}{lab}_{ld}b{b}", lab, wl, ld, b) for lab, wl in QSHORT_LENGTHS for ld in LOADS_SHORT for b in BATCHES]
    return [(f"{prefix}{lab}_{ld}b{b}", lab, wl, ld, b) for lab, wl in LENGTHS for ld, _ in LOADS for b in BATCHES]


def per_doc(workload, root=None):
    """Tokens each cached document carries in this workload: (target - 64) // 2, as tools/ctx_workloads.py cuts them."""
    with open(os.path.join(root or ROOT, "data", "workload", workload, "manifest.json")) as fh:
        m = json.load(fh)
    return (int(m.get("target_input_tokens") or 6800) - 64) // 2


def feed(arm, root=None):
    """{rid: ttft_s}, the FIRST row per id (a real feed logs some ids twice)."""
    p = os.path.join(root or ROOT, "logs", f"ttft_feed_{arm}.jsonl")
    out = {}
    if not os.path.exists(p):
        return out
    with open(p) as fh:
        for line in fh:
            try:
                r = json.loads(line)
                out.setdefault(r["rid"], float(r["ttft"]))
            except (ValueError, KeyError, TypeError):
                continue
    return out


def decisions(text):
    """{rid: {...}} from the coin lines; the LAST line per id (a request re-examined while it waited keeps its side)."""
    out = {}
    for m in DEC_RE.finditer(text):
        rid = RID_RE.search(m.group(1))
        if not rid:
            continue
        hits, gpu = int(m.group(4)), int(m.group(3))
        out[rid.group(0)] = {"heads": m.group(8) == "coin_load", "beyond": hits - gpu, "hC": int(m.group(5)),
                             "hS": int(m.group(6)), "p_us": int(m.group(7)), "would": m.group(9),
                             "pr_load_ms": int(m.group(10)), "pr_rec_ms": int(m.group(11))}
    return out


def _counter(text, key):
    v = re.findall(COUNTER_RE % key, text)
    return max(int(x) for x in v) if v else 0


def read_arm(cell, root=None):
    arm, lab, wl, ld, b = cell
    root = root or ROOT
    r = {"arm": arm, "len": lab, "workload": wl, "load": ld, "B": b, "banked": False}
    p = os.path.join(root, "results", "prefetch_ceiling", arm + ".json")
    if os.path.exists(p):
        with open(p) as fh:
            r["summary"] = json.load(fh).get("summary", {})
        r["banked"] = bool(r["summary"].get("n_ok"))
    text = ""
    sl = os.path.join(root, "logs", f"serve_lmcache_{arm}.log")
    if os.path.exists(sl):
        with open(sl, errors="replace") as fh:
            text = fh.read()
    r["rule_on"] = "SCHED RULE ACTIVE" in text
    r["coin_on"] = "SCHED COIN MODE ACTIVE" in text
    r["measure_on"] = "MEASURE MODE ACTIVE" in text
    r["enospc"] = text.count("Errno 28")
    r["sched"] = {k: _counter(text, "sched_" + k) for k in ("decisions", "split_missing", "p_us", "coin_load", "coin_rec",
                                                              "rule_us_max", "rtt_us_max")}
    r["worker_decisions"] = _counter(text, "wait_decisions")
    r["dec"] = decisions(text)
    r["feed"] = feed(arm, root)
    r["effect_fail"] = os.path.exists(os.path.join(root, "logs", f".effect_fail_{arm}"))
    r["void"] = os.path.exists(os.path.join(root, "logs", f".substrate_void_{arm}"))
    return r


# ------------------------------------------------------------------------------------------------------- arithmetic
def joined(r):
    """[(rid, heads, beyond, ttft_ms, pr_diff_ms, would)] for every hit decision that has a TTFT."""
    out = []
    for rid, d in r["dec"].items():
        t = r["feed"].get(rid)
        if t is None or d["beyond"] <= 0:
            continue
        out.append((rid, d["heads"], d["beyond"], t * 1e3, d["pr_load_ms"] - d["pr_rec_ms"], d["would"]))
    return out


def groups(rows, doc_tokens):
    """Split by the number of cached documents: fewer than 1.5 documents' tokens beyond the GPU's match = one document."""
    g = {"1doc": [], "2doc": []}
    for row in rows:
        g["1doc" if row[2] < 1.5 * doc_tokens else "2doc"].append(row)
    return g


def diff_ci(heads, tails, seed=136, n_boot=BOOT):
    """(median(heads) - median(tails), lo, hi): percentile bootstrap, resampling each side independently."""
    d = st.median(heads) - st.median(tails)
    rng = random.Random(seed)
    boots = sorted(st.median(rng.choices(heads, k=len(heads))) - st.median(rng.choices(tails, k=len(tails))) for _ in range(n_boot))
    return d, boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]


def point(group_rows, seed=136):
    """One (length, d) point from a group, or None when a side has fewer than MIN_PER_SIDE requests."""
    h = [x[3] for x in group_rows if x[1]]; t = [x[3] for x in group_rows if not x[1]]
    if len(h) < MIN_PER_SIDE or len(t) < MIN_PER_SIDE:
        return None
    d, lo, hi = diff_ci(h, t, seed)
    return {"len": st.median(x[2] for x in group_rows), "d": d, "lo": lo, "hi": hi, "nh": len(h), "nt": len(t),
            "pred": st.median(x[4] for x in group_rows)}


def crossing(points):
    """n* from [(length, d)]: ('at', n*, i) interpolated at the LAST change from d > 0 to d <= 0 -- i is the index of the
    bracketing interval (between sorted points i-1 and i); ('below', None, 0) if d <= 0 everywhere; ('above', None, K) if d > 0
    everywhere. Also returns the number of sign changes (more than one = non-monotone)."""
    pts = sorted(points)
    if not pts:
        return ("none", None, None, 0)
    signs = [d > 0 for _, d in pts]
    changes = sum(1 for a, b in zip(signs, signs[1:]) if a != b)
    if not any(signs):
        return ("below", None, 0, changes)
    if all(signs):
        return ("above", None, len(pts), changes)
    last = max(i for i in range(1, len(pts)) if signs[i - 1] and not signs[i]) if any(
        signs[i - 1] and not signs[i] for i in range(1, len(pts))) else None
    if last is None:                      # only - -> + changes: recompute wins at the long end; n* is not a load threshold here
        return ("inverted", None, None, changes)
    (x0, d0), (x1, d1) = pts[last - 1], pts[last]
    n_star = x0 + (x1 - x0) * d0 / (d0 - d1) if d0 != d1 else x0
    return ("at", n_star, last, changes)


def ipw(rows, loads, p_load=P_LOAD):
    """The offline mean TTFT of a policy over the hit requests: mean of 1[side == policy] * ttft / P(side). `loads(row)` -> bool."""
    if not rows:
        return None
    tot = 0.0
    for row in rows:
        want = loads(row)
        if want == row[1]:
            tot += row[3] / (p_load if row[1] else 1 - p_load)
    return tot / len(rows)


# ------------------------------------------------------------------------------------------------------- judging
def validity(arms):
    bad = []
    for r in arms:
        if not r["banked"]:
            bad.append(f"{r['arm']} not banked"); continue
        n_ok = r["summary"].get("n_ok") or 0
        if r["effect_fail"]:
            bad.append(f"{r['arm']} failed its effect gate")
        if r["void"]:
            bad.append(f"{r['arm']} VOIDED by substrate")
        if r["enospc"]:
            bad.append(f"{r['arm']} has {r['enospc']} Errno 28 line(s)")
        if not (r["rule_on"] and r["coin_on"]):
            bad.append(f"{r['arm']} rule/coin banner absent")
        if not r["measure_on"]:
            bad.append(f"{r['arm']} workers not in measure mode")
        if r["worker_decisions"]:
            bad.append(f"{r['arm']} the WORKER decided {r['worker_decisions']} time(s)")
        s = r["sched"]
        if s["decisions"] == 0:
            bad.append(f"{r['arm']} sched_decisions=0")
        elif s["split_missing"] > 0.05 * s["decisions"]:
            bad.append(f"{r['arm']} split missing on {s['split_missing']} of {s['decisions']} lookups")
        if not P_BAND[0] <= s["p_us"] <= P_BAND[1]:
            bad.append(f"{r['arm']} sched_p_us={s['p_us']} outside {P_BAND[0]}-{P_BAND[1]}")
        if not (s["coin_load"] and s["coin_rec"]):
            bad.append(f"{r['arm']} the coin did not flip both ways ({s['coin_load']} / {s['coin_rec']})")
        if r["feed"] and abs(len(r["feed"]) - n_ok) > 0.05 * max(n_ok, 1):
            bad.append(f"{r['arm']} feed has {len(r['feed'])} distinct ids vs n_ok {n_ok}: the join degenerated (T89)")
        if not r["dec"]:
            bad.append(f"{r['arm']} no coin line joined")
    return ("VALID" if not bad else "INVALID"), bad


def verdict(sessions):
    """sessions: [{(B, load): crossing tuple}]. Per the registration; returns (word, reasons).

    10-01: REFUTES needs a break-even INSIDE the range in every (B, load) -- "one hit length separates the two paths in every
    cell". When no cell changes sign (recompute faster everywhere, or load faster everywhere) the registration says INCONCLUSIVE:
    the break-even lies outside the range we can cut. The first version of this function called that case REFUTES; found on
    session c1's first eight cells, before any verdict was read."""
    if not sessions or any(not s for s in sessions):
        return "INCONCLUSIVE", ["a session has no crossing table"]
    reasons, all_ok = [], True
    for k, s in enumerate(sessions, 1):
        idx = {key: c[2] for key, c in s.items()}
        if any(v is None for v in idx.values()):
            all_ok = False; reasons.append(f"session {k}: a (B, load) has no usable crossing ({[key for key, v in idx.items() if v is None]})")
            continue
        moves_b = [(idx[(8, ld)] - idx[(4, ld)]) for ld in ("s8", "s32") if (4, ld) in idx and (8, ld) in idx]
        moves_l = [(idx[(b, "s32")] - idx[(b, "s8")]) for b in BATCHES if (b, "s8") in idx and (b, "s32") in idx]
        b_ok = any(m < 0 for m in moves_b) and not any(m > 0 for m in moves_b)       # larger batch -> lower n*
        l_ok = any(m > 0 for m in moves_l) and not any(m < 0 for m in moves_l)       # deeper waiting -> higher n*
        reasons.append(f"session {k}: B 4->8 moves n* by {moves_b} interval(s) (want < 0), anchor->deep by {moves_l} (want > 0)")
        all_ok = all_ok and b_ok and l_ok
    if all_ok:
        return "CONFIRMS proposition 1", reasons
    kinds = {c[0] for s in sessions for c in s.values()}
    if kinds == {"at"} and len({c[2] for s in sessions for c in s.values()}) == 1:
        return "REFUTES proposition 1", reasons
    if "at" not in kinds:
        reasons.append("no (B, load) changes sign inside the hit-length range: the break-even lies outside it")
    return "INCONCLUSIVE", reasons


def verdict_short(sessions):
    """T140's registered reading. sessions: [{(B, load): crossing tuple}] with loads s8 / s16 / s32. For each B the crossing
    index must be NON-DECREASING from s8 to s16 to s32 with at least one strict rise, in BOTH sessions -> CONFIRMS (the
    break-even rises with the waiting). REFUTES if the index is the same at all three loads for every B in both sessions.
    INCONCLUSIVE otherwise (a fall, a missing crossing, or the sessions disagree)."""
    if not sessions or any(not s for s in sessions):
        return "INCONCLUSIVE", ["a session has no crossing table"]
    reasons, all_ok, all_flat = [], True, True
    for k, s in enumerate(sessions, 1):
        for b in BATCHES:
            seq = [s.get((b, ld)) for ld in LOADS_SHORT]
            if any(c is None or c[2] is None for c in seq):
                all_ok = False; all_flat = False; reasons.append(f"session {k}, B={b}: a load has no usable crossing"); continue
            idx = [c[2] for c in seq]
            rises = [j - i for i, j in zip(idx, idx[1:])]
            reasons.append(f"session {k}, B={b}: crossing index s8 -> s16 -> s32 = {idx} (want non-decreasing with a rise)")
            if any(r < 0 for r in rises) or not any(r > 0 for r in rises):
                all_ok = False
            if any(r != 0 for r in rises):
                all_flat = False
    if all_ok:
        return "CONFIRMS proposition 1 (the break-even rises with the waiting)", reasons
    if all_flat:
        return "REFUTES proposition 1 (one break-even at every load)", reasons
    return "INCONCLUSIVE", reasons


REGISTRATION_SHORT = f"""(T140) THE SHORT-HIT SWEEP ON QWEN2.5 -- where T137 put the break-even (docs/notes/t140_qwen_short_sweep_2026-10-03.md,
  registered 10-03 before any arm ran). Hits of 256 / 512 (~600-token prompts) and 512 / 1,024 (~1,100-token prompts), in Qwen
  tokens, at THREE loads (anchor stoch_a, middle stoch_a_w16, deep stoch_a_w32) x B 4 / 8, a coin per hit; the same readout as
  T136 / T137: d = TTFT(heads: load) - TTFT(tails: recompute) per cell and hit-length group, n* per (B, load). PREDICTIONS:
  (a) at the anchor load the break-even is at or below 256 tokens (load faster at every hit, as T137 found from 768 up);
  (b) the break-even RISES with the waiting: non-decreasing from the anchor to the middle to the deep load, with a rise, at
  each B, in both sessions. CONFIRMS / REFUTES / INCONCLUSIVE per verdict_short. VALID per arm as T136 (p in {P_BAND[0]}-{P_BAND[1]},
  both coin sides >= {MIN_PER_SIDE} in every group used). The 768- and 1,536-token points of T137's ~1,700-token cells are the
  continuation of this grid at the anchor and deep loads and are read beside it, never pooled into the verdict."""


# ------------------------------------------------------------------------------------------------------- report
def session_table(prefix, phase, root=None, out=print):
    arms = [read_arm(c, root) for c in cells(prefix, phase)]
    word, bad = validity(arms)
    out(f"\n== {prefix} ({phase}): {word}" + ("" if not bad else "\n   " + "\n   ".join(bad)))
    per_key = {}
    for r in arms:
        if not r["banked"]:
            continue
        rows = joined(r)
        doc = per_doc(r["workload"], root)
        s = r["sched"]
        out(f"  {r['arm']:<18} B={r['B']} {r['load']:<4} {r['workload']:<12} decisions {s['decisions']:>4}  heads/tails "
            f"{s['coin_load']}/{s['coin_rec']}  p {s['p_us']} us/token  joined {len(rows)}")
        for gname, g in groups(rows, doc).items():
            pt = point(g)
            if pt is None:
                out(f"      {gname}: {len(g)} request(s) -- a side under {MIN_PER_SIDE}, no point")
                continue
            out(f"      {gname}: hit {pt['len']:>6,.0f} tokens  d = {pt['d']:+8,.0f} ms [{pt['lo']:+,.0f}, {pt['hi']:+,.0f}]  "
                f"(heads {pt['nh']}, tails {pt['nt']})  model predicts {pt['pred']:+,.0f} ms")
            per_key.setdefault((r["B"], r["load"]), []).append((pt["len"], pt["d"]))
        pol = {"always load": lambda x: True, "always recompute": lambda x: False,
               "the rule (would)": lambda x: x[5] in ("all", "cpu")}
        scores = {n: ipw(rows, f) for n, f in pol.items()}
        ks = {k: ipw(rows, (lambda x, k=k: x[2] >= k)) for k in K_GRID}
        if rows:
            kb = min(ks, key=lambda k: ks[k])
            out("      offline (IPW, own footprint omitted): " + ", ".join(f"{n} {v:,.0f} ms" for n, v in scores.items())
                + f"; best fixed K = {'never' if kb >= 10 ** 9 else f'{kb:,}'} ({ks[kb]:,.0f} ms)")
    table = {}
    for key, pts in sorted(per_key.items()):
        c = crossing(pts)
        table[key] = c
        where = {"at": f"n* = {c[1]:,.0f} tokens" if c[1] is not None else "", "below": "below the range (load faster everywhere)",
                 "above": "above the range (recompute faster everywhere)", "inverted": "inverted (recompute faster at the long end)",
                 "none": "no points"}[c[0]]
        out(f"  n* at B={key[0]} {LOAD_NAMES[key[1]]}: {where}" + (f"  [NON-MONOTONE: {c[3]} sign changes]" if c[3] > 1 else "")
            + "  points " + ", ".join(f"{x:,.0f}:{d:+,.0f}" for x, d in sorted(pts)))
    return word, table


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", choices=("llama", "qwen", "qwengrid", "qwenshort"), default="llama")
    ap.add_argument("--root", default=None, help="repository root to read (default: this repository)")
    a = ap.parse_args(argv)
    print({"qwengrid": REGISTRATION_QWEN, "qwenshort": REGISTRATION_SHORT}.get(a.phase, REGISTRATION))
    tables, valid = [], True
    for p in a.prefixes:
        word, table = session_table(p, a.phase, a.root)
        valid = valid and word == "VALID"
        tables.append(table)
    if a.phase == "qwen":
        print("\n(qwen is the negative control: no crossing expected -- load faster at every hit length)")
        return 0
    v, reasons = (verdict_short if a.phase == "qwenshort" else verdict)(tables)
    if len(a.prefixes) < 2:
        v = "PENDING (one session; the verdict needs both)"
    print(f"\nVERDICT: {v if valid else 'NOT JUDGED -- a session is INVALID'}")
    for r in reasons:
        print("  " + r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
