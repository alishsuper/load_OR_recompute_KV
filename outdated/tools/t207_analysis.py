#!/usr/bin/env python3
"""T207 -- the gated timing choice on Qwen2.5, the busy load: slide 20's empty gated cell.

    tools/t207_analysis.py lm_e7 lm_f7

REGISTERED 2026-10-30, before any arm ran (docs/notes/t207_fill_2026-10-30.md); redesigned the same evening, before any arm ran.

  Per session two arms (scripts/t207_fill_qwen.sh = T193's runner but the named lines): Qwen2.5-7B TP=1, the busy load (stoch_a,
  B = 4), 1,000 requests, our copy: the rule alone (z) and the rule + T187's timing choice + the outcome gate (o, T193's env).
  Sessions e7 (forward) and f7 (reverse). Per request joined by id, ms. T193's bars, unchanged:
  (1) "The gated timing choice never hurts": o - z <= +300 ms in both sessions -> CONFIRMS; > +300 in both -> REFUTES; else
      INCONCLUSIVE.
  (2) "A started preload finishes": of the preloads the gated choice started, the share done at their admission >= 0.80 in both
      sessions -> CONFIRMS; < 0.60 in both -> REFUTES; else INCONCLUSIVE.
  Expectation, stated before the run: (1) and (2) CONFIRMS, a tie -- T186's timing choice on Qwen2.5 preloaded every hit it weighed and
  0.99-1.00 of them were in CPU memory at admission (promotions at 13 GB/s from the page cache); the gate should refuse nothing.
  Reported beside, never judged: the two-run means of z and o (slide 20's cells), the gate's and the fit's counters.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (arm; paired; verdict)
import analyze_measured_defer_pilot as T81  # noqa: E402  (resident_share)
import analyze_timing_choice_full_rate as T87  # noqa: E402  (the fit's counters)
import analyze_outcome_gate as T93  # noqa: E402  (the gate's counters, its banners and done_verdict -- read, never extended)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAND = 300.0
PREFIXES = ("lm_e7", "lm_f7")
STATE, LETTER = "s8b4", "q"
KINDS = (("z", "the rule"), ("o", "the rule + the gated timing choice"))


def load_session(prefix, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, LETTER) for k, _ in KINDS}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in T93.BANNERS[k] if b not in t]
        if k == "o":
            a["counters"] = T87.counters(t); a["gate"] = T93.gate_counters(t); a["resident"] = T81.resident_share(t)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    d = T7.K.paired(arms["o"], arms["z"])
    if d is None:
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    return dict(bad=[], arms=arms, d=d, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k, _ in KINDS}, done=arms["o"]["gate"]["done_share"])


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T207 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    d1, dn, ms = [], [], []
    for pfx in prefixes:
        s = load_session(pfx, root)
        if s["bad"]:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); d1.append(None); dn.append(None)
            continue
        m, g, c = s["means"], s["arms"]["o"]["gate"], s["arms"]["o"]["counters"]
        out(f"  {pfx}: mean TTFT z {m['z']:,.0f} | o {m['o']:,.0f} ms; per request o - z {s['d'][0]:+,.0f} [{s['d'][1]:+,.0f}, {s['d'][2]:+,.0f}] (n {s['d'][3]})")
        out(f"    the gate: done at admission {g['pf_outcome_done']}, not done {g['pf_outcome_late']} (done share "
            f"{g['done_share'] if g['done_share'] is None else round(g['done_share'], 2)}); refused {g['pf_skip_outcome']}; the fit weighed "
            f"{c['pf_fit_checked']}, refused {c['pf_skip_no_fit']}, partial {c['pf_skip_partial']}; share preloaded "
            f"{c['share'] if c['share'] is None else round(c['share'], 2)}")
        d1.append(s["d"][0]); dn.append(s["done"]); ms.append(m)
    if ms and len(ms) == len(prefixes):
        out("  slide 20's cells (two-run means, s): rule " + f"{sum(x['z'] for x in ms) / len(ms) / 1e3:.2f} | + timing (gated) {sum(x['o'] for x in ms) / len(ms) / 1e3:.2f}")
    v = {"1": T7.verdict(d1, lambda d: d <= BAND, lambda d: d > BAND), "2": T93.done_verdict(dn)}
    out(f"VERDICT (1, Qwen2.5) the gated timing choice never hurts (o - z <= +{BAND:.0f} in both): {v['1']}")
    out(f"VERDICT (2, Qwen2.5) a started preload finishes (done at admission >= {T93.DONE_OK} in both; REFUTES < {T93.DONE_NO} in both): {v['2']}")
    return v


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes or PREFIXES, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
