#!/usr/bin/env python3
"""T213 -- slide 21's five Llama-2 cells: LMCache as shipped at up to 16 and up to 32 offered, the plain preload at up to 32.

    tools/t213_analysis.py lm_z7 lm_d8

REGISTERED 2026-11-02, before any arm ran (docs/notes/t213_llama2_cells_2026-11-02.md).

  T211's runner (scripts/t213_llama2_cells.sh): Llama-2-7B TP=2, B = 4, 1,000 requests of hiloc4800L, our copy; per session LMCache
  as shipped at up to 16 (la_s16b4) and up to 32 (la_s32b4), and the rule + the plain preload at up to 32 (lp_s32b4). Sessions z7
  (forward, before the meeting) and d8 (reverse, after it). No bar: the cells fill. Reported: each cell as a two-run mean (or the first
  session's value with --one, footnoted on the slide); the plain preload at 32 against T211's rule-alone arms at 32 (other sessions:
  v7 42,426 and w7 42,529 ms, two-run 42.48 s) -- as shipped and the preload are expected behind the rule alone on Llama-2, as at up
  to 8 (slide 20) and up to 16 (slide 21).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
LETTER = "l"
PREFIXES = ("lm_z7", "lm_d8")
CELLS = (("s16b4", "a", "as shipped, up to 16"), ("s32b4", "a", "as shipped, up to 32"), ("s32b4", "p", "the plain preload, up to 32"))
SLIDE_RULE = {"s16b4": "19.33", "s32b4": "42.48"}        # slide 21's Llama-2 rule-alone cells (T211, two-run means), s
T211_Z32 = ("lm_v7", "lm_w7")                              # T211's rule-alone arms at up to 32, the preload's comparison


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T213 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    cells = {}
    for state, kind, name in CELLS:
        ms = []
        for p in prefixes:
            a = T7.arm(p, kind, state, root, LETTER)
            if a["summary"] is None or a["bad"]:
                out(f"  {a['arm']}: INVALID or not banked -- {'; '.join(a['bad'])}"); continue
            if kind == "a" and "SCHED RULE ACTIVE" in T7.K._text(a["arm"], root):
                out(f"  {a['arm']}: INVALID -- as shipped ran the rule"); continue
            m = a["summary"]["ttft_mean"] * 1e3
            out(f"  {a['arm']}: mean TTFT {m:,.0f} ms"); ms.append((p, m))
        if ms:
            mean = sum(m for _, m in ms) / len(ms) / 1e3
            cells[(state, kind)] = (mean, len(ms), ms)
            tag = "two-run mean" if len(ms) == 2 else "ONE run"
            out(f"  {name}: {mean:.2f} s ({tag}); slide 21's rule alone {SLIDE_RULE[state]} s: {mean - float(SLIDE_RULE[state]):+.2f} s")
        else:
            out(f"  {name}: PENDING")
    if ("s32b4", "p") in cells:
        for pfx, m in cells[("s32b4", "p")][2]:
            for zp in T211_Z32:
                z = T7.arm(zp, "z", "s32b4", root, LETTER)
                if z["summary"] is not None and not z["bad"]:
                    out(f"  beside: {pfx}'s preload at 32 {m:,.0f} ms against T211 {zp}'s rule alone {z['summary']['ttft_mean'] * 1e3:,.0f} ms: "
                        f"{m - z['summary']['ttft_mean'] * 1e3:+,.0f} ms (other sessions, not a bar)")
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
