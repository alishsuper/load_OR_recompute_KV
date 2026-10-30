#!/usr/bin/env python3
"""T208 -- the gated timing choice with the plain preload's pin at up to 8 and up to 16 offered, Llama-3 (slide 21's empty cells).

    tools/t208_analysis.py lm_n7 lm_o7

REGISTERED 2026-10-30, before any arm ran (docs/notes/t208_gain_timing_2026-10-30.md).

  Per session and load, three arms (scripts/t208_gain_timing.sh = T199's runner but the named lines), Llama-3-8B TP=2, B = 4, 1,000
  requests, our copy: the rule alone (z), + the plain preload at arrival (p, pin 0.5), + the gated timing choice with the plain
  preload's pin (w: T199's env). Two loads: up to 8 offered (stoch_a, T185's busy load; arms *_s8b4) and up to 16 (stoch_a_w16, T196's;
  *_s16b4). Sessions n7 (forward) and o7 (reverse). Per request joined by id, ms. Per load, T199's bars unchanged:
  (1) "The timing choice takes the gain": CONFIRMS if (w - z) < -300 ms in both sessions; REFUTES if >= -300 in both; else INCONCLUSIVE.
  (2) "... as much of it as the plain preload, given the same room": CONFIRMS if (w - p) <= +300 ms in both sessions; REFUTES if
      > +300 in both; INCONCLUSIVE otherwise.
  Expectation, stated before the run: up to 16, (1) and (2) CONFIRMS -- the wait (about 10 s) is longer than any load, the plain
  preload gained 1.74 s there (T196), and at up to 32 the same env took 3.07 of the preload's 3.16 s (T199). Up to 8, (2) CONFIRMS
  (T187's fit tied the plain preload at this load: +0.05 / -0.04 s) and (1) CONFIRMS but close: the plain preload gained 0.61 s
  (T185), so the bar holds only if the gate lets nearly every preload start.
  Reported beside, never judged: per load the two-run means of z, p and w, the gains z - p and z - w (slide 21's cells), the mean queue
  wait per arm (vLLM's histogram), the no-room counts, the share preloaded and the gate.
  VALID per arm: T167's checks and the arm's banners.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import effect_gate as EG  # noqa: E402
import t177_analysis as T7  # noqa: E402
import t187_analysis as T87  # noqa: E402
import t193_analysis as T93  # noqa: E402
import t198_analysis as T98  # noqa: E402  (queue_wait_s)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = "t"
LOADS = (("s8b4", "up to 8 offered"), ("s16b4", "up to 16 offered"))
KINDS = (("z", "the rule alone"), ("p", "+ the plain preload"), ("w", "+ the gated timing choice, pin 0.5"))
BAND = T7.BAND
BANNERS = {"z": ("SCHED RULE ACTIVE",), "p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"),
           "w": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE")}
PF = ("pf_sent", "pf_promoted_keys", "pf_admit_cpu_only", "pf_no_room")


def load_session(prefix, state, root=None):
    arms = {k: T7.arm(prefix, k, state, root, LETTER) for k, _ in KINDS}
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
    dw, dwp = T7.K.paired(arms["w"], arms["z"]), T7.K.paired(arms["w"], arms["p"])
    if dw is None or dwp is None:
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    return dict(bad=[], arms=arms, dw=dw, dwp=dwp, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k, _ in KINDS})


def report(prefixes, root=None, out=print):
    out(f"T208 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    verdicts = {}
    for state, name in LOADS:
        out(f"\n######## {name} ({state})")
        v1, v2, ms, waits = [], [], [], []
        for pfx in prefixes:
            s = load_session(pfx, state, root)
            if s["bad"]:
                out(f"  {pfx}: INVALID or not banked -- {'; '.join(s['bad'])}"); v1.append(None); v2.append(None)
                continue
            m, a = s["means"], s["arms"]
            w = [a[k]["wait_s"] for k, _ in KINDS if a[k]["wait_s"] is not None]
            out(f"  {pfx}: mean TTFT z {m['z']:,.0f} | p {m['p']:,.0f} | w {m['w']:,.0f} ms; mean queue wait "
                + (", ".join(f"{k} {a[k]['wait_s']:.2f} s" for k, _ in KINDS if a[k]["wait_s"] is not None) or "no snapshot"))
            out(f"    w - z {s['dw'][0]:+,.0f} [{s['dw'][1]:+,.0f}, {s['dw'][2]:+,.0f}]; w - p {s['dwp'][0]:+,.0f} [{s['dwp'][1]:+,.0f}, {s['dwp'][2]:+,.0f}] (n {s['dw'][3]})")
            c, g = a["w"]["counters"], a["w"]["gate"]
            out(f"    no room: p {a['p']['pf']['pf_no_room']}, w {a['w']['pf']['pf_no_room']}; the choice preloaded "
                f"{c['share'] if c['share'] is None else round(c['share'], 2)} of {c['pf_fit_checked']} weighed, the gate refused "
                f"{g['pf_skip_outcome']}, done at admission {g['pf_outcome_done']} / {g['pf_outcome_done'] + g['pf_outcome_late']}")
            v1.append(s["dw"][0]); v2.append(s["dwp"][0]); ms.append(m)
            if a["z"]["wait_s"] is not None:
                waits.append(a["z"]["wait_s"])
        if len(ms) == len(prefixes) and ms:
            mean = {k: sum(x[k] for x in ms) / len(ms) / 1e3 for k, _ in KINDS}
            out(f"  slide 21's cells (two-run means, s): wait {sum(waits) / len(waits) if waits else float('nan'):.2f} | rule {mean['z']:.2f} | "
                f"+ preload {mean['p']:.2f} | gain {mean['z'] - mean['p']:.2f} | + timing {mean['w']:.2f} | gain {mean['z'] - mean['w']:.2f}")
        verdicts[state] = (T7.verdict(v1, lambda d: d < -BAND, lambda d: d >= -BAND), T7.verdict(v2, lambda d: d <= BAND, lambda d: d > BAND))
        out(f"VERDICT (1, {name}) the timing choice takes the gain (w - z < -{BAND:.0f} in both): {verdicts[state][0]}")
        out(f"VERDICT (2, {name}) as much as the plain preload given the same room (w - p <= +{BAND:.0f} in both): {verdicts[state][1]}")
    return verdicts


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
