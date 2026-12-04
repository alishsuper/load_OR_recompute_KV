#!/usr/bin/env python3
"""T182 -- the rule against never-load and LMCache as shipped on Qwen2.5, under a production trace (Mooncake FAST'25, conversation).

    tools/t182_analysis.py lm_r9 lm_s9

REGISTERED 2026-10-20, before any arm ran (docs/notes/t182_trace_replay_2026-10-20.md).

  Per session, three arms (scripts/t182_trace_replay.sh): never-load (qn), the rule (qz), LMCache as shipped (qa); Qwen2.5-7B TP=1,
  B = 4, the 1,500 requests of data/workload/mcconv1500q (T97's tool, Qwen2.5's tokenizer) replayed open-loop at the trace's arrivals x 1.586 (a mean offered rate
  of 1.0 request/s), disk on, our copy in every arm. Per request joined by id, ms: d_n = TTFT(rule) - TTFT(never-load),
  d_a = TTFT(rule) - TTFT(as shipped). The BETTER fixed policy in a session is the one with the lower mean TTFT.
  (1) "The rule matches the better fixed policy": CONFIRMS if (the rule - the better) <= +300 ms in both sessions; REFUTES if
      > +300 ms in both; INCONCLUSIVE otherwise.
  (2) "The rule beats the worse fixed policy": CONFIRMS if (the rule - the worse) < -300 ms in both sessions; REFUTES if >= -300 in
      both; INCONCLUSIVE otherwise.
  Reported: the better fixed policy per session, the P95s, the rule's decisions (recompute / CPU cut / load-all / ties). VALID per
  arm: >= 1,350 answers (of 1,500), the fix's banner, never-load at 8,192, as shipped without the rule, not stopped by its effect gate.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_on_fixed_copy as K   # noqa: E402  (paired, _text, BAND)
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (arm with the state and the letter; verdict)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAND = K.BAND
STATE, LETTER, NEED = "mc", "q", 1350
KINDS = (("n", "never-load"), ("z", "the rule"), ("a", "as shipped"))


def arm(prefix, kind, root=None):
    """T177's arm() on the trace cell (letter q, state mc) with the pilot's own answer bar and the effect gate's stop."""
    a = T7.arm(prefix, kind, STATE, root, LETTER)
    if a["summary"] is not None and a["summary"].get("n_ok", 0) < NEED and not any("answers" in b for b in a["bad"]):
        a["bad"].append(f"{a['summary'].get('n_ok')} answers (need {NEED})")
    if os.path.exists(os.path.join(root or REPO, "logs", f".effect_fail_{a['arm']}")):
        a["bad"].append("stopped by its effect gate")
    return a


def decisions(prefix, root=None):
    t = K._text(f"{prefix}{LETTER}z_{STATE}", root)
    import re
    def mx(key):
        v = [int(x) for x in re.findall(r"\b%s=(\d+)" % key, t)]
        return max(v) if v else 0
    return {k: mx(f"sched_{k}") for k in ("decisions", "recompute", "cut_cpu", "load_all", "tie")}


def load_session(prefix, root=None):
    n, z, a = (arm(prefix, k, root) for k in ("n", "z", "a"))
    if any(x["bad"] for x in (n, z, a)):
        return {"bad": [f"{x['arm']}: {'; '.join(x['bad'])}" for x in (n, z, a) if x["bad"]]}
    dn, da = K.paired(z, n), K.paired(z, a)
    if dn is None or da is None:
        return {"bad": ["fewer than 30 requests joined"]}
    mn, ma, mz = (x["summary"]["ttft_mean"] * 1e3 for x in (n, a, z))
    better = "never-load" if mn <= ma else "as shipped"
    d_better, d_worse = (dn, da) if better == "never-load" else (da, dn)
    p95 = {k: x["summary"]["ttft_p95"] * 1e3 for k, x in (("n", n), ("a", a), ("z", z))}
    return dict(bad=[], better=better, d_better=d_better, d_worse=d_worse, d_n=dn, d_a=da, means=(mn, mz, ma), p95=p95, decisions=decisions(prefix, root))


def report(prefixes, root=None, out=print):
    out(f"T182 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    d1, d2 = [], []
    for p in prefixes:
        s = load_session(p, root)
        if s["bad"]:
            out(f"  {p}: INVALID or not banked -- {'; '.join(s['bad'])}"); d1.append(None); d2.append(None)
            continue
        mn, mz, ma = s["means"]
        out(f"  {p}: mean TTFT never-load {mn:,.0f} | the rule {mz:,.0f} | as shipped {ma:,.0f} ms; P95 {s['p95']['n']:,.0f} | {s['p95']['z']:,.0f} | {s['p95']['a']:,.0f}")
        out(f"    the rule - never-load {s['d_n'][0]:+,.0f} [{s['d_n'][1]:+,.0f}, {s['d_n'][2]:+,.0f}]; the rule - as shipped {s['d_a'][0]:+,.0f} "
            f"[{s['d_a'][1]:+,.0f}, {s['d_a'][2]:+,.0f}] (per request, n {s['d_n'][3]}); the better fixed policy: {s['better']}; the rule's decisions {s['decisions']}")
        d1.append(s["d_better"][0]); d2.append(s["d_worse"][0])
    out(f"VERDICT (1) the rule matches the better fixed policy: {T7.verdict(d1, lambda d: d <= BAND, lambda d: d > BAND)}")
    out(f"VERDICT (2) the rule beats the worse fixed policy: {T7.verdict(d2, lambda d: d < -BAND, lambda d: d >= -BAND)}")
    return d1, d2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
