#!/usr/bin/env python3
"""T222 -- H: P at up to 32 on the shared host (Llama-3, another job writing to the SSD for half the run, a small CPU tier): a pilot picks
the tier, then the seven arms run twice at it.

    tools/t222_analysis.py --pilot [--verbose]        # the gate: prints 4, 8 or NONE on its last line
    tools/t222_analysis.py lm_x3 lm_y3                # the full run's bars

REGISTERED 2026-11-04, before any arm ran (docs/notes/t222_shared_up32_2026-11-04.md).

  T221's runner at up to 32 (scripts/t222_shared_up32.sh): Llama-3-8B TP=2 on hiloc4800T3L, B = 4, 1,000 requests, our copy, up to 32
  offered (stoch_a_w32), the page cache evicted, the other job writing to the SSD unpaced on completions 250-499 and 750-999, the CPU
  tier RLKV_T222_CPU_GB per rank. Per request joined by id, ms; phases by request index.
  THE PILOT: z (decision 1) and p (+ the plain preload) at 4 GB (session k7, forward) and at 8 GB (m7, reverse). A tier PASSES if
      (p - z) over the writing phases > +300 ms (the preload hurts while the job writes) AND (p - z) over the quiet phases < -600 ms (it
      gains enough on the quiet drive that decision 2 can lead decision 1 by more than the 300 ms band over the run). If both pass, the
      larger quiet gain wins; if neither, the full run is not started and the user decides.
  THE FULL RUN at the chosen tier, sessions x3 (forward) and y3 (reverse), arms n never-load, a as shipped, e the offline estimate after
  Mooncake, z decision 1, p + the plain preload, g + decision 2 (the gated timing choice, window 8), c = g + the CPU-room check.
  (1) "The plain preload hurts while the job writes": CONFIRMS if (p - z) writing > +300 in both; REFUTES if <= +300 in both; else
      INCONCLUSIVE.
  (2) "Decision 1 + decision 2 is the best of all": CONFIRMS if (g - x) < -300 over the run for every x in n, a, e, z, p in both;
      REFUTES if in both some x has (g - x) >= -300; else INCONCLUSIVE.
  (3) The same for c (decision 2 with the room check) against n, a, e, z, p.
  (4) "Decision 1 beats the three baselines": CONFIRMS if (z - x) < -300 over the run for x in n, a, e in both; REFUTES if some x >= -300
      in both; else INCONCLUSIVE.
  Reported beside: every pair per phase; store-path waits, decode ms/token per phase, bytes promoted, the gate's and the room check's
  counters per arm.
  FUTILITY CHECK (2026-11-04 ~23:45, before any T222 arm; the user: "yes, add the futility check"): after x3, if NO decision-2 variant
  (g, c, d) has (v - x) < -300 ms over the run for every x in n, a, e, z, p in x3, y3 is not run -- every goal-1 bar needs both
  sessions, so none could CONFIRM; bars (1) and (4) then read on x3 alone (INCONCLUSIVE at best). An x3 that did not bank whole
  (PENDING) does not stop the chain.
  ADDENDUM 2026-11-04 ~23:50, still before any T222 arm ran (the user: "yes, build E now for H"): an eighth arm in x3 / y3, d = g + T224's
  drive gate (RLKV_PREFETCH_DRIVE_MS=500: no preload while decision 1's measured drive wait exceeds 500 ms; a queued preload dropped at
  dequeue for the same reason). The pilot is unchanged.
  (5) "Decision 1 + decision 2 with the drive gate is the best of all": CONFIRMS if (d - x) < -300 ms over the run for every x in n, a, e,
      z, p in both sessions; REFUTES if in both some x has (d - x) >= -300; else INCONCLUSIVE. Beside: d against g and c, and d - z per
      phase. Expectation: (5) the likeliest of (2) / (3) / (5) to CONFIRMS -- in P the drive wait rose past 1,000 ms within 3-5 requests of
      the writer starting, so d stops preloading where g kept going.
  Expectation, stated before the run: the pilot passes at 4 GB on the writing condition (as P at 16: +3.05 s) and its quiet gain is the
  open question (extrapolated about 0.5-1 s); 8 GB doubles the preload's room, so a larger quiet gain, with the writing condition
  uncertain. (1) CONFIRMS at the chosen tier; (2) / (3) INCONCLUSIVE or CONFIRMS, depending on whether the gate stops preloading as
  the writer starts (T221 answers that first); (4) CONFIRMS (B: Llama-3 at 8 by 0.86 / 7.8 / 7.7 s). Fails if the pilot gate closes:
  no tier where the preload both hurts under the writer and gains over 0.6 s on the quiet drive at up to 32.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import effect_gate as EG  # noqa: E402
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import analyze_cpu_tier_room_llama2 as T12  # noqa: E402  (lmcache_waits)
import analyze_shared_ssd_three_models as T16  # noqa: E402  (phase_of, paired_phase)
import analyze_both_decisions_shared_host as T20  # noqa: E402  (decode per phase)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER, MODEL, STATE = "t", "Llama-3-8B", "s32b4"
PILOT = (("lm_k7", 4), ("lm_m7", 8))
PREFIXES = ("lm_x3", "lm_y3")
KINDS = ("n", "a", "e", "z", "p", "g", "c", "d")
BAND = T7.BAND
QUIET_GAIN = 600
BANNERS = {"n": (), "a": (), "e": ("SCHED RULE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE"), "z": ("SCHED RULE ACTIVE", "SCHED PROBE ACTIVE"),
           "p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"),
           "g": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8"),
           "c": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8", "PREFETCH CPU ROOM ACTIVE hold_s=30"),
           "d": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8", "PREFETCH DRIVE GATE ACTIVE limit_ms=500")}


def _arm(prefix, k, tier, root=None):
    a = T7.arm(prefix, k, STATE, root, LETTER)
    if a["summary"] is None:
        return a
    t = T7.K._text(a["arm"], root)
    a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
    if k in ("n", "a") and "SCHED RULE ACTIVE" in t:
        a["bad"].append("a fixed-policy arm ran the rule")
    if tier is not None and f"'max_local_cpu_size': {tier}.0" not in t:
        a["bad"].append(f"the CPU tier is not {tier} GB")
    a["tier"] = next((g for g in (4, 8) if f"'max_local_cpu_size': {g}.0" in t), None)
    a["waits"], a["cuts"] = T12.lmcache_waits(a["arm"], root)
    a["ctr"] = {c: EG._max_counter(t, c) for c in ("pf_promote_bytes", "pf_skip_outcome", "pf_cpu_stalls", "pf_skip_cpu_room", "pf_drive_checks", "pf_skip_drive", "pf_drop_drive")}
    return a


def pilot(root=None, out=print):
    """The registered gate. Returns 4, 8 or None."""
    passing = []
    for pfx, tier in PILOT:
        z, p = _arm(pfx, "z", tier, root), _arm(pfx, "p", tier, root)
        bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in (z, p) if x["bad"]]
        if bad:
            out(f"  pilot {pfx} ({tier} GB): PENDING -- {'; '.join(bad)}"); continue
        w, q = T16.paired_phase(p, z, "writing"), T16.paired_phase(p, z, "quiet")
        if w is None or q is None:
            out(f"  pilot {pfx} ({tier} GB): PENDING -- fewer than 30 requests joined in a phase"); continue
        ok = w[0] > BAND and q[0] < -QUIET_GAIN
        out(f"  pilot {pfx} ({tier} GB): z {z['summary']['ttft_mean']:.2f} s, p {p['summary']['ttft_mean']:.2f} s; p - z writing {w[0]:+,.0f} "
            f"[{w[1]:+,.0f}, {w[2]:+,.0f}] (> +{BAND:.0f}), quiet {q[0]:+,.0f} [{q[1]:+,.0f}, {q[2]:+,.0f}] (< -{QUIET_GAIN}); store waits p {p['waits']} "
            f"-> {'PASSES' if ok else 'fails'}")
        if ok:
            passing.append((q[0], tier))
    return min(passing)[1] if passing else None


def load_session(prefix, root=None):
    arms = {k: _arm(prefix, k, None, root) for k in KINDS}
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    tiers = {x.get("tier") for x in arms.values() if x["summary"] is not None}
    if len(tiers) > 1:
        bad.append(f"the arms ran different tiers: {sorted(t for t in tiers if t)}")
    if bad:
        return {"bad": bad}
    d = {}
    for ph in ("quiet", "writing", "whole"):
        d[ph] = {f"{a}{b}": T16.paired_phase(arms[a], arms[b], ph) for a, b in (("p", "z"), ("g", "n"), ("g", "a"), ("g", "e"), ("g", "z"), ("g", "p"),
                                                                                  ("c", "n"), ("c", "a"), ("c", "e"), ("c", "z"), ("c", "p"), ("c", "g"),
                                                                                  ("d", "n"), ("d", "a"), ("d", "e"), ("d", "z"), ("d", "p"), ("d", "g"), ("d", "c"),
                                                                                  ("z", "n"), ("z", "a"), ("z", "e"))}
        if any(v is None for v in d[ph].values()):
            return {"bad": [f"fewer than 30 requests joined in the {ph} phase"]}
    dec = {k: T20._decode_ms(arms[k]["arm"], root) for k in KINDS}
    return dict(bad=[], arms=arms, d=d, dec=dec, tier=tiers.pop(), means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in KINDS})


def futile(whole):
    """The futility rule on one session's whole-run pairs {"gn": ms, ...}: True when no decision-2 variant beat every other arm by BAND."""
    return not any(all(whole[v + x] < -BAND for x in "naezp") for v in "gcd")


def futility(prefix="lm_x3", root=None, out=None):
    """STOP / CONTINUE / PENDING for the registered futility check after the first full session."""
    s = load_session(prefix, root)
    if s["bad"]:
        if out:
            out(f"  {prefix}: PENDING -- {'; '.join(s['bad'])}")
        return "PENDING"
    whole = {k: v[0] for k, v in s["d"]["whole"].items()}
    if out:
        for v in "gcd":
            out(f"  {prefix}: {v} - x over the run: " + ", ".join(f"{x} {whole[v + x]:+,.0f}" for x in "naezp")
                + f" -> {'beats every other arm' if all(whole[v + x] < -BAND for x in 'naezp') else 'does not'}")
    return "STOP" if futile(whole) else "CONTINUE"


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T222 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"\n######## {MODEL}, up to 32 offered, the writer on for requests 250-499 and 750-999")
    b1, b2, b3, b4, b5 = [], [], [], [], []
    for pfx in prefixes:
        s = load_session(pfx, root)
        if s["bad"]:
            out(f"  {pfx}: PENDING -- {'; '.join(s['bad'])}")
            for b in (b1, b2, b3, b4, b5):
                b.append(None)
            continue
        m, a, d, dec = s["means"], s["arms"], s["d"], s["dec"]
        out(f"  {pfx} (tier {s['tier']} GB): mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in KINDS) + " ms")
        out("    store-path waits: " + ", ".join(f"{k} {a[k]['waits']}" for k in KINDS) + "; decode ms/token writing / quiet: "
            + ", ".join(f"{k} {dec[k]['writing']:.0f}/{dec[k]['quiet']:.0f}" for k in KINDS if dec[k]))
        out("    promoted GB: " + ", ".join(f"{k} {(a[k]['ctr']['pf_promote_bytes'] or 0) / 1e9:.0f}" for k in ("p", "g", "c", "d"))
            + f"; the gate refused g {a['g']['ctr']['pf_skip_outcome']}, c {a['c']['ctr']['pf_skip_outcome']}; the room check (c): waits counted "
            f"{a['c']['ctr']['pf_cpu_stalls']}, refused {a['c']['ctr']['pf_skip_cpu_room']}; the drive gate (d): looks {a['d']['ctr']['pf_drive_checks']}, "
            f"refused {a['d']['ctr']['pf_skip_drive']}, dropped {a['d']['ctr']['pf_drop_drive']}")
        for ph in ("quiet", "writing", "whole"):
            out(f"    {ph:8s}: " + "; ".join(f"{k[0]} - {k[1]} {v[0]:+,.0f}" for k, v in d[ph].items()))
        b1.append(d["writing"]["pz"][0]); b2.append([d["whole"]["g" + x][0] for x in "naezp"])
        b3.append([d["whole"]["c" + x][0] for x in "naezp"]); b4.append([d["whole"]["z" + x][0] for x in "nae"])
        b5.append([d["whole"]["d" + x][0] for x in "naezp"])
    best = (lambda v: all(x < -BAND for x in v), lambda v: any(x >= -BAND for x in v))
    v = dict(preload_hurts_writing=T7.verdict(b1, lambda h: h > BAND, lambda h: h <= BAND),
             gated_best=T7.verdict(b2, *best), room_best=T7.verdict(b3, *best), d1_beats_baselines=T7.verdict(b4, *best),
             drive_best=T7.verdict(b5, *best))
    out(f"VERDICT (1) the plain preload hurts while the job writes (p - z > +{BAND:.0f}, both): {v['preload_hurts_writing']}")
    out(f"VERDICT (2) decision 1 + decision 2 best of all (g - x < -{BAND:.0f} for n, a, e, z, p, both): {v['gated_best']}")
    out(f"VERDICT (3) the same with the room check (c - x < -{BAND:.0f}, both): {v['room_best']}")
    out(f"VERDICT (4) decision 1 beats the three baselines (z - x < -{BAND:.0f} for n, a, e, both): {v['d1_beats_baselines']}")
    out(f"VERDICT (5) decision 1 + decision 2 with the drive gate best of all (d - x < -{BAND:.0f} for n, a, e, z, p, both): {v['drive_best']}")
    return v


def _phase_mean_s(a, phase):
    v = [x for r, x in a["feed"].items() if phase == "whole" or T16.phase_of(r) == phase]
    return sum(v) / len(v) if v else None


def cells(prefixes=PREFIXES, root=None):
    """The slide's data (decision_2_H, 11-05): per session, every arm's mean TTFT over the run and per phase (s), store-path waits,
    decode ms/token per phase, bytes promoted, the gate's / room check's / drive gate's counters, the paired differences (ms); the
    verdicts as report() reads them; the pilot's gate lines."""
    verdicts = report(prefixes, root, out=lambda *_: None)
    runs = []
    for pfx in prefixes:
        s = load_session(pfx, root)
        if s["bad"]:
            runs.append(None); continue
        a = s["arms"]
        runs.append(dict(prefix=pfx, tier=s["tier"],
                         ttft_s={k: {ph: _phase_mean_s(a[k], ph) for ph in ("whole", "writing", "quiet")} for k in KINDS},
                         store_waits={k: a[k]["waits"] for k in KINDS}, decode_ms={k: s["dec"][k] for k in KINDS},
                         ctr={k: a[k]["ctr"] for k in KINDS},
                         d={ph: {key: list(v[:3]) for key, v in x.items()} for ph, x in s["d"].items()}))
    pilot_lines = []
    tier = pilot(root, out=pilot_lines.append)
    return dict(runs=runs, n_runs=sum(r is not None for r in runs), verdicts=verdicts, pilot=dict(tier=tier, lines=pilot_lines),
                partial={pfx: {k: _phase_mean_s(T7.arm(pfx, k, STATE, root, LETTER), "whole") for k in KINDS if T7.arm(pfx, k, STATE, root, LETTER)["summary"]}
                         for pfx in prefixes})


def dump(path, prefixes=PREFIXES, root=None):
    import json
    with open(path, "w") as fh:
        json.dump(cells(prefixes, root), fh, indent=1)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    ap.add_argument("--pilot", action="store_true", help="the registered gate: the last line printed is 4, 8 or NONE")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--json", default=None, help="write the slide's data (decision_2_H) here instead of printing the report")
    ap.add_argument("--futility", action="store_true", help="the registered check after x3: the last line printed is STOP, CONTINUE or PENDING")
    a = ap.parse_args(argv)
    if a.futility:
        lines = []
        v = futility((tuple(a.prefixes) or ("lm_x3",))[0], a.root, out=lines.append)
        if a.verbose:
            print("T222 FUTILITY CHECK (registered before any arm)"); print("\n".join(lines))
        print(v)
        return 0
    if a.json:
        dump(a.json, tuple(a.prefixes) or PREFIXES, a.root); print("wrote", a.json); return 0
    if a.pilot:
        lines = []
        tier = pilot(a.root, out=lines.append)
        if a.verbose:
            print(f"T222 PILOT REGISTRATION: {REGISTRATION.splitlines()[0]}")
            print("\n".join(lines))
        print(tier if tier else "NONE")
        return 0
    report(tuple(a.prefixes) or PREFIXES, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
