#!/usr/bin/env python3
"""T187 -- the timing choice at the FULL promotion rate, whole hits only, on Llama-2 and Llama-3.

    tools/analysis/analyze_timing_choice_full_rate.py --phase llama lm_y0 lm_z0
    tools/analysis/analyze_timing_choice_full_rate.py --phase llama3 lm_p0 lm_q0
    tools/analysis/analyze_timing_choice_full_rate.py --two-models lm_y0 lm_z0 lm_p0 lm_q0

REGISTERED 2026-10-23, before any arm ran (docs/notes/t187_fit_full_2026-10-23.md).

  Per model and session, two arms (scripts/t187_fit_full.sh): T186's better fixed-timing arm on that model (Llama-2: the rule alone,
  z; Llama-3: the rule + the plain preload at arrival, p) and the rule + the timing choice at the full promotion rate, whole hits only
  (f: a hit's preload is started at arrival only if the WHOLE hit fits the request's predicted wait at the rate the promotions
  COMPLETE, allocation and pin included, with the backlog ahead charged at that rate, and skipped at dequeue if it no longer fits
  whole); the busy load (stoch_a, B = 4), 1,000 requests, our copy in every arm. Per request joined by id, ms.
  (1) "The timing choice never hurts" (per model): CONFIRMS if TTFT(f) - TTFT(base) <= +300 ms in both sessions; REFUTES if
      > +300 ms in both; INCONCLUSIVE otherwise (base: z on Llama-2, p on Llama-3, T186's better arm there in both of its sessions).
  (2) "A preload the choice starts is a preload that finishes" (per model): of the preloaded hits, the share wholly in CPU memory at
      admission (pf_admit_cpu_only over the admissions with a preloaded hit). CONFIRMS if >= 0.80 in both sessions; REFUTES if < 0.60
      in both; INCONCLUSIVE otherwise. T186: 0.33 / 0.30 on Llama-2 with the reads' rate, 0.96 / 0.97 on Llama-3.
  Reported, not judged: the preload share (1 - (refused + partial + late + no rate) / weighed) per model -- Llama-2's is expected well
  below Llama-3's, but the claim is (2), not a share; every arm's mean and P95; f - base; the full rate, the counters, the predicted
  and actual waits, the backlog.
  Expectation, stated before the run: Llama-3 (1) CONFIRMS (a 0.22-0.44 GB-per-rank hit at 668 MB/s needs 0.3-0.7 s of a 2.3 s budget:
  nearly every hit fits whole and f lands on p) and (2) CONFIRMS; Llama-2 (1) CONFIRMS and (2) CONFIRMS (a whole 0.87 GB-per-rank hit
  at 165-180 MB/s needs 4.8 s of a 5.9 s budget, so a hit is started only into an empty backlog, and a started hit finishes); f may
  beat z there, since a hit in CPU memory at admission spares the recompute. Fails if Llama-2's resident share stays near a third
  (the full rate is not the bottleneck's rate: the 1.4-1.8 s overhead per promotion, or the pin budget, is the next lever) or if f
  loses to z by more than 300 ms (the started preloads still crowd the drive).
  VALID per arm: T167's checks (>= 900 answers, the fix's banner) and the rule's banner; for p the preload's banner; for f the
  preload's, the levers', the full-rate and the whole-hit banners.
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

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
STATE = "s8b4"
LETTER = {"llama": "l", "llama3": "t"}
BASE = {"llama": "z", "llama3": "p"}                                   # T186's better fixed-timing arm on each model
KINDS = {"llama": (("z", "the rule"), ("f", "the rule + the timing choice at the full rate, whole hits")),
         "llama3": (("p", "the rule + preload, every hit"), ("f", "the rule + the timing choice at the full rate, whole hits"))}
BAND = T7.BAND
RES_OK, RES_NO = 0.80, 0.60
BANNERS = {"z": ("SCHED RULE ACTIVE",),
           "p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"),
           "f": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH LEVERS ACTIVE", "PREFETCH FULL RATE ACTIVE", "PREFETCH WHOLE HIT ACTIVE")}
COUNTERS = ("pf_fit_checked", "pf_skip_no_fit", "pf_skip_partial", "pf_skip_late", "pf_skip_no_rate", "pf_trimmed", "pf_promoted_keys",
            "pf_full_mbps", "pf_full_samples", "pf_backlog_max_bytes", "pf_pred_n", "pf_pred_ms_sum", "pf_actual_ms_sum", "pf_stale")


def counters(text):
    c = {k: EG._max_counter(text, k) or 0 for k in COUNTERS}
    w = c["pf_fit_checked"]
    c["share"] = (1 - (c["pf_skip_no_fit"] + c["pf_skip_partial"] + c["pf_skip_late"] + c["pf_skip_no_rate"]) / w) if w else None
    return c


def load_session(prefix, phase, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, LETTER[phase]) for k, _ in KINDS[phase]}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        for b in BANNERS[k]:
            if b not in t:
                a["bad"].append(f"{b} missing")
        if k in ("p", "f"):
            a["resident"] = T81.resident_share(t)
        if k == "f":
            a["counters"] = counters(t)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    base = BASE[phase]
    d = T7.K.paired(arms["f"], arms[base])
    if d is None:
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    means = {k: arms[k]["summary"]["ttft_mean"] * 1e3 for k, _ in KINDS[phase]}
    p95 = {k: arms[k]["summary"]["ttft_p95"] * 1e3 for k, _ in KINDS[phase]}
    return dict(bad=[], arms=arms, means=means, p95=p95, d=d, base=base, resident=arms["f"].get("resident"), share=arms["f"]["counters"]["share"])


def resident_verdict(rs):
    if len(rs) < 2 or any(r is None for r in rs):
        return "PENDING"
    if all(r >= RES_OK for r in rs):
        return "CONFIRMS"
    if all(r < RES_NO for r in rs):
        return "REFUTES"
    return "INCONCLUSIVE"


def report(prefixes, phase, root=None, out=print):
    out(f"T187 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"\n######## {phase}, the busy load ({STATE}); base = {BASE[phase]} ({dict(KINDS[phase])[BASE[phase]]})")
    d1, res, shares = [], [], []
    for pfx in prefixes:
        s = load_session(pfx, phase, root)
        if s["bad"]:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); d1.append(None); res.append(None); shares.append(None)
            continue
        m, q, b = s["means"], s["p95"], s["base"]
        out(f"  {pfx}: mean TTFT {b} {m[b]:,.0f} | f {m['f']:,.0f} ms; P95 {q[b]:,.0f} | {q['f']:,.0f}")
        out(f"    per request: f - {b} {s['d'][0]:+,.0f} [{s['d'][1]:+,.0f}, {s['d'][2]:+,.0f}] (n {s['d'][3]})")
        c = s["arms"]["f"]["counters"]; rp = s["arms"][b].get("resident") if b == "p" else None; rf = s["resident"]
        out(f"    the timing choice: weighed {c['pf_fit_checked']}, refused {c['pf_skip_no_fit']}, partial {c['pf_skip_partial']}, late {c['pf_skip_late']}, "
            f"no rate {c['pf_skip_no_rate']}, stale {c['pf_stale']}; share preloaded {c['share'] if c['share'] is None else round(c['share'], 2)}; "
            f"full rate {c['pf_full_mbps']} MB/s over {c['pf_full_samples']}; backlog max {c['pf_backlog_max_bytes'] / 1e9:.1f} GB; "
            f"wait predicted {(c['pf_pred_ms_sum'] / c['pf_pred_n'] / 1000) if c['pf_pred_n'] else 0:.2f} s against actual "
            f"{(c['pf_actual_ms_sum'] / c['pf_pred_n'] / 1000) if c['pf_pred_n'] else 0:.2f} s; wholly in CPU memory at admission: "
            f"f {rf if rf is None else round(rf, 2)}" + (f", plain preload {rp if rp is None else round(rp, 2)}" if b == "p" else ""))
        d1.append(s["d"][0]); res.append(rf); shares.append(s["share"])
    out(f"VERDICT (1, {phase}) the timing choice never hurts (f - {BASE[phase]} <= +{BAND:.0f} in both): {T7.verdict(d1, lambda d: d <= BAND, lambda d: d > BAND)}")
    out(f"VERDICT (2, {phase}) a started preload finishes (wholly in CPU memory at admission >= {RES_OK} in both; REFUTES < {RES_NO} in both): {resident_verdict(res)}")
    return d1, res, shares


def two_models(groups, root=None, out=print):
    """groups: {phase: [prefix, prefix]}. Reported, not judged: the preload share per model."""
    for phase, pfx in groups.items():
        sh = [load_session(p, phase, root).get("share") for p in pfx]
        out(f"  {phase}: the preload share {[None if x is None else round(x, 2) for x in sh]}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--phase", choices=("llama", "llama3"))
    ap.add_argument("--two-models", action="store_true")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    if a.two_models:
        two_models({"llama": a.prefixes[0:2], "llama3": a.prefixes[2:4]}, a.root)
    else:
        if not a.phase:
            ap.error("--phase or --two-models")
        report(a.prefixes, a.phase, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
