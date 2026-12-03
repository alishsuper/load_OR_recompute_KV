#!/usr/bin/env python3
"""T201 -- one rule, every fix on, on the rows each fix touched and one no-change check.

    tools/t201_analysis.py --all                      # every cell, the registered prefixes, the overall verdict
    tools/t201_analysis.py --cell trace lm_v5         # one cell (a runner's own reading at its session's end)

REGISTERED 2026-10-26, before any arm ran (docs/notes/t201_one_rule_2026-10-26.md).

  ONE rule setting on every rule arm: RLKV_SCHED_CPU_BEYOND_GPU=1 (T194) + RLKV_SCHED_READ_AFFINE=1 (T195; with T200's
  RLKV_SCHED_READ_T0_MAX=0.1 only if T200 CONFIRMED its bar 1) + the one-chunk probe priced from its last read (RLKV_SCHED_PROBE_S=15,
  _DUTY=100, _MAX_S=300, _LAST=1; T192). Four cells, each its base design's runner and arms, two sessions:
    busyq    Qwen2.5 at the busy load (T167's design; c6 / d6) -- the no-change check
    trace    Llama-2 under the Mooncake trace (T194's / T190's design; v5 / w5)
    sharedl  Llama-2 with another job writing to the SSD (T192's design; x5 / y5)
    shared3  Llama-3 with another job writing to the SSD (T195's / T178's design; a6 / b6)
  Each cell is judged by its base design's own registered bars, unchanged:
    busyq   (A) the rule ties or beats LMCache as shipped, the better policy there (T167: within 300 ms, both sessions); (B) beats
            never-load by more than 300 ms (both).
    trace   T190's (1) the rule - the better fixed policy <= +300 ms; (2) the rule - the worse < -300 ms (both sessions).
    sharedl T192's (1) writer-on loss <= quiet loss + 300 ms; (2) d = the rule - never-load <= +500 ms (both sessions).
    shared3 T195's (1) quiet half: the rule - always-load <= +300 ms; (2) writer on: the rule - never-load <= +300 ms; (3) T178's d < -300 ms.
  "One rule holds" (overall): CONFIRMS if busyq (A), trace (1), sharedl (1) and (2), and shared3 (2) and (3) all CONFIRM; REFUTES if any
  of them REFUTES; INCONCLUSIVE otherwise. shared3 (1) is reported with it, as T195 left it (REFUTES at the 0.2 s bound).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_on_fixed_copy as T167  # noqa: E402
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (verdict)
import t190_analysis as T190  # noqa: E402
import t192_analysis as T192  # noqa: E402
import t195_analysis as T195  # noqa: E402

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
BAND = 300.0
CELLS = {"busyq": ("lm_c6", "lm_d6"), "trace": ("lm_v5", "lm_w5"), "sharedl": ("lm_x5", "lm_y5"), "shared3": ("lm_a6", "lm_b6")}


def words_verdict(words, yes, no):
    if len(words) < 2 or any(w is None for w in words):
        return "PENDING"
    if all(w in yes for w in words):
        return "CONFIRMS"
    if all(w in no for w in words):
        return "REFUTES"
    return "INCONCLUSIVE"


def cell(name, prefixes, root=None, out=print):
    """The cell's base reading and its registered verdicts, {bar: verdict}."""
    out(f"\n######## T201, cell {name}: {', '.join(prefixes)}")
    if name == "busyq":
        wn, ws = T167.report(prefixes, "qwen", root, out)
        v = {"A": words_verdict(ws, ("beats", "ties"), ("loses",)), "B": words_verdict(wn, ("faster",), ("not",))}
    elif name == "trace":
        d1, d2 = T190.report(prefixes, "llama", root, out)
        v = {"1": T7.verdict(d1, lambda d: d <= BAND, lambda d: d > BAND), "2": T7.verdict(d2, lambda d: d < -BAND, lambda d: d >= -BAND)}
    elif name == "sharedl":
        b1, b2 = T192.report(prefixes, root, out)
        v = {"1": T7.verdict(b1, lambda x: x <= T192.BAND_HALF, lambda x: x > T192.BAND_HALF),
             "2": T7.verdict(b2, lambda x: x <= T192.BAND_D, lambda x: x > T192.BAND_D)}
    elif name == "shared3":
        res = [T195.session(p, root, out) for p in prefixes]
        qs, ws, ds = [r[0] for r in res], [r[1] for r in res], [r[2] for r in res]
        v = {"1": T195.verdict(qs, lambda d: d <= BAND, lambda d: d > BAND), "2": T195.verdict(ws, lambda d: d <= BAND, lambda d: d > BAND),
             "3": T195.verdict(ds, lambda d: d < -BAND, lambda d: d >= -BAND)}
    else:
        raise ValueError(name)
    out(f"T201 {name}: " + ", ".join(f"({k}) {x}" for k, x in v.items()))
    return v


PRIMARY = {"busyq": ("A",), "trace": ("1",), "sharedl": ("1", "2"), "shared3": ("2", "3")}


def overall(vs):
    xs = [vs[c][k] for c, ks in PRIMARY.items() for k in ks]
    if any(x == "REFUTES" for x in xs):
        return "REFUTES"
    if all(x == "CONFIRMS" for x in xs):
        return "CONFIRMS"
    if any(x == "PENDING" for x in xs):
        return "PENDING"
    return "INCONCLUSIVE"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="*")
    ap.add_argument("--cell", choices=sorted(CELLS))
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("T201 REGISTERED " + REGISTRATION.splitlines()[0])
    if a.cell and not a.all:
        cell(a.cell, a.prefixes or CELLS[a.cell], a.root)
        return 0
    vs = {c: cell(c, p, a.root) for c, p in CELLS.items()}
    print(f"\nVERDICT (one rule holds on every row it was run): {overall(vs)}")
    print(f"  with it, Llama-3's quiet half (T195's bar 1): {vs['shared3']['1']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
