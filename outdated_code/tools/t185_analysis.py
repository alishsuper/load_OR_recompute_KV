#!/usr/bin/env python3
"""T185 -- the preload as the rule's choice, on Llama-3 and Qwen2.5: never-load, the rule, LMCache as shipped, the rule + preload at arrival.

    tools/t185_analysis.py --phase llama3 lm_c0 lm_d0
    tools/t185_analysis.py --phase qwen lm_e0 lm_f0

REGISTERED 2026-10-21, before any arm ran (docs/notes/t185_preload_rule_2026-10-21.md).

  Per model and session, four arms (scripts/t185_preload_rule.sh): never-load (n), the rule (z), LMCache as shipped (a), the rule +
  T150's preload at arrival (p); the busy load (stoch_a, B = 4), 1,000 requests, our copy in every arm. Per request joined by id, ms.
  (1) "The preload is the rule's gain": CONFIRMS if TTFT(p) - TTFT(z) < -300 ms in both sessions; REFUTES if >= -300 ms in both;
      INCONCLUSIVE otherwise.
  (2) "The rule with the preload beats the better fixed policy": CONFIRMS if TTFT(p) - min(TTFT(n), TTFT(a)) < -300 ms in both
      sessions; REFUTES if >= -300 in both; INCONCLUSIVE otherwise.
  Reported: every arm's mean and P95; the ladder z - n, a - n, p - z, p - a; the share of the preloaded hits wholly in CPU memory at
  admission; the preload's promotions; the rule's decisions. Expectation, stated before the run: Llama-3 CONFIRMS both (T179's hint:
  about -0.6 s); Qwen2.5 REFUTES both (its whole SSD load is about 80 ms, under the bar) -- a measurement of the preload's cost there.
  VALID per arm: T167's checks (>= 900 answers, the fix's banner, never-load at 8,192, as shipped without the rule) and, for p, the
  rule's banner AND the preload's banner in the serve log.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (arm; paired; verdict)
import analyze_measured_defer_pilot as T81  # noqa: E402  (resident_share)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
STATE = "s8b4"
LETTER = {"llama3": "t", "qwen": "q"}
KINDS = (("n", "never-load"), ("z", "the rule"), ("a", "always-load (as shipped)"), ("p", "the rule + preload at arrival"))
BAND = T7.BAND


def load_session(prefix, phase, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, LETTER[phase]) for k, _ in KINDS}
    p = arms["p"]
    if p["summary"] is not None:
        t = T7.K._text(p["arm"], root)
        if "SCHED RULE ACTIVE" not in t:
            p["bad"].append("the rule + preload ran without the rule's banner")
        if "PREFETCH AT ARRIVAL ACTIVE" not in t:
            p["bad"].append("the rule + preload ran without the preload's banner")
        p["resident"] = T81.resident_share(t)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    pz, pa, pn = T7.K.paired(arms["p"], arms["z"]), T7.K.paired(arms["p"], arms["a"]), T7.K.paired(arms["p"], arms["n"])
    zn, an = T7.K.paired(arms["z"], arms["n"]), T7.K.paired(arms["a"], arms["n"])
    if any(x is None for x in (pz, pa, pn, zn, an)):
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    means = {k: arms[k]["summary"]["ttft_mean"] * 1e3 for k, _ in KINDS}
    p95 = {k: arms[k]["summary"]["ttft_p95"] * 1e3 for k, _ in KINDS}
    better = "never-load" if means["n"] <= means["a"] else "as shipped"
    d_better = pn if better == "never-load" else pa
    return dict(bad=[], arms=arms, means=means, p95=p95, better=better, pz=pz, pa=pa, pn=pn, zn=zn, an=an, d_better=d_better)


def report(prefixes, phase, root=None, out=print):
    out(f"T185 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"\n######## {phase}, the busy load ({STATE})")
    d1, d2 = [], []
    for pfx in prefixes:
        s = load_session(pfx, phase, root)
        if s["bad"]:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); d1.append(None); d2.append(None)
            continue
        m, q = s["means"], s["p95"]
        out(f"  {pfx}: mean TTFT never-load {m['n']:,.0f} | the rule {m['z']:,.0f} | as shipped {m['a']:,.0f} | the rule + preload {m['p']:,.0f} ms; "
            f"P95 {q['n']:,.0f} | {q['z']:,.0f} | {q['a']:,.0f} | {q['p']:,.0f}")
        out(f"    the ladder, per request: the rule - never-load {s['zn'][0]:+,.0f}; as shipped - never-load {s['an'][0]:+,.0f}; "
            f"the preload - the rule {s['pz'][0]:+,.0f} [{s['pz'][1]:+,.0f}, {s['pz'][2]:+,.0f}]; the preload - as shipped {s['pa'][0]:+,.0f} "
            f"[{s['pa'][1]:+,.0f}, {s['pa'][2]:+,.0f}] (n {s['pz'][3]}); the better fixed policy: {s['better']}")
        r = s["arms"]["p"].get("resident")
        out(f"    the preload's hits wholly in CPU memory at admission: {r:.0%}" if r is not None else "    the preload's residency: not in the log")
        d1.append(s["pz"][0]); d2.append(s["d_better"][0])
    out(f"VERDICT (1, {phase}) the preload is the rule's gain (p - z < -300 in both): {T7.verdict(d1, lambda d: d < -BAND, lambda d: d >= -BAND)}")
    out(f"VERDICT (2, {phase}) the rule + preload beats the better fixed policy (p - better < -300 in both): {T7.verdict(d2, lambda d: d < -BAND, lambda d: d >= -BAND)}")
    return d1, d2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", choices=("llama3", "qwen"), required=True)
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.phase, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
