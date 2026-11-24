# T140 -- the short-hit coin sweep on Qwen2.5: where T137 put the break-even (registered 2026-10-03 17:00, before any arm ran)

## Why
T137 (results/notes/t137_qwen_coin_sweep_2026-10-03.md): on Qwen2.5 loading beats recomputing at every hit length from 768
tokens up at the anchor load (two sessions, 30 of 32 intervals clear of zero), and the 768-token advantage becomes a tie under
deep waiting in both sessions -- a break-even BELOW 768 tokens that rises with the waiting, read from points whose intervals
include zero. This grid sits where that break-even is, with a middle load between the two, so the move can be resolved.
The user's go, 10-03 16:50.

## Design (no serving-path change)
* Workloads hiloc4800Q600 (per document 268 Qwen tokens: hits of 256 / 512) and hiloc4800Q1100 (518: hits of 512 / 1,024),
  cut with Qwen's tokenizer from the same 4,800-request sequence as every other length (tools/ctx_workloads.py --tokenizer;
  --verify: sequence identical; means 562 / 1,062 tokens).
* 12 cells: 2 lengths x 3 loads (stoch_a anchor, stoch_a_w16 middle -- bursts of 16, mid 8, drain 2 -- stoch_a_w32 deep) x
  B 4 / 8; coin mode P(load) = 0.5 per hit; Qwen2.5-7B TP=1, disk 1 x 400 GB, 1,000 requests per arm; two sessions (e1 seed
  136 forward, e2 seed 137 reversed), ~5.5 h each. Runner scripts/t140_qwen_short_sweep.sh (T137's with the cell list and the
  third schedule; machinery T118's verbatim); launcher scripts/gated_t140_launch.sh waits on "=== T139 SESSION 3 FINISHED";
  reader tools/t136_analysis.py --phase qwenshort.

## Registered before the run
Readout as T136 / T137: d = TTFT(heads: load) - TTFT(tails: recompute) per cell and hit-length group, median with a bootstrap
95 % interval; n* per (B, load) where d changes sign (interpolated), "below the range" when load is faster at every hit.
* Prediction (a): at the anchor load the break-even is at or below 256 tokens -- load faster at every hit in every anchor cell.
* Prediction (b): the break-even RISES with the waiting: the crossing index is non-decreasing from the anchor to the middle
  to the deep load with at least one rise, at each B, in both sessions.
* CONFIRMS proposition 1 if (b) holds in both sessions; REFUTES if the crossing index is the same at all three loads for every
  B in both sessions; INCONCLUSIVE otherwise (a fall, a missing crossing, or the sessions disagree). Reported beside the
  verdict, as for T137: the same reading on RESOLVED signs only.
* VALID per arm as T136's coin arm: decisions > 0, a fresh split on >= 95 % of lookups, p in 100-700 us/token, measure mode on,
  the worker deciding nothing, both coin sides >= 20 in every group used.
* T137's 768- and 1,536-token points (the ~1,700-token cells, anchor and deep loads) are the continuation of this grid and are
  read beside it; they are never pooled into the verdict.
* The externality estimator (tools/t138_externality.py --phase qwenshort) is run on the same arms and reported, not judged.

## What it is not
Not a policy comparison (a coin arm's own TTFT is worse than the rule's by design). The rule's would-choice and every fixed
threshold are scored offline from the same arms, reported and not judged.
