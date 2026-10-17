#!/usr/bin/env python3
"""T169 -- T_SSD seen on Qwen2.5: what a load started at arrival still costs at admission (T165's design on the other model).

    tools/t169_analysis.py lm_g7            (one session)
    tools/t169_analysis.py lm_g7 lm_h7      (the registered verdicts)

REGISTERED 2026-10-17, before any arm ran (docs/notes/t169_ssd_seen_qwen_2026-10-17.md).

  Per session <prefix>: <prefix>qa_s8b4 (every hit loaded at admission, no prefetch) and <prefix>qf_s8b4 (the same + T150's prefetch
    at arrival); Qwen2.5, the busy load, B = 4, 1,000 requests, hiloc4800, the page cache evicted, the fixed copy. Per request,
    joined by id: T_SSD (qa), SEEN (qf), W_q (qf), PREDICTED = max(0, T_SSD - W_q); us per hit token.
  T165's verdicts and bars, unchanged:
    (1) the wait hides the SSD load: CONFIRMS if mean SEEN <= 0.25 x mean T_SSD in both sessions; REFUTES if >= 0.75 x in both.
    (2) the model predicts the seen time: CONFIRMS if SEEN - PREDICTED lies within +/- 0.10 x T_SSD in both; REFUTES if wholly above.
  Reported beside them: T165 on Llama-2 (SEEN / T_SSD 0.80 and 0.77; SEEN - PREDICTED +360 and +354).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t165_analysis as T  # noqa: E402

REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args(argv)
    T.report(a.prefixes, a.root, phase="qwen", registration="T169 REGISTRATION: " + REGISTRATION.splitlines()[0])
    print("T165 on Llama-2, for comparison: SEEN / T_SSD 0.80 (a5) and 0.77 (b5); SEEN - PREDICTED +360 and +354 us per hit token")
    return 0


if __name__ == "__main__":
    sys.exit(main())
