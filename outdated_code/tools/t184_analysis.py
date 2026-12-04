#!/usr/bin/env python3
"""T184 -- another job writing to the same SSD, on Llama-2: T168 / T178's design, judged by T167 / T177's two bars.

    tools/t184_analysis.py lm_a0 lm_b0

REGISTERED 2026-10-21, before any arm ran (docs/notes/t184_cotenant_llama2_2026-10-21.md).

  Per session, three arms (scripts/t184_llama2_cotenant.sh): never-load (ln), LMCache as shipped (la), the rule + its one-chunk
  probe (lz); the busy load, 1,000 requests, the page cache evicted, the co-tenant writer at full speed on completions 250-499 and
  750-999, RLKV_FUSED_COPY_FIX=1 in every arm. Per request joined by id, ms; the BETTER fixed policy in a session is the one with
  the lower mean TTFT over the whole arm.
  (1) "The rule matches the better fixed policy": CONFIRMS if (the rule - the better) <= +300 ms in both sessions; REFUTES if
      > +300 ms in both; INCONCLUSIVE otherwise.
  (2) "The rule beats the worse fixed policy": CONFIRMS if (the rule - the worse) < -300 ms in both sessions; REFUTES if >= -300
      in both; INCONCLUSIVE otherwise.
  Reported, not judged: T155b's d = the rule - the better fixed policy per session, beside T168's (Qwen2.5: -1,364 / -1,276) and
  T178's (Llama-3: -531 / -543); each arm's mean in the writer's phases and the quiet ones; the rule's decisions per phase; the
  writer's bytes; the device's reads. Expectation, stated before the run: on Llama-2 loading never pays at the busy load (slide 4),
  so the rule should TIE never-load (bar 1) and beat always-load (bar 2), with T155b's d near zero.
  VALID per arm: T167's checks (>= 900 answers, the fix's banner, never-load at 8,192, as shipped without the rule) AND T155b's
  (the writer ran in both of its phases, the device served the loads).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t155_analysis as T5  # noqa: E402  (the phases, the writer, T155b's validity)
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (load_session; verdict; the two bars)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
STATE = "s8b4"
LETTER = "l"
ARMS = (("ln", "never-load"), ("la", "always-load (as shipped)"), ("lz", "the rule + probe"))
BAND = T7.BAND
BESIDE = {"T168 (Qwen2.5)": (-1364, -1276), "T178 (Llama-3)": (-531, -543)}


def phases(prefix, root=None, out=print):
    """T155b's reading of the three arms: per-phase means, the writer, the device; the problems T155b would flag."""
    rs = {k: T5.read_arm(f"{prefix}{k}_{STATE}", root) for k, _ in ARMS}
    bad = {k: T5.problems("q" + k[1:], rs[k], require_fix=True) for k, _ in ARMS}
    for k, name in ARMS:
        r = rs[k]
        if not r["banked"]:
            out(f"  {prefix}{k}_{STATE}  {name}: not banked"); continue
        on, off, n_on, n_off = T5.phase_means(r)
        out(f"  {prefix}{k}_{STATE}  {name:26s} mean {r['mean']:>9,.0f} ms | writer on {on or 0:>9,.0f} (n {n_on}) | quiet {off or 0:>9,.0f} "
            f"(n {n_off}) | device read {r['dev_gb'] or 0:.1f} GB | co-tenant {r['ct_on']} phase(s) {r['ct_gb']:.0f} GB"
            + (f" | probes {r['probes']}" if k == "lz" else "") + (f" | INVALID: {'; '.join(bad[k])}" if bad[k] else ""))
    if all(rs[k]["banked"] for k, _ in ARMS):
        dp = T5.decisions_by_phase(rs["lz"])
        out(f"  the rule's decisions, writer on: {dp['on']} | quiet: {dp['off']}")
    return [p for k, _ in ARMS for p in bad[k]]


def report(prefixes, root=None, out=print):
    out(f"T184 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    d1, d2, dd = [], [], []
    for p in prefixes:
        out(f"\n== {p}")
        s = T7.load_session(p, STATE, root, LETTER)
        probs = phases(p, root, out)
        if s["bad"] or probs:
            out(f"  {p}: INVALID or not banked -- {'; '.join(s['bad'] + probs)}"); d1.append(None); d2.append(None); dd.append(None)
            continue
        mn, mz, ma = s["means"]
        out(f"  mean TTFT never-load {mn:,.0f} | the rule {mz:,.0f} | as shipped {ma:,.0f} ms; P95 {s['p95']['n']:,.0f} | {s['p95']['z']:,.0f} | {s['p95']['a']:,.0f}")
        out(f"  the rule - never-load {s['d_n'][0]:+,.0f} [{s['d_n'][1]:+,.0f}, {s['d_n'][2]:+,.0f}]; the rule - as shipped {s['d_a'][0]:+,.0f} "
            f"[{s['d_a'][1]:+,.0f}, {s['d_a'][2]:+,.0f}] (per request, n {s['d_n'][3]}); the better fixed policy: {s['better']}")
        d1.append(s["d_better"][0]); d2.append(s["d_worse"][0]); dd.append(mz - min(mn, ma))
    out(f"\nVERDICT (1, Llama-2, another job on the SSD) the rule matches the better fixed policy: {T7.verdict(d1, lambda d: d <= BAND, lambda d: d > BAND)}")
    out(f"VERDICT (2, Llama-2, another job on the SSD) the rule beats the worse fixed policy: {T7.verdict(d2, lambda d: d < -BAND, lambda d: d >= -BAND)}")
    out("T155b's d (the rule - the better fixed policy, whole arm), reported beside the other models: "
        + ", ".join("-" if d is None else f"{d:+,.0f}" for d in dd) + " ms; "
        + "; ".join(f"{k} {a:+,} / {b:+,}" for k, (a, b) in BESIDE.items()))
    return d1, d2, dd


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
