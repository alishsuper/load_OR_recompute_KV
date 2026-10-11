#!/usr/bin/env python3
"""T99 -- the cool-down floor: does the length of the cool-down before an arm (the drive's start temperature and recovery) move
the measured TTFT?

    tools/t99_analysis.py lm_q1                 (one session: its table, PENDING)
    tools/t99_analysis.py lm_q1 lm_q2           (two or more: the registered verdict)

REGISTERED 2026-10-09, before any arm ran (docs/notes/t99_cooldown_floor_2026-10-09.md).

Why. Since 09-05 the 20-minute cool-down before an arm times out at 49-54 C on later arms and every pair carries a tier_temp
  WARN whose size was never measured (risk 8). The free check on 134 banked arms (10-05) found rule-vs-K pairs start within 2 C
  of each other and could not size the effect: the banked arms do not vary enough. This pair sizes it directly.
  Per session, two arms (scripts/t99_cooldown_floor.sh): the rule at the busy load on Llama-2 (T118 / T146's arm: hiloc4800L,
  B=4, 1,000 requests, disk on, timers on, every load read from the device, the CPU tier 16 GB per rank) after the standard
  1,200 s cool-down cap (lz) and after a 3,600 s cap (lzl); the order alternates between sessions.
  d = mean TTFT(long) - mean TTFT(standard), ms, per session.
  CONFIRMS "the tier_temp WARN is immaterial" if |d| < 100 ms in every valid session (two at least). MATERIAL -- the WARN gets
    a stated correction, d -- if |d| >= 100 ms with the same sign in every valid session. INCONCLUSIVE otherwise.
  Reported beside it, not judged: the start temperature of each arm (the START line's nvme field cool_down.sh reads), the
    cool-down each arm waited, P50 / P95, the per-request difference joined by request id with a naive interval, the rule's
    decision mix, the SSD service rate and the finished-load wait the rule measured, the device's bytes read.
  VALID per session: T118's validity on both arms (banked with hits, timers on, no Errno 28, the feed joined, the rule acting
    with its p in the band 100-1,000, measure mode on, the worker deciding nothing) AND each arm's START line carries a
    temperature AND the long arm's cool-down cap reached the chain log (cool-down cap=3600 s on its cell line).
"""
from __future__ import annotations

import argparse
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t118_analysis as T  # noqa: E402
import t146_analysis as A146  # noqa: E402

ARMS = ("lz_s8b4", "lzl_s8b4")           # standard cap, long cap
CAPS = {"lz_s8b4": 1200, "lzl_s8b4": 3600}
BAND_MS = 100.0
MIN_SESSIONS = 2
P_BAND = (100, 1000)
START = re.compile(r"=== (lm_\w+) START \(.*?nvme=(\d+),(\d+),(\d+),(\d+),(\d+)")
CELL = re.compile(r"cell (lm_\w+): .*cool-down cap=(\d+) s")
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def chain_text(prefix):
    p = os.path.join(T.ROOT, "logs", f"t99_cooldown_floor_{prefix[3:]}l_chain.log")
    if not os.path.exists(p):
        return ""
    with open(p, errors="replace") as fh:
        return fh.read()


def starts(text):
    """{arm: start temperature C} -- the last START of an arm wins (a retry restarts it)."""
    out = {}
    for m in START.finditer(text):
        out[m.group(1)] = int(m.group(6))
    return out


def caps(text):
    return {m.group(1): int(m.group(2)) for m in CELL.finditer(text)}


def _serve_text(arm):
    p = os.path.join(T.ROOT, "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return ""
    with open(p, errors="replace") as fh:
        return fh.read()


def read_session(prefix):
    rows = {k: T.read_arm(f"{prefix}{k}") for k in ARMS}
    text = chain_text(prefix)
    temp, cap = starts(text), caps(text)
    bad = []
    for k, r in rows.items():
        r["temp"] = temp.get(r["arm"]); r["cap"] = cap.get(r["arm"])
        if not r["banked"]:
            bad.append(f"{r['arm']} not banked"); continue
        if r["hits_lines"] == 0:
            bad.append(f"{r['arm']} served no hits")
        if not r["timed"]:
            bad.append(f"{r['arm']} timers absent")
        if r["enospc"]:
            bad.append(f"{r['arm']} has {r['enospc']} Errno 28 line(s)")
        if r["void"]:
            bad.append(f"{r['arm']} VOIDED by substrate")
        n_ok = r["summary"].get("n_ok") or 0
        if r["feed"] and abs(len(r["feed"]) - n_ok) > 0.05 * max(n_ok, 1):
            bad.append(f"{r['arm']} feed has {len(r['feed'])} distinct ids vs n_ok {n_ok}: the join degenerated (T89)")
        if r["rule_inert"] or not r["rule_on"]:
            bad.append(f"{r['arm']} rule {'INERT' if r['rule_inert'] else 'absent'}")
        if not r["measure_on"]:
            bad.append(f"{r['arm']} workers not in measure mode")
        if r["worker_decisions"]:
            bad.append(f"{r['arm']} the WORKER decided {r['worker_decisions']} time(s) under the rule")
        s = r["sched"]
        if s["decisions"] == 0:
            bad.append(f"{r['arm']} sched_decisions=0")
        elif s["split_missing"] > 0.05 * s["decisions"]:
            bad.append(f"{r['arm']} split missing on {s['split_missing']} of {s['decisions']} lookups")
        if not P_BAND[0] <= s["p_us"] <= P_BAND[1]:
            bad.append(f"{r['arm']} sched_p_us={s['p_us']} outside {P_BAND[0]}-{P_BAND[1]}")
        if r["temp"] is None:
            bad.append(f"{r['arm']} has no START temperature in the chain log")
        if r["cap"] != CAPS[k]:
            bad.append(f"{r['arm']} cool-down cap on its cell line is {r['cap']} (want {CAPS[k]})")
    return rows, ("VALID" if not bad else "INVALID"), bad


def diff(rows):
    a, b = rows["lzl_s8b4"], rows["lz_s8b4"]
    if not (a["banked"] and b["banked"]):
        return None
    return tuple((a["summary"][k] - b["summary"][k]) * 1e3 for k in ("ttft_mean", "ttft_p50", "ttft_p95"))


def paired(rows):
    fa, fb = rows["lzl_s8b4"]["feed"], rows["lz_s8b4"]["feed"]
    v = [(fa[k] - fb[k]) * 1e3 for k in fa.keys() & fb.keys()]
    if len(v) < 30:
        return None
    m, se = st.mean(v), st.stdev(v) / len(v) ** 0.5
    return m, m - 1.96 * se, m + 1.96 * se, len(v)


def verdict(ds):
    """ds: [d_mean ms (long - standard)] for the VALID sessions."""
    if len(ds) < MIN_SESSIONS:
        return f"PENDING (a verdict needs {MIN_SESSIONS} valid sessions; has {len(ds)})"
    if all(abs(d) < BAND_MS for d in ds):
        return "CONFIRMS -- the tier_temp WARN is immaterial (a 60-minute cool-down moves the same arm by less than 100 ms, every session)"
    if all(d >= BAND_MS for d in ds) or all(d <= -BAND_MS for d in ds):
        return f"MATERIAL -- the cool-down moves the arm by {st.mean(ds):+,.0f} ms on average (every session past 100 ms, one sign); this is the correction the affected pairs get"
    return "INCONCLUSIVE"


def session_report(prefix, out=print):
    rows, word, bad = read_session(prefix)
    out(f"\n== {prefix}: {word}" + ("" if not bad else "\n   " + "\n   ".join(bad)))
    for k in ARMS:
        r = rows[k]
        if not r["banked"]:
            out(f"  {r['arm']:<16} -- not banked --"); continue
        s, c = r["summary"], r["sched"]
        dev = A146.device_gb(r["arm"])
        out(f"  {r['arm']:<16} cap {CAPS[k]:>4} s  start {r['temp']!s:>4} C  n_ok {s['n_ok']:>4}  TTFT mean {s['ttft_mean'] * 1e3:>8,.0f}  P50 {s['ttft_p50'] * 1e3:>8,.0f}  "
            f"P95 {s['ttft_p95'] * 1e3:>8,.0f} ms   rule: decisions {c['decisions']}, recompute {c['recompute']}, cpu {c['cut_cpu']}, all {c['load_all']}, "
            f"p {c['p_us']} us/token, r_s {_counter(r['arm'], 'sched_r_s_mbps')} MB/s, wait_s {_counter(r['arm'], 'sched_wait_s_ms')} ms   device read "
            + ("?" if dev is None else f"{dev:.1f} GB"))
    d = diff(rows)
    if d is None:
        out("  long - standard: a side did not bank"); return word, None
    pr = paired(rows)
    out(f"  long - standard: mean {d[0]:+,.0f} ms (P50 {d[1]:+,.0f}, P95 {d[2]:+,.0f})"
        + ("" if pr is None else f"; per request, joined by id: {pr[0]:+,.0f} [{pr[1]:+,.0f}, {pr[2]:+,.0f}] over {pr[3]} (naive interval)"))
    return word, d[0]


def _counter(arm, key):
    v = [int(x) for x in re.findall(r"\b%s=(\d+)" % key, _serve_text(arm))]
    return max(v) if v else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    a = ap.parse_args(argv)
    print("(T99) REGISTERED " + REGISTRATION)
    valid = []
    for p in a.prefixes:
        word, d = session_report(p)
        if word == "VALID" and d is not None:
            valid.append(d)
        else:
            print(f"   -> {p} is left out of the verdict")
    print(f"\nVERDICT: {verdict(valid)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
