#!/usr/bin/env python3
"""T114b's table: the anchor cell under `performance` and under `power-saver` -- which of the five terms stretch when the host CPU
slows (2026-09-23). Reads what the arms recorded through T114's reader (the client's rows, vLLM's /metrics, the hook's counters,
the feed) plus two things of its own: the whole-load times from LMCache's own `Retrieved` lines (tools/load_time_profile.events)
and the host's cpu_mhz_mean over each arm's window (logs/host_state.csv, the window from logs/.host_profile_<arm>). The
registration is printed before any number.

    tools/t114b_analysis.py lm_h1l --phase llama
"""
import argparse
import os
import re
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
from effect_gate import host_profile_by_effect        # noqa: E402
from load_time_profile import events                  # noqa: E402
from prefill_under_load import DEFAULT_C_US           # noqa: E402
from t114_analysis import read                        # noqa: E402

ARMS = ("s8b4", "s8b4_saver")
PROFILE = {"s8b4": "performance", "s8b4_saver": "power-saver"}
P_BAND = 0.10
REGISTRATION = """(T114b) HOST-CPU LOAD, ONE PAIR -- T114's anchor cell twice in one session: `performance`, then `power-saver` with the keeper held.
  VALID iff both arms bank PASS with hit tokens > 0, the timers ACTIVE on both, the feed joined 1:1, EACH arm's profile verified
  by effect (every host_state row inside the arm reads what it declared), and cpu_mhz_mean under power-saver below the control's.
  REGISTERED PREDICTIONS (a failed one is a finding, not a failed task):
    (a) t_dec grows under power-saver (the round trip is answered by a host thread);
    (b) the whole-load time of a CPU-tier hit grows under power-saver (a host-side copy);
    (c) p, the prefill per token, moves by less than %.0f %% (the GPU's term; it does not read the host's profile).""" % (P_BAND * 100)


def load_times_ms(arm):
    """Every `Retrieved` line's wall, all ranks, as LMCache printed it."""
    sl = os.path.join(REPO, "logs", f"serve_lmcache_{arm}.log")
    if not os.path.exists(sl):
        return []
    with open(sl, errors="replace") as fh:
        per = events(fh.read())
    return [e[3] for seq in per.values() for e in seq if e[0] == "load" and e[1] > 0]


def host_rows(arm):
    """(verdict lines, mean cpu_mhz) from the effect gate's own check, so the table and the gate cannot disagree."""
    out = host_profile_by_effect(arm, marker=os.path.join(REPO, "logs", f".host_profile_{arm}"),
                                 csv_path=os.path.join(REPO, "logs", "host_state.csv"))
    if out is None:
        return ["  INVALID: no host profile marker -- the runner did not declare the arm's profile"], None
    mhz = None
    for kind, msg in out:
        if kind == "note" and "cpu_mhz_mean" in msg:
            # "cpu_mhz_mean over the arm: mean 2,151, min ..." -- the first "mean " is inside the counter's name (09-23: the
            # split on it crashed the live analysis); read the number after "arm: mean"
            m = re.search(r"arm: mean ([\d,]+)", msg)
            mhz = float(m.group(1).replace(",", "")) if m else None
    return [("  " + ("INVALID: " if k == "fail" else "") + m) for k, m in out], mhz


def q(xs, f):
    if not xs:
        return float("nan")
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(f * len(xs)))]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefix"); ap.add_argument("--phase", choices=("llama", "qwen"), required=True)
    a = ap.parse_args(argv)
    print(REGISTRATION)
    c_us = DEFAULT_C_US[a.phase]
    rows = {c: read(f"{a.prefix}_{c}", c_us) for c in ARMS}
    loads = {c: load_times_ms(f"{a.prefix}_{c}") for c in ARMS}
    host = {c: host_rows(f"{a.prefix}_{c}") for c in ARMS}

    print(f"\n{a.phase}: the anchor cell under two host profiles (CPU tier only; the constant the rule prices with is {c_us:.0f} us/token)\n")
    print(f"  {'arm':11s} {'profile':12s} {'n':>5} {'TTFT':>7} {'P95':>7} {'queue':>7} {'p_exp':>8} {'t_dec':>8} {'load n':>6} {'load mean':>9} {'load P90':>8} {'CPU s':>6} {'MHz':>6}")
    for c in ARMS:
        r = rows[c]; s = r.get("summary")
        if not s:
            print(f"  {c:11s} {PROFILE[c]:12s} -- not banked --"); continue
        h = r.get("hists", {})
        qms = (h["queue"]["sum"] / h["queue"]["count"] * 1000) if h.get("queue") else float("nan")
        dec = (r["lookup_us"] / r["lookups"] / 1000.0) if r.get("lookups") else float("nan")
        L = loads[c]; mhz = host[c][1]
        print(f"  {c:11s} {PROFILE[c]:12s} {s['n_ok']:>5} {s['ttft_mean']*1000:>7,.0f} {s['ttft_p95']*1000:>7,.0f} {qms:>7,.0f} "
              f"{r.get('p_exp_us', float('nan')):>7.0f}us {dec:>7.2f}ms {len(L):>6} {(st.mean(L) if L else float('nan')):>9,.0f} "
              f"{q(L, 0.90):>8,.0f} {r.get('cpu_s', 0):>6} {(mhz if mhz is not None else float('nan')):>6,.0f}")

    print()
    for c in ARMS:
        for line in host[c][0]:
            print(f"  {a.prefix}_{c}:" + line)
        r = rows[c]
        if r.get("summary") and not r.get("timed"):
            print(f"  INVALID: {r['arm']} carries no TERM TIMERS banner")
        if r.get("inert"):
            print(f"  INVALID: {r['arm']} says TERM TIMERS INERT")
        if r.get("summary") and r.get("feed_rows", 0) < 0.95 * r["summary"]["n_ok"]:
            print(f"  WARN: {r['arm']} fed back {r['feed_rows']} ids for {r['summary']['n_ok']} rows -- the per-request join is degenerate (T89)")
    m0, m1 = host["s8b4"][1], host["s8b4_saver"][1]
    if m0 is not None and m1 is not None:
        print(f"  {'VALID' if m1 < m0 else 'INVALID'}: cpu_mhz_mean {m0:,.0f} (performance) vs {m1:,.0f} (power-saver) -- the knob "
              f"{'took' if m1 < m0 else 'did NOT take'} by effect")

    ctrl, sav = rows["s8b4"], rows["s8b4_saver"]
    if ctrl.get("lookups") and sav.get("lookups"):
        d0 = ctrl["lookup_us"] / ctrl["lookups"] / 1000.0; d1 = sav["lookup_us"] / sav["lookups"] / 1000.0
        print(f"  prediction (a): {'MET' if d1 > d0 else 'NOT MET'} -- t_dec {d0:.2f} -> {d1:.2f} ms under power-saver ({d1 - d0:+.2f})")
    else:
        print("  prediction (a): NOT MEASURABLE -- an arm has no timed lookups")
    if loads["s8b4"] and loads["s8b4_saver"]:
        l0, l1 = st.mean(loads["s8b4"]), st.mean(loads["s8b4_saver"])
        print(f"  prediction (b): {'MET' if l1 > l0 else 'NOT MET'} -- whole load {l0:,.0f} -> {l1:,.0f} ms mean under power-saver "
              f"({l1 - l0:+,.0f}; P90 {q(loads['s8b4'], 0.9):,.0f} -> {q(loads['s8b4_saver'], 0.9):,.0f})")
    else:
        print("  prediction (b): NOT MEASURABLE -- an arm printed no Retrieved line")
    if ctrl.get("p_exp_us") and sav.get("p_exp_us"):
        d = (sav["p_exp_us"] - ctrl["p_exp_us"]) / ctrl["p_exp_us"]
        print(f"  prediction (c): {'MET' if abs(d) < P_BAND else 'NOT MET'} -- p {ctrl['p_exp_us']:.0f} -> {sav['p_exp_us']:.0f} us "
              f"({d:+.1%}, band +/-{P_BAND:.0%})")
    else:
        print("  prediction (c): NOT MEASURABLE -- an arm has no prefill histogram")
    print(f"\narms banked: {sum(1 for c in ARMS if rows[c].get('summary'))} of {len(ARMS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
