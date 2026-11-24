#!/usr/bin/env python3
"""T145 -- the Llama-2 coin with the drive idle between requests: T144's long-hit light cell at 15 s, paired with its 8 s twin.

    tools/t145_analysis.py [--root DIR]        (reads lm_n1 / lm_n2 and their twins lm_m1 / lm_m2)

REGISTERED 2026-10-06, before any arm ran (docs/notes/t145_llama2_idle_coin_2026-10-06.md).

Why. In T144's session m1 the short-hit light cell tied (g -15 us per hit token; LMCache's retrieve 145 against a recompute
  price of 146) and the long-hit light cell did not: g +91 [+71, +111], retrieve 327. A long-hit request stores up to 3.5 GB
  and requests were issued 8 s apart: the drive was still writing when the next load arrived. T145 runs that cell with 15 s
  between requests, with T144's own coin seeds: the coin is keyed on the request and the seed, so arm lm_n<k>l_s0b4 loads
  exactly the requests lm_m<k>l_s1b4 loaded. A coin session is one draw; each pair shares its draw.

  Per pair (k = 1 seed 151, k = 2 seed 152), on the requests that are SSD hits in both arms:
    paired contrast = mean over loaded hits of (TTFT at 15 s - TTFT at 8 s) - the same mean over recomputed hits, with its
    interval from the two groups' variances of the per-request differences; per hit token it is the change in g.
  CONFIRMS "the gap left at 8 s was the drive still storing": in BOTH pairs the paired contrast is wholly below zero.
  REFUTES it: in BOTH pairs the paired contrast is not below zero (its interval includes zero or lies above) -- the
    long-hit gap at a light load is not the drive's unfinished store.
  INCONCLUSIVE otherwise.
  Reported, not judged: g at 15 s by T144's own cut -- a FLIP (wholly below zero: loading faster on Llama-2), a TIE (the
    interval includes zero) or still above; LMCache's retrieve cost per token in both arms (the drive's floor is 86 us).
  VALID: all four arms valid as T144's light arms (T136's coin validity, at least 15 SSD hits per coin side, the evictor
    evicted, the device read at least 0.8 of the SSD bytes loaded) and at least MIN_PAIRED requests per coin side in a pair.
"""
from __future__ import annotations

import argparse
import os
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import t136_analysis as A  # noqa: E402
import t143_analysis as D  # noqa: E402
import t144_analysis as T4  # noqa: E402

PAIRS = (("lm_n1", "lm_m1", 151), ("lm_n2", "lm_m2", 152))
MIN_PAIRED = 30

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def idle_cell(prefix):
    return (f"{prefix}l_s0b4", "l", "hiloc4800L", "s0", 4)


def light_cell(prefix):
    return [c for c in T4.cells(prefix) if c[1] == "l" and c[3] == T4.LIGHT][0]


def ssd_by_rid(r):
    """{rid: (heads, ttft_ms, hit tokens)} for the hits with SSD chunks."""
    out = {}
    for rid, d in r["dec"].items():
        t = r["feed"].get(rid)
        if t is not None and d["beyond"] > 0 and d["hS"] > 0:
            out[rid] = (d["heads"], t * 1e3, d["beyond"])
    return out


def paired(r15, r8):
    """(contrast ms, lo, hi, per-token contrast us, n loaded, n recomputed) over requests that are SSD hits with the same coin
    side in both arms; None under MIN_PAIRED per side."""
    a, b = ssd_by_rid(r15), ssd_by_rid(r8)
    dl, dr, tok = [], [], []
    for rid in a.keys() & b.keys():
        if a[rid][0] != b[rid][0]:
            continue                                   # cannot happen with one seed; never silently pooled if it does
        (dl if a[rid][0] else dr).append(a[rid][1] - b[rid][1]); tok.append(a[rid][2])
    if len(dl) < MIN_PAIRED or len(dr) < MIN_PAIRED:
        return None
    c = st.mean(dl) - st.mean(dr)
    se = (st.variance(dl) / len(dl) + st.variance(dr) / len(dr)) ** 0.5
    return c, c - 1.96 * se, c + 1.96 * se, 1000.0 * c / st.mean(tok), len(dl), len(dr)


def pair_state(x):
    if x is None:
        return None
    return "below" if x[2] < 0 else "not below"


def idle_state(g):
    """T144's own cut on the 15 s arm's g: 'flip' / 'tie' / 'above'."""
    if g is None:
        return None
    return "flip" if g[5] < 0 else ("tie" if g[4] <= 0 else "above")


def verdict(states):
    if len(states) < 2 or any(s is None for s in states):
        return "INCONCLUSIVE"
    if all(s == "below" for s in states):
        return "CONFIRMS -- the gap left at 8 s was the drive still storing"
    if all(s == "not below" for s in states):
        return "REFUTES -- 15 s between requests does not move the long-hit gap"
    return "INCONCLUSIVE"


def arm_problems(r, root):
    bad = []
    if not r["banked"]:
        return [f"{r['arm']} not banked"]
    if D.diff(D.ssd_rows(r)) is None:
        bad.append(f"{r['arm']} has fewer than {D.MIN_SSD} SSD hits on a coin side")
    if not D.evictor_evicted(r["arm"], root):
        bad.append(f"{r['arm']}: the page-cache evictor did not run or evicted nothing")
    ds = D.device_share(r, root)
    if ds is None or ds[2] < D.DEVICE_SHARE_FLOOR:
        bad.append(f"{r['arm']}: device share " + ("unknown" if ds is None else f"{ds[2]:.2f} < {D.DEVICE_SHARE_FLOOR}"))
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None, help="a copy of results/ and logs/; default: this repository")
    a = ap.parse_args(argv)
    print("(T145) REGISTERED " + REGISTRATION + "\n")
    states, valid, done = [], True, 0
    for idle, light, seed in PAIRS:
        r15, r8 = A.read_arm(idle_cell(idle), a.root), A.read_arm(light_cell(light), a.root)
        if not r15["banked"]:
            print(f"  seed {seed}: {r15['arm']} not banked yet"); states.append(None); continue
        done += 1
        _, bad = A.validity([r15, r8])
        bad += arm_problems(r15, a.root) + arm_problems(r8, a.root)
        x = paired(r15, r8) if r8["banked"] else None
        if x is None:
            bad.append(f"seed {seed}: fewer than {MIN_PAIRED} paired SSD hits on a coin side")
        g15, g8 = T4.gap(D.ssd_rows(r15)), (T4.gap(D.ssd_rows(r8)) if r8["banked"] else None)
        u15, u8 = D.retrieve_us_per_token(r15, a.root), (D.retrieve_us_per_token(r8, a.root) if r8["banked"] else None)
        fmt = lambda g: "-" if g is None else f"{g[0]:+.0f} [{g[1]:+.0f}, {g[2]:+.0f}]"       # noqa: E731
        print(f"  seed {seed}: g at 8 s {fmt(g8)} us/token (retrieve {u8 or 0:.0f}, p {r8['sched']['p_us'] if r8['banked'] else '-'})"
              f"  ->  g at 15 s {fmt(g15)} (retrieve {u15 or 0:.0f}, p {r15['sched']['p_us']}): {idle_state(g15)}")
        print("            paired contrast (15 s - 8 s, loaded - recomputed): "
              + ("-" if x is None else f"{x[0]:+,.0f} ms [{x[1]:+,.0f}, {x[2]:+,.0f}] = {x[3]:+.0f} us per hit token ({x[4]}/{x[5]} paired) -> {pair_state(x)}"))
        if bad:
            valid = False
            print("            INVALID: " + "; ".join(dict.fromkeys(bad)))
        states.append(pair_state(x))
    v = verdict(states)
    if done < 2:
        v = "PENDING (the verdict needs both pairs)"
    print(f"\nVERDICT: {v if valid else 'NOT JUDGED -- an arm is INVALID'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
