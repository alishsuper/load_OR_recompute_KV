"""
bench_policy_latency.py -- can the RL policy afford to run on the hot path?

WHY THIS RUNS BEFORE ANY TRAINING. Bug #1 of this project was hot-path
ranking cost, and it did not look like a performance bug: `evict()` converted
every evictable key to hex and built several 9,362-element structures per
call, the scheduler starved, and only 32/100 requests completed. EVERY policy
failed identically -- including standard_lru, whose ranking is a no-op reorder
-- which reads exactly like "no policy helps" rather than "the plumbing is too
slow". A learned policy is strictly more expensive than that reorder, so the
budget has to be established first, not diagnosed afterwards.

THE BUDGET, from the n=1200 settle run (`logs/serve_*_s1200.log`):
    30,298  DRAM evict() calls, each ranking up to 256 candidates
   448,350  SSD stores, each potentially triggering _enforce_capacity
     6,221  scheduler steps
     1,755  seconds of wall clock
So call volume is ~30k-130k rankings per run. Holding added time under ~1% of
wall clock (17.5s) means staying under roughly 150-300us per ranking call.
That is the number to beat.

Both halves are measured, because the model is not obviously the expensive
one: `extract_features` is pure Python doing a dict lookup and two log1p per
candidate, 256 times per call.

Usage: PYTHONPATH=. .venv/bin/python3 bench_policy_latency.py
"""
from __future__ import annotations

import time

import numpy as np

from rl_env import N_FEATURES, extract_features
from tier_tracker import Tier, TierTracker

N_CANDIDATES = 256
# MEASURED, not guessed. From logs/serve_standard_lru_s1200.log:
#   30,298  DRAM evict() calls
#    6,221  scheduler steps, which bounds SSD _enforce_capacity -- it is
#           called from exactly one site, inside get_finished_jobs
# so ~36.5k rankings per 1,200-request run. An earlier version of this file
# assumed SSD enforcement fired per store (448,350 of them) and put the
# ceiling at 130k, which made a perfectly affordable policy read as TIGHT.
# The high column keeps 2x headroom for configs under more eviction pressure.
CALLS_LOW, CALLS_HIGH = 36_500, 73_000
RUN_SECONDS = 1755.0
BUDGET_FRACTION = 0.01


def build_state(n_blocks: int = 27_000):
    tracker = TierTracker({Tier.SSD: n_blocks})
    keys = [f"{i:064x}" for i in range(n_blocks)]
    for k in keys:
        tracker.on_store(k, Tier.SSD, 1)
    # Realistic hit skew: a minority of blocks carry most of the accesses.
    for i in range(0, n_blocks, 7):
        for _ in range(i % 5):
            tracker.lookup(keys[i], record=True)
    candidates = keys[:N_CANDIDATES]
    # ~7% of candidates queued, matching the measured high-locality density.
    needed = {k: (i % 4, i * 3) for i, k in enumerate(candidates[::14])}
    return tracker, candidates, needed


def timed(fn, iters: int) -> float:
    fn()                                    # warm caches / JIT
    t0 = time.perf_counter()
    for _ in range(iters):
        fn()
    return (time.perf_counter() - t0) / iters * 1e6      # microseconds


def report(label: str, us: float) -> None:
    lo = us * CALLS_LOW / 1e6
    hi = us * CALLS_HIGH / 1e6
    budget = RUN_SECONDS * BUDGET_FRACTION
    verdict = "OK" if hi <= budget else ("TIGHT" if lo <= budget else "TOO SLOW")
    print(f"{label:<34} {us:>9.1f}us {lo:>8.1f}s {hi:>8.1f}s   {verdict}")


def main() -> None:
    tracker, candidates, needed = build_state()
    print(f"{N_CANDIDATES} candidates/call, {N_FEATURES} features, "
          f"tracker holding {len(tracker)} blocks")
    print(f"budget: {RUN_SECONDS * BUDGET_FRACTION:.1f}s added over a "
          f"{RUN_SECONDS:.0f}s run ({BUDGET_FRACTION:.0%})\n")
    print(f"{'stage':<34} {'per call':>11} {'@30k':>8} {'@130k':>8}   verdict")
    print("-" * 76)

    report("extract_features (pure python)",
           timed(lambda: extract_features(candidates, tracker, needed,
                                          now=10_000, queue_depth=4), 300))

    feats = extract_features(candidates, tracker, needed, now=10_000,
                             queue_depth=4)
    report("  + list->np.array conversion",
           timed(lambda: np.asarray(feats, dtype=np.float32), 2000))

    X = np.asarray(feats, dtype=np.float32)
    w = np.random.randn(N_FEATURES).astype(np.float32)
    report("linear scoring (numpy)", timed(lambda: X @ w, 5000))

    W1 = np.random.randn(N_FEATURES, 32).astype(np.float32)
    b1 = np.random.randn(32).astype(np.float32)
    W2 = np.random.randn(32).astype(np.float32)
    report("MLP 8-32-1 (numpy)",
           timed(lambda: np.maximum(X @ W1 + b1, 0) @ W2, 5000))

    W1b = np.random.randn(N_FEATURES, 128).astype(np.float32)
    b1b = np.random.randn(128).astype(np.float32)
    W2b = np.random.randn(128, 64).astype(np.float32)
    b2b = np.random.randn(64).astype(np.float32)
    W3b = np.random.randn(64).astype(np.float32)
    report("MLP 8-128-64-1 (numpy)",
           timed(lambda: np.maximum(
               np.maximum(X @ W1b + b1b, 0) @ W2b + b2b, 0) @ W3b, 2000))

    report("argsort of scores", timed(lambda: np.argsort(X @ w), 5000))

    try:
        import torch
        torch.set_num_threads(1)        # never contend with the engine
        tX = torch.from_numpy(X)
        net = torch.nn.Sequential(torch.nn.Linear(N_FEATURES, 32),
                                  torch.nn.ReLU(), torch.nn.Linear(32, 1))
        net.eval()
        with torch.inference_mode():
            report("MLP 8-32-1 (torch cpu, 1 thread)",
                   timed(lambda: net(tX), 2000))
    except ImportError:
        print("torch not available; skipping")

    print("\nRead the END-TO-END row, not the model row: a policy pays "
          "feature\nextraction + conversion + forward + sort on every call.")
    total = (timed(lambda: extract_features(candidates, tracker, needed,
                                            now=10_000, queue_depth=4), 300)
             + timed(lambda: np.asarray(feats, dtype=np.float32), 2000)
             + timed(lambda: np.argsort(
                 np.maximum(X @ W1 + b1, 0) @ W2), 5000))
    print()
    report("END-TO-END (features+MLP+sort)", total)


if __name__ == "__main__":
    main()
