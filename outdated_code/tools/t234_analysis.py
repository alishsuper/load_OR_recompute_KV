#!/usr/bin/env python3
"""T234 (G3) -- B's design on Gemma-3-4B: decision 1 against all three baselines on the shared drive, Prof. Du's third model.

    tools/t234_analysis.py --offc                        # the estimate's constants from the pilot (lm_k8mz_s8b4), or NONE
    tools/t234_analysis.py lm_u8 lm_v8                   # the bars
    tools/t234_analysis.py --json <path>                 # the slide's data (16_2_G3)

REGISTERED 2026-11-07, before any arm ran (docs/notes/t234_gemma3_b_2026-11-07.md).

  T219's runner with a gemma3 phase (scripts/t234_gemma3_b.sh): Gemma-3-4B TP=1 on hiloc4800G3 (its own tokenizer; 6,766 tokens a
  request, the longest 6,788), up to 8 offered (stoch_a), B = 4, 1,000 requests, our copy, the CPU tier 24 GB, the page cache evicted,
  the other job writing to the SSD unpaced on completions 250-499 and 750-999. Arms n never-load (always-recompute), a as shipped
  (always-load), e the offline estimate after Mooncake (its p and R_S the medians over the quiet half of the pilot's decision-1 arm,
  lm_k8mz_s8b4: T225's rule), z decision 1. Sessions u8 (forward), v8 (reverse); arm letter m. Per request joined by id, ms.
  x* = the baseline with the lowest two-run mean over the run.
  (1) "Decision 1 ties the best baseline": (z - x*) < +300 over the run in both sessions CONFIRMS; >= +300 in both REFUTES; else
      INCONCLUSIVE.
  (2) "Decision 1 beats the other two baselines": (z - x) < -300 for both other x in both sessions CONFIRMS; some such x >= -300 in both
      REFUTES; else INCONCLUSIVE.
  Beside: T219's own bar (beats all three by 300 ms).
  Expectation, stated before the run: (1) CONFIRMS with x* = always-recompute or decision 1 itself first -- of a 6.7k-token hit only the
  global layers' KV (5 of 34) is reusable beyond the 1,024-token window, so a load is small and a recompute cheap; decision 1 should find
  that and tie; (2) CONFIRMS -- always-load and the estimate pay the writer's queue on every hit. Fails if (1) REFUTES: the probe's reads
  and the few loads cost decision 1 more than 300 ms against always-recompute on a model where almost nothing is worth loading.
"""
import argparse
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import analyze_shared_ssd_three_models as T16  # noqa: E402  (phase_of)
import t219_analysis as T19  # noqa: E402
from t229_analysis import _DEC  # noqa: E402  (the decision line: p_us, rS_mbps)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER, MODEL, STATE = "m", "Gemma-3-4B", "s8b4"
PILOT = "lm_k8"                                  # decision 1 alone (cell mz_s8b4): the engine smoke and the estimate's constants
PREFIXES = ("lm_u8", "lm_v8")
BAND = T7.BAND
DEADLINE = "Mon 11-09 14:00"                     # the launcher starts the task only before this (the chain's fallback)


def offc(root=None):
    """The estimate's constants (T225's rule): p and R_S, medians over the quiet half of the pilot's decision-1 arm; NONE if that arm is
    missing or measured nothing."""
    path = os.path.join(root or T7.K.REPO, "logs", f"serve_lmcache_{PILOT}{LETTER}z_{STATE}.log")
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


def verdicts(prefixes=PREFIXES, root=None, out=None):
    sessions = [T19.load_session(p, LETTER, root) for p in prefixes]
    ok = [s for s in sessions if not s["bad"]]
    if out:
        for p, s in zip(prefixes, sessions):
            if s["bad"]:
                out(f"  {p}: PENDING -- {'; '.join(s['bad'])}")
            else:
                m, d = s["means"], s["d"]
                out(f"  {p}: mean TTFT " + " | ".join(f"{k} {m[k]:,.0f}" for k in T19.KINDS) + " ms")
                for ph in ("quiet", "writing", "whole"):
                    out(f"    {ph:8s}: " + "; ".join(f"z - {x} {d[ph][x][0]:+,.0f} [{d[ph][x][1]:+,.0f}, {d[ph][x][2]:+,.0f}]" for x in ("n", "a", "e")))
    if len(ok) < len(prefixes):
        return dict(tie="PENDING", beats_other_two="PENDING", t219_bar="PENDING", best=None)
    mean = {k: sum(s["means"][k] for s in ok) / len(ok) for k in ("n", "a", "e")}
    best = min(mean, key=mean.get); others = [x for x in ("n", "a", "e") if x != best]
    tie = T7.verdict([s["d"]["whole"][best][0] for s in ok], lambda v: v < BAND, lambda v: v >= BAND)
    beats = T7.verdict([[s["d"]["whole"][x][0] for x in others] for s in ok], lambda v: all(x < -BAND for x in v), lambda v: any(x >= -BAND for x in v))
    t219 = T7.verdict([[s["d"]["whole"][x][0] for x in ("n", "a", "e")] for s in ok], lambda v: all(x < -BAND for x in v), lambda v: any(x >= -BAND for x in v))
    return dict(tie=tie, beats_other_two=beats, t219_bar=t219, best=best)


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T234 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"\n######## {MODEL}, up to 8 offered, the writer on for requests 250-499 and 750-999; the estimate's constants: {offc(root)}")
    v = verdicts(prefixes, root, out)
    name = dict(T19.NAME)
    out(f"VERDICT (1) decision 1 ties the best baseline ({name.get(v['best'], 'pending')}; z - x* < +{BAND:.0f}, both): {v['tie']}")
    out(f"VERDICT (2) decision 1 beats the other two (z - x < -{BAND:.0f}, both): {v['beats_other_two']}")
    out(f"beside: T219's bar on {MODEL} (beats all three by {BAND:.0f} ms): {v['t219_bar']}")
    return v


def dump(path, prefixes=PREFIXES, root=None):
    """The slide's data (16_2_G3): T219's cells for this model alone (the same shape as t219.json)."""
    import json
    with open(path, "w") as fh:
        json.dump(T19.cells(prefixes, root, ((LETTER, MODEL),)), fh, indent=1)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    ap.add_argument("--offc", action="store_true", help="print the estimate's constants from the pilot (or NONE)")
    ap.add_argument("--json", default=None, help="write the slide's data here instead of printing the report")
    a = ap.parse_args(argv)
    if a.offc:
        print(offc(a.root)); return 0
    if a.json:
        dump(a.json, tuple(a.prefixes) or PREFIXES, a.root); return 0
    report(tuple(a.prefixes) or PREFIXES, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
