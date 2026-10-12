# T156: the CPU-load term under load, read after the wait (registered 2026-10-12, before any arm ran)

## Why

The rule prices a load from LMCache's CPU tier at the copy rate, 2 to 5 us per token, which T148 and T149 measured at one request
in flight. Under load, T149 left the term INCONCLUSIVE on both models. Overloaded, the loaded side was slower at its point estimate,
398 to 582 us per token against a recompute price of 258 to 286, but the intervals were +/- 500 to 800 us per token on 54 to 75
loaded hits. If the slowdown is real, the rule loads CPU-resident hits it should recompute. This is C10's open gap 2.

The interval was wide because every overloaded TTFT was 40 to 50 s of waiting in line. The coin is drawn at the decision, after the
wait, so the wait is the same draw for both sides: it adds noise and no signal. Subtracting each request's own wait removes it.

## What changes

* The rule's decision line carries `admit_ms`, the request's wait from its arrival (vLLM's wall-clock `arrival_time`) to the
  decision, as the line's last field. A request re-examined while it waits is read at its last line, the admitting one.
* The reader (`tools/t156_analysis.py`) compares loaded against recomputed CPU-only hits on `after = TTFT - admit_ms`.
* Only the two loaded states, busy (`stoch_a`, s8b4) and overloaded (`stoch_a_w32`, s32b4), 1,000 requests each.
* The coin's load share is 0.5, not 0.1: balanced sides (about 265 hits each) and nearer the rule's own operating point, which
  loads every CPU-resident hit.
* Everything else is T149's runner verbatim (`tests/test_t156_cpu_term.py` diffs it). The disk tier is off: no SSD writes.

## Sessions

Four: Llama-2 k1 (coin seed 561, cells forward) and k2 (562, reverse), then Qwen2.5 k1 (561) and k2 (562). Arms
`lm_k{1,2}{l,q}c_{s8b4,s32b4}`, about 30 minutes each plus the 20-minute cool-down: about 7 hours. A coin session is one draw, so
the verdict needs two valid sessions per model.

## The verdict, per model and state (fixed now)

g_after = minus (mean after-time of the loaded side minus that of the recomputed side) / mean hit tokens, in us per token: positive
when loading is faster. Its 95 % interval comes from the two sides' variances.

* **Primary, the rule's CPU decision under load.** CONFIRMS if g_after's interval lies wholly above 0 in every valid session.
  REFUTES if it lies wholly below 0 in every valid session: the rule then needs the CPU part priced from its realized cost.
  INCONCLUSIVE otherwise.
* **Secondary, T149's bar, for the five-terms slide.** Wholly above 150 in every valid session confirms "the term costs far less
  than recomputing"; wholly below 100 refutes it.

## Validity

T149's CPU-cell validity (banked, the coin valid, every hit CPU-only, prefix caching off, at least 15 hits per coin side), and at
least 95 % of the joined hits carry `admit_ms >= 0`. The effect gate checks the field at minute five: an arm whose lines read -1
stops there.

## Expected power

On simulated data with T149's overloaded waits (30 to 55 s), the after-the-wait interval is more than ten times narrower than the
raw one. The residual noise is the service time's own, which T149 did not measure; the run measures it.

## Cost

About 7 GPU hours, no drive writes. Chained after T155a's probe (`scripts/gated_t156_launch.sh`).
