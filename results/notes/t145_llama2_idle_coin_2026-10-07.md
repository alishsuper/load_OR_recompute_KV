# T145 — the Llama-2 coin with the drive idle between requests: CONFIRMS — with 15 s between requests the long-hit cell ties (2026-10-07, two pairs, 4 arms VALID)

Registration: `docs/notes/t145_llama2_idle_coin_2026-10-06.md` (before any arm ran). T144's long-hit light cell (hits 3,328 /
6,656 Llama-2 tokens, one request in flight, 400 requests, B=4, the page cache evicted) with **15 s** between requests
instead of 8, run once with each of T144's coin seeds: lm_n1l_s0b4 (seed 151, 10-07 02:50–04:34) pairs with T144's
lm_m1l_s1b4 and lm_n2l_s0b4 (seed 152, 04:59–06:43) with lm_m2l_s1b4 — the same requests loaded by the same coin. Reader:
`tools/t145_analysis.py`. The device served 1.00 of the loaded SSD bytes in both new arms (228.6 and 191.9 GB); 0 % of the
tier's files were resident at the end of either; each arm wrote 950 GB to the drive.

## The pairs

| seed | g at 8 s (T144) | g at 15 s (T145) | LMCache's retrieve, µs/token, 8 s → 15 s | recompute price | paired contrast, 15 s − 8 s, loaded − recomputed |
|---|---|---|---|---|---|
| 151 | +91 [+71, +111] | **−13 [−34, +8]** — a tie | 327 → 189 | 233 | **−396 ms [−491, −300]** = −104 µs per hit token (110 / 90 paired) |
| 152 | +85 [+62, +109] | **−16 [−34, +3]** — a tie | 309 → 193 | 234 | **−386 ms [−489, −283]** = −101 µs per hit token (98 / 101 paired) |

**VERDICT: CONFIRMS — the gap left at 8 s was the drive still storing.** In both pairs the paired contrast is wholly below
zero. The 15-second cell ties in both (the interval includes zero; not a flip).

## What it says

* With the drive idle a long Llama-2 hit costs about 190 µs per token to load and 233 to recompute at batch 1 — and the
  request pays the same either way: the per-token load advantage is spent on what a load costs beyond LMCache's own
  retrieve (the same ≈ 50–100 µs per token seen in the anatomy note). On the shorter hits (T144: retrieve 145, price 146)
  the same arithmetic gave the same tie.
* So on Llama-2 the whole range is now measured on one drive with the same coin: **+280 to +465 µs per hit token at the
  anchor load** (T136, T144's controls), **+85 to +91 with one request in flight 8 s apart** (the drive still writing the
  previous request's 3.5 GB), **−13 to −21 with the drive idle** (8 s on the shorter hits, 15 s on the longer). The sign is
  the drive's state; it is never loading-faster on this drive, because the idle drive's own cost (86 µs per token at
  6.11 GB/s, plus the stack's) matches the batch-1 recompute price. Qwen2.5 and Llama-3 win because their KV per token is
  4–9× smaller for a similar price (T137, T143, T142).
* The expectation written in the registration — that the 15-second cell might flip — did not happen: the loads came down to
  189–193 µs per token, not to the 145 of the shorter hits (a 3.5 GB read at 6 GB/s is 0.6 s of device time on its own).

## Cost and caveats

Two arms, 2.1 h and 950 GB of drive writes each. Each pair shares one coin draw by construction; two pairs agree (−104 and
−101 µs per hit token). The 8-second twins were run 7–8 h earlier in another session; TTFT at a light load carries little
waiting, and the per-request pairing removes the request-mix variance, not a possible drift of the drive between the
sessions (its probe read 1.33 GB/s against a 1.24 baseline in both gates).
