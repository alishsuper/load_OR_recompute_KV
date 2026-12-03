#!/usr/bin/env python3
"""T196 -- the gain follows the wait: the plain preload and the gated timing choice at longer waits, Llama-3.

    tools/t196_analysis.py lm_g4 lm_h4

REGISTERED 2026-10-26, before any arm ran (docs/notes/t196_wait_sweep_2026-10-26.md).

  Per session, five arms on Llama-3 (scripts/t196_wait_sweep.sh = T193's runner but the named lines), B = 4, 1,000 requests each,
  our copy: at up to 16 offered (stoch_a_w16) the rule alone (z) and the rule + the plain preload at arrival (p, T185's); at up to 32
  offered (stoch_a_w32) z, p and the rule + the gated timing choice (o, T193's). Sessions g4 (forward) and h4 (reverse). Per request
  joined by id, ms; the gain = z - p.
  (1) "The wait hides a load at up to 32 offered": CONFIRMS if (p - z) < -300 ms in both sessions; REFUTES if >= -300 in both;
      INCONCLUSIVE otherwise.
  (2) "... and at up to 16 offered": the same bar on the s16b4 cells.
  (3) "The timing choice takes the gain where the wait is long": CONFIRMS if (o - z) at up to 32 < -300 ms in both sessions; REFUTES if
      >= -300 in both; INCONCLUSIVE otherwise.
  (4) "The gain grows with the wait": CONFIRMS if the gain at up to 32 exceeds the gain at up to 16 in both sessions; REFUTES if it is
      smaller in both; INCONCLUSIVE otherwise.
  Reported beside, never judged: T185's gain at the busy load (up to 8 offered: the rule 4.68 against the preload 4.07 s, 0.61 s), the
  P95s, the preload's counters (looked up, promoted, admitted CPU-resident), the timing choice's share preloaded and its gate.
  VALID per arm: T167's checks (>= 900 answers, the fix's banner) and the arm's banners.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import effect_gate as EG  # noqa: E402  (_max_counter)
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (arm; paired; verdict)
import analyze_timing_choice_full_rate as T87  # noqa: E402  (the fit's counters)
import analyze_outcome_gate as T93  # noqa: E402  (the gate's counters)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = "t"
CELLS = (("s16b4", ("z", "p")), ("s32b4", ("z", "p", "o")))
BAND = T7.BAND
BANNERS = {"z": ("SCHED RULE ACTIVE",), "p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"),
           "o": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH LEVERS ACTIVE", "PREFETCH FULL RATE ACTIVE",
                 "PREFETCH WHOLE HIT ACTIVE", "PREFETCH OUTCOME GATE ACTIVE")}
T185_BUSY = {"z": 4680, "p": 4071}      # Llama-3, up to 8 offered, two-run means, ms (results/notes/t185_result_*.md)
PF = ("pf_sent", "pf_promoted_keys", "pf_admit_cpu_only", "pf_no_room")


def load_session(prefix, root=None):
    out = {"bad": [], "cells": {}}
    for state, kinds in CELLS:
        arms = {k: T7.arm(prefix, k, state, root, LETTER) for k in kinds}
        for k, a in arms.items():
            if a["summary"] is None:
                continue
            t = T7.K._text(a["arm"], root)
            for b in BANNERS[k]:
                if b not in t:
                    a["bad"].append(f"{b} missing")
            if k in ("p", "o"):
                a["pf"] = {c: EG._max_counter(t, c) or 0 for c in PF}
            if k == "o":
                a["counters"] = T87.counters(t); a["gate"] = T93.gate_counters(t)
        out["bad"] += [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
        cell = {"arms": arms}
        if not any(x["bad"] for x in arms.values()):
            for k in kinds:
                if k != "z":
                    cell[f"{k}_z"] = T7.K.paired(arms[k], arms["z"])
                    if cell[f"{k}_z"] is None:
                        out["bad"].append(f"{state} {k}: fewer than 30 requests joined to z")
            cell["means"] = {k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in kinds}
            cell["p95"] = {k: arms[k]["summary"]["ttft_p95"] * 1e3 for k in kinds}
        out["cells"][state] = cell
    return out


def report(prefixes, root=None, out=print):
    out(f"T196 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    v = {"p32": [], "p16": [], "o32": [], "grow": []}
    for pfx in prefixes:
        s = load_session(pfx, root)
        if s["bad"]:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}")
            for k in v:
                v[k].append(None)
            continue
        gains = {}
        for state, kinds in CELLS:
            c = s["cells"][state]
            m, q = c["means"], c["p95"]
            out(f"  {pfx} {state}: mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in kinds) + " ms; P95 " + " | ".join(f"{q[k]:,.0f}" for k in kinds))
            for k in kinds:
                if k == "z":
                    continue
                d = c[f"{k}_z"]
                out(f"    {k} - z {d[0]:+,.0f} [{d[1]:+,.0f}, {d[2]:+,.0f}] (n {d[3]}); preload: {c['arms'][k]['pf']}")
            gains[state] = -c["p_z"][0]
            if "o" in kinds:
                cc, g = c["arms"]["o"]["counters"], c["arms"]["o"]["gate"]
                out(f"    the timing choice: share preloaded {cc['share'] if cc['share'] is None else round(cc['share'], 2)} of {cc['pf_fit_checked']} "
                    f"weighed; the gate refused {g['pf_skip_outcome']}, done at admission {g['pf_outcome_done']} / {g['pf_outcome_done'] + g['pf_outcome_late']}")
        v["p32"].append(s["cells"]["s32b4"]["p_z"][0]); v["p16"].append(s["cells"]["s16b4"]["p_z"][0])
        v["o32"].append(s["cells"]["s32b4"]["o_z"][0]); v["grow"].append(gains["s32b4"] - gains["s16b4"])
        out(f"    the gain (z - p): up to 16 {gains['s16b4']:+,.0f} ms, up to 32 {gains['s32b4']:+,.0f} ms; busy (T185, up to 8) {T185_BUSY['z'] - T185_BUSY['p']:+,} ms")
    out(f"VERDICT (1) the wait hides a load at up to 32 offered (p - z < -{BAND:.0f} in both): {T7.verdict(v['p32'], lambda d: d < -BAND, lambda d: d >= -BAND)}")
    out(f"VERDICT (2) ... and at up to 16 offered (p - z < -{BAND:.0f} in both): {T7.verdict(v['p16'], lambda d: d < -BAND, lambda d: d >= -BAND)}")
    out(f"VERDICT (3) the timing choice takes the gain where the wait is long (o - z < -{BAND:.0f} at up to 32 in both): "
        f"{T7.verdict(v['o32'], lambda d: d < -BAND, lambda d: d >= -BAND)}")
    out(f"VERDICT (4) the gain grows with the wait (gain at 32 > gain at 16 in both): {T7.verdict(v['grow'], lambda d: d > 0, lambda d: d < 0)}")
    return v


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)


if __name__ == "__main__":
    main()
