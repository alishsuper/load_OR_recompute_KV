#!/usr/bin/env python3
"""T147 -- the GPU-hit term, measured: what a hit in vLLM's own GPU prefix cache saves per cached token, at a light load and at
the anchor load, on Llama-2.

    tools/t147_analysis.py lm_v1                 (one session: PENDING)
    tools/t147_analysis.py lm_v1 lm_v2           (the registered verdict)

REGISTERED 2026-10-08, before any arm ran (docs/notes/t147_gpu_hit_2026-10-08.md).

Why. The five-term estimate (results/notes/five_terms_estimates_2026-10-07.md) left the GPU-hit term "not timed": the roofline
  gives it a floor of 0.28 us per cached token (one HBM read of the KV) plus 6.4 (the suffix's attention over it) on Llama-2,
  against a recompute price of 222 us per token at one in flight. The professors (09-21): no term is small by assumption.

  Workload hiloc4800LG (tools/ctx_workloads.py --gpu-twins 500): hiloc4800L's first 500 requests, each followed by a TWIN on the
  same two documents with another request's question. The twin's document prefix (6,749-6,755 tokens, the file's
  shared_prefix_tokens) is in vLLM's GPU prefix cache at reuse distance one. Per load, two arms that differ in ONE thing --
  vLLM's prefix cache on (--enable-prefix-caching) or off -- with LMCache at its never-load bound in both (K=8192: it stores,
  retrieves nothing) and no disk tier. Request ids are the index, so each request pairs with itself across the two arms.
  Loads: light (light_p8: one in flight, 8 s apart, 400 requests) and the anchor load (stoch_a, up to 8 offered, 1,000).

  Per twin: d = TTFT(off) - TTFT(on), ms; g = d / shared_prefix_tokens, us per cached token = what the GPU hit SAVED.
  Per load: mean g over the twins with a 95 % interval from the per-request g (requests at one in flight share nothing; at the
    anchor load they share their waiting, so that interval is naive); the originals' mean d beside it (the control: the same
    two arms, requests whose prefix the cache may or may not hold).
  CONFIRMS "a GPU hit costs far less than recomputing it" if at the LIGHT load the twins' g interval is wholly above 150 us per
    cached token (the hit saves more than two thirds of the 222 us recompute price: T_GPU under 10x its 7 us floor) in every valid
    session, two at least. REFUTES it if the interval is wholly below 100 (a hit costs more than half of recomputing) in every
    valid session. INCONCLUSIVE otherwise.
  Reported, not judged: the anchor load's g and the share of prefix tokens the GPU cache served there (vLLM's own hit rate: under
    load the twin can arrive while its original is still running); the implied T_GPU = p - g per cached token with p the price
    at one in flight (222 us, T144/T145); the never-load counts; the device read.
  VALID per arm: T118's validity (banked with hits, timers on, no Errno 28, the feed joined, no rule acting) AND LMCache at
    never-load (min_retrieve_tokens = 8192, hits skipped, none loaded) AND vLLM's config line says enable_prefix_caching=True
    in the ON arm and =False in the OFF arm AND vLLM's last reported prefix-cache hit rate is above 0 in the ON arm and 0.0 % in
    the OFF arm AND at least MIN_TWINS twins joined across the pair.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t118_analysis as T   # noqa: E402
import t146_analysis as N   # noqa: E402  (never_load_counts, P_BAND, NEVER_K)

LOADS = ("s1b4", "s8b4")
LIGHT = "s1b4"
ON, OFF = "lg1", "lg0"
WORKLOAD = os.path.join("data", "workload", "hiloc4800LG", "requests.jsonl")
G_CONFIRM, G_REFUTE = 150.0, 100.0        # us per cached token
P_LIGHT_US = 222.0                         # the recompute price at one in flight (T144 / T145, the five-terms note)
MIN_SESSIONS, MIN_TWINS = 2, 100
PC_RE = re.compile(r"enable_prefix_caching=(True|False)")
HIT_RE = re.compile(r"Prefix cache hit rate: ([0-9.]+)%")

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def rid(index):
    return f"rlkv{index:06d}"


def twins(root=None):
    """{rid: shared_prefix_tokens} for the twin rows and the set of original rids, from the workload file."""
    p = os.path.join(root or REPO, WORKLOAD)
    tw, orig = {}, set()
    with open(p) as fh:
        for i, line in enumerate(fh):
            r = json.loads(line)
            if "gpu_twin_of" in r:
                tw[rid(i)] = int(r["shared_prefix_tokens"])
            else:
                orig.add(rid(i))
    return tw, orig


def prefix_cache(text):
    """(vLLM's enable_prefix_caching as logged, or None; the last reported hit rate in %, or None)."""
    m = PC_RE.findall(text); h = HIT_RE.findall(text)
    return (m[0] == "True" if m else None), (float(h[-1]) if h else None)


def _serve_text(arm, root=None):
    p = os.path.join(root or T.ROOT, "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return ""
    with open(p, errors="replace") as fh:
        return fh.read()


def pair(on, off, tw, orig):
    """on / off: T118 arm records. -> {"g": [us per cached token per twin], "d_twin": [ms], "d_orig": [ms]}"""
    fa, fb = on["feed"], off["feed"]
    both = sorted(fa.keys() & fb.keys())          # request order: deterministic, and a reader can line values up with ids
    g = [1000.0 * (fb[r] - fa[r]) * 1e3 / tw[r] for r in both if r in tw]
    d_twin = [(fb[r] - fa[r]) * 1e3 for r in both if r in tw]
    d_orig = [(fb[r] - fa[r]) * 1e3 for r in both if r in orig]
    return {"g": g, "d_twin": d_twin, "d_orig": d_orig}


def ci(v):
    """(mean, lo, hi, n) with a 95 % interval from the sample, or None under 2 values."""
    if len(v) < 2:
        return None
    m = st.mean(v); se = st.stdev(v) / len(v) ** 0.5
    return m, m - 1.96 * se, m + 1.96 * se, len(v)


def read_session(prefix, root=None):
    arms = {f"{fam}_{load}": T.read_arm(f"{prefix}{fam}_{load}") for fam in (ON, OFF) for load in LOADS}
    word, why = T.validity(arms, N.P_BAND)
    bad = [] if word == "VALID" else [why]
    for key, r in arms.items():
        if not r["banked"]:
            continue
        text = _serve_text(r["arm"], root)
        if r["min_retrieve"] != N.NEVER_K:
            bad.append(f"{r['arm']} read min_retrieve_tokens={r['min_retrieve']} (want {N.NEVER_K})")
        skipped, loaded = N.never_load_counts(text)
        r["skipped"], r["loaded"] = skipped, loaded
        if skipped == 0:
            bad.append(f"{r['arm']} skipped no hit: LMCache's threshold never fired")
        if loaded:
            bad.append(f"{r['arm']} LOADED {loaded} hit(s): it is not never-load")
        pc, hit = prefix_cache(text)
        r["pc"], r["hit_rate"] = pc, hit
        want = key.startswith(ON)
        if pc is None or pc != want:
            bad.append(f"{r['arm']}: vLLM logged enable_prefix_caching={pc}, the arm is prefix cache {'ON' if want else 'OFF'}")
        if hit is None:
            bad.append(f"{r['arm']}: vLLM reported no prefix-cache hit rate")
        elif want and hit <= 0:
            bad.append(f"{r['arm']}: the ON arm's GPU cache served nothing (hit rate {hit}%)")
        elif not want and hit > 0:
            bad.append(f"{r['arm']}: the OFF arm reports a prefix-cache hit rate of {hit}%")
    return arms, ("VALID" if not bad else "INVALID"), bad


def light_state(x):
    """'confirms' / 'refutes' / 'open' / None from the light load's g interval."""
    if x is None:
        return None
    if x[1] > G_CONFIRM:
        return "confirms"
    if x[2] < G_REFUTE:
        return "refutes"
    return "open"


def verdict(states):
    """states: the light-load state per VALID session -> word."""
    if len(states) < MIN_SESSIONS or any(s is None for s in states):
        return f"PENDING (a verdict needs {MIN_SESSIONS} valid sessions with the light pair joined; has {len([s for s in states if s])})"
    if all(s == "confirms" for s in states):
        return "CONFIRMS -- a GPU hit costs far less than recomputing it (the hit saves more than 150 us per cached token at the light load, every session)"
    if all(s == "refutes" for s in states):
        return "REFUTES -- a GPU hit saves less than 100 us per cached token at the light load in every session"
    return "INCONCLUSIVE"


def session_report(prefix, root=None, out=print):
    arms, word, bad = read_session(prefix, root)
    out(f"\n== {prefix}: {word}" + ("" if not bad else "\n   " + "\n   ".join(bad)))
    for key, r in arms.items():
        if not r["banked"]:
            out(f"  {r['arm']:<16} -- not banked --"); continue
        s = r["summary"]
        out(f"  {r['arm']:<16} {key[-4:]:<5} n_ok {s['n_ok']:>4}  TTFT mean {s['ttft_mean'] * 1e3:>8,.0f}  P50 {s['ttft_p50'] * 1e3:>8,.0f}  P95 {s['ttft_p95'] * 1e3:>8,.0f} ms"
            f"   prefix cache {'ON ' if r.get('pc') else 'OFF'} hit rate {r.get('hit_rate')}%   never-load: skipped {r.get('skipped', '?')}, loaded {r.get('loaded', '?')}")
    tw, orig = twins(root)
    state = None
    for load in LOADS:
        on, off = arms[f"{ON}_{load}"], arms[f"{OFF}_{load}"]
        if not (on["banked"] and off["banked"]):
            out(f"  {load}: a side did not bank"); continue
        p = pair(on, off, tw, orig)
        cg, cd, co = ci(p["g"]), ci(p["d_twin"]), ci(p["d_orig"])
        if cg is None or cg[3] < MIN_TWINS:
            out(f"  {load}: only {0 if cg is None else cg[3]} twins joined (need {MIN_TWINS})")
            if load == LIGHT:
                state = None
            continue
        out(f"  {load}: twins save g = {cg[0]:+,.0f} [{cg[1]:+,.0f}, {cg[2]:+,.0f}] us per cached token over {cg[3]} twins "
            f"(d {cd[0]:+,.0f} [{cd[1]:+,.0f}, {cd[2]:+,.0f}] ms); implied T_GPU = {P_LIGHT_US - cg[0]:,.0f} us per cached token against the 7 us floor"
            + ("" if co is None else f"; originals (control) d {co[0]:+,.0f} [{co[1]:+,.0f}, {co[2]:+,.0f}] ms over {co[3]}")
            + (f"   -> {light_state(cg)}" if load == LIGHT else "   [anchor load: reported, not judged]"))
        if load == LIGHT:
            state = light_state(cg)
    return word, state


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None, help="a copy of results/, logs/ and data/workload; default: this repository")
    a = ap.parse_args(argv)
    print("(T147) REGISTERED " + REGISTRATION)
    states = []
    for p in a.prefixes:
        word, state = session_report(p, a.root)
        if word == "VALID":
            states.append(state)
        else:
            print(f"   -> {p} is left out of the verdict")
    print(f"\nVERDICT: {verdict(states)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
