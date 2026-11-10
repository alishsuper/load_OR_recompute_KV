#!/usr/bin/env python3
"""T168 -- T155b on the fixed copy: the rule against both fixed policies on a drive whose state changes, every arm on T163's copy.

    tools/t168_analysis.py lm_o5            (one session)
    tools/t168_analysis.py lm_o5 lm_o6      (the registered verdict)

REGISTERED 2026-10-16, before any arm ran (docs/notes/t168_cotenant_fixed_copy_2026-10-16.md).

  T155b's design, arms, phases, verdict and bar unchanged (tools/t155_analysis.py), with RLKV_FUSED_COPY_FIX=1 in every arm:
    never-load (qn), LMCache as shipped (qa), the rule + its one-chunk probe (qz); Qwen2.5, the busy load, 1,000 requests, the page
    cache evicted, the co-tenant writer at full speed on completions 250-499 and 750-999.
  d = mean TTFT(the rule) - min(mean TTFT(never-load), mean TTFT(always-load)), ms, per session.
  CONFIRMS "the rule beats both fixed policies when the drive's state changes" if d < -300 ms in EVERY valid session (two at
    least); REFUTES if d >= -300 ms in every valid session; INCONCLUSIVE otherwise.
  VALID per session: T155b's conditions, and the fused-copy fix's banner in every arm's serve log.
  Reported beside it: T155b's d on LMCache's copy (o3 -1,297 ms, o4 -1,366 ms) for comparison, not judged.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t155_analysis as T  # noqa: E402

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()
T155B_D = {"lm_o3": -1297, "lm_o4": -1366}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    print("(T168) REGISTERED " + REGISTRATION)
    ds = [T.session(p, a.root, require_fix=True) for p in a.prefixes]
    print(f"\nVERDICT: {T.verdict(ds)}")
    print("T155b on LMCache's copy, for comparison: " + ", ".join(f"{k} d = {v:+,} ms" for k, v in T155B_D.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
