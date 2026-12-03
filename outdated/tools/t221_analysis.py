#!/usr/bin/env python3
"""T221 -- P': P's second run (T220's registered session t8) with a seventh arm, decision 2 + the CPU-room check, on the shared host:
Llama-3 at up to 16, the CPU tier 4 GB per rank, another job writing to the SSD for half the run.

    tools/t221_analysis.py lm_t8

REGISTERED 2026-11-04, before any arm ran (docs/notes/t221_shared_room_2026-11-04.md).

  T220's runner verbatim plus one arm (scripts/t221_shared_room.sh): Llama-3-8B TP=2 on hiloc4800T3L, B = 4, 1,000 requests, our copy,
  up to 16 offered (stoch_a_w16), the CPU tier 4 GB per rank, the page cache evicted, the other job writing to the SSD unpaced on
  completions 250-499 and 750-999. Arms: T220's six (n never-load, a as shipped, e the offline estimate after Mooncake, z the rule alone,
  p + the plain preload, g + the gated timing choice, window 8) and c = g + T212's CPU-room check (RLKV_PREFETCH_CPU_ROOM=1, hold 30 s).
  One session, t8 (reverse), which is also T220's second run (T220's bars read over s8 + t8). Per request joined by id, ms.
  (1) "With the room check, decision 2 no longer loses while the job writes": (c - z) over the writing phases. CONFIRMS if < +300 ms;
      REFUTES if >= +1,000 ms (most of T220's +1,521 for g remains); else INCONCLUSIVE.
  (2) "Decision 1 + decision 2 (with the room check) ranks first of all seven over the run": CONFIRMS if (c - x) < -300 ms for x in
      n, a, e, p and (c - x) < 0 for x in z, g; REFUTES if (c - z) >= +300 ms; else INCONCLUSIVE. The margin over decision 1 is read
      by its sign: in T220's pilot the preload gained 0.30 s on decision 1 in the quiet half, so even a gate that never loses while the
      job writes leads decision 1 by about 0.15 s over the run -- inside the 300 ms band one run resolves. Said so on any slide.
  Reported beside: every pair per phase; the room check's counters (store waits counted, preloads refused for one); LMCache's
  store-path waits per arm; decode ms/token per phase; bytes promoted; the gate's counters.
  Expectation, stated before the run: (1) INCONCLUSIVE or CONFIRMS -- on Llama-3 the gated arm's store waits were few (157) and the loss
  sat at the start of each writer phase, which a 30 s hold after the first wait should cut; (2) INCONCLUSIVE (the reachable margin over
  decision 1 is under the band). Fails if (1) REFUTES: the room check does not stop decision 2's loss under the writer -- the bytes
  promoted, not the store waits, carry it, as on Llama-2 (T212).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import effect_gate as EG  # noqa: E402
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import analyze_cpu_tier_room_llama2 as T12  # noqa: E402  (lmcache_waits)
import analyze_shared_ssd_three_models as T16  # noqa: E402  (phase_of, paired_phase)
import analyze_both_decisions_shared_host as T20  # noqa: E402  (the six arms, their checks, decode per phase)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER, MODEL, STATE = "t", "Llama-3-8B", "s16b4"
PREFIXES = ("lm_t8",)
KINDS = T20.KINDS + ("c",)
NAME = dict(T20.NAME, c="decision 1 + decision 2 + room check")
BAND = T7.BAND
C_BANNERS = ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8", "PREFETCH CPU ROOM ACTIVE hold_s=30")


def load_session(prefix, root=None):
    s = T20.load_session(prefix, LETTER, root)
    c = T7.arm(prefix, "c", STATE, root, LETTER)
    if c["summary"] is not None:
        t = T7.K._text(c["arm"], root)
        c["bad"] += [f"{b} missing" for b in C_BANNERS if b not in t]
        if f"'max_local_cpu_size': {T20.TIER_GB}.0" not in t:
            c["bad"].append(f"the CPU tier is not {T20.TIER_GB} GB")
        c["waits"], c["cuts"] = T12.lmcache_waits(c["arm"], root)
        c["room"] = {k: EG._max_counter(t, k) for k in ("pf_cpu_stalls", "pf_skip_cpu_room", "pf_skip_outcome", "pf_promote_bytes")}
    bad = list(s["bad"]) + ([f"{c['arm']}: {'; '.join(c['bad'])}"] if c["bad"] else [])
    if bad:
        return {"bad": bad}
    arms = dict(s["arms"], c=c)
    d = {}
    for ph in ("quiet", "writing", "whole"):
        d[ph] = {x: T16.paired_phase(c, arms[x], ph) for x in T20.KINDS}
        if any(v is None for v in d[ph].values()):
            return {"bad": [f"fewer than 30 requests joined in the {ph} phase"]}
    dec = {k: T20._decode_ms(arms[k]["arm"], root) for k in KINDS}
    return dict(bad=[], arms=arms, d=d, dec=dec, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in KINDS})


def bar1(cz_writing):
    return "CONFIRMS" if cz_writing < BAND else ("REFUTES" if cz_writing >= 1000 else "INCONCLUSIVE")


def bar2(whole):
    if all(whole[x] < -BAND for x in ("n", "a", "e", "p")) and all(whole[x] < 0 for x in ("z", "g")):
        return "CONFIRMS"
    return "REFUTES" if whole["z"] >= BAND else "INCONCLUSIVE"


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T221 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"\n######## {MODEL}, up to 16 offered, CPU tier {T20.TIER_GB} GB, the writer on for requests 250-499 and 750-999")
    verdicts = {}
    for pfx in prefixes:
        s = load_session(pfx, root)
        if s["bad"]:
            out(f"  {pfx}: PENDING -- {'; '.join(s['bad'])}")
            verdicts[pfx] = {"room_stops_the_writer_loss": "PENDING", "ranks_first_of_seven": "PENDING"}
            continue
        m, a, d, dec = s["means"], s["arms"], s["d"], s["dec"]
        out(f"  {pfx}: mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in KINDS) + " ms")
        out("    store-path waits: " + ", ".join(f"{k} {a[k]['waits']}" for k in KINDS)
            + "; decode ms/token writing / quiet: " + ", ".join(f"{k} {dec[k]['writing']:.0f}/{dec[k]['quiet']:.0f}" for k in KINDS if dec[k]))
        r = a["c"]["room"]
        out(f"    the room check (c): store waits counted {r['pf_cpu_stalls']}, preloads refused for one {r['pf_skip_cpu_room']}, refused by the gate "
            f"{r['pf_skip_outcome']}, promoted {(r['pf_promote_bytes'] or 0) / 1e9:.0f} GB")
        for ph in ("quiet", "writing", "whole"):
            out(f"    {ph:8s}: " + "; ".join(f"c - {x} {v[0]:+,.0f} [{v[1]:+,.0f}, {v[2]:+,.0f}]" for x, v in d[ph].items()))
        whole = {x: d["whole"][x][0] for x in T20.KINDS}
        v1, v2 = bar1(d["writing"]["z"][0]), bar2(whole)
        out(f"VERDICT (1) with the room check decision 2 no longer loses while the job writes (c - z writing {d['writing']['z'][0]:+,.0f} ms; "
            f"< +{BAND:.0f} confirms, >= +1,000 refutes): {v1}")
        out(f"VERDICT (2) decision 1 + decision 2 ranks first of all seven over the run (c - n/a/e/p < -{BAND:.0f}, c - z/g < 0; "
            f"c - z {whole['z']:+,.0f} ms; the reachable lead over decision 1 is ~0.15 s, inside the 300 ms band): {v2}")
        verdicts[pfx] = {"room_stops_the_writer_loss": v1, "ranks_first_of_seven": v2}
    return verdicts


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(tuple(a.prefixes) or PREFIXES, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
