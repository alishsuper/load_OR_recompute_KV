# T159: the GPU-hit term at the busy load, read after the wait (registered 2026-10-14, before any arm ran)

## Why

Slide 4's GPU-hit cell at the busy load reads a NEGATIVE cost (-54 / -58 us per cached token on Llama-2, -58 / -51 on Qwen2.5).
T149 measured it on raw TTFT, the wait in line included: the saving's interval [+188, +465] (and [+196, +465]) contains the
recompute price 272, so the negative is the point estimate inside noise, and a hit's shorter wait in line is credited to the hit.
Every other measured cell is now read after each request's wait (T156 for the CPU load busy and overloaded, T158 for the GPU hit
overloaded). The user, 10-14, on the negative cells: "2 go ahead" (re-measure the busy cell the same way).

## The design

T158's runner and reader verbatim (the accounting-only admit log on every arm; hit twins against miss twins on TTFT minus each
request's wait), at the BUSY load instead of overloaded: stoch_a, s8b4, B = 4, 1,000 requests, the twins' hit share 0.5 (h50),
never-load, vLLM's prefix cache on, disk off (no drive writes). Runner `scripts/t159_gpu_term_busy.sh`; reader
`tools/t158_analysis.py lm_a9 lm_b9 --phase llama|qwen --state s8b4`.

## Sessions

Four: Llama-2 a9 (seed 591) and b9 (592), Qwen2.5 a9 and b9. Arms `lm_a9lg_s8b4`, `lm_b9lg_s8b4`, `lm_a9qg_s8b4`, `lm_b9qg_s8b4`.

## The verdict, per model (fixed now; T158's)

g_after = (mean after-time of the miss twins - mean after-time of the hit twins) / mean shared prefix tokens of the hit twins, us
per cached token, 95 % interval from the two sides' variances.

* **Primary.** CONFIRMS "a GPU hit saves time at the busy load" if g_after's interval lies wholly above 0 in every valid session;
  REFUTES if wholly below 0 in every valid session; INCONCLUSIVE otherwise.
* **Secondary, T149's bar.** Wholly above 150 in every valid session; wholly below 100 refutes.
* **For slide 4:** the cell's cost is the busy price (Llama-2 272, Qwen2.5 260 us per token, the five-terms note) minus g_after.

## Validity

T158's: banked; never-load and nothing loaded; enable_prefix_caching=True with a hit rate above 0; at least 15 twins per side;
at least 95 % of the joined twins carry admit_ms >= 0 (the effect gate checks the admit lines at minute five).

## Cost

About 3 engine hours, no drive writes.
