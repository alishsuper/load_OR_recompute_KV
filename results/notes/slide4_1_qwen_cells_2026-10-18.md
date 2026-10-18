# Slide 4.1: Qwen2.5's five terms -- the cells and where each comes from (2026-10-18)

The user, 10-18: "can we add one figure for qwen showing all these five terms. let's call it 4.1". Slide 4's layout for Qwen2.5-7B
on one RTX 3090 (57,344 B of KV per token). Mean / P90 per request, the max below; a cost cell is the price minus the saving, mean
[95 %]. Floors (results/notes/roofline_2026-09-30.md, results/notes/five_terms_estimates_2026-10-07.md, T164): recompute 196.0,
SSD 9.4, CPU 4.26 (57,344 B at the measured 13.47 GB/s), the GPU hit 0.06 (HBM read) + 9.8 (the suffix's attention over it).

## Read today from banked arms (`tools/five_terms.py` read, as slide 4's Llama-2 cells)

| cell | arms | mean / P90, max (n) |
|---|---|---|
| recompute, idle | T164 `lm_s7qc_s0b4`, `lm_t7qc_s0b4` (the coin's recomputed hits; the price the rule measured at each decision) | **218.9 / 222.0, max 233.0** (182) |
| recompute, light | T164 `lm_s7qc_s1b4`, `lm_t7qc_s1b4` | **219.1 / 222.0, max 232.0** (182) |
| recompute, busy | T143 `lm_k{1,2}q{s,l}_s8b{4,8}` (the five-terms note's 260 / 306) | **259.7 / 306.0, max 359.0** (5,995) |
| recompute, overloaded | T143 `lm_k{1,2}q{s,l}_s32b{4,8}` (260 / 309) | **260.4 / 309.0, max 350.0** (5,989) |
| decision, idle | T164 `lm_s7qc_s0b4`, `lm_t7qc_s0b4` (round trip + the rule's arithmetic, ms) | **1.79 / 2.12, max 2.53** (182) |
| decision, light | T164 `lm_s7qc_s1b4`, `lm_t7qc_s1b4` | **1.78 / 2.08, max 2.31** (182) |
| decision, a batch of 8 | T160 `lm_n8qc_s32b8`, `lm_o8qc_s32b8` (its note's 3.36 / 4.67) | **3.36 / 4.67, max 10.62** (1,308) |

## From the banked notes, unchanged

- SSD load busy 21.0 / 23.4, max 35.1; overloaded 21.2 / 24.1, max 36.5 (T173, our copy, long hits at B = 4).
- CPU load, timed on our copy (T164): idle 5.95 / 5.97, max 9.25; light 5.95 / 5.97, max 9.24; busy 5.93 / 6.07, max 9.01;
  overloaded 5.95 / 6.07, max 9.08; a batch of 8 5.94 / 6.07, max 9.06.
- GPU hit: idle and light 34, saves 224 (T149, both sessions); busy and overloaded one cell 15 [12, 19], saves 242-248 (T158, T159;
  the pooled-cells note); a batch of 8 50 [43, 57], saves 257-261 (T160).
- Decision busy 4.22 / 6.30, max 23.50; overloaded 4.36 / 6.47, max 30.09 (T146's rule arms, the same sessions).
- Recompute at a batch of 8: 309 / 323, max 335 (T160).

## Not measured on Qwen2.5

The SSD load at idle, light and a batch of 8 -- no Qwen2.5 arm loaded from the drive at one request in flight or at B = 8 (T160's
Qwen2.5 parts were the CPU load and the GPU hit). On slide 4.1 those cells read "not measured".

## What the slide shows

Over the floor: recompute 1.1x idle and light, 1.3x at B = 4, 1.6x at B = 8; the SSD load 2.2x and 2.3x its 9.4 floor at B = 4;
the CPU load 1.4x everywhere. The SSD load is 21 us per token against 260 to recompute: on Qwen2.5 a load from the drive costs a
twelfth of recomputing, where on Llama-2 it costs more (slide 4).
