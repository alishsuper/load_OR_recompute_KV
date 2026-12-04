#!/usr/bin/env python3
"""The running answer of a long session, priced at every arm boundary instead of at the end (2026-09-07 23:15).

WHY. T56 is a four-arm sweep: ~10 hours, one variable per arm. Its mechanism checks already fire at request 300 of every
arm (tools/effect_gate.py -- the coefficient reached the engine, the rule is deciding, the tier is not full). What they
cannot see is the NUMBER: an arm can be mechanically perfect and still be measured against a reference that is wrong,
and that only shows in a paired comparison. Waiting for the end means learning it after ten hours of GPU time.

WHAT IT DOES. Pairs two banked arms on request index, reports mean(REF - ARM) with its standard error and t, and appends
the line to a running markdown file the hourly report can read. With --expect-min it also ASSERTS: a comparison whose
value falls under the floor exits 3, which lets a runner stop a session whose reference arm is not what it claims to be
(T56's use: alpha 1.0 IS the shipped wait rule, which T30 banked at +2,818 ms against always-fetch; a session that
cannot reproduce that sign would compare its two swept arms against a broken reference).

SIGN. delta = TTFT(REF) - TTFT(ARM), so POSITIVE means ARM is faster than REF -- the same convention the runners' final
V() uses, deliberately, so the interim line and the final line cannot disagree in sign.

Exit codes: 0 fine, 3 the expectation floor was missed, 4 cannot compute (an arm has no rows, or they do not overlap).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics as st
import sys


def rows(path):
    """index -> ttft seconds, for the rows that actually answered."""
    with open(path) as fh:
        d = json.load(fh)
    return {r["index"]: r["ttft"] for r in d.get("results", [])
            if not r.get("error") and r.get("ttft") is not None}


def paired(arm_rows, ref_rows):
    common = sorted(set(arm_rows) & set(ref_rows))
    if len(common) < 2:
        return None
    d = [ref_rows[i] - arm_rows[i] for i in common]
    m = st.mean(d)
    se = st.stdev(d) / math.sqrt(len(d))
    return m * 1000.0, se * 1000.0, len(d)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("arm")
    ap.add_argument("ref")
    ap.add_argument("--label", default=None)
    ap.add_argument("--dir", default="results/prefetch_ceiling")
    ap.add_argument("--out", default=None, help="markdown file to append the running table to")
    ap.add_argument("--expect-min", type=float, default=None,
                    help="floor in ms; a value under it exits 3 so the caller can stop the session")
    ap.add_argument("--stamp", default=None, help="timestamp to write (default: now)")
    a = ap.parse_args()

    label = a.label or f"{a.arm} vs {a.ref}"
    try:
        ar, rr = rows(os.path.join(a.dir, f"{a.arm}.json")), rows(os.path.join(a.dir, f"{a.ref}.json"))
    except (OSError, ValueError, KeyError) as e:
        print(f"INTERIM {label}: cannot compute -- {type(e).__name__}: {e}")
        return 4
    p = paired(ar, rr)
    if p is None:
        print(f"INTERIM {label}: cannot compute -- {len(ar)} and {len(rr)} rows share fewer than 2 indices")
        return 4
    m, se, n = p
    t = m / se if se else float("inf")
    floor = "" if a.expect_min is None else f"   floor +{a.expect_min:.0f}"
    verdict = "" if a.expect_min is None else ("   OK" if m >= a.expect_min else "   BELOW THE FLOOR")
    line = f"{label:<46}{m:>+8.0f} +/- {se:<5.0f} ms  t={t:>+5.1f}  n={n}{floor}{verdict}"
    print(f"INTERIM {line}")
    if a.out:
        stamp = a.stamp or __import__("datetime").datetime.now().strftime("%m-%d %H:%M")
        new = not os.path.exists(a.out)
        with open(a.out, "a") as fh:
            if new:
                fh.write("# interim verdicts (delta = TTFT(ref) - TTFT(arm); + means the arm is faster)\n\n")
            fh.write(f"- `{stamp}` {line}\n")
    if a.expect_min is not None and m < a.expect_min:
        print(f"INTERIM EXPECTATION MISSED: {label} is {m:+.0f} ms, under the +{a.expect_min:.0f} ms floor")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
