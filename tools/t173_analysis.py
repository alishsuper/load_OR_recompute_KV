#!/usr/bin/env python3
"""T173 -- slide 4's last cells on LMCache's copy, re-timed on ours: Llama-2's SSD load idle and light, Qwen2.5's busy and overloaded.

    tools/t173_analysis.py lm_x8 [lm_y8 ...]

REGISTERED 2026-10-17, before any arm ran (docs/notes/t173_slide4_rest_fixed_copy_2026-10-17.md).

  Arms <prefix>l_s0b4 (idle), <prefix>l_s1b4 (light) on Llama-2; <prefix>q_s8b4 (busy), <prefix>q_s32b4 (overloaded) on Qwen2.5: T166's
    SSD cell (the coin at 0.5, disk on, the page cache evicted, RLKV_FUSED_COPY_FIX=1). The cell: LMCache's own per-request
    "Retrieved ... cost" on loaded hits with no CPU part, us per token, the slower rank, pooled over the sessions: mean / P90 / max.
    VALID per arm: T160's SSD checks (banked, the evictor ran, device share >= 0.80, >= 15 loaded SSD hits), no Errno 28 in the
    serve log, and the fix's banner in it (T166's arm_cell, with the model's arm letter).
  A re-measurement, no verdict: each cell beside the same cell on LMCache's copy, pooled over its two sessions and computed here from
    the banked arms with five_terms.read (as slide 4's were): T145 idle, T144 light (long hits), T143's long hits at B = 4 (slide 4's
    column; the Qwen2.5 card's 18 pools T143's eight arms per load, printed beside it).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import five_terms as F       # noqa: E402  (read: the per-request SSD load, as slide 4's cells)
import t149_analysis as X    # noqa: E402  (_serve_text)
import t160_analysis as S    # noqa: E402  (ssd_arm: T160's SSD validity; summary)

# (arm letter, cell, name, the same cell on LMCache's copy, the Qwen2.5 card's pool or None)
CELLS = (("l", "s0b4", "Llama-2 idle", ["lm_n1l_s0b4", "lm_n2l_s0b4"], None),
         ("l", "s1b4", "Llama-2 light", ["lm_m1l_s1b4", "lm_m2l_s1b4"], None),
         ("q", "s8b4", "Qwen2.5 busy", ["lm_k1ql_s8b4", "lm_k2ql_s8b4"], [f"lm_k{k}q{l}_s8b{b}" for k in (1, 2) for l in "sl" for b in (4, 8)]),
         ("q", "s32b4", "Qwen2.5 overloaded", ["lm_k1ql_s32b4", "lm_k2ql_s32b4"],
          [f"lm_k{k}q{l}_s32b{b}" for k in (1, 2) for l in "sl" for b in (4, 8)]))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def arm_cell(prefix, model, state, root=None):
    """(arm, values, device share, problems) -- T166's arm_cell on the model's arm letter, plus the Errno 28 check."""
    arm = f"{prefix}{model}_{state}"
    a = S.ssd_arm(arm, root)
    bad = list(a["bad"])
    if "not banked" not in bad:
        text = X._serve_text(arm, root)
        if "RLKV FUSED COPY FIX ACTIVE" not in text:
            bad.append("the fused-copy fix's banner is not in the serve log")
        if "Errno 28" in text:
            bad.append("Errno 28 in the serve log")
    return arm, a["ssd"], a["share"], bad


def pooled(arms, root=None):
    """summary of the per-request SSD loads pooled over banked arms (five_terms.read), or None."""
    v = []
    for a in arms:
        r = F.read(a, root)
        v += r["ssd"] if r else []
    return S.summary(v)


def fmt(s):
    return f"{s[0]:,.1f} / {s[1]:,.1f}, max {s[2]:,.1f} us per token (n = {s[3]})" if s else "n/a"


def report(prefixes, root=None, out=print):
    out(f"T173 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    cells = {}
    for model, state, name, before_arms, card_arms in CELLS:
        values = []
        for p in prefixes:
            arm, v, share, bad = arm_cell(p, model, state, root)
            if bad:
                out(f"  {arm}: {'not banked' if bad == ['not banked'] else 'INVALID -- ' + '; '.join(bad)}")
                continue
            out(f"  {arm}: {fmt(S.summary(v))}; the device served {share:.2f}")
            values += v
        now, before = S.summary(values), pooled(before_arms, root)
        cells[(model, state)] = (now, before)
        out(f"== {name}: {fmt(now)}")
        out(f"     on LMCache's copy ({', '.join(before_arms)}): {fmt(before)}"
            + (f"; difference of the means {now[0] - before[0]:+,.1f}" if now and before else ""))
        if card_arms:
            out(f"     the Qwen2.5 card's pool on LMCache's copy (T143, both lengths, B = 4 and 8): {fmt(pooled(card_arms, root))}")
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
