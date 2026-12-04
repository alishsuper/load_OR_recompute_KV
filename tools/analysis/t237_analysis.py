#!/usr/bin/env python3
"""T237 (H31) -- P2's nine arms on Llama-3.1-8B at up to 32 (the shared host, the 8 GB tier, another job writing to the SSD half the run):
two sessions, the futility check after the first.

    tools/analysis/t237_analysis.py --futility lm_m8            # STOP / CONTINUE / PENDING after the first session
    tools/analysis/t237_analysis.py lm_m8 lm_p8                 # the bars
    tools/analysis/t237_analysis.py --json <path>               # the slide's data

REGISTERED 2026-11-08, before any arm ran (docs/notes/t237_llama31_at32_2026-11-08.md).

  T231's runner at up to 32 (scripts/t237_llama31_at32.sh): Llama-3.1-8B TP=2 on hiloc4800T3L, B = 4, 1,000 requests, our copy, up to 32
  offered (stoch_a_w32), the CPU tier 8 GB per rank (H's pilot choice at 32), the page cache evicted, the other job writing to the SSD
  unpaced on completions 250-499 and 750-999. Arms n never-load, a as shipped, e the offline estimate after Mooncake (Llama-3's constants), z
  decision 1, p + the plain preload, g + decision 2 (window 8), c = g + the CPU-room check, d = g + the drive gate (E, 500 ms), f = g + E2.
  Sessions m8 (forward), p8 (reverse). Per request joined by id, ms.
  (1) the plain preload hurts while the job writes: (p - z) writing > +300 in both CONFIRMS; <= +300 in both REFUTES; else INCONCLUSIVE.
  (2) / (3) / (5) / (6) decision 1 + decision 2 (g / c / d / f) is the best of all: (v - x) < -300 over the run for every x in n, a, e, z, p
      in both CONFIRMS; some x >= -300 in both REFUTES; else INCONCLUSIVE.
  (4) decision 1 beats the three baselines: (z - x) < -300 for x in n, a, e in both.
  FUTILITY: after m8, if no variant (g, c, d, f) beat every other arm by 300 ms in m8, p8 is not run.
  Expectation, stated before the run: (4) CONFIRMS (H on Llama-3-8B at 32: decision 1 2.7 s ahead of never-load, 48 s ahead of the loaders);
  (6) CONFIRMS -- at 32 the run's own stores keep the finished-load wait near E's 0.5 s limit on the quiet drive (H: E over-refused there,
  +1.8 s against decision 1 in the quiet half); E2 judges the last three loads instead of the slow average, so it re-opens on the quiet drive
  while still refusing under the writer; (5) INCONCLUSIVE or REFUTES (E over-refuses as on Llama-3-8B). Fails if E2 re-opens into the
  writer (the writer flips the drive within 3-5 requests), or the longer waits at 32 let the plain preload win outright (H: p best of all).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import effect_gate as EG  # noqa: E402
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import analyze_cpu_tier_room_llama2 as T12  # noqa: E402  (lmcache_waits)
import analyze_shared_ssd_three_models as T16  # noqa: E402  (phase_of, paired_phase)
import analyze_both_decisions_shared_host as T20  # noqa: E402  (decode per phase)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER, MODEL, STATE = "v", "Llama-3.1-8B", "s32b4"
PILOT = ()                               # no pilot: Llama-3.1 shares Llama-3's architecture and constants (L31)
PREFIXES = ("lm_m8", "lm_p8")
KINDS = ("n", "a", "e", "z", "p", "g", "c", "d", "f")   # f = E2 (T233)
BAND = T7.BAND
VARIANTS = "gcdf"                                  # the decision-2 versions (f = E2)
OTHERS = "naezp"                                   # what each must beat
QUIET_GAIN = 600
BANNERS = {"n": (), "a": (), "e": ("SCHED RULE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE"), "z": ("SCHED RULE ACTIVE", "SCHED PROBE ACTIVE"),
           "p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"),
           "g": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8"),
           "c": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8", "PREFETCH CPU ROOM ACTIVE hold_s=30"),
           "d": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8", "PREFETCH DRIVE GATE ACTIVE limit_ms=500"),
           "f": ("SCHED RULE ACTIVE", "PREFETCH OUTCOME GATE ACTIVE", "PREFETCH DRIVE GATE ACTIVE", "PREFETCH DRIVE GATE v2 ACTIVE")}   # E2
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
    if a["tier"] != 8:
        a["bad"].append("the CPU tier is not 8 GB")
    a["waits"], a["cuts"] = T12.lmcache_waits(a["arm"], root)
    a["ctr"] = {c: EG._max_counter(t, c) for c in ("pf_abandon_drive", "pf_skip_inflight", "pf_promote_bytes", "pf_skip_outcome", "pf_cpu_stalls", "pf_skip_cpu_room", "pf_drive_checks", "pf_skip_drive", "pf_drop_drive")}
    return a


def pilot(root=None, out=print):
    """T237: no pilot (Llama-3's constants, as L31); kept for the interface. Returns None; the old docstring said
    banked, else None."""
    out("T237 PILOT: none (Llama-3's constants, as L31)")
    return None


_DEC = __import__("re").compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S* .*?p_us=(\d+) rC_mbps=\d+ rS_mbps=(\d+)")


def offc(tier, root=None):
    """The estimate's constants (registered, T225's rule): p and R_S, medians over the quiet half of the pilot's decision-1 arm; NONE if
    that arm is missing or measured nothing."""
    import statistics as st
    pfx = dict((t, p) for p, t in PILOT).get(tier)
    if not pfx:
        return "NONE"
    path = os.path.join(root or T7.K.REPO, "logs", f"serve_lmcache_{pfx}{LETTER}z_{STATE}.log")
    if not os.path.exists(path):
        return "NONE"
    ps, rs = [], []
    for line in open(path, errors="replace"):
        m = _DEC.search(line)
        if m and T16.phase_of(f"rlkv{int(m.group(1)):06d}") == "quiet":
            ps.append(int(m.group(2)))
            if int(m.group(3)) > 0:
                rs.append(int(m.group(3)))
    if len(ps) < 30 or len(rs) < 10:
        return "NONE"
    return f"RLKV_SCHED_OFFLINE_P_US={st.median(ps):.0f} RLKV_SCHED_OFFLINE_RS_MBPS={st.median(rs):.0f}"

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
        pairs = ([("p", "z")] + [(v, x) for v in VARIANTS for x in OTHERS] + [(w, v) for i, v in enumerate(VARIANTS) for w in VARIANTS[i + 1:]]
                 + [("z", x) for x in ("n", "a", "e") if x in KINDS])          # 11-08: from KINDS / VARIANTS / OTHERS -- arm f had no pairs (the T232 futility crash, 11-08)
        d[ph] = {f"{a}{b}": T16.paired_phase(arms[a], arms[b], ph) for a, b in pairs}
        if any(v is None for v in d[ph].values()):
            return {"bad": [f"fewer than 30 requests joined in the {ph} phase"]}
    dec = {k: T20._decode_ms(arms[k]["arm"], root) for k in KINDS}
    return dict(bad=[], arms=arms, d=d, dec=dec, tier=tiers.pop(), means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in KINDS})


def futile(whole):
    """The futility rule on one session's whole-run pairs {"gn": ms, ...}: True when no decision-2 variant beat every other arm by BAND."""
    return not any(all(whole[v + x] < -BAND for x in OTHERS) for v in VARIANTS)


def futility(prefix="lm_m8", root=None, out=None):
    """STOP / CONTINUE / PENDING for the registered futility check after the first full session."""
    s = load_session(prefix, root)
    if s["bad"]:
        if out:
            out(f"  {prefix}: PENDING -- {'; '.join(s['bad'])}")
        return "PENDING"
    whole = {k: v[0] for k, v in s["d"]["whole"].items()}
    if out:
        for v in VARIANTS:
            out(f"  {prefix}: {v} - x over the run: " + ", ".join(f"{x} {whole[v + x]:+,.0f}" for x in OTHERS)
                + f" -> {'beats every other arm' if all(whole[v + x] < -BAND for x in OTHERS) else 'does not'}")
    return "STOP" if futile(whole) else "CONTINUE"


def pooled(bs, band=BAND):
    """11-09 (registered before any H31 arm ran): the sessions read together. bs = per session the list of (v - x) over the run, ms, for x
    in OTHERS (None for a session not banked). CONFIRMS when v is the fastest arm in every session and its mean margin over the sessions is
    under -band against every x; REFUTES otherwise; PENDING until two sessions are banked."""
    if len(bs) < 2 or any(b is None for b in bs):
        return "PENDING"
    fastest = all(all(x < 0 for x in b) for b in bs)
    means = [sum(b[i] for b in bs) / len(bs) for i in range(len(bs[0]))]
    return "CONFIRMS" if fastest and all(m < -band for m in means) else "REFUTES"


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T237 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"\n######## {MODEL}, up to 32 offered, the 8 GB tier, the writer on for requests 250-499 and 750-999 (Llama-3.1-8B, TP=2)")
    b1, b2, b3, b4, b5, b6 = [], [], [], [], [], []
    for pfx in prefixes:
        s = load_session(pfx, root)
        if s["bad"]:
            out(f"  {pfx}: PENDING -- {'; '.join(s['bad'])}")
            for b in (b1, b2, b3, b4, b5, b6):
                b.append(None)
            continue
        m, a, d, dec = s["means"], s["arms"], s["d"], s["dec"]
        out(f"  {pfx} (tier {s['tier']} GB): mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in KINDS) + " ms")
        out("    store-path waits: " + ", ".join(f"{k} {a[k]['waits']}" for k in KINDS) + "; decode ms/token writing / quiet: "
            + ", ".join(f"{k} {dec[k]['writing']:.0f}/{dec[k]['quiet']:.0f}" for k in KINDS if dec[k]))
        out("    promoted GB: " + ", ".join(f"{k} {(a[k]['ctr']['pf_promote_bytes'] or 0) / 1e9:.0f}" for k in ("p", "g", "c", "d"))
            + f"; the gate refused g {a['g']['ctr']['pf_skip_outcome']}, c {a['c']['ctr']['pf_skip_outcome']}; the room check (c): waits counted "
            f"{a['c']['ctr']['pf_cpu_stalls']}, refused {a['c']['ctr']['pf_skip_cpu_room']}; the drive gate (d): looks {a['d']['ctr']['pf_drive_checks']}, "
            f"refused {a['d']['ctr']['pf_skip_drive']}, dropped {a['d']['ctr']['pf_drop_drive']}; E2 (f): looks {a['f']['ctr']['pf_drive_checks']}, "
            f"refused {a['f']['ctr']['pf_skip_drive']}, abandoned {a['f']['ctr']['pf_abandon_drive']}, in-flight refusals {a['f']['ctr']['pf_skip_inflight']}")
        for ph in ("quiet", "writing", "whole"):
            out(f"    {ph:8s}: " + "; ".join(f"{k[0]} - {k[1]} {v[0]:+,.0f}" for k, v in d[ph].items()))
        b1.append(d["writing"]["pz"][0]); b2.append([d["whole"]["g" + x][0] for x in "naezp"])
        b3.append([d["whole"]["c" + x][0] for x in "naezp"]); b4.append([d["whole"]["z" + x][0] for x in "nae"])
        b5.append([d["whole"]["d" + x][0] for x in "naezp"]); b6.append([d["whole"]["f" + x][0] for x in "naezp"])
    best = (lambda v: all(x < -BAND for x in v), lambda v: any(x >= -BAND for x in v))
    v = dict(preload_hurts_writing=T7.verdict(b1, lambda h: h > BAND, lambda h: h <= BAND),
             gated_best=T7.verdict(b2, *best), room_best=T7.verdict(b3, *best), d1_beats_baselines=T7.verdict(b4, *best),
             drive_best=T7.verdict(b5, *best), e2_best=T7.verdict(b6, *best),
             pooled_gated=pooled(b2), pooled_room=pooled(b3), pooled_drive=pooled(b5), pooled_e2=pooled(b6))
    out(f"VERDICT (1) the plain preload hurts while the job writes (p - z > +{BAND:.0f}, both): {v['preload_hurts_writing']}")
    out(f"VERDICT (2) decision 1 + decision 2 best of all (g - x < -{BAND:.0f} for n, a, e, z, p, both): {v['gated_best']}")
    out(f"VERDICT (3) the same with the room check (c - x < -{BAND:.0f}, both): {v['room_best']}")
    out(f"VERDICT (4) decision 1 beats the three baselines (z - x < -{BAND:.0f} for n, a, e, both): {v['d1_beats_baselines']}")
    out(f"VERDICT (5) decision 1 + decision 2 with the drive gate best of all (d - x < -{BAND:.0f} for n, a, e, z, p, both): {v['drive_best']}")
    out(f"VERDICT (6) decision 1 + decision 2 with E2 best of all (f - x < -{BAND:.0f} for {', '.join(OTHERS)}, both): {v['e2_best']}")
    out(f"POOLED (registered 11-09: the fastest arm in every session and the mean margin over the sessions < -{BAND:.0f} against every other arm): "
        f"the gate {v['pooled_gated']}, the room check {v['pooled_room']}, the drive gate {v['pooled_drive']}, E2 {v['pooled_e2']}")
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
    ap.add_argument("--pilot", action="store_true", help="the pilot's state: the last line printed is 4 or NONE")
    ap.add_argument("--offc", type=int, metavar="TIER", help="the estimate's constants from the pilot's decision-1 arm (prints one line: RLKV_SCHED_OFFLINE_P_US=... RLKV_SCHED_OFFLINE_RS_MBPS=..., or NONE)")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--json", default=None, help="write the slide's data (decision_2_H) here instead of printing the report")
    ap.add_argument("--futility", action="store_true", help="the registered check after x3: the last line printed is STOP, CONTINUE or PENDING")
    a = ap.parse_args(argv)
    if a.futility:
        lines = []
        v = futility((tuple(a.prefixes) or ("lm_m8",))[0], a.root, out=lines.append)
        if a.verbose:
            print("T237 FUTILITY CHECK (registered before any arm)"); print("\n".join(lines))
        print(v)
        return 0
    if a.json:
        dump(a.json, tuple(a.prefixes) or PREFIXES, a.root); print("wrote", a.json); return 0
    if a.offc is not None:
        print(offc(a.offc, a.root)); return 0
    if a.pilot:
        lines = []
        tier = pilot(a.root, out=lines.append)
        if a.verbose:
            print(f"T237 PILOT: {REGISTRATION.splitlines()[0]}")
            print("\n".join(lines))
        print(tier if tier else "NONE")
        return 0
    report(tuple(a.prefixes) or PREFIXES, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
