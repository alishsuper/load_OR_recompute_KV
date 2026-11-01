#!/usr/bin/env python3
"""Compare GPU duty cycles across arms — does a tier-ON arm idle more than its bypass twin?

The question this exists to answer: the PCIe dose showed the same ~100 ms/request of
transfer costing Llama 4,238 ms of TTFT (42.8x amplification) and Qwen 151 ms (2.2x).
That is an overlap asymmetry -- transfer hides behind compute on one and not the other.
Idle fraction measures it directly.

READ THE MEMORY COLUMN, NOT JUST SM. A sample with sm=0 and mem>0 is the GPU waiting on
a transfer that IS in flight -- the copy engine is working, overlap is simply not
available at that instant. A sample with sm=0 AND mem=0 is the device doing nothing at
all: blocked on the host, on disk, or on a peer. Only the second is a stall in the sense
that matters, and conflating them would make every arm look equally bad.

Usage:  .venv/bin/python tools/idle_report.py [arm ...]
"""
import glob
import os
import sys


def load(arm):
    p = f"logs/idle_{arm}.csv"
    if not os.path.exists(p):
        return None
    per = {}
    with open(p) as f:
        next(f, None)
        for line in f:
            parts = line.strip().split(",")
            if len(parts) != 4:
                continue
            try:
                gpu, sm, mem = int(parts[1]), int(parts[2]), int(parts[3])
            except ValueError:
                continue
            per.setdefault(gpu, []).append((sm, mem))
    return per or None


def summarise(arm):
    per = load(arm)
    if not per:
        return None
    out = []
    for gpu in sorted(per):
        s = per[gpu]
        n = len(s)
        busy = sum(1 for sm, _ in s if sm >= 99)
        stall = sum(1 for sm, mem in s if sm == 0 and mem == 0)
        wait = sum(1 for sm, mem in s if sm == 0 and mem > 0)
        out.append({"gpu": gpu, "n": n,
                    "busy": busy / n * 100, "stall": stall / n * 100,
                    "wait": wait / n * 100,
                    "mean_sm": sum(sm for sm, _ in s) / n})
    return out


def main(arms):
    if not arms:
        arms = sorted(os.path.basename(p)[5:-4]
                      for p in glob.glob("logs/idle_*.csv"))
    if not arms:
        print("no idle_*.csv found — the sampler has not run yet")
        return
    print("GPU DUTY CYCLE PER ARM  (samples at 250 ms)\n")
    print(f"{'arm':<20}{'gpu':>4}{'n':>8}{'mean SM':>9}"
          f"{'busy>=99%':>11}{'STALLED':>10}{'wait-xfer':>11}")
    for a in arms:
        rows = summarise(a)
        if not rows:
            print(f"{a:<20}  (no samples)")
            continue
        for r in rows:
            print(f"{a:<20}{r['gpu']:>4}{r['n']:>8}{r['mean_sm']:>8.1f}%"
                  f"{r['busy']:>10.1f}%{r['stall']:>9.1f}%{r['wait']:>10.1f}%")
    print("""
  STALLED   = sm 0 AND mem 0: neither computing nor moving data. Blocked off-GPU.
  wait-xfer = sm 0 AND mem >0: idle SMs while a transfer is in flight. Expected, benign.

  The comparison that matters is a tier-ON arm against its BYPASS TWIN. A higher STALLED
  fraction on the keep arm is the overlap failure, measured. Similar fractions mean the
  tier is not what the GPU is waiting for, and this lead closes.""")


if __name__ == "__main__":
    main(sys.argv[1:])
