# T160: the terms at a batch of eight -- slide 4's new column (registered 2026-10-14, before any arm ran)

## Why

Slide 4's busy and overloaded columns both run the engine at B = 4: vLLM's own stats read 3.5-3.8 requests running, max 4, in
the CPU-load arms (T156) and in the SSD arms (T144, T136); overloaded only lengthens the line outside the engine (2.7-3.0 waiting
busy, 22.4-22.7 overloaded). The terms paid after admission therefore read alike at the two loads
(`results/notes/decision_time_same_sessions_2026-10-14.md`). The batch is what moves them: on Llama-3 (T142) going from B = 4 to
B = 8 raised the recompute price 17-43 % and the decision 0.24-1.13 ms in all eight matched cells.

The user, 10-14: "let's add one more experiment with higher batch" -- one new column, B = 8 with the batch held full (up to 32
offered); then, on the SSD cell, "add the ssd run, go ahead" (about 4.5 TB of writes, about 0.5 % of the drive's wear).

## The design

One cell, `s32b8`: up to 32 offered (`stoch_a_w32`), B = 8, 1,000 requests. The GPU KV cache is 65,536 tokens on both models
(vLLM: maximum concurrency 8.00x at 8,192 tokens per request), so eight requests fit.

* **CPU load** (Llama-2 and Qwen2.5): T156's cell verbatim at B = 8 -- every hit CPU-resident (disk off), vLLM's prefix cache off,
  the scheduler's coin at 0.5, each decision line carrying admit_ms. Runner `scripts/t160_batch8_terms.sh <phase> cpu`; reader
  `tools/t156_analysis.py --states s32b8`. These arms also carry the **recompute price** (p_us) and the **decision time**
  (rtt_us + rule_us) of every request.
* **GPU hit** (Llama-2 and Qwen2.5): T158 / T159's cell verbatim at B = 8 -- never-load, vLLM's prefix cache on, the twins' hit
  share 0.5 (h50), the accounting-only admit log. Runner `scripts/t160_batch8_terms.sh <phase> gpu`; reader
  `tools/t158_analysis.py --state s32b8`. **The twin-hit check** (new): a batch of 8 fills more of the GPU cache with running
  requests, and a hit twin that found its prefix evicted would read as a cheap miss. vLLM's prefix-cache hit share (hits over
  queried tokens) must be at least 0.242, 90 % of the designed 0.269 (B = 4 read 0.280-0.283; all twins missing would read about
  0.01): checked at each 300-request milestone (the arm ends below it) and on the finished arm (not banked below it).
  `tools/t160_twin_hits.py`.
* **SSD load** (Llama-2 only; Qwen2.5's SSD load is 18 us per token): T144's anchor cell verbatim at B = 8 -- the coin at 0.5,
  disk on, the page cache evicted for the whole arm, long hits (hiloc4800L). Runner `scripts/t160_ssd_batch8.sh`. About 2.2 TB of
  writes per arm (T144's anchor arms wrote 2,234 GB each).
  **The same-session control** (`<sfx>l_s32b4`, the same cell at B = 4) runs only if `logs/T160_SSD_CONTROL` exists when the SSD
  session starts: the user's choice, made before any SSD arm runs. It doubles the SSD part's writes (about 9 TB in all).

## Sessions

Two: n8 (seed 601, cells forward) and o8 (seed 602, reverse); neither name appears in any log or arm file. Order: Llama-2 CPU n8,
o8; Llama-2 GPU n8, o8; Qwen2.5 CPU n8, o8; Qwen2.5 GPU n8, o8; Llama-2 SSD n8, o8. Arms: `lm_n8lc_s32b8`, `lm_o8lc_s32b8`,
`lm_n8lg_s32b8`, `lm_o8lg_s32b8`, `lm_n8qc_s32b8`, `lm_o8qc_s32b8`, `lm_n8qg_s32b8`, `lm_o8qg_s32b8`, `lm_n8l_s32b8`,
`lm_o8l_s32b8` (and `lm_n8l_s32b4`, `lm_o8l_s32b4` with the control).

## The verdicts, per model (fixed now) -- `tools/t160_analysis.py lm_n8 lm_o8 --phase llama|qwen`

* **CPU load:** CONFIRMS "a CPU load still saves time at B = 8" if g_after's 95 % interval lies wholly above 0 in both valid
  sessions; REFUTES if wholly below 0 in both; INCONCLUSIVE otherwise. T149's bar (150 / 100) beside it.
* **GPU hit:** the same on the GPU twins' g_after; a session is valid only with the twin-hit share at or above 0.242.
* **Recompute follows the batch:** CONFIRMS if the mean price per token of each B = 8 CPU arm is more than 1.05 x the B = 4
  reference in both sessions -- the reference is T156's own overloaded CPU arms, the same set-up at B = 4 (Llama-2
  `lm_k1lc_s32b4`, `lm_k2lc_s32b4`: 275; Qwen2.5 `lm_k1qc_s32b4`, `lm_k2qc_s32b4`); REFUTES if at or below 1.05 x in both;
  INCONCLUSIVE otherwise.
* **SSD load (Llama-2):** with the control, B = 8 minus B = 4 on the mean per-token SSD load (LMCache's timer, loaded hits with
  no CPU part, the slower rank), 95 % interval: CONFIRMS "the SSD load rises with the batch" if wholly above 0 in both sessions;
  REFUTES if not above 0 in either; INCONCLUSIVE otherwise. Without the control: reported beside T144's busy cell (655, B = 4)
  and T136's overloaded cell (667), labelled across days, no verdict.
* **Decision:** reported (mean / P90 / max per request) beside T156's overloaded CPU arms (the same set-up at B = 4); no verdict.

## Validity

T156's (CPU arms) and T158's (GPU arms) as they stand, plus the twin-hit share for the GPU arms. SSD arms: banked, the evictor
evicted, the device served at least 80 % of the loaded SSD bytes (T144's anchor arms read 1.00), at least 15 loaded SSD hits, no
Errno 28. The effect gate at 300, 600, 900 requests and on the finished arm, as in every runner.

## Slide 4

A new column, B = 8 (up to 32 offered): recompute and decision pooled over the two sessions' CPU arms (mean / P90, max); the SSD
load pooled over the two SSD arms; the CPU load and the GPU hit as the term's own cost, the arm's mean price minus the saving
(the GPU hit takes the price of the same session's CPU arm). The cells read "T160" until the arms bank.

## Cost

Ten arms (twelve with the control): about 8 engine hours (about 9.5 with the control). Drive writes: the SSD part only, about
4.5 TB (about 9 TB with the control); the drive reads 96 % used today, the stop rule at 100 %.
