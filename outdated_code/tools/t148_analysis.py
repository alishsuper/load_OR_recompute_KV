#!/usr/bin/env python3
"""T148 -- the CPU-load term, measured by the coin: what loading a hit from LMCache's CPU tier costs per token against recomputing
it, on Llama-2, at one in flight and at the anchor load.

    tools/t148_analysis.py lm_x1                 (one session: PENDING)
    tools/t148_analysis.py lm_x1 lm_x2           (the registered verdict)

REGISTERED 2026-10-08, before any arm ran (docs/notes/t148_cpu_load_2026-10-08.md).

Why. The five-term estimate (results/notes/five_terms_estimates_2026-10-07.md) left T_CPU with "no valid timer": LMCache's own
  retrieve clock reads CPU hits at 10-11 us per token on Llama-2 (18-20 GB/s on one GPU for Qwen2.5), below the link's floor of
  19.5 (13.47 GB/s), so it stops before the asynchronous copy to the GPU ends. The coin needs no timer: on every CPU hit it loads
  or recomputes, keyed on the request, and the request's own TTFT is the measurement (T136's method; T147's for the GPU hit).

  Workload hiloc4800LG (T147's twins): the twin's ~6,750-token prefix was stored a moment earlier by its original, so it is a
  CPU-tier hit at reuse distance one; vLLM's own GPU prefix cache is OFF so the hit is LMCache's to serve; no disk tier, so every
  hit is CPU-only (hS = 0). Cells per session: one in flight, 8 s apart (light_p8, 400 requests) and the anchor load (stoch_a,
  up to 8 offered, 1,000). B=4. Sessions x1 (seed 161) and x2 (seed 162).

  On CPU-only hits: d = mean TTFT(loaded) - mean TTFT(recomputed), ms (interval from the two sides' variances);
    g = -d / mean hit tokens, us per token = what the CPU load SAVED against recomputing those tokens.
  CONFIRMS "a CPU load costs far less than recomputing it" if at ONE IN FLIGHT g's interval is wholly above 150 us per token
    (T_CPU under 72 at the 222 us price: under 4x its 19.5 us floor) in every valid session, two at least. REFUTES it if the
    interval is wholly below 100 (a CPU load costs more than half of recomputing) in every valid session. INCONCLUSIVE
    otherwise.
  Reported, not judged: the anchor load (a loaded request there also skips waiting, so the TTFT gap holds the queue -- T143's
    Qwen2.5 CPU hits read a saving above the price itself at load); the implied T_CPU = p - g with p the arm's own mean price;
    LMCache's own retrieve timer per token on the loaded CPU hits beside it; hits by length.
  VALID per arm: T136's coin validity (banked, the rule and coin banners, measure mode, the worker deciding nothing, a fresh
    split, p in the band, both coin sides present, the feed joined) AND every hit CPU-only (no hit with hS > 0) AND vLLM's config
    line says enable_prefix_caching=False with a reported hit rate of 0.0 % AND at least MIN_SIDE CPU-only hits per coin side.
"""
from __future__ import annotations

import argparse
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
import t136_analysis as A  # noqa: E402
import t143_analysis as D  # noqa: E402  (LMCache's Retrieved lines)

LIGHT, ANCHOR = "s1", "s8"
LOADS = (LIGHT, ANCHOR)
WORKLOAD = "hiloc4800LG"
G_CONFIRM, G_REFUTE = 150.0, 100.0
MIN_SIDE, MIN_SESSIONS = 15, 2
PC_RE = re.compile(r"enable_prefix_caching=(True|False)")
HIT_RE = re.compile(r"Prefix cache hit rate: ([0-9.]+)%")

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def cells(prefix):
    """[(arm, length label, workload, load, B)] -- the runner's two cells."""
    return [(f"{prefix}lc_{ld}b4", "c", WORKLOAD, ld, 4) for ld in LOADS]


def cpu_rows(r):
    """[(heads, ttft_ms, hit tokens)] for the hits with a CPU part and no SSD part, joined to the feed by request id."""
    out = []
    for rid, d in r["dec"].items():
        t = r["feed"].get(rid)
        if t is not None and d["beyond"] > 0 and d["hC"] > 0 and d["hS"] == 0:
            out.append((d["heads"], t * 1e3, d["beyond"]))
    return out


def ssd_hits(r):
    return sum(1 for d in r["dec"].values() if d["hS"] > 0)


def saving(rows):
    """(g, g_lo, g_hi, d, d_lo, d_hi, n_loaded, n_recomputed, mean hit tokens) or None under MIN_SIDE a side.
    g = -d / tokens: positive when loading is faster."""
    h = [t for heads, t, _ in rows if heads]; tl = [t for heads, t, _ in rows if not heads]
    if len(h) < MIN_SIDE or len(tl) < MIN_SIDE:
        return None
    d = st.mean(h) - st.mean(tl)
    se = (st.variance(h) / len(h) + st.variance(tl) / len(tl)) ** 0.5
    tok = st.mean(n for _, _, n in rows)
    lo, hi = d - 1.96 * se, d + 1.96 * se
    return -1000.0 * d / tok, -1000.0 * hi / tok, -1000.0 * lo / tok, d, lo, hi, len(h), len(tl), tok


def prefix_cache(text):
    m = PC_RE.findall(text); h = HIT_RE.findall(text)
    return (m[0] == "True" if m else None), (float(h[-1]) if h else None)


def retrieve_us_per_token_cpu(r, root=None):
    """Median of LMCache's own retrieve cost per token over the loaded CPU-only hits (the timer the note calls not valid)."""
    ret = D.retrieved(r["arm"], root)
    v = [1000.0 * ret[rid][1] / ret[rid][2] for rid, d in r["dec"].items()
         if d["heads"] and d["hC"] > 0 and d["hS"] == 0 and rid in ret and ret[rid][2] > 0]
    return st.median(v) if v else None


def light_state(x):
    if x is None:
        return None
    if x[1] > G_CONFIRM:
        return "confirms"
    if x[2] < G_REFUTE:
        return "refutes"
    return "open"


def verdict(states):
    if len(states) < MIN_SESSIONS or any(s is None for s in states):
        return f"PENDING (a verdict needs {MIN_SESSIONS} valid sessions with the one-in-flight cell resolved; has {len([s for s in states if s])})"
    if all(s == "confirms" for s in states):
        return "CONFIRMS -- a CPU load costs far less than recomputing it (it saves more than 150 us per token at one in flight, every session)"
    if all(s == "refutes" for s in states):
        return "REFUTES -- a CPU load saves less than 100 us per token at one in flight in every session"
    return "INCONCLUSIVE"


def session(prefix, root=None, out=print):
    arms = [A.read_arm(c, root) for c in cells(prefix)]
    _, bad = A.validity(arms)
    state = None
    for r in arms:
        if not r["banked"]:
            continue
        p = os.path.join(root or A.ROOT, "logs", f"serve_lmcache_{r['arm']}.log")
        text = open(p, errors="replace").read() if os.path.exists(p) else ""
        pc, hit = prefix_cache(text)
        if pc is not False:
            bad.append(f"{r['arm']}: vLLM logged enable_prefix_caching={pc}; the GPU prefix cache must be OFF")
        if hit is None or hit > 0:
            bad.append(f"{r['arm']}: vLLM's prefix-cache hit rate reads {hit}% (must be 0.0: the hit is LMCache's to serve)")
        if ssd_hits(r):
            bad.append(f"{r['arm']}: {ssd_hits(r)} hit(s) had an SSD part -- there must be no disk tier")
        rows = cpu_rows(r)
        x = saving(rows)
        if x is None:
            bad.append(f"{r['arm']} has fewer than {MIN_SIDE} CPU-only hits on a coin side ({sum(1 for h, _, _ in rows if h)} loaded / {sum(1 for h, _, _ in rows if not h)} recomputed)")
        us = retrieve_us_per_token_cpu(r, root)
        line = (f"  {r['arm']:<14} {'one in flight' if r['load'] == LIGHT else 'anchor load  '} p {r['sched']['p_us']:>4} us/token  CPU-only hits: "
                + ("-" if x is None else f"saved g {x[0]:+5.0f} [{x[1]:+.0f}, {x[2]:+.0f}] us/token   d {x[3]:+7,.0f} [{x[4]:+,.0f}, {x[5]:+,.0f}] ms ({x[6]}/{x[7]}; {x[8]:,.0f} tokens)"
                   f"   implied T_CPU {r['sched']['p_us'] - x[0]:,.0f} us/token (floor 19.5)")
                + "   LMCache's own timer " + ("-" if us is None else f"{us:.1f} us/token (median; not valid)"))
        if r["load"] == LIGHT:
            state = light_state(x)
            line += f"   -> {state}"
        else:
            line += "   [anchor load: reported, not judged]"
        out(line)
    word = "VALID" if not bad else "INVALID"
    out(f"== {prefix}: {word}" + ("" if not bad else "\n   " + "\n   ".join(bad)))
    return word, state


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None, help="a copy of results/ and logs/; default: this repository")
    a = ap.parse_args(argv)
    print("(T148) REGISTERED " + REGISTRATION + "\n")
    states = []
    for p in a.prefixes:
        word, state = session(p, a.root)
        if word == "VALID":
            states.append(state)
        else:
            print(f"   -> {p} is left out of the verdict")
    print(f"\nVERDICT: {verdict(states)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
