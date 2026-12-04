#!/usr/bin/env python3
"""T193 -- the outcome gate on the timing choice, Llama-2: the rule alone (z) against the rule + T187's timing choice + the outcome
gate (o: RLKV_PREFETCH_OUTCOME=0.8, _N=20, _EXPLORE=8), judged by two bars stated before the run.

    tools/analysis/analyze_outcome_gate.py lm_d2 lm_e2

REGISTERED 2026-10-24, before any arm ran (docs/notes/t193_outcome_gate_2026-10-24.md).

  Per session, two arms (scripts/t193_outcome_gate.sh) on Llama-2 at the busy load (stoch_a, B = 4, 1,000 requests, our copy):
  z the rule, deciding at admission; o the rule + the timing choice at the full rate, whole hits only (T187) + the outcome gate.
  T187 (10-24) found its timing choice 1.38 / 1.40 s a request behind z on Llama-2: the fit never said no (a lone promotion's rate,
  2.9-7.7 GB/s), and fewer than half of the started preloads were done at admission (65 / 80 still loading).
  (1) "The gated timing choice never hurts": o - z per request joined by id <= +300 ms in both sessions -> CONFIRMS; > +300 in
      both -> REFUTES; otherwise INCONCLUSIVE. T187: +1,377 / +1,402.
  (2) "A started preload finishes": of the preloads the gated choice STARTED, the share done at their admission
      (pf_outcome_done / (pf_outcome_done + pf_outcome_late), the worker's own record) >= 0.80 in both sessions -> CONFIRMS;
      < 0.60 in both -> REFUTES; otherwise INCONCLUSIVE. (T187's bar 2 read the share of prefetched requests whose hit was wholly in
      CPU memory at admission; that counts refused preloads and hits already in the CPU tier, so it is reported beside, not judged.)
  Reported, not judged: the preloads the gate refused and explored; the fit's other refusals; the resident share as T187 read it.
  Expectation, stated before the run: (1) CONFIRMS -- the gate stops most Llama-2 preloads, and the few it starts finish; (2) CONFIRMS
  if the gate holds the done share near its 0.8 target, INCONCLUSIVE if its open spells crowd the drive between closings.
  VALID per arm: T167's checks (>= 900 answers, the fix's banner) and the rule's banner; for o the preload's, the levers', the
  full-rate, the whole-hit and the outcome-gate banners.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import effect_gate as EG  # noqa: E402  (_max_counter)
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (arm; paired; verdict)
import analyze_measured_defer_pilot as T81  # noqa: E402  (resident_share)
import analyze_timing_choice_full_rate as T87  # noqa: E402  (the fit's counters)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
STATE = "s8b4"
LETTER = "l"
KINDS = (("z", "the rule"), ("o", "the rule + the gated timing choice"))
BAND = T7.BAND
DONE_OK, DONE_NO = 0.80, 0.60
BANNERS = {"z": ("SCHED RULE ACTIVE",),
           "o": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH LEVERS ACTIVE", "PREFETCH FULL RATE ACTIVE",
                 "PREFETCH WHOLE HIT ACTIVE", "PREFETCH OUTCOME GATE ACTIVE")}
T187 = {"y0": 1377, "z0": 1402}       # f - z, ms (results/notes/t187_result_2026-10-24.md)
GATE = ("pf_outcome_done", "pf_outcome_late", "pf_skip_outcome", "pf_outcome_explore")


def gate_counters(text):
    c = {k: EG._max_counter(text, k) or 0 for k in GATE}
    n = c["pf_outcome_done"] + c["pf_outcome_late"]
    c["done_share"] = (c["pf_outcome_done"] / n) if n else None
    return c


def load_session(prefix, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, LETTER) for k, _ in KINDS}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        for b in BANNERS[k]:
            if b not in t:
                a["bad"].append(f"{b} missing")
        if k == "o":
            a["counters"] = T87.counters(t); a["gate"] = gate_counters(t); a["resident"] = T81.resident_share(t)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    d = T7.K.paired(arms["o"], arms["z"])
    if d is None:
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    means = {k: arms[k]["summary"]["ttft_mean"] * 1e3 for k, _ in KINDS}
    p95 = {k: arms[k]["summary"]["ttft_p95"] * 1e3 for k, _ in KINDS}
    return dict(bad=[], arms=arms, means=means, p95=p95, d=d, done=arms["o"]["gate"]["done_share"])


def done_verdict(xs):
    if len(xs) < 2 or any(x is None for x in xs):
        return "PENDING"
    if all(x >= DONE_OK for x in xs):
        return "CONFIRMS"
    if all(x < DONE_NO for x in xs):
        return "REFUTES"
    return "INCONCLUSIVE"


def report(prefixes, root=None, out=print):
    out(f"T193 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"\n######## Llama-2, the busy load ({STATE}); base = z (the rule)")
    d1, dn = [], []
    for pfx in prefixes:
        s = load_session(pfx, root)
        if s["bad"]:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); d1.append(None); dn.append(None)
            continue
        m, q = s["means"], s["p95"]
        out(f"  {pfx}: mean TTFT z {m['z']:,.0f} | o {m['o']:,.0f} ms; P95 {q['z']:,.0f} | {q['o']:,.0f}")
        out(f"    per request: o - z {s['d'][0]:+,.0f} [{s['d'][1]:+,.0f}, {s['d'][2]:+,.0f}] (n {s['d'][3]})")
        g, c, r = s["arms"]["o"]["gate"], s["arms"]["o"]["counters"], s["arms"]["o"]["resident"]
        out(f"    the gate: started preloads done at admission {g['pf_outcome_done']}, not done {g['pf_outcome_late']} "
            f"(done share {g['done_share'] if g['done_share'] is None else round(g['done_share'], 2)}); refused {g['pf_skip_outcome']}, "
            f"explored {g['pf_outcome_explore']}; the fit weighed {c['pf_fit_checked']}, refused {c['pf_skip_no_fit']}, partial "
            f"{c['pf_skip_partial']}, late {c['pf_skip_late']}; full rate {c['pf_full_mbps']} MB/s; wholly in CPU memory at admission "
            f"(T187's reading) {r if r is None else round(r, 2)}")
        d1.append(s["d"][0]); dn.append(s["done"])
    out(f"VERDICT (1, Llama-2) the gated timing choice never hurts (o - z <= +{BAND:.0f} in both): "
        f"{T7.verdict(d1, lambda d: d <= BAND, lambda d: d > BAND)}")
    out(f"VERDICT (2, Llama-2) a started preload finishes (done at admission >= {DONE_OK} in both; REFUTES < {DONE_NO} in both): {done_verdict(dn)}")
    out("T187, the same choice without the gate: " + "; ".join(f"{k} f - z {v:+,} ms" for k, v in T187.items()))
    return d1, dn


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)


if __name__ == "__main__":
    main()
