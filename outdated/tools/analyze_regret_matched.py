#!/usr/bin/env python3
"""Compare regret_rate across arms at a MATCHED number of eviction calls.

Why this exists. `regret_rate` is cumulative: it starts near 0.23 on a cold
tier and climbs monotonically to ~0.71 as the tier saturates and the policy
starts re-evicting blocks that are still wanted. Measured on the hiloc1200
warmup arm:

    evict_calls    217 -> regret_rate 0.233
                 13399                0.438
                 24392                0.556
                 37878                0.612
                 53235                0.664
                 66483                0.699

So the END-OF-RUN value is a function of how many evictions the arm happened
to perform, not only of how well it chose. Arms with different hit rates make
different numbers of inserts and therefore different numbers of evictions, so
comparing final values silently mixes "chose better" with "evicted less".

This reads the RLKV-STATS series out of each arm's server log and reports
regret_rate at a common evict_calls point (the largest count reached by every
arm), linearly interpolated between the two bracketing samples.

Usage:
    analyze_regret_matched.py logs/serve_standard_lru_a1_lru.log ...
    analyze_regret_matched.py --dir logs --run hiloc_learned
"""

from __future__ import annotations

import argparse
import os
import re
import sys

FIELD = re.compile(r"\b(\w+)=([0-9.]+)")


def series(path: str, fields=("evict_calls", "regret_rate")):
    """Extract (evict_calls, regret_rate, ...) samples from RLKV-STATS lines."""
    out = []
    with open(path, errors="replace") as fh:
        for line in fh:
            if "RLKV-STATS" not in line:
                continue
            kv = dict(FIELD.findall(line))
            try:
                out.append(tuple(float(kv[f]) for f in fields))
            except KeyError:
                continue
    out.sort(key=lambda r: r[0])
    return out


def at(samples, x):
    """Linear interpolation of y at evict_calls == x. None if out of range."""
    if not samples or x < samples[0][0] or x > samples[-1][0]:
        return None
    prev = samples[0]
    for cur in samples:
        if cur[0] >= x:
            if cur[0] == prev[0]:
                return cur[1]
            w = (x - prev[0]) / (cur[0] - prev[0])
            return prev[1] + w * (cur[1] - prev[1])
        prev = cur
    return samples[-1][1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("logs", nargs="*", help="server logs, one per arm")
    ap.add_argument("--dir", default="logs")
    ap.add_argument("--run", help="glob arms by run tag, e.g. hiloc_learned arms")
    args = ap.parse_args()

    paths = list(args.logs)
    if args.run:
        import glob

        for tag in ("warmup", "a1_lru", "m_single", "m_loo", "a2_lru"):
            paths += sorted(glob.glob(os.path.join(args.dir, f"serve_*_{tag}.log")))
    paths = [p for p in dict.fromkeys(paths) if os.path.exists(p)]
    if not paths:
        print("no logs found", file=sys.stderr)
        return 1

    arms = [(os.path.basename(p), series(p)) for p in paths]
    arms = [(n, s) for n, s in arms if s]
    if not arms:
        print("no RLKV-STATS samples in any log", file=sys.stderr)
        return 1

    common = min(s[-1][0] for _, s in arms)

    print(f"{'arm':<44}{'final_ec':>10}{'final_rr':>10}"
          f"{'rr@' + str(int(common)):>14}")
    base = None
    for name, s in arms:
        m = at(s, common)
        d = ""
        if m is not None:
            if base is None:
                base = m
            else:
                d = f"   {(m - base) * 100:+.2f}pp vs first"
        print(f"{name:<44}{s[-1][0]:>10.0f}{s[-1][1]:>10.3f}"
              f"{(m if m is not None else float('nan')):>14.3f}{d}")
    print()
    print(f"  Matched at evict_calls={common:.0f} (the largest count all arms reached).")
    print("  LOWER regret_rate is better. A TTFT win with no movement here is an")
    print("  artifact -- this project has produced three and retracted all three.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
