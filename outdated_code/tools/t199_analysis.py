#!/usr/bin/env python3
"""T199 -- the timing choice with the plain preload's CPU room, Llama-3 at up to 32 offered.

    tools/t199_analysis.py lm_q5 lm_r5

REGISTERED 2026-10-26, before any arm ran (docs/notes/t199_pin_half_2026-10-26.md).

  Per session, three arms at up to 32 offered (scripts/t199_pin_half.sh = T196's runner but the named lines), Llama-3-8B TP=2, B = 4,
  1,000 requests, our copy: the rule alone (z), + the plain preload at arrival (p, pin 0.5), + the gated timing choice with the plain
  preload's pin (w: T193's env with RLKV_PREFETCH_PIN_FRAC=0.5). Sessions q5 (forward) and r5 (reverse). Per request joined by id, ms.
  (1) "The timing choice takes the gain": CONFIRMS if (w - z) < -300 ms in both sessions; REFUTES if >= -300 in both; else INCONCLUSIVE.
  (2) "... as much of it as the plain preload, given the same room": CONFIRMS if (w - p) <= +300 ms in both sessions; REFUTES if
      > +300 in both; INCONCLUSIVE otherwise. (T196 with the quarter pin: o - p +953 / +1,014 ms.)
  Reported beside, never judged: the no-room counts, the share preloaded, the gate.
  VALID per arm: T167's checks and the arm's banners.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import effect_gate as EG  # noqa: E402
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import analyze_timing_choice_full_rate as T87  # noqa: E402
import analyze_outcome_gate as T93  # noqa: E402

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER, STATE = "t", "s32b4"
KINDS = (("z", "the rule alone"), ("p", "+ the plain preload"), ("w", "+ the gated timing choice, pin 0.5"))
BAND = T7.BAND
BANNERS = {"z": ("SCHED RULE ACTIVE",), "p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"),
           "w": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE")}
T196_O_MINUS_P = {"lm_g4": 953, "lm_h4": 1014}       # T196's gated choice (quarter pin) against the plain preload, ms
PF = ("pf_sent", "pf_promoted_keys", "pf_admit_cpu_only", "pf_no_room")


def load_session(prefix, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, LETTER) for k, _ in KINDS}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
        if k in ("p", "w"):
            a["pf"] = {c: EG._max_counter(t, c) or 0 for c in PF}
        if k == "w":
            a["counters"] = T87.counters(t); a["gate"] = T93.gate_counters(t)
            a["pin"] = "pin_frac=0.5" in t or "PIN_FRAC=0.5" in t
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    dw, dwp = T7.K.paired(arms["w"], arms["z"]), T7.K.paired(arms["w"], arms["p"])
    if dw is None or dwp is None:
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    return dict(bad=[], arms=arms, dw=dw, dwp=dwp, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k, _ in KINDS})


def report(prefixes, root=None, out=print):
    out(f"T199 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    v1, v2 = [], []
    for pfx in prefixes:
        s = load_session(pfx, root)
        if s["bad"]:
            out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); v1.append(None); v2.append(None)
            continue
        m, a = s["means"], s["arms"]
        out(f"  {pfx}: mean TTFT z {m['z']:,.0f} | p {m['p']:,.0f} | w {m['w']:,.0f} ms")
        out(f"    w - z {s['dw'][0]:+,.0f} [{s['dw'][1]:+,.0f}, {s['dw'][2]:+,.0f}]; w - p {s['dwp'][0]:+,.0f} [{s['dwp'][1]:+,.0f}, {s['dwp'][2]:+,.0f}] (n {s['dw'][3]})")
        c, g = a["w"]["counters"], a["w"]["gate"]
        out(f"    no room: p {a['p']['pf']['pf_no_room']}, w {a['w']['pf']['pf_no_room']}; the choice preloaded {c['share'] if c['share'] is None else round(c['share'], 2)} "
            f"of {c['pf_fit_checked']} weighed, done at admission {g['pf_outcome_done']} / {g['pf_outcome_done'] + g['pf_outcome_late']}")
        v1.append(s["dw"][0]); v2.append(s["dwp"][0])
    out(f"VERDICT (1) the timing choice takes the gain (w - z < -{BAND:.0f} in both): {T7.verdict(v1, lambda d: d < -BAND, lambda d: d >= -BAND)}")
    out(f"VERDICT (2) as much as the plain preload given the same room (w - p <= +{BAND:.0f} in both): {T7.verdict(v2, lambda d: d <= BAND, lambda d: d > BAND)}")
    out("T196, the quarter pin: o - p " + ", ".join(f"{k} {v:+,} ms" for k, v in T196_O_MINUS_P.items()))
    return v1, v2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)


if __name__ == "__main__":
    main()
