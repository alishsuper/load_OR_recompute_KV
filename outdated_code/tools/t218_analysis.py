#!/usr/bin/env python3
"""T218 -- slide 17's missing comparators at up to 16: LMCache always-recompute (never-load) and the offline-estimate rule after Mooncake's
Algorithm 1, beside the rule alone, on Llama-3.

    tools/t218_analysis.py lm_p8 lm_q8

REGISTERED 2026-11-03, before any arm ran (docs/notes/t218_l3_up16_2026-11-03.md).

  T215's runner at up to 16 (scripts/t218_l3_up16.sh): Llama-3-8B TP=2, B = 4, 1,000 requests of hiloc4800T3L, our copy, up to 16 offered
  (stoch_a_w16), the setting of slide 17's middle row (T196 / T208 / T210); per session n never-load (LMCache's own threshold above the
  context), z the rule alone, e the offline-estimate rule (RLKV_SCHED_OFFLINE=1, p 241 us/token and R_S 3,577 MB/s fitted from T196's rule
  arms g4/h4, W_S 0, t0 60 ms). Sessions p8 (forward) and q8 (reverse), after D's Qwen batch. Per request joined by id, ms.
  No bar: the cells fill (slide 17 has never-load and the estimate at up to 8 and 32 already). Reported: the three two-run means; z - n and
  e - z per session; the decisions of z and e by class (whether the estimate loads the same hits as the rule -- the mechanism of a tie);
  beside, the rule-alone arms' mean against slide 17's 11.49 s (T196, other sessions, not a bar).
  Expectation, stated before the run: never-load well behind the rule (as at 8: 7.29 against 4.68 s), the estimate within the run-to-run
  drift of the rule (the two load the same hits where the drive's wait is small, as at 8: +8 / -205 ms).
  VALID per arm: T167's checks and the arm's banners (z the rule; e the rule + the offline-estimate banner; n no rule, the threshold at the
  context).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import t215_analysis as T15  # noqa: E402  (decisions by class from the serve log)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = "t"
STATE = "s16b4"
PREFIXES = ("lm_p8", "lm_q8")
KINDS = ("n", "z", "e")
NAME = {"n": "never-load (LMCache always-recompute)", "z": "the rule alone", "e": "the offline estimate (after Mooncake)"}
BANNERS = {"z": ("SCHED RULE ACTIVE",), "e": ("SCHED RULE ACTIVE", "SCHED OFFLINE ESTIMATE ACTIVE"), "n": ()}
SLIDE_RULE_16 = 11.49


def load_session(prefix, root=None):
    arms = {k: T7.arm(prefix, k, STATE, root, LETTER) for k in KINDS}
    for k, a in arms.items():
        if a["summary"] is None:
            continue
        t = T7.K._text(a["arm"], root)
        a["bad"] += [f"{b} missing" for b in BANNERS[k] if b not in t]
        if k == "n" and "SCHED RULE ACTIVE" in t:
            a["bad"].append("the never-load arm ran the rule")
        if k == "z" and "SCHED OFFLINE ESTIMATE ACTIVE" in t:
            a["bad"].append("the rule-alone arm ran the offline estimate")
        a["dec"] = T15.decisions(t)
    bad = [f"{x['arm']}: {'; '.join(x['bad'])}" for x in arms.values() if x["bad"]]
    if bad:
        return {"bad": bad, "arms": arms}
    zn, ez = T7.K.paired(arms["z"], arms["n"]), T7.K.paired(arms["e"], arms["z"])
    if zn is None or ez is None:
        return {"bad": ["fewer than 30 requests joined"], "arms": arms}
    return dict(bad=[], arms=arms, zn=zn, ez=ez, means={k: arms[k]["summary"]["ttft_mean"] * 1e3 for k in KINDS})


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T218 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    ms = []
    for pfx in prefixes:
        s = load_session(pfx, root)
        if s["bad"]:
            out(f"  {pfx}: PENDING -- {'; '.join(s['bad'])}"); continue
        m, a = s["means"], s["arms"]
        out(f"  {pfx}: mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in KINDS) + " ms")
        out(f"    z - n {s['zn'][0]:+,.0f} [{s['zn'][1]:+,.0f}, {s['zn'][2]:+,.0f}]; e - z {s['ez'][0]:+,.0f} [{s['ez'][1]:+,.0f}, {s['ez'][2]:+,.0f}] (n {s['zn'][3]})")
        cl = lambda d: ", ".join(f"{k} {v}" for k, v in sorted(d["classes"].items())) or "none"  # noqa: E731
        out(f"    decisions: the rule {cl(a['z']['dec'])}; the estimate {cl(a['e']['dec'])}")
        ms.append(m)
    cells = None
    if ms and len(ms) == len(prefixes):
        cells = {k: sum(x[k] for x in ms) / len(ms) / 1e3 for k in KINDS}
        out(f"  cells (two-run means, s): never-load {cells['n']:.2f} | the rule {cells['z']:.2f} | the offline estimate {cells['e']:.2f}")
        out(f"  beside: the rule alone here {cells['z']:.2f} s against slide 17's {SLIDE_RULE_16:.2f} s (T196, other sessions, not a bar)")
    return cells


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(tuple(a.prefixes) or PREFIXES, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
