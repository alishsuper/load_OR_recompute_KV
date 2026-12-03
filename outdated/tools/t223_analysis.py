#!/usr/bin/env python3
"""T223 -- B on Llama-2: decision 1 against all three baselines on the shared drive, in the same sessions, so slide 16_2 covers all three
models (and can replace slide 16).

    tools/t223_analysis.py lm_u8 lm_v8

REGISTERED 2026-11-04, before any arm ran (docs/notes/t223_shared_llama2_2026-11-04.md).

  T219's runner unchanged (scripts/t219_shared_all.sh, phase llama): Llama-2-7B TP=2 on hiloc4800L, up to 8 offered (stoch_a), B = 4,
  1,000 requests, our copy, the page cache evicted, the other job writing to the SSD unpaced on completions 250-499 and 750-999. Arms:
  n never-load (always-recompute), a as shipped (always-load), e the offline estimate after Mooncake (T219's Llama-2 constants), z
  decision 1. Sessions u8 (forward), v8 (reverse). Per request joined by id, ms. x* = the baseline with the lowest two-run mean over the
  run (expected: always-recompute -- on Llama-2 a load waits 1.3-1.8 s in the drive's queue even when the other job is quiet).
  (1) "Decision 1 ties the best baseline": CONFIRMS if (z - x*) < +300 over the run in both sessions; REFUTES if >= +300 in both; else
      INCONCLUSIVE.
  (2) "Decision 1 beats the other two baselines": CONFIRMS if (z - x) < -300 over the run for both x other than x*, in both sessions;
      REFUTES if in both sessions some such x has (z - x) >= -300; else INCONCLUSIVE.
  Beside: T219's own bar (z - x < -300 for all three) read on Llama-2, expected REFUTES (a tie with always-recompute is not a beat).
  Expectation, stated before the run: (1) CONFIRMS (slide 16: 7.87 against 7.71 s; T204 with every fix +222 / +65 ms); (2) CONFIRMS
  (slide 16: always-load 26.6 s; the estimate loads every hit as always-load does). Fails if (1) REFUTES: decision 1's probes and few
  loads cost more than 300 ms on Llama-2 with the writer.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402
import t219_analysis as T19  # noqa: E402

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER, MODEL = "l", "Llama-2-7B"
PREFIXES = ("lm_u8", "lm_v8")
BAND = T7.BAND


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
    out(f"T223 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    out(f"\n######## {MODEL}, up to 8 offered, the writer on for requests 250-499 and 750-999")
    v = verdicts(prefixes, root, out)
    name = dict(T19.NAME)
    out(f"VERDICT (1) decision 1 ties the best baseline ({name.get(v['best'], 'pending')}; z - x* < +{BAND:.0f}, both): {v['tie']}")
    out(f"VERDICT (2) decision 1 beats the other two (z - x < -{BAND:.0f}, both): {v['beats_other_two']}")
    out(f"beside: T219's bar on Llama-2 (beats all three by {BAND:.0f} ms): {v['t219_bar']}")
    return v


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(tuple(a.prefixes) or PREFIXES, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
