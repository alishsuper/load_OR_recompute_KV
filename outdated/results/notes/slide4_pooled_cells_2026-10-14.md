# Slide 4's merged CPU-load and GPU-hit cells: busy and overloaded as one cell, mean [95 % interval] (2026-10-14)

The user, 10-14: merge the CPU-load and GPU-hit cells across busy and overloaded, and show "mean [95 % interval]". No new run;
`tools/slide4_pooled_cells.py` reads the banked arms with T156's and T158's readers.

**Why one cell.** Busy (up to 8 offered) and overloaded (up to 32 offered) both run the engine at B = 4: vLLM's own stats read
3.5-3.8 requests running, max 4, at both loads; overloaded only lengthens the line outside the engine
(`results/notes/decision_time_same_sessions_2026-10-14.md`). The two loads' readings differ by less than a cell's own interval
(Llama-2 CPU load: busy minus overloaded +11 [-6, +28] us per token).

**Why no P90.** Neither term has a per-request timer: LMCache's CPU retrieve timer stops before the copy to the GPU ends (it reads
faster than the link), and a GPU hit is not timed at all. The cost is the recompute price minus the saving, and the saving is the
gap between two groups of requests -- loaded against recomputed (the coin, T156), hit twins against miss twins (T158, T159) --
read after each request's wait in line. So each session gives a mean with a standard error, not a distribution.

**How pooled.** The cost per arm = price - saving (CPU: the arm's own mean price, the rule's p_us; GPU: the state's price, Llama-2
272 busy / 277 overloaded, Qwen2.5 260). The cell = the mean of the four arms' costs; its 95 % interval from the four savings'
standard errors, sqrt(sum se^2) / 4 (the price taken as known).

## Llama-2

| term | arm | load | saves (se) | price | cost |
|---|---|---|---|---|---|
| CPU load | lm_k1lc_s8b4 | busy | +240 (8.8) | 271 | 31 |
| CPU load | lm_k2lc_s8b4 | busy | +249 (8.5) | 272 | 23 |
| CPU load | lm_k1lc_s32b4 | overloaded | +253 (7.9) | 275 | 22 |
| CPU load | lm_k2lc_s32b4 | overloaded | +264 (8.3) | 274 | 10 |
| GPU hit | lm_a9lg_s8b4 | busy | +251 (3.9) | 272 | 21 |
| GPU hit | lm_b9lg_s8b4 | busy | +251 (3.8) | 272 | 21 |
| GPU hit | lm_a7lg_s32b4 | overloaded | +251 (4.2) | 277 | 26 |
| GPU hit | lm_a8lg_s32b4 | overloaded | +256 (4.1) | 277 | 21 |

**Cells, Llama-2:** CPU load **21 [13, 30]** us per token (saves 240-264, T156); GPU hit **22 [18, 26]** us per cached token
(saves 251-256, T159 busy and T158 overloaded).

## Qwen2.5

| term | arm | load | saves (se) | price | cost |
|---|---|---|---|---|---|
| CPU load | lm_k1qc_s8b4 | busy | +249 (5.2) | 270 | 21 |
| CPU load | lm_k2qc_s8b4 | busy | +248 (4.9) | 269 | 21 |
| CPU load | lm_k1qc_s32b4 | overloaded | +241 (4.6) | 267 | 26 |
| CPU load | lm_k2qc_s32b4 | overloaded | +251 (4.9) | 271 | 20 |
| GPU hit | lm_a9qg_s8b4 | busy | +243 (3.2) | 260 | 17 |
| GPU hit | lm_b9qg_s8b4 | busy | +242 (3.6) | 260 | 18 |
| GPU hit | lm_a7qg_s32b4 | overloaded | +247 (4.4) | 260 | 13 |
| GPU hit | lm_a8qg_s32b4 | overloaded | +248 (3.9) | 260 | 12 |

**Cells, Qwen2.5 (the card):** CPU load **22 [17, 27]** us per token (saves 241-251); GPU hit **15 [12, 19]** us per cached token
(saves 242-248).

## The new column

B = 8 with up to 32 offered, the batch held full: T160 (registered 10-14, `docs/notes/t160_batch_of_eight_2026-10-14.md`) fills
recompute, the SSD load (Llama-2), the CPU load, the GPU hit and the decision; the cells read "T160" until its arms bank.
