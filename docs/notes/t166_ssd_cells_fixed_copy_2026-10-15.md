# T166: slide 4's SSD cells on the fixed copy (registered 2026-10-15, before any arm ran)

## Why

Every SSD cell on slide 4 was timed with LMCache 0.5.4's own copy into vLLM 0.27.1's fused KV layout, which does not restore the KV
(T161 step a, T162: garbage answers on every loaded hit) and finished its copy part in about half the time a full copy takes. T163
fixed the copy (`RLKV_FUSED_COPY_FIX=1`: every byte verified at 74-87 % of the link; the answer check CORRECT on both models). The
user, 10-15: "go for all of it". A load from the SSD ends in the same CPU-to-GPU copy, so the SSD cells are re-measured on the fixed
copy: expected about one copy at the link more, +10 to +20 us per token on Llama-2.

## The design

`scripts/t166_ssd_fixed.sh <suffix> <seed> [order]` (T160's SSD runner, T144's machinery): Llama-2, the coin at 0.5, the rule
pricing, disk on, the page cache evicted for the whole arm (every load read from the device), long hits (hiloc4800L), 1,000 requests,
the fix on (its banner checked by effect at each milestone and on the finished arm).

| cell | load | B |
|---|---|---|
| `l_s8b4` | busy: up to 8 offered (stoch_a) | 4 |
| `l_s32b4` | overloaded: up to 32 offered (stoch_a_w32) | 4 |
| `l_s32b8` | a batch of 8: up to 32 offered (stoch_a_w32) | 8 |

Two sessions: c5 (seed 621, cells forward) and d5 (seed 622, reverse). Arms `lm_{c5,d5}l_{s8b4,s32b4,s32b8}` (6). Launcher
`scripts/gated_t166_launch.sh`, after T165's FINISHED marker. About 2.2 TB of writes per arm, about 13 TB in all.

## What is read -- `tools/t166_analysis.py lm_c5 lm_d5`

Per cell, pooled over the two sessions: LMCache's own per-request "Retrieved ... cost" on loaded hits with no CPU part, us per token,
the slower rank: **mean / P90 / max** for slide 4's SSD row (busy, overloaded, batch of 8). A re-measurement, no verdict: each cell is
reported beside the cell slide 4 carried on LMCache's own copy (T144 busy 655, T136 overloaded 667 -- page cache on there -- T160's
batch of 8 691).

## Validity

Per arm: banked; the evictor evicted; the device served at least 0.80 of the loaded SSD bytes; at least 15 loaded SSD hits; no
Errno 28; the fix's banner in the serve log; the effect gate at 300, 600, 900 requests and on the finished arm.
