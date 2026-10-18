#!/usr/bin/env python3
"""T174 -- Qwen2.5's SSD load at one request in flight and at a batch of 8, on our copy: slide 4.1's "not measured" cells.

    tools/t174_analysis.py lm_x9 [lm_y9 ...]

REGISTERED 2026-10-18, before any arm ran (docs/notes/t174_qwen_ssd_rest_2026-10-18.md).

  Arms <prefix>q_s0b4 (idle), <prefix>q_s1b4 (light), <prefix>q_s32b8 (a batch of 8): T173's SSD cell (the coin at 0.5, disk on, the
    page cache evicted, RLKV_FUSED_COPY_FIX=1). The cell: LMCache's own per-request "Retrieved ... cost" on loaded hits with no CPU
    part, us per token, pooled over the sessions: mean / P90 / max, and the mean over the 9.4 floor.
  VALID per arm: T173's checks (tools/t173_analysis.arm_cell): banked, the evictor ran, the device served >= 0.80 of the loaded SSD
    bytes, >= 15 loaded SSD hits, no Errno 28, the fix's banner.
  A measurement, no verdict: no earlier value exists for these cells on either copy. Beside them, T173's busy and overloaded cells
    (21.0 and 21.2).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import t160_analysis as S    # noqa: E402  (summary)
import t173_analysis as A    # noqa: E402  (arm_cell: T173's validity, the model's arm letter)

FLOOR = 9.4
CELLS = (("s0b4", "Qwen2.5 idle"), ("s1b4", "Qwen2.5 light"), ("s32b8", "Qwen2.5 batch of 8"))
REGISTRATION = __doc__.split("REGISTERED", 1)[1].strip()


def fmt(s):
    return f"{s[0]:.1f} / {s[1]:.1f}, max {s[2]:.1f} us per token (n = {s[3]}); {s[0] / FLOOR:.1f}x its floor of {FLOOR}" if s else "n/a"


def report(prefixes, root=None, out=print):
    out(f"T174 REGISTRATION: {REGISTRATION.splitlines()[0]}")
    cells = {}
    for state, name in CELLS:
        values = []
        for p in prefixes:
            arm, v, share, bad = A.arm_cell(p, "q", state, root)
            if bad:
                out(f"  {arm}: {'not banked' if bad == ['not banked'] else 'INVALID -- ' + '; '.join(bad)}")
                continue
            out(f"  {arm}: {fmt(S.summary(v))}; the device served {share:.2f}")
            values += v
        cells[state] = S.summary(values)
        out(f"== {name}: {fmt(cells[state])}")
    out("     beside them (T173, B = 4): busy 21.0 / 23.4, max 35.1; overloaded 21.2 / 24.1, max 36.5")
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
