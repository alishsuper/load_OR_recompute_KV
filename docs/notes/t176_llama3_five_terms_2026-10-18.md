# T176: Llama-3's five terms at every column -- slide 4.2 (registered 2026-10-18, before any arm ran)

## Why

Slide 4 (Llama-2, two GPUs) and slide 4.1 (Qwen2.5, one GPU) carry all five terms at five columns. T175 times Llama-3-8B's deciding
pair (the SSD load against recompute) at the busy load only. The user, 10-18, on a full Llama-3 table: "i still want that, it
wouldn't waste a lot of ssd wear, right?" -- no: only the SSD cells write the drive (Llama-3 has a quarter of Llama-2's KV per
token: about 0.24 TB per 400-request arm, 0.56 TB per 1,000), the CPU-load and GPU-hit arms run with the disk off.

**T176 runs only if T175's answer check reads CORRECT** (our copy has not been checked on Llama-3 before T175).

## The design: slide 4's methods on Llama-3-8B (TP=2, the same two GPUs as Llama-2, 65,536 tokens of GPU KV)

Columns: idle (light_p15), light (light_p8), busy (stoch_a), overloaded (stoch_a_w32) at B = 4, a batch of 8 (stoch_a_w32, B = 8).
Two sessions: e9 (seed 661, cells forward) and f9 (662, reverse) -- names no file carries.

| part | runner | arms | what | requests | disk |
|---|---|---|---|---|---|
| A | `scripts/t176_llama3_ssd.sh` (T175's but the named lines) | `<sfx>t_{s0b4,s1b4,s32b4,s32b8}` | the coin at 0.5, the page cache evicted, our copy, hiloc4800T3L: the SSD load, the recompute price and the decision time from one arm; the busy column is T175's `lm_u9t` / `lm_v9t_s8b4` | 400, 400, 1,000, 1,000 | on |
| B | `scripts/t176_llama3_terms.sh llama3 cpu` (T164's but the named lines) | `<sfx>tc_<state>` | T164's CPU-load cell: CPU-resident twins (hiloc4800T3G), the prefix cache off, the coin at 0.5, our copy | 150, 150, 500, 500, 500 | off |
| C | `scripts/t176_llama3_terms.sh llama3 gpu` | `<sfx>tg_<state>` | T158 / T159 / T160's GPU-hit cell: never-load, the prefix cache on, twins at hit share 0.5 (hiloc4800T3Gh50), the admit log | 400, 400, 1,000, 1,000, 1,000 | off |

Llama-3's twin workloads, derived like Llama-2's (`tools/ctx_workloads.py <name> --gpu-twins 500 --base hiloc4800T3L --tokenizer
models/llama-3-8b-hf --hit-share {1.0, 0.5, 0.1} --seed 149`): hiloc4800T3G (500 hit twins), hiloc4800T3Gh50 (270 hit / 230 miss),
hiloc4800T3Gh10 (50 / 450); the shared prefix 6,743-6,747 tokens -- the same structure as hiloc4800LG / LGh50 / LGh10.

The tier check for part A (T140's lesson): T175's design at idle and light holds 400 requests, as T173's Llama-2 and T174's Qwen2.5
cells; Llama-3's KV per token sits between the two, so the first 400 requests carry tens of loaded SSD hits (T142's Llama-3 arms:
hundreds per 1,000).

## What is read (fixed now) -- `tools/t176_analysis.py lm_e9 lm_f9`

Every cell as slide 4 reads it on Llama-2, pooled over the two sessions: the SSD load (LMCache's Retrieved cost on loaded hits with
no CPU part), the recompute price (the rule's, at each decision) and the decision time from part A; the CPU load (LMCache's load of
a CPU-only hit, timed on our copy) from part B; the GPU hit (the recompute price minus the twins' saving after each request's wait,
mean [95 %]) from part C. Validity per arm as each method's own (T173's SSD checks; T164's CPU checks with Llama-3's raw-link floor
of 4.16 us; T158's GPU checks). Checked at registration on Llama-2's banked arms, the reader reproduces T164's idle CPU cell
(22.77 / 22.79, max 26.22) and T158's overloaded saving for a7 (+251 [+243, +259]). A measurement, no verdict.

## Cost

About 25 hours after T175: part A about 11 h (two sessions), parts B and C about 7 h each. Drive writes about 3.2 TB (part A),
nothing measurable from B and C; with T175's 1.1 TB, about half a percent of the wear counter on a drive at 103 % (no faults).
