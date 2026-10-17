# T173: slide 4's last cells on LMCache's copy, re-timed on ours (registered 2026-10-17, before any arm ran)

## Why

Slide 4 still carries three cells timed on LMCache 0.5.4's own copy into vLLM 0.27.1's fused KV layout, which does not restore the
KV (T161 step a, T162): Llama-2's SSD load idle (T145: 220 / 396, max 524) and light (T144's long hits: 322 / 494, max 675), and the
Qwen2.5 card's SSD line (T143: 18 / 21, max 40 busy and max 48 overloaded). Every other cell is on our copy (T163) since T164 and
T166. The user, 10-17: "start T173 now" -- step 1 of the next-steps list: slide 4 wholly on correct loads.

## The design: T166's, with these cells

`scripts/t173_ssd_rest.sh <llama|qwen> <suffix> <seed> [order]` is `scripts/t166_ssd_fixed.sh` verbatim except the named lines (the
phase as an argument, the cells per phase, the schedules and workloads they need, the measure env per phase, the names). The SSD cell
as T166 reads it: T144's coin cell (P(load) = 0.5 per hit), disk on, the page cache evicted for the whole arm, the CPU tier 16 GB per
rank, RLKV_FUSED_COPY_FIX=1 in every arm (its banner checked by effect at each milestone and on the finished arm).

| phase | arm | load | B | workload | requests | the same cell on LMCache's copy (pooled over its two sessions) |
|---|---|---|---|---|---|---|
| Llama-2 | `<sfx>l_s0b4` | idle: one in flight, 15 s apart (light_p15) | 4 | hiloc4800L | 400 | T145 `lm_n{1,2}l_s0b4`: 220 / 396, max 524 |
| Llama-2 | `<sfx>l_s1b4` | light: one in flight, 8 s apart (light_p8) | 4 | hiloc4800L | 400 | T144 `lm_m{1,2}l_s1b4`: 322 / 494, max 675 |
| Qwen2.5 | `<sfx>q_s8b4` | busy: up to 8 offered (stoch_a) | 4 | hiloc4800 | 1,000 | T143 `lm_k{1,2}ql_s8b4`: 17.4 / 20.3, max 29.2 |
| Qwen2.5 | `<sfx>q_s32b4` | overloaded: up to 32 offered (stoch_a_w32) | 4 | hiloc4800 | 1,000 | T143 `lm_k{1,2}ql_s32b4`: 17.6 / 20.5, max 42.3 |

**Qwen2.5: slide 4's column, not the card's pool.** The card's 18 / 21 pools T143's eight arms per load (short and long hits, B = 4
and 8). Slide 4's busy and overloaded columns are B = 4 (the user, 10-14) and its Llama-2 cells are long hits, so T173 runs the long
hits at B = 4 and compares them with T143's same two arms -- like for like, the copy the only difference. The card's pooled line is
printed beside it.

Two sessions per phase: x8 (seed 631, cells forward) and y8 (seed 632, reverse) -- names no file carries. Llama-2 first, then
Qwen2.5. Arms `lm_{x8,y8}l_{s0b4,s1b4}` and `lm_{x8,y8}q_{s8b4,s32b4}` (8). Launcher `scripts/gated_t173_launch.sh`, after T169's
FINISHED marker (written 10-17 12:24).

## What is read (fixed now) -- `tools/t173_analysis.py lm_x8 lm_y8`

T166's reading: LMCache's own per-request "Retrieved ... cost" on loaded hits with no CPU part, us per token, the slower rank, pooled
over the two sessions (`five_terms.read`, as slide 4's cells were): **mean / P90 / max** per cell, beside the same cell on LMCache's
copy, computed by the reader from the banked arms above, and the difference of the means. A re-measurement, no verdict: T166 found
the correct copy 11 to 33 us per token above LMCache's at busy, overloaded and a batch of 8 on Llama-2; on Qwen2.5 a correct copy
costs about 6 us per token (T164), so the difference there is expected near that.

## Validity, per arm

T160's SSD checks as T166 applies them: banked; the evictor evicted; the device served at least 0.80 of the loaded SSD bytes; at
least 15 loaded hits with no CPU part; no Errno 28; and the fused-copy fix's banner in the serve log.

## Tier split, checked before registering (T140's lesson)

Llama-2 at one in flight: T145's and T144's cells had 99 % of the cached prefixes beyond the GPU on the SSD (the five-terms note),
208 loaded SSD hits over each pair of sessions. Qwen2.5: T143's long-hit B = 4 arms gave 601 loaded SSD hits per load over its two
sessions, on the same workload, loads, coin and evictor.

## Cost

About 9 hours: Llama-2's two cells per session about 3.3 hours with their cool-downs (400 requests 15 s and 8 s apart: 100 and 53
minutes), Qwen2.5's 1,000-request arms 20 to 30 minutes each. Drive writes about 2 to 4 TB, on a drive at 102 % of its rated wear
with no faults (the user: run on, report any fault).

## Corrected before the first commit (10-17)

The first draft named T149 as the source of the idle and light cells and ran them at 150 requests. Re-reading the five-terms note's
groups (`tools/five_terms.py` GROUPS) before committing: the sources are T145 and T144, each 400 requests; the Qwen2.5 comparison was
narrowed to T143's matching arms. No arm had run.
