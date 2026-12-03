#!/usr/bin/env python3
"""T225 -- Q: H on Qwen2.5 with long hits (hiloc4800Q16: 8,000-token documents, hits of 7,000-16,000 tokens) on the shared host: a
pilot picks the tier, the estimate's constants are fitted on the pilot, then the eight arms run twice at that tier.

    tools/t225_analysis.py --pilot [--verbose]        # the gate: prints 4, 8 or NONE on its last line
    tools/t225_analysis.py --offc <tier>               # the estimate's constants from the pilot's decision-1 arm at that tier
    tools/t225_analysis.py --futility lm_x4            # STOP / CONTINUE / PENDING after the first full session
    tools/t225_analysis.py lm_x4 lm_y4                 # the full run's bars

REGISTERED 2026-11-04, before any arm ran (docs/notes/t225_qwen_long_2026-11-04.md).

  H's design (T222, with E's arm d and the futility check) on Qwen2.5-7B TP=1 (scripts/t225_qwen_long.sh): hiloc4800Q16 (the same
  request sequence as every retrieval run; each document cut at 8,000 Qwen tokens; mean prompt 14,621, max 16,050), the context 16,384,
  B = 4, 1,000 requests, our copy, up to 16 offered (stoch_a_w16), the page cache evicted, the other job writing to the SSD unpaced on
  completions 250-499 and 750-999, the CPU tier RLKV_T225_CPU_GB. Per request joined by id, ms; phases by request index.
  THE PILOT: z and p at 4 GB (session k5, forward) and at 8 GB (m5, reverse); a tier PASSES if (p - z) writing > +300 ms AND (p - z)
      quiet < -600 ms; both pass: the larger quiet gain wins; neither: the full run is not started and the user decides.
  THE ESTIMATE'S CONSTANTS: p (us/token) and R_S (MB/s), the medians of the pilot's decision-1 arm at the chosen tier over its quiet
      half (R_S over decisions that measured one) -- the most favourable fit an offline estimate could have; the other terms as T215.
  THE FULL RUN, sessions x4 (forward) and y4 (reverse): n never-load, a as shipped, e the estimate, z decision 1, p + the plain preload,
      g + decision 2 (window 8), c = g + the CPU-room check, d = g + the drive gate (T224, 500 ms).
  (1) the plain preload hurts while the job writes: (p - z) writing > +300 in both CONFIRMS; <= +300 in both REFUTES.
  (2) / (3) / (5) decision 1 + decision 2 (g / c / d) is the best of all: (v - x) < -300 over the run for every x in n, a, e, z, p in
      both CONFIRMS; some x >= -300 in both REFUTES; else INCONCLUSIVE.
  (4) decision 1 beats the three baselines: (z - x) < -300 for x in n, a, e in both.
  FUTILITY: after x4, if no variant (g, c, d) beat every other arm by 300 ms in x4, y4 is not run.
  Expectation, stated before the run: the long hits put Qwen2.5 in Llama-3's regime -- a read of about 0.3 s a hit to hide, so the
  preload gains on the quiet drive (the pilot's second condition) and, pinned in a small tier under the writer, hurts (the first);
  (5) the likeliest goal-1 bar. Fails if the pilot gate closes: no tier where Qwen2.5's preload both hurts under the writer and gains
  over 0.6 s on the quiet drive even with 16,000-token hits.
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
LETTER, MODEL, STATE = "q", "Qwen2.5-7B", "s16b4"
PILOT = (("lm_k5", 4), ("lm_m5", 8))
PREFIXES = ("lm_x4", "lm_y4")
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


_DEC = __import__("re").compile(r"RLKV-DEC req=cmpl-rlkv(\d+)-\S* .*?p_us=(\d+) rC_mbps=\d+ rS_mbps=(\d+)")


def offc(tier, root=None):
    """The estimate's constants (registered): p and R_S, medians over the quiet half of the pilot's decision-1 arm at this tier; NONE if
    that arm is missing or measured nothing."""
    import os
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


def futile(whole):
    """The futility rule on one session's whole-run pairs {"gn": ms, ...}: True when no decision-2 variant beat every other arm by BAND."""
    return not any(all(whole[v + x] < -BAND for x in "naezp") for v in "gcd")


def futility(prefix="lm_x4", root=None, out=None):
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
    out(f"\n######## {MODEL}, hiloc4800Q16 (long hits), up to 16 offered, the writer on for requests 250-499 and 750-999")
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


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    ap.add_argument("--pilot", action="store_true", help="the registered gate: the last line printed is 4, 8 or NONE")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--offc", type=int, metavar="TIER", help="the estimate's constants from the pilot's decision-1 arm at this tier; the last line printed")
    ap.add_argument("--futility", action="store_true", help="the registered check after x3: the last line printed is STOP, CONTINUE or PENDING")
    a = ap.parse_args(argv)
    if a.offc:
        print(offc(a.offc, a.root))
        return 0
    if a.futility:
        lines = []
        v = futility((tuple(a.prefixes) or ("lm_x4",))[0], a.root, out=lines.append)
        if a.verbose:
            print("T222 FUTILITY CHECK (registered before any arm)"); print("\n".join(lines))
        print(v)
        return 0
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
