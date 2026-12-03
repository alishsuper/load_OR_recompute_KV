#!/usr/bin/env python3
"""T186 -- the rule with the timing choice, on three models: the rule, the rule + the plain preload, the rule + T154's timed preload.

    tools/t186_analysis.py --phase llama lm_g0 lm_h0
    tools/t186_analysis.py --phase llama3 lm_i0 lm_j0
    tools/t186_analysis.py --phase qwen lm_k0 lm_l0
    tools/t186_analysis.py --three-models lm_g0 lm_h0 lm_i0 lm_j0 lm_k0 lm_l0

REGISTERED 2026-10-21, before any arm ran (docs/notes/t186_timing_rule_2026-10-21.md).

  Per model and session, three arms (scripts/t186_timing_rule.sh): the rule (z), the rule + T150's preload at arrival for every hit
  (p), the rule + T154's timed preload (v: the preload is started at arrival only if the hit fits the request's predicted wait at
  the drive's realized rate, with the backlog ahead and a deadline re-check); the busy load (stoch_a, B = 4), 1,000 requests, our
  copy in every arm. Per request joined by id, ms.
  (1) "The timing choice never hurts" (per model): CONFIRMS if TTFT(v) - min(TTFT(z), TTFT(p)) <= +300 ms in both sessions;
      REFUTES if > +300 ms in both; INCONCLUSIVE otherwise.
  (2) "One rule, the right timing on each model" (across models): the preload share = the share of the hits the fit weighed that
      got a preload (1 - (refused + late + no rate) / weighed). CONFIRMS if it is below 0.25 on Llama-2 in both sessions AND above
      0.60 on Llama-3 in both; REFUTES if Llama-2's share is at or above Llama-3's in both pairs; INCONCLUSIVE otherwise.
  Reported: every arm's mean and P95; the ladder p - z, v - z, v - p; the preload's hits wholly in CPU memory at admission in p
  and v; the fit's counters (weighed, refused, trimmed, late), the realized rate, the predicted and actual waits, the backlog.
  Expectation, stated before the run: Llama-3 CONFIRMS (1) (v near p, both ahead of z); Qwen2.5 CONFIRMS (1) (all within 0.1 s);
  Llama-2 REFUTES (1) and (2) REFUTES -- T154's fit refused 82 / 95 of 398 / 383 hits weighed and trimmed 167 / 164, yet only 30 / 26 %
  of the preloaded hits were wholly in CPU memory at admission (backlog up to 6-7 GB); it lost to never-load by +888 / +276 ms. Then T186's
  counters say what the fit must weigh, and a changed fit is the next step.
  VALID per arm: T167's checks (>= 900 answers, the fix's banner) and the rule's banner; for p the preload's banner; for v the
  preload's, the levers' and the realized-rate banners.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import effect_gate as EG  # noqa: E402  (_max_counter)
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (arm; paired; verdict)
import analyze_measured_defer_pilot as T81  # noqa: E402  (resident_share)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
STATE = "s8b4"
LETTER = {"llama": "l", "llama3": "t", "qwen": "q"}
KINDS = (("z", "the rule"), ("p", "the rule + preload, every hit"), ("v", "the rule + the timed preload (T154's v3)"))
BAND = T7.BAND
SHARE_LOW, SHARE_HIGH = 0.25, 0.60
BANNERS = {"p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"),
           "v": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH LEVERS ACTIVE", "PREFETCH REALIZED RATE ACTIVE"),
           "z": ("SCHED RULE ACTIVE",)}


def counters(text):
    c = {k: EG._max_counter(text, k) or 0 for k in ("pf_fit_checked", "pf_skip_no_fit", "pf_skip_late", "pf_skip_no_rate", "pf_trimmed", "pf_promoted_keys",
                                                       "pf_real_mbps", "pf_real_samples", "pf_backlog_max_bytes", "pf_pred_n", "pf_pred_ms_sum", "pf_actual_ms_sum")}
    w = c["pf_fit_checked"]
    c["share"] = (1 - (c["pf_skip_no_fit"] + c["pf_skip_late"] + c["pf_skip_no_rate"]) / w) if w else None
    return c


def load_session(prefix, phase, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, LETTER[phase]) for k, _ in KINDS}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        for b in BANNERS[k]:
            if b not in t:
                a["bad"].append(f"{b} missing")
        if k in ("p", "v"):
            a["resident"] = T81.resident_share(t)
        if k == "v":
            a["counters"] = counters(t)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    pz, vz, vp = T7.K.paired(arms["p"], arms["z"]), T7.K.paired(arms["v"], arms["z"]), T7.K.paired(arms["v"], arms["p"])
    if any(x is None for x in (pz, vz, vp)):
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    means = {k: arms[k]["summary"]["ttft_mean"] * 1e3 for k, _ in KINDS}
    p95 = {k: arms[k]["summary"]["ttft_p95"] * 1e3 for k, _ in KINDS}
    d_best = vz if means["z"] <= means["p"] else vp
    return dict(bad=[], arms=arms, means=means, p95=p95, pz=pz, vz=vz, vp=vp, d_best=d_best, share=arms["v"]["counters"]["share"])


def report(prefixes, phase, root=None, out=print):
    out(f"T186 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"\n######## {phase}, the busy load ({STATE})")
    d1, shares = [], []
    for pfx in prefixes:
        s = load_session(pfx, phase, root)
        if s["bad"]:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); d1.append(None); shares.append(None)
            continue
        m, q = s["means"], s["p95"]
        out(f"  {pfx}: mean TTFT the rule {m['z']:,.0f} | + preload {m['p']:,.0f} | + timed preload {m['v']:,.0f} ms; P95 {q['z']:,.0f} | {q['p']:,.0f} | {q['v']:,.0f}")
        out(f"    per request: preload - rule {s['pz'][0]:+,.0f}; timed - rule {s['vz'][0]:+,.0f} [{s['vz'][1]:+,.0f}, {s['vz'][2]:+,.0f}]; "
            f"timed - preload {s['vp'][0]:+,.0f} [{s['vp'][1]:+,.0f}, {s['vp'][2]:+,.0f}] (n {s['vz'][3]})")
        c = s["arms"]["v"]["counters"]; rp, rv = s["arms"]["p"].get("resident"), s["arms"]["v"].get("resident")
        out(f"    the timed preload: weighed {c['pf_fit_checked']}, refused {c['pf_skip_no_fit']}, late {c['pf_skip_late']}, no rate {c['pf_skip_no_rate']}, trimmed {c['pf_trimmed']}; "
            f"share preloaded {c['share'] if c['share'] is None else round(c['share'], 2)}; realized {c['pf_real_mbps']} MB/s over {c['pf_real_samples']}; backlog max "
            f"{c['pf_backlog_max_bytes'] / 1e9:.1f} GB; wait predicted {(c['pf_pred_ms_sum'] / c['pf_pred_n'] / 1000) if c['pf_pred_n'] else 0:.2f} s against actual "
            f"{(c['pf_actual_ms_sum'] / c['pf_pred_n'] / 1000) if c['pf_pred_n'] else 0:.2f} s; wholly in CPU memory at admission: preload "
            f"{rp if rp is None else round(rp, 2)}, timed {rv if rv is None else round(rv, 2)}")
        d1.append(s["d_best"][0]); shares.append(s["share"])
    out(f"VERDICT (1, {phase}) the timing choice never hurts (v - the better of z, p <= +300 in both): {T7.verdict(d1, lambda d: d <= BAND, lambda d: d > BAND)}")
    return d1, shares


def three_models(groups, root=None, out=print):
    """groups: {phase: [prefix, prefix]}. Bar (2) across Llama-2 and Llama-3; Qwen2.5 reported."""
    sh = {}
    for phase, pfx in groups.items():
        sh[phase] = [load_session(p, phase, root).get("share") for p in pfx]
        out(f"  {phase}: the preload share {sh[phase]}")
    l2, l3 = sh.get("llama", []), sh.get("llama3", [])
    if len(l2) < 2 or len(l3) < 2 or any(x is None for x in l2 + l3):
        out("VERDICT (2, three models) one rule, the right timing on each: PENDING"); return "PENDING"
    if all(x < SHARE_LOW for x in l2) and all(x > SHARE_HIGH for x in l3):
        v = "CONFIRMS"
    elif all(a >= b for a, b in zip(l2, l3)):
        v = "REFUTES"
    else:
        v = "INCONCLUSIVE"
    out(f"VERDICT (2, three models) one rule, the right timing on each (Llama-2 < {SHARE_LOW}, Llama-3 > {SHARE_HIGH}, both sessions): {v}")
    return v


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", choices=("llama", "llama3", "qwen"))
    ap.add_argument("--three-models", action="store_true")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    if a.three_models:
        groups = {"llama": a.prefixes[0:2], "llama3": a.prefixes[2:4], "qwen": a.prefixes[4:6]}
        three_models(groups, a.root)
    else:
        if not a.phase:
            ap.error("--phase or --three-models")
        report(a.prefixes, a.phase, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
