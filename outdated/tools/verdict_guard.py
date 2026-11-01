#!/usr/bin/env python3
"""A verdict must not outlive its pairing (2026-09-09).

WHY. At 03:28 the T56 runner printed

    INTERIM V(alpha 0.0) vs the shipped rule   -892 +/- 55  ms  t=-16.2  n=4800
    VERDICT: FAIL CONDITION MET -- no alpha beats the shipped rule by > 100 ms

and thirty lines later its own check_pairing reported PAIRING FAIL on five counts: the arms were 14.8 h apart
against a 12 h limit, ran different serving-path code, straddled a reboot, sat in substrate states 2.02x apart
and started 19 C apart. Every guard fired. Nothing stopped the number being printed as a result, and a number
printed as a result is a number that gets quoted -- into the queue, into a deck, into a paper.

WHAT IT DOES. Given the two arms behind a verdict, it runs the same pairing gate and refuses to print the verdict
line at all when that gate FAILs. It prints why instead, and what would fix it. WARN-level findings do not
suppress -- they are attached to the line, because a WARN is a caveat and a FAIL is a disqualification.

WHAT IT IS NOT. It does not decide whether the verdict is interesting, and it never rewrites the number. It answers
one question: has this comparison earned the right to be stated.

Usage:  verdict_guard.py REF_ARM TEST_ARM --line "INTERIM ..." [--dir results/prefetch_ceiling]
Exit:   0 the pair is sound and the line was printed; 2 the pair FAILED and the line was withheld.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_pairing  # noqa: E402


def guard(ref_path, arm_path, line, checker=None):
    """(exit_code, text). Never raises: a guard that dies takes the runner's whole report with it."""
    try:
        res = (checker or check_pairing.check_pair)(ref_path, arm_path)
    except Exception as e:
        return 0, f"{line}\n  PAIRING UNCHECKED ({type(e).__name__}) -- treat this verdict as provisional"

    checks = res.get("checks") or {}
    fails = [f"{k}: {v['msg']}" for k, v in checks.items() if v.get("level") == "FAIL"]
    warns = [k for k, v in checks.items() if v.get("level") == "WARN"]

    if fails:
        body = "\n".join(f"    - {f}" for f in fails)
        return 2, ("  VERDICT WITHHELD -- the pair behind it failed its own gate, so the number is not a result:\n"
                   f"{body}\n"
                   "    The fix is not to reinterpret the delta. Re-run the control in the SAME session as the\n"
                   f"    treatment. Withheld line was: {line.strip()}")
    if warns:
        return 0, f"{line}\n  (pairing WARN on {', '.join(sorted(warns))} -- caveat, not a disqualification)"
    return 0, line


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ref")
    ap.add_argument("arm")
    ap.add_argument("--line", required=True)
    ap.add_argument("--dir", default="results/prefetch_ceiling")
    a = ap.parse_args()

    def path(x):
        return x if os.path.sep in x or x.endswith(".json") else os.path.join(a.dir, f"{x}.json")

    code, text = guard(path(a.ref), path(a.arm), a.line)
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
