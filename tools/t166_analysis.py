#!/usr/bin/env python3
"""T166 -- slide 4's SSD cells on the fixed copy: Llama-2's SSD load at busy, overloaded and a batch of 8.

    tools/t166_analysis.py lm_c5 [lm_d5 ...]

REGISTERED 2026-10-15, before any arm ran (docs/notes/t166_ssd_cells_fixed_copy_2026-10-15.md).

  Arms <prefix>l_s8b4 (busy), <prefix>l_s32b4 (overloaded), <prefix>l_s32b8 (a batch of 8): T144's coin cell, disk on, the page
    cache evicted, RLKV_FUSED_COPY_FIX=1. The cell: LMCache's own per-request "Retrieved ... cost" on loaded hits with no CPU part,
    us per token, the slower rank, pooled over the sessions: mean / P90 / max. VALID per arm: T160's SSD checks (banked, the
    evictor evicted, the device served at least 0.80 of the loaded SSD bytes, at least 15 loads) and the fix's banner in the serve log.
  A re-measurement, no verdict: each cell is reported beside the cell slide 4 carried, timed on LMCache's own copy (T144 busy 655,
    T136 overloaded 667 with the page cache on, T160's batch of 8 691); the expected difference is about one copy at the link,
    +10 to +20 us per token.
"""
import argparse
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t149_analysis as X    # noqa: E402  (_serve_text)
import t160_analysis as S    # noqa: E402  (ssd_arm: T160's SSD validity; summary)

CELLS = (("s8b4", "busy", 655), ("s32b4", "overloaded", 667), ("s32b8", "batch of 8", 691))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def arm_cell(prefix, state, root=None):
    arm = f"{prefix}l_{state}"
    a = S.ssd_arm(arm, root)
    bad = list(a["bad"])
    if "not banked" not in bad and "RLKV FUSED COPY FIX ACTIVE" not in X._serve_text(arm, root):
        bad.append("the fused-copy fix's banner is not in the serve log")
    return arm, a["ssd"], a["share"], bad


def report(prefixes, root=None, out=print):
    out(f"T166 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    cells = {}
    for state, name, before in CELLS:
        pooled = []
        for p in prefixes:
            arm, v, share, bad = arm_cell(p, state, root)
            if bad:
                out(f"  {arm}: INVALID -- {'; '.join(bad)}")
                continue
            s = S.summary(v)
            out(f"  {arm}: {s[0]:,.0f} / {s[1]:,.0f}, max {s[2]:,.0f} us per token (n = {s[3]}); the device served {share:.2f}")
            pooled += v
        s = S.summary(pooled)
        cells[state] = s
        out(f"== {name}: " + (f"{s[0]:,.0f} / {s[1]:,.0f}, max {s[2]:,.0f} us per token (n = {s[3]}); on LMCache's copy {before} "
                              f"(difference {s[0] - before:+,.0f})" if s else "n/a"))
    return cells


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    report(a.prefixes, a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
