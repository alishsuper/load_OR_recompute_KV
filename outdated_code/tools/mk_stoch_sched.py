"""4A stochastic mixed-load schedule generator.

Emits a seeded, APERIODIC schedule of load regimes for bench_client's
index-locked machinery: segments of (count, workers) plus variable-length
pauses at segment boundaries. Index-locking is preserved -- the schedule is
a pure function of request index, so every arm sharing a seed sees the
identical offered-load sequence and paired per-index analysis stays valid
(the bb2 lesson).

Why aperiodic + variable pauses: with the fixed 96-cycle, "fire in the
pause" is a complete policy -- there is nothing to adapt to. Here, pause
lengths vary (some longer than the warm retention horizon: firing too early
self-evicts, the deep3 lesson), burst intensities vary (some bursts leave
no idle capacity: firing costs bystanders, the conservation-law lesson),
and trough segments vary in rate. A fixed threshold is wrong somewhere by
construction; the clairvoyant-vs-tuned-threshold gap ("adaptivity gap") is
the quantity 4A exists to measure.

Output:
  data/sched/<tag>.json        -- the schedule (clairvoyant arm + analysis)
  data/sched/<tag>_truth.json  -- per-index regime labels (analysis ONLY;
                                  no policy may read this)

Usage: mk_stoch_sched.py SEED N_REQUESTS OUT_TAG [WORKERS]
       WORKERS = "burst=32,mid=16,drain=4" -- the per-regime concurrency allowance.

A LOAD AXIS, added 2026-09-22. The worker levels are the only thing the RNG does not touch: it draws regime NAMES, segment
COUNTS and pause lengths, never the allowance. So the same SEED and N with different WORKERS emits a byte-identical pattern --
same segment boundaries, same regimes per index, same pauses -- at a different level, which is the one-variable load axis this
project's pairing rules want. It exists because `--concurrency` turned out NOT to be a load axis: the client's worker count is
capped per index by THIS file, so the T123 pilot's concurrency-16 arm never exceeded 8 in flight and duplicated its
concurrency-8 arm (measured 09-22: mean in flight 6.77 vs 6.76). To offer more load, raise the allowance here.
"""
import json
import os
import random
import sys

SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 20260814
N = int(sys.argv[2]) if len(sys.argv) > 2 else 4800
TAG = sys.argv[3] if len(sys.argv) > 3 else f"stoch_{SEED}"

# Regime palette. Counts are drawn per segment; workers is the concurrency
# allowance (matches RLKV_IPHASES semantics). "burst" saturates (no idle
# capacity -> warming is zero-sum there); "drain" is the engagement regime
# gate 2 proved warmable; pauses are the free-capacity windows.
REGIMES = {
    "burst":  {"workers": 8, "count": (60, 110), "weight": 0.45},
    "mid":    {"workers": 4, "count": (30, 70),  "weight": 0.25},
    "drain":  {"workers": 1, "count": (8, 20),   "weight": 0.30},
}
if len(sys.argv) > 4:                       # "burst=32,mid=16,drain=4": the level, not the pattern
    for part in sys.argv[4].split(","):
        name, _, val = part.partition("=")
        name = name.strip()
        if name not in REGIMES:
            sys.exit(f"unknown regime {name!r}; expected one of {sorted(REGIMES)}")
        REGIMES[name]["workers"] = int(val)
# Pause after a segment: probability and length range (seconds). Long
# pauses (> ~25s) exceed what a lead-12 warm survives at Qwen retention;
# the clairvoyant fires LATE inside them, a fixed rule fires at entry.
PAUSE_P = 0.55
PAUSE_S = (5.0, 35.0)

rng = random.Random(SEED)
names = list(REGIMES)
weights = [REGIMES[r]["weight"] for r in names]

segments = []       # [{start, count, workers, regime}]
pauses = []         # [{at_index, seconds}]  pause opens when cursor hits idx
truth = [None] * N  # per-index regime label
i = 0
prev = None
while i < N:
    r = rng.choices(names, weights=weights)[0]
    if r == prev:                       # discourage same-regime runs
        r = rng.choices(names, weights=weights)[0]
    lo, hi = REGIMES[r]["count"]
    c = min(rng.randint(lo, hi), N - i)
    segments.append({"start": i, "count": c,
                     "workers": REGIMES[r]["workers"], "regime": r})
    for j in range(i, i + c):
        truth[j] = r
    i += c
    prev = r
    if i < N and rng.random() < PAUSE_P:
        pauses.append({"at_index": i,
                       "seconds": round(rng.uniform(*PAUSE_S), 1)})

os.makedirs("data/sched", exist_ok=True)
sched = {"seed": SEED, "n": N, "segments": segments, "pauses": pauses,
         "regimes": REGIMES, "pause_p": PAUSE_P, "pause_s": PAUSE_S}
json.dump(sched, open(f"data/sched/{TAG}.json", "w"), indent=1)
json.dump(truth, open(f"data/sched/{TAG}_truth.json", "w"))

n_burst = sum(s["count"] for s in segments if s["regime"] == "burst")
n_drain = sum(s["count"] for s in segments if s["regime"] == "drain")
print(f"{TAG}: {len(segments)} segments, {len(pauses)} pauses "
      f"(total pause {sum(p['seconds'] for p in pauses):.0f}s), "
      f"burst={n_burst} mid={N-n_burst-n_drain} drain={n_drain} of {N}; "
      f"workers " + "/".join(f"{r}={REGIMES[r]['workers']}" for r in ("burst", "mid", "drain"))
      + f", peak {max(s['workers'] for s in segments)}")
