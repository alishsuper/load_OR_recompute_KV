#!/usr/bin/env python3
"""T146 -- never-load beside the rule: is the scheduler-side rule as good as the best fixed policy on Llama-2, and is that policy
wrong on Qwen2.5?

    tools/t146_analysis.py lm_w1 --phase llama              (one session: its table, PENDING)
    tools/t146_analysis.py lm_w1 lm_w2 --phase llama        (two or more: the registered verdict)

REGISTERED 2026-10-07, before any arm ran (docs/notes/t146_never_load_beside_rule_2026-10-07.md).

Why. On Llama-2 the coin found recompute faster than loading or tied in every state of this drive (T136 at the anchor load,
  T144 at a light load, T145 with the drive idle), so the best fixed policy there is never to load. In T118's five sessions
  the rule beat LMCache's fixed threshold K=4096 by 620 ms at the anchor load and 3,906 under deep waiting, recomputing about
  97 % of the hits it priced -- close to never-loading, but never measured beside it. On Qwen2.5 the coin found loading faster
  at every length (T137) and from the device too (T143), and the rule loaded every hit it priced (T118 session 5: 0 of 774
  recomputed): never-load should lose there.

  Per session and model, four arms (scripts/t146_never_load.sh): never-load (LMCACHE_MIN_RETRIEVE_TOKENS=8192, the context: no
  hit reaches it) and the rule (T118's arm, unchanged), each at the anchor load (stoch_a) and under deep waiting (stoch_a_w32),
  B=4, 1,000 requests, T118's workloads (Llama-2 hiloc4800L, Qwen2.5 hiloc4800).
  d = mean TTFT(rule) - mean TTFT(never-load), ms, per load and session (T118's prediction (a), the same arms' summaries).
  LLAMA-2: CONFIRMS "the rule matches the best fixed policy on Llama-2" if d <= +300 ms (T118's registered tie margin) at BOTH
    loads in EVERY valid session; REFUTES it if, at one load, d > +300 ms in every valid session; INCONCLUSIVE otherwise.
  QWEN2.5: CONFIRMS "never-load is the wrong fixed policy on Qwen2.5" if d < -300 ms at the anchor load in every valid session;
    REFUTES it if d >= -300 ms there in every valid session; INCONCLUSIVE otherwise. Deep waiting is reported, not judged.
  A verdict needs at least two valid sessions. Reported beside it, not judged: P50 and P95 of the same difference; the mean of
    the per-request differences joined by request id with a naive interval (requests in an arm share their waiting, so that
    interval is too narrow -- the sessions are the replication); the rule's decision mix; the device's bytes read per arm.
  VALID per session: T118's validity on the four arms (banked with hits, timers on, no Errno 28, the feed joined, the rule
    acting only in its arms with its p in the effect gate's band 100-1,000) AND each never-load arm read min_retrieve_tokens =
    8192, skipped hits and loaded none.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 12-04: the tool sits in outdated_code/tools/
sys.path.insert(0, os.path.join(REPO, "tools"))
import t118_analysis as T  # noqa: E402

LOADS = ("s8b4", "s32b4")
ANCHOR = "s8b4"
NEVER_K = 8192
BAND_MS = 300.0
MIN_SESSIONS = 2
P_BAND = (100, 1000)
FAMILY = {"llama": ("ln", "lz"), "qwen": ("qn", "qz")}
SKIP_RE = re.compile(r"but need to load: \d+ < min_retrieve \d+")
LOAD_RE = re.compile(r"LMCache hit tokens: \d+, need to load: (\d+)")

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def _serve_text(arm):
    p = os.path.join(T.ROOT, "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return ""
    with open(p, errors="replace") as fh:
        return fh.read()


def never_load_counts(text):
    """(hits skipped by the threshold, hits loaded) -- the effect gate's own two readings of a never-load arm."""
    return len(SKIP_RE.findall(text)), sum(1 for x in LOAD_RE.findall(text) if int(x) > 0)


def device_gb(arm):
    try:
        with open(os.path.join(T.ROOT, "logs", f"device_reads_{arm}.json")) as fh:
            return json.load(fh)["bytes_read"] / 1e9
    except (OSError, KeyError, ValueError):
        return None


def read_session(prefix, phase):
    n, z = FAMILY[phase]
    rows = {f"{fam}_{load}": T.read_arm(f"{prefix}{fam}_{load}") for fam in (n, z) for load in LOADS}
    word, why = T.validity(rows, P_BAND)
    bad = [] if word == "VALID" else [why]
    for load in LOADS:
        r = rows[f"{n}_{load}"]
        if not r["banked"]:
            continue
        if r["min_retrieve"] != NEVER_K:
            bad.append(f"{r['arm']} read min_retrieve_tokens={r['min_retrieve']} (want {NEVER_K})")
        skipped, loaded = never_load_counts(_serve_text(r["arm"]))
        r["skipped"], r["loaded"] = skipped, loaded
        if skipped == 0:
            bad.append(f"{r['arm']} skipped no hit: the threshold never fired")
        if loaded:
            bad.append(f"{r['arm']} LOADED {loaded} hit(s): it is not never-load")
    return rows, ("VALID" if not bad else "INVALID"), bad


def diffs(rows, phase):
    """{load: (d_mean, d_p50, d_p95) ms} for the loads whose two arms banked."""
    n, z = FAMILY[phase]
    out = {}
    for load in LOADS:
        a, b = rows[f"{z}_{load}"], rows[f"{n}_{load}"]
        if a["banked"] and b["banked"]:
            out[load] = tuple((a["summary"][k] - b["summary"][k]) * 1e3 for k in ("ttft_mean", "ttft_p50", "ttft_p95"))
    return out


def paired(rows, phase, load):
    """(mean of per-request TTFT(rule) - TTFT(never-load) over ids in both feeds, naive lo, hi, n) ms, or None."""
    n, z = FAMILY[phase]
    fa, fb = rows[f"{z}_{load}"]["feed"], rows[f"{n}_{load}"]["feed"]
    v = [(fa[k] - fb[k]) * 1e3 for k in fa.keys() & fb.keys()]
    if len(v) < 30:
        return None
    m, se = st.mean(v), st.stdev(v) / len(v) ** 0.5
    return m, m - 1.96 * se, m + 1.96 * se, len(v)


def llama_verdict(ds):
    """ds: [{load: d_mean ms}] for the VALID sessions -> (word, reason)."""
    if len(ds) < MIN_SESSIONS or any(set(d) != set(LOADS) for d in ds):
        return f"PENDING (a verdict needs {MIN_SESSIONS} valid sessions with both loads; has {len(ds)})", ""
    if all(d[ld] <= BAND_MS for d in ds for ld in LOADS):
        return "CONFIRMS -- the rule matches the best fixed policy on Llama-2 (within +300 ms of never-load at both loads, every session)", ""
    for ld in LOADS:
        if all(d[ld] > BAND_MS for d in ds):
            return f"REFUTES -- the rule is slower than never-load by more than 300 ms at {ld} in every session", ld
    return "INCONCLUSIVE", ""


def qwen_verdict(ds):
    if len(ds) < MIN_SESSIONS or any(ANCHOR not in d for d in ds):
        return f"PENDING (a verdict needs {MIN_SESSIONS} valid sessions with the anchor load; has {len(ds)})"
    if all(d[ANCHOR] < -BAND_MS for d in ds):
        return "CONFIRMS -- never-load is the wrong fixed policy on Qwen2.5 (the rule faster by more than 300 ms at the anchor load, every session)"
    if all(d[ANCHOR] >= -BAND_MS for d in ds):
        return "REFUTES -- at the anchor load never-load is within 300 ms of the rule (or faster) in every session"
    return "INCONCLUSIVE"


def session_report(prefix, phase, out=print):
    rows, word, bad = read_session(prefix, phase)
    n, z = FAMILY[phase]
    out(f"\n== {prefix} ({phase}): {word}" + ("" if not bad else "\n   " + "\n   ".join(bad)))
    for fam in (n, z):
        for load in LOADS:
            r = rows[f"{fam}_{load}"]
            if not r["banked"]:
                out(f"  {r['arm']:<16} -- not banked --"); continue
            s, c = r["summary"], r["sched"]
            dev = device_gb(r["arm"])
            extra = (f"rule: decisions {c['decisions']}, recompute {c['recompute']}, cpu {c['cut_cpu']}, all {c['load_all']}, p {c['p_us']} us/token"
                     if fam == z else f"never-load: skipped {r.get('skipped', '?')}, loaded {r.get('loaded', '?')}, K {r['min_retrieve']}")
            out(f"  {r['arm']:<16} {load:<5} n_ok {s['n_ok']:>4}  TTFT mean {s['ttft_mean'] * 1e3:>8,.0f}  P50 {s['ttft_p50'] * 1e3:>8,.0f}  "
                f"P95 {s['ttft_p95'] * 1e3:>8,.0f} ms   {extra}   device read " + ("?" if dev is None else f"{dev:.1f} GB"))
    d = diffs(rows, phase)
    for load in LOADS:
        if load not in d:
            out(f"  rule - never-load at {load}: a side did not bank"); continue
        pr = paired(rows, phase, load)
        out(f"  rule - never-load at {load}: mean {d[load][0]:+,.0f} ms (P50 {d[load][1]:+,.0f}, P95 {d[load][2]:+,.0f})"
            + ("" if pr is None else f"; per request, joined by id: {pr[0]:+,.0f} [{pr[1]:+,.0f}, {pr[2]:+,.0f}] over {pr[3]} (naive interval)"))
    return word, {ld: v[0] for ld, v in d.items()}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", required=True, choices=("llama", "qwen"))
    a = ap.parse_args(argv)
    print("(T146) REGISTERED " + REGISTRATION)
    valid = []
    for p in a.prefixes:
        word, d = session_report(p, a.phase)
        if word == "VALID":
            valid.append(d)
        else:
            print(f"   -> {p} is left out of the verdict")
    v = llama_verdict(valid)[0] if a.phase == "llama" else qwen_verdict(valid)
    print(f"\nVERDICT ({a.phase}): {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
