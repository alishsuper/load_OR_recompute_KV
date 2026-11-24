# T174: Qwen2.5's SSD load at one request in flight and at a batch of 8 (registered 2026-10-18, before any arm ran)

## Why

Slide 4.1 (Qwen2.5's five terms, added 10-18) reads "not measured" in three SSD cells: idle, light and a batch of 8 -- no Qwen2.5
arm ever loaded from the drive at one request in flight, and T160's Qwen2.5 parts at B = 8 were the CPU load and the GPU hit. The
user, 10-18: "yes, run the Qwen SSD idle, light and B=8 cells".

## The design: T173's SSD cell, Qwen2.5 only

`scripts/t174_qwen_ssd.sh qwen <suffix> <seed> [order]` is `scripts/t173_ssd_rest.sh` verbatim except the named lines (Qwen2.5 only,
the cells, the schedules, the names). The SSD cell as T166 / T173 read it: the coin at 0.5 per hit, disk on, the page cache evicted
for the whole arm, the CPU tier 16 GB, RLKV_FUSED_COPY_FIX=1 (its banner checked by effect). Qwen2.5-7B on one RTX 3090, hiloc4800
(long hits, as T173's busy and overloaded cells).

| arm | load | B | requests |
|---|---|---|---|
| `<sfx>q_s0b4` | idle: one in flight, 15 s apart (light_p15) | 4 | 400 |
| `<sfx>q_s1b4` | light: one in flight, 8 s apart (light_p8) | 4 | 400 |
| `<sfx>q_s32b8` | a batch of 8: up to 32 offered (stoch_a_w32) | 8 | 1,000 |

Two sessions: x9 (seed 641, cells forward) and y9 (seed 642, reverse) -- names no file carries. Arms `lm_{x9,y9}q_{s0b4,s1b4,s32b8}`
(6). Launcher `scripts/gated_t174_launch.sh`, after T170b's FINISHED marker (the smoke re-run).

## Tier split, checked before registering (T140's lesson)

The CPU tier holds about 40 of the workload's documents, so the first requests rarely read the drive. On T173's busy arms (the same
workload, CPU tier and coin), the loaded hits with an SSD part and no CPU part by request index: 13 and 11 in the first 150, 35 and
31 in the first 250, **70 and 76 in the first 400**. The request order does not depend on the load, so 400 requests at one in flight
give about 70 loaded SSD hits per arm (150 would give fewer than the 15 the validity check needs); 1,000 at B = 8 give about 280.

## What is read (fixed now) -- `tools/t174_analysis.py lm_x9 lm_y9`

T173's reading: LMCache's own per-request "Retrieved ... cost" on loaded hits with no CPU part, us per token, pooled over the two
sessions: mean / P90 / max, and the mean over the 9.4 floor; validity per arm as T173's. A measurement, no verdict: no earlier
value exists for these cells on either copy. They fill slide 4.1's three "not measured" cells.

## Cost

About 8 hours (per session: 100 + 53 + about 25 minutes of arms and three 20-minute cool-downs). Drive writes well under 1 TB
(57 KB of KV per token), on a drive at 103 % of its rated wear with no faults (the user: run on, report any fault).
