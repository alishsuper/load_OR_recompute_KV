# T164: slide 4's CPU-load row on the fixed copy -- mean / P90 / max at every state (registered 2026-10-15, before any arm ran)

## Why

The user, 10-14: slide 4 shows every term as mean / P90 / max, "so i wanna keep it like that for cpu load and gpu hit too". The
CPU-load row could not be read that way: no per-request clock was valid, and T161 step a / T162 then found LMCache 0.5.4's copy
into vLLM 0.27.1's fused KV layout returning wrong KV (garbage answers on every loaded hit). T163 fixed the copy (our copy,
`RLKV_FUSED_COPY_FIX=1`: every byte verified at 74-87 % of the link; the answer check CORRECT on both models). With the fix,
LMCache's own per-request "Retrieved ... cost" line spans a correct, synchronous copy, so it is a per-request CPU-load time. The
user, 10-15: "A: CPU row, two sessions". (The GPU hit has no per-request clock; its row stays mean [95 %].)

## The design

T156's CPU-load cell (every hit CPU-resident, disk off, vLLM's prefix cache off, the scheduler's coin at 0.5, admit_ms on every
decision line) with the fix on, at every column of slide 4. Runner `scripts/t164_cpu_row_fixed.sh <phase> cpu <suffix> <seed>`
(T160's machinery; the fix's banner checked by effect at each milestone and on the finished arm).

| cell | load | B | requests |
|---|---|---|---|
| s0b4 | idle: one in flight, 15 s apart (light_p15) | 4 | 150 |
| s1b4 | light: one in flight, 8 s apart (light_p8) | 4 | 150 |
| s8b4 | busy: up to 8 offered (stoch_a) | 4 | 500 |
| s32b4 | overloaded: up to 32 offered (stoch_a_w32) | 4 | 500 |
| s32b8 | a batch of 8: up to 32 offered (stoch_a_w32) | 8 | 500 |

Two sessions per model: s7 (seed 611, cells forward) and t7 (seed 612, reverse); Llama-2 then Qwen2.5. Arms
`lm_{s7,t7}{l,q}c_{s0b4,s1b4,s8b4,s32b4,s32b8}` (20). Launcher `scripts/gated_t164_launch.sh`.

## What is read (fixed now) -- `tools/t164_analysis.py lm_s7 lm_t7 --phase llama|qwen`

* **The row:** per request, LMCache's "Retrieved ... cost" line on loaded hits with no SSD part, us per token, the slower rank;
  pooled over the two sessions: **mean / P90 / max** per state. A cell is valid only if its median is at or above the link's raw
  floor (bytes per token per rank at 15.75 GB/s: Qwen2.5 3.64, Llama-2 16.64 us) and the fix's banner is in the serve log --
  the arms of T149 and T156 fail both (medians 9.89 and 9.93 on Llama-2, no banner), as they must.
* **The saving** (a CPU load against recomputing, us per token): idle and light on raw TTFT (one in flight, no wait), busy,
  overloaded and the batch of 8 after each request's wait. Per (model, state): **CONFIRMS** "a CPU load still saves time on the
  correct copy" if the interval lies wholly above 0 in both valid sessions; **REFUTES** if wholly below 0 in both;
  **INCONCLUSIVE** otherwise.
* Slide 4: the CPU-load row and the Qwen2.5 card take the row's mean / P90 / max; the savings beside them.

## Validity

T156's for every arm, the effect gate from 100 requests (the idle and light cells run 150), the fix's banner, no Errno 28.

## Cost

About 9-10 engine hours (about 2.3 per model and session); no drive writes.
