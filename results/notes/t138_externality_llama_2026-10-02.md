# T138: what one load costs the others, from the coin arms -- measurable at the anchor load with B=4, in both sessions (Llama, 2026-10-02 12:24)

Off-engine, on T136's 32 Llama coin arms. `tools/t138_externality.py lm_c1 lm_c2 --phase llama`; the estimator, its null and its
interval were written and tested on a synthetic engine before any banked arm was read (a122e9f; the interval was changed from
a moving-block bootstrap, which undercovered there, to beta +/- 1.96 x the re-randomisation null's SD -- recorded in the queue row).

**The quantity.** For each request, how many of the neighbours the schedule lets share the engine with it (index window
i +/- (c - 1), c = the in-flight level) were LOADED by the coin instead of recomputed. beta = the within-stratum slope of the
request's TTFT on that number (strata: cell, own side, own hit group, number of neighbours with a hit): ms of TTFT per
neighbour that loads instead of recomputing = D_tier - D_GPU, proposition 3's two terms as one difference.

## Per state, pooled over the four lengths (ms per loading neighbour, [95 % interval], p under re-drawn coins)

| state | session c1 | session c2 |
|---|---|---|
| anchor load, B=4 | +388 [+252, +525], p < 0.001 | +221 [+94, +349], p 0.002 |
| anchor load, B=8 | +58 [-38, +154], p 0.24 | +14 [-73, +100], p 0.75 |
| deep waiting, B=4 | +959 [+323, +1,595], p 0.003 | -148 [-752, +456], p 0.65 |
| deep waiting, B=8 | +686 [+138, +1,233], p 0.015 | +37 [-526, +600], p 0.90 |

All 32 arms valid (neighbours' load share 0.48-0.53, 912-980 exposed requests per arm).

## The registered reading: A MEASURABLE EXTERNALITY at the anchor load with B=4

A neighbour that loads costs each other request 0.2-0.4 s more than the same neighbour recomputing -- the interval is clear
of zero with one sign in both sessions. Nowhere else: at B=8 the difference is ~0 in both sessions (a recompute shares the
GPU with more requests, so D_GPU is larger and the difference smaller -- the direction the model expects); under deep waiting
session c1's two resolved effects did not repeat in c2 and do not count.

## What it means, and what it does not

* On Llama the externality has the SAME sign as the request's own interest: loading is slower for the request (T136) and
  slower for its neighbours. There is no trade-off for an engine-wide rule to arbitrate, and the per-request rule already
  recomputes ~97 % of hits. T92 would gain little on Llama.
* The case that matters is Qwen, where loading is FASTER for the request itself: if a load still delays the neighbours, the
  two interests point opposite ways and proposition 3's rule has something to decide. T137's arms answer it.
* Size, with care: at the anchor load a request has ~7 hit neighbours on each side of the window, so one load's total cost to
  the others is of the order of 14 x 0.2-0.4 s -- more than its own cost (1.4-2.4 s at 3,328 tokens) -- but the window is the
  schedule's, not the realised overlap, so the per-neighbour number is diluted and the total is an order of magnitude only.
* Not measured: D_tier and D_GPU separately (only their difference), and anything about non-hit requests' own choices.

## For the register
First evidence for proposition 3 (C10 / C6): "at the anchor load with B=4 a load delays each neighbouring request by 0.2-0.4 s
more than a recompute would (two sessions)". Never "loads delay the others" without the state; never the deep-waiting numbers.
