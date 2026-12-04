#!/usr/bin/env python3
"""Preflight assertion: refuse to start an engine that could wedge a shared box.

The 08-24 failure was pure arithmetic -- LMCACHE_MAX_LOCAL_CPU_SIZE is applied PER WORKER,
so 65 GB with TP=2 requested 130 GB of PINNED memory on a 188 GB machine. Pinned pages are
unreclaimable, so the kernel could not recover and the machine had to be rebooted by hand.

This makes that class of mistake impossible to commit silently: it multiplies the declared
per-worker cache by the tensor-parallel degree, adds model weights, and refuses if the
total exceeds a safe fraction of MemAvailable.

Usage: check_mem_budget.py --cpu-gb 32 --tp 2 [--model-gb 13.5] [--max-frac 0.6]
Exit 0 = safe, 1 = refuse.
"""
import argparse
import sys


def mem_available_gb() -> float:
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemAvailable"):
                return int(line.split()[1]) / 1024 / 1024
    raise RuntimeError("MemAvailable not found in /proc/meminfo")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--cpu-gb", type=float, required=True,
                   help="per-worker host cache size (e.g. LMCACHE_MAX_LOCAL_CPU_SIZE)")
    p.add_argument("--tp", type=int, required=True, help="tensor-parallel degree")
    p.add_argument("--model-gb", type=float, default=13.5,
                   help="model weights per worker copy in host RAM during load")
    p.add_argument("--max-frac", type=float, default=0.6,
                   help="refuse if the demand exceeds this fraction of MemAvailable")
    a = p.parse_args()

    avail = mem_available_gb()
    pinned = a.cpu_gb * a.tp
    total = pinned + a.model_gb * a.tp
    budget = avail * a.max_frac

    print(f"MEM BUDGET: {a.cpu_gb:.0f} GB/worker x TP={a.tp} = {pinned:.0f} GB pinned "
          f"+ {a.model_gb * a.tp:.0f} GB weights = {total:.0f} GB")
    print(f"            MemAvailable {avail:.0f} GB; ceiling {a.max_frac:.0%} = {budget:.0f} GB")
    if total > budget:
        print(f"REFUSED: {total:.0f} GB exceeds the {budget:.0f} GB ceiling. "
              f"Pinned memory is unreclaimable -- this is how the box wedged on 08-24.")
        return 1
    print("OK: within budget")
    return 0


if __name__ == "__main__":
    sys.exit(main())
