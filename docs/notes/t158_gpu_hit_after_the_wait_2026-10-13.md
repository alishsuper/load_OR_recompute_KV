# T158: the GPU-hit term under overload, read after the wait (registered 2026-10-13, before any arm ran)

## Why

The professors asked for every cost term measured, none assumed free, in a table across the engine's states (09-21, 09-30). T149
filled it and left three cells INCONCLUSIVE under load: the CPU load busy and overloaded, and the GPU hit overloaded. T156 closed the
two CPU cells (CONFIRMS on both models, a CPU load saves 240 to 264 us per token) by removing each request's wait in line from its
TTFT: under overload the wait is 40 to 50 s, the same draw for both sides of the comparison, and it drowned the signal. The GPU hit
overloaded is the last open cell (T149: Llama-2 -433 / -387 us per cached token at the point, Qwen2.5 likewise wide). The user,
10-13: "yes i want it before the meeting".

## What changes

* **The admit log** (`RLKV_ADMIT_LOG=1`, `install_admit_log` in `lmcache_hook/rlkv_sched_rule.py`, off by default): the GPU-hit
  arms do not run the rule, so they have no decision line to carry the wait. The admit log wraps LMCache's scheduler-side lookup
  for ACCOUNTING ONLY: each admission attempt prints `RLKV-ADMIT req=<id> admit_ms=<ms>` and LMCache's own answer is returned
  unchanged. Where the rule is installed it does not install (the rule's line already carries admit_ms).
* **The reader** (`tools/t158_analysis.py`) compares hit twins with miss twins on `after = TTFT - admit_ms` (the request's last
  admit line, its admission).
* **Only the overloaded state** (stoch_a_w32, s32b4), 1,000 requests, with the twins' hit share 0.5 (the h50 workload, as T149's
  idle and light cells) instead of 0.1: balanced sides.
* Everything else is T149's runner verbatim (`tests/test_t158_gpu_term.py` diffs it): never-load (min_retrieve_tokens 8192), vLLM's
  prefix cache ON, the disk tier off (no SSD writes).

## Sessions

Four: Llama-2 a7 (seed 571) and a8 (572), Qwen2.5 a7 and a8. Arms `lm_a{7,8}{l,q}g_s32b4`, about 30 minutes each plus the cool-down.
The twins' coin is in the workload, so a session's draw is the engine's, not a new coin; two sessions per model as T149.

## The verdict, per model (fixed now)

g_after = (mean after-time of the miss twins - mean after-time of the hit twins) / mean shared prefix tokens of the hit twins, us
per cached token: what a GPU hit saves; 95 % interval from the two sides' variances.

* **Primary.** CONFIRMS "a GPU hit saves time under overload" if g_after's interval lies wholly above 0 in every valid session;
  REFUTES if wholly below 0 in every valid session; INCONCLUSIVE otherwise.
* **Secondary, T149's bar.** Wholly above 150 in every valid session confirms "the term costs far less than recomputing"; wholly
  below 100 refutes it.

## Validity

T149's gpu-cell validity (banked; never-load and nothing loaded; enable_prefix_caching=True with a hit rate above 0; at least 15
twins per side), and at least 95 % of the joined twins carry admit_ms >= 0. The effect gate checks the admit lines at minute five.

## Cost

About 3.5 engine hours, no drive writes. Chained after T155 step b.
