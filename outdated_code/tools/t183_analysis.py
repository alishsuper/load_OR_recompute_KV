#!/usr/bin/env python3
"""T183 -- the rule against never-load and LMCache as shipped at the OVERLOADED load, on Llama-2 and Qwen2.5 (T167's arms at T177's load).

    tools/t183_analysis.py --phase llama lm_d9 lm_l9
    tools/t183_analysis.py --phase qwen lm_t9 lm_z9

REGISTERED 2026-10-20, before any arm ran (docs/notes/t183_overloaded_two_models_2026-10-20.md).

  Per model and session, three arms (scripts/t183_overloaded.sh): never-load (n), the rule (z), LMCache as shipped (a); the overloaded
  load (up to 32 offered, stoch_a_w32), B = 4, 1,000 requests, disk on, our copy in every arm. Per request joined by id, ms:
  d_n = TTFT(rule) - TTFT(never-load), d_a = TTFT(rule) - TTFT(as shipped). The BETTER fixed policy in a session is the one with
  the lower mean TTFT.
  (1) "The rule matches the better fixed policy": CONFIRMS if (the rule - the better) <= +300 ms in both sessions; REFUTES if
      > +300 ms in both; INCONCLUSIVE otherwise.
  (2) "The rule beats the worse fixed policy": CONFIRMS if (the rule - the worse) < -300 ms in both sessions; REFUTES if >= -300 in
      both; INCONCLUSIVE otherwise.
  Reported: the better fixed policy per session, against T167's at the busy load (Llama-2 never-load, Qwen2.5 as shipped) -- a FLIP if
  it differs in both sessions; the P95s. VALID per arm: T167's checks (>= 900 answers, the fix's banner, never-load at 8,192, as
  shipped without the rule).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (arm with the state and the letter; load_session; verdict)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
STATE = "s32b4"
LETTER = {"llama": "l", "qwen": "q"}
BUSY_BETTER = {"llama": "never-load", "qwen": "as shipped"}      # T167 at the busy load (results/notes/t167_result_2026-10-16.md)
BAND = T7.BAND


def report(prefixes, phase, root=None, out=print):
    out(f"T183 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"\n######## {phase}, overloaded ({STATE})")
    d1, d2, bs = [], [], []
    for p in prefixes:
        s = T7.load_session(p, STATE, root, LETTER[phase])
        if s["bad"]:
            out(f"  {p}: INVALID or not banked -- {'; '.join(s['bad'])}"); d1.append(None); d2.append(None); bs.append(None)
            continue
        mn, mz, ma = s["means"]
        out(f"  {p}: mean TTFT never-load {mn:,.0f} | the rule {mz:,.0f} | as shipped {ma:,.0f} ms; P95 {s['p95']['n']:,.0f} | {s['p95']['z']:,.0f} | {s['p95']['a']:,.0f}")
        out(f"    the rule - never-load {s['d_n'][0]:+,.0f} [{s['d_n'][1]:+,.0f}, {s['d_n'][2]:+,.0f}]; the rule - as shipped {s['d_a'][0]:+,.0f} "
            f"[{s['d_a'][1]:+,.0f}, {s['d_a'][2]:+,.0f}] (per request, n {s['d_n'][3]}); the better fixed policy: {s['better']}")
        d1.append(s["d_better"][0]); d2.append(s["d_worse"][0]); bs.append(s["better"])
    out(f"VERDICT (1, {phase} overloaded) the rule matches the better fixed policy: {T7.verdict(d1, lambda d: d <= BAND, lambda d: d > BAND)}")
    out(f"VERDICT (2, {phase} overloaded) the rule beats the worse fixed policy: {T7.verdict(d2, lambda d: d < -BAND, lambda d: d >= -BAND)}")
    if bs and all(b is not None for b in bs):
        if all(b != BUSY_BETTER[phase] for b in bs):
            word = "a FLIP in every session"
        elif all(b == BUSY_BETTER[phase] for b in bs):
            word = "no flip in every session"
        else:
            word = "mixed"
        out(f"The better fixed policy, busy (T167: {BUSY_BETTER[phase]}) -> overloaded: {bs}: {word}")
    return d1, d2, bs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", choices=("llama", "qwen"), required=True)
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.phase, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
