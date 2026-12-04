#!/usr/bin/env python3
"""T214 -- the tight CPU tier on Llama-3: the rule alone, the plain preload and the gated timing choice with the CPU-room check, at up to
16 offered with LMCACHE_MAX_LOCAL_CPU_SIZE=4 (every arm before T214: 16).

    tools/t214_analysis.py lm_b8 lm_c8

REGISTERED 2026-11-02, before any arm ran (docs/notes/t214_tight_tier_2026-11-02.md).

  T212's runner on Llama-3 (scripts/t214_tight_tier.sh): Llama-3-8B TP=2, B = 4, 1,000 requests of hiloc4800T3L, our copy, up to 16
  offered (stoch_a_w16), the CPU tier 4 GB per rank; per session z the rule alone, p the rule + the plain preload (T185's env, pin 0.5)
  and c the rule + the gated timing choice (T199's env) + the CPU-room check (T212's env). Sessions b8 (forward, before the meeting)
  and c8 (reverse, after it). Per request joined by id, ms.
  (1) "With a tight tier the plain preload hurts on Llama-3 too": CONFIRMS if (p - z) > +300 ms in both sessions; REFUTES if <= +300
      in both; else INCONCLUSIVE.
  (2) "The gated choice with the room check beats both": CONFIRMS if (c - z) < -300 AND (c - p) < -300 in both sessions; REFUTES if
      in both sessions either (c - z) >= -300 or (c - p) >= -300; else INCONCLUSIVE.
  Reported beside, never judged: LMCache's store-path waits and stores cut short per arm; the hook's waits and refusals; the fit's and
  the gate's counters; the mean queue wait per arm; the three means. With one session banked, the per-session numbers and PENDING.
  Expectation, stated before the run: (1) CONFIRMS -- the pins (2 GB of 4) leave the stores no room, as on Llama-2 with 8 of 16;
  (2) CONFIRMS narrowly or INCONCLUSIVE -- the room check cut the waits six-fold on Llama-2, and a Llama-3 hit (0.21 GB per GPU) pays
  to load when there is room; the gain will be below the 16 GB tier's 1.74-1.86 s. Fails if (1) REFUTES (the tier is not tight
  enough for the stores to wait) or (2) REFUTES with (1) CONFIRMS (the room check refuses too much, or the loss is again the promoted
  bytes rather than the waits -- then the T212 reading holds on Llama-3 too).
  VALID per arm: T167's checks and the arm's banners (z the rule; p + the preload; c + the preload, the outcome gate, the CPU-room banner).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import effect_gate as EG  # noqa: E402
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import analyze_timing_choice_full_rate as T87  # noqa: E402
import analyze_outcome_gate as T93  # noqa: E402
import analyze_preload_conversation_trace as T98  # noqa: E402  (queue_wait_s)
import analyze_cpu_tier_room_llama2 as T12  # noqa: E402  (lmcache_waits)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = "t"
PREFIXES = ("lm_b8", "lm_c8")
LOADS = (("s16b4", "up to 16 offered", ("z", "p", "c")),)
NAME = {"z": "the rule alone", "p": "+ the plain preload", "c": "+ the gated timing choice, pin 0.5, with the CPU-room check"}
BAND = T7.BAND
TIER_GB = 4
BANNERS = {"z": ("SCHED RULE ACTIVE",), "p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"),
           "c": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE", "PREFETCH CPU ROOM ACTIVE")}
PF = ("pf_sent", "pf_promoted_keys", "pf_admit_cpu_only", "pf_no_room", "pf_cpu_stalls", "pf_skip_cpu_room")


def load_session(prefix, state, kinds, root=None):
    arms = {k: T7.arm(prefix, k, state, root, LETTER) for k in kinds}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
        if f"'max_local_cpu_size': {TIER_GB}.0" not in t:
            a["bad"].append(f"the CPU tier is not {TIER_GB} GB")
        a["waits"], a["cuts"] = T12.lmcache_waits(a["arm"], root)
        if k in ("p", "c"):
            a["pf"] = {c: EG._max_counter(t, c) or 0 for c in PF}
        if k == "c":
            a["counters"] = T87.counters(t); a["gate"] = T93.gate_counters(t)
        a["wait_s"] = T98.queue_wait_s(a["arm"], root)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    dp, dc, dcp = T7.K.paired(arms["p"], arms["z"]), T7.K.paired(arms["c"], arms["z"]), T7.K.paired(arms["c"], arms["p"])
    if dp is None or dc is None or dcp is None:
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    return dict(bad=[], arms=arms, dp=dp, dc=dc, dcp=dcp, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in kinds})


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T214 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    verdicts = {}
    for state, name, kinds in LOADS:
        out(f"\n######## {name} ({state}), Llama-3, CPU tier {TIER_GB} GB per rank")
        dps, beats, ms, qw = [], [], [], []
        for pfx in prefixes:
            s = load_session(pfx, state, kinds, root)
            if s["bad"]:
                out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); dps.append(None); beats.append(None); continue
            m, a = s["means"], s["arms"]
            out(f"  {pfx}: mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in kinds) + " ms; mean queue wait "
                + (", ".join(f"{k} {a[k]['wait_s']:.2f} s" for k in kinds if a[k]["wait_s"] is not None) or "no snapshot"))
            out(f"    p - z {s['dp'][0]:+,.0f} [{s['dp'][1]:+,.0f}, {s['dp'][2]:+,.0f}]; c - z {s['dc'][0]:+,.0f} [{s['dc'][1]:+,.0f}, {s['dc'][2]:+,.0f}]; "
                f"c - p {s['dcp'][0]:+,.0f} [{s['dcp'][1]:+,.0f}, {s['dcp'][2]:+,.0f}] (n {s['dc'][3]})")
            out("    LMCache's store-path waits for room: " + ", ".join(f"{k} {a[k]['waits']}" for k in kinds) + "; stores cut short: "
                + ", ".join(f"{k} {a[k]['cuts']}" for k in kinds))
            p, c, g = a["c"]["pf"], a["c"]["counters"], a["c"]["gate"]
            out(f"    the hook (c): {p['pf_cpu_stalls']} wait(s) counted, {p['pf_skip_cpu_room']} preload(s) refused for a recent one; no room {p['pf_no_room']}; "
                f"preloaded {c['share'] if c['share'] is None else round(c['share'], 2)} of {c['pf_fit_checked']} weighed, refused by the fit {c['pf_skip_no_fit']}, "
                f"by the gate {g['pf_skip_outcome']}; done at admission {g['pf_outcome_done']} / {g['pf_outcome_done'] + g['pf_outcome_late']}; the plain preload: no room {a['p']['pf']['pf_no_room']}")
            dps.append(s["dp"][0]); beats.append((s["dc"][0], s["dcp"][0])); ms.append(m)
            if a["z"]["wait_s"] is not None:
                qw.append(a["z"]["wait_s"])
        if ms and len(ms) == len(prefixes):
            mean = {k: sum(x[k] for x in ms) / len(ms) / 1e3 for k in kinds}
            out(f"  cells (two-run means, s): wait {sum(qw) / len(qw) if qw else float('nan'):.2f} | rule {mean['z']:.2f} | + preload {mean['p']:.2f} | gain {mean['z'] - mean['p']:+.2f} "
                f"| + timing (room) {mean['c']:.2f} | gain {mean['z'] - mean['c']:+.2f}")
        v1 = T7.verdict(dps, lambda d: d > BAND, lambda d: d <= BAND)
        v2 = T7.verdict(beats, lambda b: b[0] < -BAND and b[1] < -BAND, lambda b: b[0] >= -BAND or b[1] >= -BAND)
        verdicts[state] = {"preload_hurts": v1, "beats_both": v2}
        out(f"VERDICT (1, {name}, Llama-3, {TIER_GB} GB) the plain preload hurts with a tight tier (p - z > +{BAND:.0f} in both): {v1}")
        out(f"VERDICT (2, {name}, Llama-3, {TIER_GB} GB) the gated choice with the room check beats both (c - z < -{BAND:.0f} and c - p < -{BAND:.0f} in both): {v2}")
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
