#!/usr/bin/env python3
"""T210 -- LMCache as shipped at up to 16 and up to 32 offered, Llama-3: slide 21's two empty AS SHIPPED cells.

    tools/t210_analysis.py lm_r7 lm_u7

REGISTERED 2026-11-01, before any arm ran (docs/notes/t210_as_shipped_2026-11-01.md).

  T196's runner on its as-shipped arm only (scripts/t210_as_shipped.sh): LMCache loads every hit at admission, no rule of ours, the
  copy fix on; Llama-3-8B TP=2, B = 4, 1,000 requests of hiloc4800T3L, our copy; up to 16 offered (stoch_a_w16, ta_s16b4) then up to
  32 (stoch_a_w32, ta_s32b4). Sessions r7 (forward) and u7 (reverse).
  No bar: the task fills two cells of a column the user asked for; the rule-alone and preload cells beside them come from other
  sessions (T196's at up to 16, T199's at up to 32), so a difference across them is reported, never judged.
  Expectation, stated before the run: as shipped lands near the rule alone at both loads (the rule loads nearly every hit whole on
  Llama-3's quiet drive: T196 / T199 recomputed 17 or fewer of 1,000), so about 11.5 s at up to 16 and 25 s at up to 32; the preload
  stays 1.7-3.2 s ahead of both.
  VALID per arm: T167's checks (>= 900 answers, the copy fix's banner, no rule banner, min_retrieve_tokens 0), the effect gate PASS.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_rule_llama3_busy_overloaded as T7  # noqa: E402  (arm)

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
PREFIXES = ("lm_r7", "lm_u7")
LOADS = (("s16b4", "up to 16 offered"), ("s32b4", "up to 32 offered"))
SLIDE = {"s16b4": ("11.49", "9.75"), "s32b4": ("25.08", "21.91")}      # slide 21's rule-alone and preload cells (T196; T199), s


def session(prefix, state, root=None):
    a = T7.arm(prefix, "a", state, root, "t")
    if a["summary"] is None or a["bad"]:
        return None, a["bad"] or ["not banked"]
    t = T7.K._text(a["arm"], root)
    if "SCHED RULE ACTIVE" in t:
        return None, ["the rule's banner is in an as-shipped arm"]
    return a["summary"]["ttft_mean"] * 1e3, []


def report(prefixes=PREFIXES, root=None, out=print):
    out(f"T210 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    cells = {}
    for state, name in LOADS:
        ms = []
        for p in prefixes:
            m, bad = session(p, state, root)
            if m is None:
                out(f"  {p}{'t' + 'a'}_{state}: INVALID or not banked -- {'; '.join(bad)}"); continue
            out(f"  {p}ta_{state}: mean TTFT {m:,.0f} ms"); ms.append(m)
        if len(ms) == len(prefixes) and ms:
            mean = sum(ms) / len(ms) / 1e3; cells[state] = mean
            z, pv = (float(x) for x in SLIDE[state])
            out(f"  {name}: as shipped {mean:.2f} s (two-run mean); beside, slide 21's rule alone {z:.2f} and preload {pv:.2f} (other sessions): "
                f"as shipped - rule {mean - z:+.2f} s, as shipped - preload {mean - pv:+.2f} s")
        else:
            out(f"  {name}: PENDING")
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
