#!/usr/bin/env python3
"""T150 -- prefetch during the wait, the pilot: does moving the hit's SSD chunks into the CPU tier while the request waits in line
beat the best fixed policy on Llama-2 at the busy load?

    tools/t150_analysis.py lm_h1                 (one session: its table, PENDING)
    tools/t150_analysis.py lm_h1 lm_h2           (two or more: the registered verdict)

REGISTERED 2026-10-09, before any arm ran (docs/notes/t150_prefetch_pilot_2026-10-09.md).

Why. Under the busy load a Llama-2 request waits 5 s before admission, two thirds of its TTFT, and three requests in four wait
  longer than their hit's whole SSD load (4.36 s; results/notes/waiting_time_reading_2026-10-09.md). The rule prices that load
  at admission, on the critical path, and recomputes most hits there -- the best fixed policy on Llama-2 is never to load (T146).
  Prof. Du (10-09): use the wait. lmcache_hook/rlkv_prefetch.py looks the hit up at ARRIVAL when the request will wait and moves
  its SSD chunks into the CPU tier while it waits; at admission the rule sees a CPU-resident hit and prices the CPU hop (T148:
  7 us per token, 0.047 s for the whole hit) instead of the SSD hop.

  Per session, six arms (scripts/t150_prefetch_pilot.sh): never-load (LMCACHE_MIN_RETRIEVE_TOKENS=8192), the rule (T118's arm)
  and the rule + prefetch, each at the busy load (stoch_a) and the overloaded load (stoch_a_w32); B=4, 1,000 requests,
  hiloc4800L, the CPU tier 24 GB per rank in every arm, every load read from the device.
  d = mean TTFT(rule + prefetch) - mean TTFT(never-load), ms, per load and session.
  CONFIRMS "prefetch during the wait beats the best fixed policy on Llama-2 at the busy load" if d < -300 ms (T118's tie margin)
    at the BUSY load in EVERY valid session; REFUTES it if d >= -300 ms there in every valid session; INCONCLUSIVE otherwise.
  A verdict needs at least two valid sessions. Reported beside it, not judged: the same difference at the overloaded load; the
    rule + prefetch against the rule alone; P50 and P95; the mean of the per-request differences joined by request id with a naive
    interval (requests in an arm share their waiting: the sessions are the replication); the rule's decision mix per arm; the share
    of prefetched requests admitted with a CPU-resident hit; the bytes promoted and the device's bytes read; vLLM's own mean wait
    in line per arm (the queue-time histogram).
  VALID per session: T118's validity on the never-load and rule arms (banked with hits, timers on, no Errno 28, the feed joined,
    the rule acting only where named with its p in the band 100-1,000) AND each never-load arm read min_retrieve_tokens = 8192,
    skipped hits and loaded none (T146) AND each prefetch arm: the rule's own validity, the prefetch banner, lookups sent at
    arrival, chunks promoted, at least one prefetched request admitted CPU-resident, no prefetch error on more than 5 % of the
    arrivals AND no prefetch line in any other arm.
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
import t118_analysis as T  # noqa: E402
import t146_analysis as A146  # noqa: E402

LOADS = ("s8b4", "s32b4")
BUSY = "s8b4"
NEVER_K = 8192
BAND_MS = 300.0
MIN_SESSIONS = 2
P_BAND = (100, 1000)
FAMILY = ("ln", "lz", "lp")
TREAT = "lp"           # the treatment arm's family; T152 (tools/t152_analysis.py) reads its "lv" arms through the same code
PF_KEYS = ("pf_sent", "pf_skipped_idle", "pf_hits", "pf_promoted_keys", "pf_promote_bytes", "pf_no_room", "pf_stale",
           "pf_admit_cpu_only", "pf_admit_mixed", "pf_admit_disk_only", "pf_admit_no_hit", "pf_errors", "pf_lookup_us_max", "pf_expired")
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def _serve_text(arm):
    p = os.path.join(T.ROOT, "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(p):
        return ""
    with open(p, errors="replace") as fh:
        return fh.read()


def _max(text, key):
    v = [int(x) for x in re.findall(r"\b%s=(\d+)" % re.escape(key), text)]
    return max(v) if v else 0


def pf_counters(text):
    return {k: _max(text, k) for k in PF_KEYS}


def prefetched_decisions(text):
    """{rid: class} for the decisions whose line carries pf=1 (the hit was prefetched during the wait)."""
    out = {}
    for line in text.splitlines():
        # 10-11 10:20: the serve log prefixes every scheduler line with "(EngineCore pid=N) " -- never anchor at the line start
        # (the T118 lesson); the first session read "prefetched decisions 0" with 400+ pf=1 lines on disk.
        if "RLKV-DEC " in line and " pf=1" in line:
            m = re.search(r"req=(\S+) .*?class=(\w+)", line)
            if m:
                out[m.group(1)] = m.group(2)
    return out


def mean_wait_s(arm):
    """vLLM's own mean queue time per request from the arm's metrics snapshot, or None."""
    try:
        import wait_time_reading as W
        r = W.read_arm(arm)
        if r and r["queue"] and r["queue"][2]:
            return r["queue"][3] / r["queue"][2]
    except Exception:  # noqa: BLE001
        return None
    return None


def read_session(prefix):
    rows = {f"{fam}_{load}": T.read_arm(f"{prefix}{fam}_{load}") for fam in FAMILY for load in LOADS}
    base = {k: v for k, v in rows.items() if not k.startswith(TREAT + "_")}
    word, why = T.validity(base, P_BAND)
    bad = [] if word == "VALID" else [why]
    for load in LOADS:
        r = rows[f"ln_{load}"]
        if r["banked"]:
            if r["min_retrieve"] != NEVER_K:
                bad.append(f"{r['arm']} read min_retrieve_tokens={r['min_retrieve']} (want {NEVER_K})")
            skipped, loaded = A146.never_load_counts(_serve_text(r["arm"]))
            r["skipped"], r["loaded"] = skipped, loaded
            if skipped == 0:
                bad.append(f"{r['arm']} skipped no hit: the threshold never fired")
            if loaded:
                bad.append(f"{r['arm']} LOADED {loaded} hit(s): it is not never-load")
        for fam in ("ln", "lz"):
            r2 = rows[f"{fam}_{load}"]
            if r2["banked"] and "PREFETCH AT ARRIVAL" in _serve_text(r2["arm"]):
                bad.append(f"{r2['arm']} carries a prefetch line: the treatment under a control's name")
        p = rows[f"{TREAT}_{load}"]
        text = _serve_text(p["arm"]) if p["banked"] else ""
        p["pf"] = pf_counters(text); p["pf_dec"] = prefetched_decisions(text)
        if not p["banked"]:
            bad.append(f"{p['arm']} not banked"); continue
        s = p["sched"]
        if p["rule_inert"] or not p["rule_on"]:
            bad.append(f"{p['arm']} rule {'INERT' if p['rule_inert'] else 'absent'}")
        if not p["measure_on"]:
            bad.append(f"{p['arm']} workers not in measure mode")
        if p["worker_decisions"]:
            bad.append(f"{p['arm']} the WORKER decided {p['worker_decisions']} time(s) under the rule")
        if s["decisions"] == 0:
            bad.append(f"{p['arm']} sched_decisions=0")
        elif s["split_missing"] > 0.05 * s["decisions"]:
            bad.append(f"{p['arm']} split missing on {s['split_missing']} of {s['decisions']} lookups")
        if not P_BAND[0] <= s["p_us"] <= P_BAND[1]:
            bad.append(f"{p['arm']} sched_p_us={s['p_us']} outside {P_BAND[0]}-{P_BAND[1]}")
        if p["hits_lines"] == 0:
            bad.append(f"{p['arm']} served no hits")
        if not p["timed"]:
            bad.append(f"{p['arm']} timers absent")
        if p["enospc"]:
            bad.append(f"{p['arm']} has {p['enospc']} Errno 28 line(s)")
        if "PREFETCH AT ARRIVAL ACTIVE" not in text:
            bad.append(f"{p['arm']} carries no prefetch banner")
        pf = p["pf"]
        if pf["pf_sent"] == 0 or pf["pf_promoted_keys"] == 0 or pf["pf_admit_cpu_only"] == 0:
            bad.append(f"{p['arm']} prefetch did not act: sent {pf['pf_sent']}, promoted {pf['pf_promoted_keys']}, admitted CPU-resident {pf['pf_admit_cpu_only']}")
        arrivals = _max(text, "pf_arrivals")
        if arrivals and pf["pf_errors"] > 0.05 * arrivals:
            bad.append(f"{p['arm']} prefetch errors on {pf['pf_errors']} of {arrivals} arrivals")
        n_ok = p["summary"].get("n_ok") or 0
        if p["feed"] and abs(len(p["feed"]) - n_ok) > 0.05 * max(n_ok, 1):
            bad.append(f"{p['arm']} feed has {len(p['feed'])} distinct ids vs n_ok {n_ok}: the join degenerated (T89)")
    return rows, ("VALID" if not bad else "INVALID"), bad


def diffs(rows, a=None, b="ln"):
    a = TREAT if a is None else a
    """{load: (d_mean, d_p50, d_p95) ms} for the loads whose two arms banked."""
    out = {}
    for load in LOADS:
        x, y = rows[f"{a}_{load}"], rows[f"{b}_{load}"]
        if x["banked"] and y["banked"]:
            out[load] = tuple((x["summary"][k] - y["summary"][k]) * 1e3 for k in ("ttft_mean", "ttft_p50", "ttft_p95"))
    return out


def paired(rows, load, a=None, b="ln"):
    a = TREAT if a is None else a
    fa, fb = rows[f"{a}_{load}"]["feed"], rows[f"{b}_{load}"]["feed"]
    v = [(fa[k] - fb[k]) * 1e3 for k in fa.keys() & fb.keys()]
    if len(v) < 30:
        return None
    m, se = st.mean(v), st.stdev(v) / len(v) ** 0.5
    return m, m - 1.96 * se, m + 1.96 * se, len(v)


def verdict(ds):
    """ds: [{load: d_mean ms (prefetch - never-load)}] for the VALID sessions -> word."""
    if len(ds) < MIN_SESSIONS or any(BUSY not in d for d in ds):
        return f"PENDING (a verdict needs {MIN_SESSIONS} valid sessions with the busy load; has {len(ds)})"
    if all(d[BUSY] < -BAND_MS for d in ds):
        return "CONFIRMS -- prefetch during the wait beats the best fixed policy on Llama-2 at the busy load (faster than never-load by more than 300 ms, every session)"
    if all(d[BUSY] >= -BAND_MS for d in ds):
        return "REFUTES -- at the busy load the rule + prefetch is within 300 ms of never-load (or slower) in every session"
    return "INCONCLUSIVE"


def session_report(prefix, out=print):
    rows, word, bad = read_session(prefix)
    out(f"\n== {prefix}: {word}" + ("" if not bad else "\n   " + "\n   ".join(bad)))
    for fam in FAMILY:
        for load in LOADS:
            r = rows[f"{fam}_{load}"]
            if not r["banked"]:
                out(f"  {r['arm']:<16} -- not banked --"); continue
            s, c = r["summary"], r["sched"]
            dev = A146.device_gb(r["arm"]); w = mean_wait_s(r["arm"])
            if fam == "ln":
                extra = f"never-load: skipped {r.get('skipped', '?')}, loaded {r.get('loaded', '?')}, K {r['min_retrieve']}"
            else:
                extra = f"rule: decisions {c['decisions']}, recompute {c['recompute']}, cpu {c['cut_cpu']}, all {c['load_all']}, p {c['p_us']} us/token"
            if fam == TREAT:
                pf = r["pf"]; adm = pf["pf_admit_cpu_only"] + pf["pf_admit_mixed"] + pf["pf_admit_disk_only"] + pf["pf_admit_no_hit"]
                dec = r["pf_dec"]; loaded = sum(1 for v in dec.values() if v in ("all", "cpu"))
                extra += (f"; prefetch: sent {pf['pf_sent']} (idle {pf['pf_skipped_idle']}), promoted {pf['pf_promoted_keys']} chunks "
                          f"{pf['pf_promote_bytes'] / 1e9:.1f} GB (no room {pf['pf_no_room']}, stale {pf['pf_stale']}), admitted CPU-resident "
                          f"{pf['pf_admit_cpu_only']} of {adm} (mixed {pf['pf_admit_mixed']}, disk {pf['pf_admit_disk_only']}), "
                          f"prefetched decisions {len(dec)} of which loaded {loaded}, lookup max {pf['pf_lookup_us_max'] / 1000:.1f} ms, errors {pf['pf_errors']}")
            out(f"  {r['arm']:<16} {load:<5} n_ok {s['n_ok']:>4}  TTFT mean {s['ttft_mean'] * 1e3:>8,.0f}  P50 {s['ttft_p50'] * 1e3:>8,.0f}  "
                f"P95 {s['ttft_p95'] * 1e3:>8,.0f} ms   wait " + ("?" if w is None else f"{w:5.2f} s") + f"   {extra}   device read "
                + ("?" if dev is None else f"{dev:.1f} GB"))
    d_pn, d_zn, d_pz = diffs(rows, TREAT, "ln"), diffs(rows, "lz", "ln"), diffs(rows, TREAT, "lz")
    for load in LOADS:
        tag = "busy" if load == BUSY else "overloaded (reported)"
        for name, d, a, b in (("rule + prefetch - never-load", d_pn, TREAT, "ln"), ("rule - never-load", d_zn, "lz", "ln"),
                              ("rule + prefetch - rule", d_pz, TREAT, "lz")):
            if load not in d:
                out(f"  {name} at {load} ({tag}): a side did not bank"); continue
            pr = paired(rows, load, a, b)
            out(f"  {name} at {load} ({tag}): mean {d[load][0]:+,.0f} ms (P50 {d[load][1]:+,.0f}, P95 {d[load][2]:+,.0f})"
                + ("" if pr is None else f"; per request, joined by id: {pr[0]:+,.0f} [{pr[1]:+,.0f}, {pr[2]:+,.0f}] over {pr[3]} (naive interval)"))
    return word, {ld: v[0] for ld, v in d_pn.items()}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    a = ap.parse_args(argv)
    print("(T150) REGISTERED " + REGISTRATION)
    valid = []
    for p in a.prefixes:
        word, d = session_report(p)
        if word == "VALID":
            valid.append(d)
        else:
            print(f"   -> {p} is left out of the verdict")
    print(f"\nVERDICT: {verdict(valid)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
