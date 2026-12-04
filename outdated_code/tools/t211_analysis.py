#!/usr/bin/env python3
"""T211 -- the timing choice at longer waits on Llama-2: the rule alone beside the gated timing choice (pin 0.5) at up to 16 and up to 32
offered, the plain preload beside at up to 16 (slide 21's Llama-2 rows).

    tools/t211_analysis.py lm_v7 lm_w7

REGISTERED 2026-11-01, before any arm ran (docs/notes/t211_llama2_load_2026-11-01.md).

  T208's runner on Llama-2 (scripts/t211_llama2_load.sh): Llama-2-7B TP=2, B = 4, 1,000 requests of hiloc4800L, our copy; per session
  z the rule alone and w the rule + the gated timing choice with the plain preload's pin (T199's env) at up to 16 (stoch_a_w16, s16b4)
  and up to 32 (stoch_a_w32, s32b4), and p the rule + the plain preload at up to 16. Sessions v7 (forward) and w7 (reverse). Per request
  joined by id, ms. Per load, T199's bar (1):
  (1) "The timing choice takes a gain": CONFIRMS if (w - z) < -300 ms in both sessions; REFUTES if >= -300 in both; else INCONCLUSIVE.
  Reported beside, never judged: at up to 16, the plain preload p - z (at up to 8 it loses 0.80 s, slide 20); the mean queue wait per
  arm; the gate's and the fit's counters; slide 21's cells (two-run means: wait, rule, preload, gain, timing, gain).
  Expectation, stated before the run: at up to 8 a whole Llama-2 hit (0.87 GB per GPU, promoted at 165-180 MB/s: about 5 s) does not
  fit the 5-s wait and the gated choice ties the rule alone (T193, T202). At up to 16 the wait is 10 s or more and whole hits start to
  fit, but the promotions (about 0.17 GB/s) cannot keep up with the hits (about 0.4 GB/s), so the fit's backlog term refuses more than
  half: (1) INCONCLUSIVE or a narrow CONFIRMS at up to 16 (a gain of 0.3-0.6 s), CONFIRMS at up to 32; the plain preload still loses at
  up to 16 (p - z > +300). Fails if the gated choice loses at either load (the backlog term lets reads pile up on the drive).
  VALID per arm: T167's checks and the arm's banners (z the rule; p + the preload; w + the preload and the outcome gate).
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

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = "l"
PREFIXES = ("lm_v7", "lm_w7")
LOADS = (("s16b4", "up to 16 offered", ("z", "p", "w")), ("s32b4", "up to 32 offered", ("z", "w")))
NAME = {"z": "the rule alone", "p": "+ the plain preload", "w": "+ the gated timing choice, pin 0.5"}
BAND = T7.BAND
BANNERS = {"z": ("SCHED RULE ACTIVE",), "p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"),
           "w": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE")}
PF = ("pf_sent", "pf_promoted_keys", "pf_admit_cpu_only", "pf_no_room")


def load_session(prefix, state, kinds, root=None):
    arms = {k: T7.arm(prefix, k, state, root, LETTER) for k in kinds}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
        if k in ("p", "w"):
            a["pf"] = {c: EG._max_counter(t, c) or 0 for c in PF}
        if k == "w":
            a["counters"] = T87.counters(t); a["gate"] = T93.gate_counters(t)
        a["wait_s"] = T98.queue_wait_s(a["arm"], root)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    dw = T7.K.paired(arms["w"], arms["z"])
    dp = T7.K.paired(arms["p"], arms["z"]) if "p" in arms else None
    if dw is None or ("p" in arms and dp is None):
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    return dict(bad=[], arms=arms, dw=dw, dp=dp, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in kinds})


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T211 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    verdicts = {}
    for state, name, kinds in LOADS:
        out(f"\n######## {name} ({state}), Llama-2")
        v1, dps, ms, waits = [], [], [], []
        for pfx in prefixes:
            s = load_session(pfx, state, kinds, root)
            if s["bad"]:
                out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); v1.append(None); continue
            m, a = s["means"], s["arms"]
            out(f"  {pfx}: mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in kinds) + " ms; mean queue wait "
                + (", ".join(f"{k} {a[k]['wait_s']:.2f} s" for k in kinds if a[k]["wait_s"] is not None) or "no snapshot"))
            line = f"    w - z {s['dw'][0]:+,.0f} [{s['dw'][1]:+,.0f}, {s['dw'][2]:+,.0f}] (n {s['dw'][3]})"
            if s["dp"]:
                line += f"; p - z {s['dp'][0]:+,.0f} [{s['dp'][1]:+,.0f}, {s['dp'][2]:+,.0f}]"; dps.append(s["dp"][0])
            out(line)
            c, g = a["w"]["counters"], a["w"]["gate"]
            out(f"    no room: w {a['w']['pf']['pf_no_room']}; the choice preloaded {c['share'] if c['share'] is None else round(c['share'], 2)} of "
                f"{c['pf_fit_checked']} weighed, refused by the fit {c['pf_skip_no_fit']}, by the gate {g['pf_skip_outcome']}; done at admission "
                f"{g['pf_outcome_done']} / {g['pf_outcome_done'] + g['pf_outcome_late']}")
            v1.append(s["dw"][0]); ms.append(m)
            if a["z"]["wait_s"] is not None:
                waits.append(a["z"]["wait_s"])
        if ms and len(ms) == len(prefixes):
            mean = {k: sum(x[k] for x in ms) / len(ms) / 1e3 for k in kinds}
            cells = f"wait {sum(waits) / len(waits) if waits else float('nan'):.2f} | rule {mean['z']:.2f}"
            if "p" in mean:
                cells += f" | + preload {mean['p']:.2f} | gain {mean['z'] - mean['p']:+.2f}"
            cells += f" | + timing {mean['w']:.2f} | gain {mean['z'] - mean['w']:+.2f}"
            out(f"  slide 21's Llama-2 cells (two-run means, s): {cells}")
        verdicts[state] = T7.verdict(v1, lambda d: d < -BAND, lambda d: d >= -BAND)
        out(f"VERDICT (1, {name}, Llama-2) the timing choice takes a gain (w - z < -{BAND:.0f} in both): {verdicts[state]}")
        if dps:
            out(f"  beside, the plain preload at {name}: p - z {' / '.join(f'{d:+,.0f}' for d in dps)} ms (at up to 8 it loses 0.80 s, slide 20)")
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
