# T137 -- the coin sweep on Qwen2.5: proposition 1 where loading wins (registered 2026-10-01 15:00, before any Qwen coin arm ran)

## Why
T136 runs the length x batch x load grid on Llama-2 in coin mode. Its first eight cells (session c1, hits of 768-3,328 tokens)
show the two paths tied at the short hits and recompute ahead at 3,328 tokens in every state: on Llama the break-even may lie
above the range we can cut (the model's window is 8,192 tokens). The gap still moves with the state in the predicted directions,
but a break-even that never enters the range cannot be shown moving. On Qwen2.5 the scheduler-side rule chose to load every hit
in five sessions (0 recompute decisions), so its break-even should sit at the SHORT end -- inside the range.

The user's decision (10-01 14:5x): run the same grid on Qwen, two sessions, chained directly behind T136.

## Design (no serving-path change: coin mode merged with T136, bce3475)
* Same coin: P(load) = 0.5 per hit, keyed on the request id, seed 136 (session d1, cells forward) and 137 (d2, cells reversed).
* 16 cells: cached length {~1,700 / 3,400 / 6,800 / ~8,000 tokens, cut with QWEN's tokenizer} x load {stoch_a, stoch_a_w32} x
  B {4, 8}; Qwen2.5-7B, TP=1, one 3090, disk 1 x 400 GB, 1,000 requests per arm. Workloads hiloc4800QXS / QS / Q8 are derived
  from the same 4,800-request sequence as every other length (tools/ctx_workloads.py --tokenizer); hiloc4800 is the banked
  6,800-token Qwen workload (sequence verified identical to hiloc4800L's).
* Runner scripts/t137_qwen_coin_sweep.sh (T136's with the phase fixed and the Qwen grid; machinery = T118's verbatim);
  launcher scripts/gated_t137_launch.sh waits on "=== T136 FINISHED"; reader tools/t136_analysis.py --phase qwengrid.
* ~35 minutes per cell with its cool-down: ~9.5 h per session, Fri ~12:00 -> Sat ~07:00 for both.

## Registered before the run
Readout, as T136: per cell and hit-length group d = TTFT(heads: load) - TTFT(tails: recompute), the median difference with a
bootstrap 95 % interval; n* per (B, load) where d changes sign.
* Prediction (a): at the long hits (6,656 and 7,680 tokens) load is faster, d < 0, in every cell of both sessions.
* Prediction (b): n* is inside the range at the short end and moves -- lower at B = 8 than at B = 4 (recompute dearer), higher
  under deep waiting than at the anchor load (loading dearer).
* CONFIRMS proposition 1 (on Qwen) if, in BOTH sessions, n* moves with B at a fixed load AND with the load at a fixed B in the
  predicted directions, each move crossing at least one hit-length point and none going the other way; REFUTES it if n* sits
  between the same two hit-length points in every (B, load) of both sessions; INCONCLUSIVE otherwise -- including "load faster
  in every cell at every length" (the break-even below 768 tokens), which would be reported as such.
* VALID per arm as T136's coin arm: decisions > 0, a fresh split on >= 95 % of lookups, p in 100-700 us/token, measure mode on,
  the worker deciding nothing, both coin sides >= 20 in every group used.
* A failed prediction is a finding, not a failed task.

## What it is not
Not a policy comparison: a coin arm's own mean TTFT is worse than the rule's by design. The rule's would-choice and every fixed
threshold are scored offline from the same arms (their own footprint omitted), reported and not judged.
