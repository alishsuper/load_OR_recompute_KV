#!/usr/bin/env python3
"""T216 -- D: another job on the SSD at up to 16 offered, three models: the rule alone, the plain preload, the gated timing choice (window 8).

    tools/analysis/analyze_shared_ssd_three_models.py lm_i8 lm_j8

REGISTERED 2026-11-03, before any arm ran (docs/notes/t216_shared_up16_2026-11-03.md).

  T202's runner at up to 16 with the plain preload arm added and three models (scripts/t216_shared_up16.sh): Llama-3-8B TP=2 on hiloc4800T3L,
  Llama-2-7B TP=2 on hiloc4800L, Qwen2.5-7B TP=1 on hiloc4800; B = 4, 1,000 requests, our copy, up to 16 offered (stoch_a_w16), the page cache evicted, the other job writing to the SSD unpaced on completions
  250-499 and 750-999 (quiet on 0-249 and 500-749); per session z the rule alone (with its one-chunk probe), p the rule + the plain preload
  (T185's env, pin 0.5), g the rule + the gated timing choice with the outcome window 8 (T202's). Sessions i8 (forward) and j8 (reverse).
  Per request joined by id, ms; the writer's phases by request index.
  Judged per model. (1) "While the other job writes, the plain preload hurts": CONFIRMS if (p - z) over the writing phases > +300 ms in both
      sessions; REFUTES if <= +300 in both; else INCONCLUSIVE.
  (2) "Over the run the gated choice is ahead of both": CONFIRMS if (g - z) < -300 AND (g - p) < -300 over the whole run in both
      sessions; REFUTES if in both sessions either (g - z) >= -300 or (g - p) >= -300; else INCONCLUSIVE.
  Reported beside, never judged: the three differences per phase (quiet / writing / whole); the gate's counters (preloads refused, done,
  late); the writer's bytes per arm; the mean queue wait per arm.
  Expectation, stated before the run. Llama-3: (1) CONFIRMS (a preload's reads lose against the writer and its pins hold the tier; at up to
  16 the preloads are more and larger than at up to 8), (2) CONFIRMS (T202 at up to 8: -0.90 / -0.68 s against the plain preload over the
  run; at 16 the quiet-drive gain to keep is 1.7 s). Llama-2: (1) CONFIRMS (the preload hurts there with or without a writer), (2) REFUTES
  (the gate ties decision 1 at best: the preload has no helping half). Qwen2.5: (1) CONFIRMS, (2) INCONCLUSIVE or REFUTES (the quiet half
  is at the floor; the rule alone already beats both fixed policies there by 1.3 s on the shared drive).
  Fails if (1) REFUTES (the preload does not pay under the writer even at 16: nothing for a gate to refuse) or (2) REFUTES (the gate
  refuses too much in the quiet phases, or too little in the writer's).
  VALID per arm: T197's checks (the writer ran in both phases and wrote), the arm's banners (z the rule + probe; p + the preload; g + the
  preload, the outcome gate with window 8).
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/ (12-04: tools/ is in subfolders)

import _paths  # noqa: E402,F401 -- every tools/* subfolder on sys.path
import effect_gate as EG  # noqa: E402
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import analyze_outcome_gate as T93  # noqa: E402
import analyze_preload_conversation_trace as T98  # noqa: E402  (queue_wait_s)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
MODELS = (("t", "Llama-3-8B"), ("l", "Llama-2-7B"), ("q", "Qwen2.5-7B"))
STATE = "s16b4"
PREFIXES = ("lm_i8", "lm_j8")
KINDS = ("z", "p", "g")
NAME = {"z": "the rule alone", "p": "+ the plain preload", "g": "+ the gated timing choice, window 8"}
BAND = T7.BAND
BANNERS = {"z": ("SCHED RULE ACTIVE", "SCHED PROBE ACTIVE"), "p": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE"),
           "g": ("SCHED RULE ACTIVE", "PREFETCH AT ARRIVAL ACTIVE", "PREFETCH OUTCOME GATE ACTIVE target=0.80 window=8")}
PHASES = ((0, 250, "quiet"), (250, 500, "writing"), (500, 750, "quiet"), (750, 1000, "writing"))
PF = ("pf_sent", "pf_promoted_keys", "pf_no_room", "pf_skip_outcome", "pf_outcome_done", "pf_outcome_late")


def phase_of(rid):
    i = int(re.sub(r"\D", "", rid)[-6:])
    for lo, hi, name in PHASES:
        if lo <= i < hi:
            return name
    return "beyond"


def paired_phase(a, b, phase):
    """T7.K.paired restricted to the requests of one phase ("whole" = all), by request index."""
    fa = {r: v for r, v in a["feed"].items() if phase == "whole" or phase_of(r) == phase}
    fb = {r: v for r, v in b["feed"].items() if phase == "whole" or phase_of(r) == phase}
    return T7.K.paired({"feed": fa}, {"feed": fb})


def writer_gb(arm, root=None):
    p = os.path.join(root or T7.K.REPO, "logs", f"cotenant_{arm}.log")
    if not os.path.exists(p):
        return None
    return sum(float(l.split()[1]) for l in open(p, errors="replace") if l.startswith("DONE ")) / 1e9


def load_session(prefix, letter, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, letter) for k in KINDS}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
        a["writer_gb"] = writer_gb(a["arm"], root)
        a["wait_s"] = T98.queue_wait_s(a["arm"], root)
        if k in ("p", "g"):
            a["pf"] = {c: EG._max_counter(t, c) or 0 for c in PF}
        if k == "g":
            a["gate"] = T93.gate_counters(t)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    d = {}
    for ph in ("quiet", "writing", "whole"):
        d[ph] = {"pz": paired_phase(arms["p"], arms["z"], ph), "gz": paired_phase(arms["g"], arms["z"], ph), "gp": paired_phase(arms["g"], arms["p"], ph)}
        if any(v is None for v in d[ph].values()):
            return {"bad": [f"fewer than 30 requests joined in the {ph} phase"], "arms": arms}
    return dict(bad=[], arms=arms, d=d, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in KINDS})


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T216 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    verdicts = {}
    for letter, model in MODELS:
        out(f"\n######## {model}, up to 16 offered, the writer on for requests 250-499 and 750-999")
        hurts, beats, ms = [], [], []
        for pfx in prefixes:
            s = load_session(pfx, letter, root)
            if s["bad"]:
                out(f"  {pfx}: PENDING -- {'; '.join(s['bad'])}"); hurts.append(None); beats.append(None); continue
            m, a, d = s["means"], s["arms"], s["d"]
            out(f"  {pfx}: mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in KINDS) + " ms; mean queue wait "
                + (", ".join(f"{k} {a[k]['wait_s']:.2f} s" for k in KINDS if a[k]["wait_s"] is not None) or "no snapshot")
                + "; the writer wrote " + ", ".join(f"{k} {a[k]['writer_gb']:.0f} GB" for k in KINDS if a[k]["writer_gb"] is not None))
            for ph in ("quiet", "writing", "whole"):
                x = d[ph]
                out(f"    {ph:8s}: p - z {x['pz'][0]:+,.0f} [{x['pz'][1]:+,.0f}, {x['pz'][2]:+,.0f}]; g - z {x['gz'][0]:+,.0f} [{x['gz'][1]:+,.0f}, {x['gz'][2]:+,.0f}]; "
                    f"g - p {x['gp'][0]:+,.0f} [{x['gp'][1]:+,.0f}, {x['gp'][2]:+,.0f}] (n {x['gz'][3]})")
            g, p = a["g"], a["p"]
            out(f"    the gate (g): refused {g['pf']['pf_skip_outcome']}, done at admission {g['pf']['pf_outcome_done']} / {g['pf']['pf_outcome_done'] + g['pf']['pf_outcome_late']}, "
                f"promoted {g['pf']['pf_promoted_keys']} chunks; the plain preload (p): promoted {p['pf']['pf_promoted_keys']}, no room {p['pf']['pf_no_room']}")
            hurts.append(d["writing"]["pz"][0]); beats.append((d["whole"]["gz"][0], d["whole"]["gp"][0])); ms.append(m)
        if ms and len(ms) == len(prefixes):
            mean = {k: sum(x[k] for x in ms) / len(ms) / 1e3 for k in KINDS}
            out(f"  cells (two-run means, s): rule {mean['z']:.2f} | + preload {mean['p']:.2f} | gain {mean['z'] - mean['p']:+.2f} | + gated {mean['g']:.2f} | gain {mean['z'] - mean['g']:+.2f}")
        v1 = T7.verdict(hurts, lambda d: d > BAND, lambda d: d <= BAND)
        v2 = T7.verdict(beats, lambda b: b[0] < -BAND and b[1] < -BAND, lambda b: b[0] >= -BAND or b[1] >= -BAND)
        out(f"VERDICT (1, {model}, up to 16, the writer's phases) the plain preload hurts while the other job writes (p - z > +{BAND:.0f} in both): {v1}")
        out(f"VERDICT (2, {model}, up to 16, the whole run) the gated choice is ahead of both (g - z < -{BAND:.0f} and g - p < -{BAND:.0f} in both): {v2}")
        verdicts[model] = {"preload_hurts_writing": v1, "gated_beats_both": v2}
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
