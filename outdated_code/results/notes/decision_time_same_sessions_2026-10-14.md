# The decision time busy and overloaded, read in the same sessions; why busy and overloaded read alike (2026-10-14)

The user, 10-14, on slide 4: "why for cpu load busy load is more slower than overloaded? for decision the same situation". No new
run: every number below is read from banked arms. Reader for the decision: `tools/five_terms.py` (the T146 groups); per arm and
the split into round trip and arithmetic: `five_terms.decisions` on each serve log.

## The decision: slide 4 compared two experiments

Slide 4's Llama-2 decision row read the busy cell from T144's control arms (`lm_m1l_s8b4`, `lm_m2l_s8b4`: 6.44 / 10.27 ms, mean / P90)
and the overloaded cell from T136's coin arms (`lm_c1l_s32b4`, `lm_c2l_s32b4`: 5.97 / 9.23 ms): different tasks, sessions and days,
and T144 ran the page-cache evictor (`tools/pagecache_evictor.py`) for the whole arm while T136 kept the page cache on.

T146 ran the rule at both loads in the same four sessions. Per request, the rule's lookup round trip plus its arithmetic, ms:

| T146 arm | busy (up to 8 offered, B = 4): mean / P90, max | arm | overloaded (up to 32 offered, B = 4): mean / P90, max |
|---|---|---|---|
| lm_w1lz_s8b4 | 5.74 / 8.99, max 17.24 | lm_w1lz_s32b4 | 5.99 / 9.34, max 26.76 |
| lm_w2lz_s8b4 | 5.83 / 9.30, max 21.39 | lm_w2lz_s32b4 | 5.96 / 9.55, max 16.11 |
| lm_w3lz_s8b4 | 5.71 / 9.18, max 25.63 | lm_w3lz_s32b4 | 5.67 / 8.59, max 17.24 |
| lm_w4lz_s8b4 | 6.08 / 9.97, max 19.76 | lm_w4lz_s32b4 | 5.79 / 8.78, max 19.80 |
| **Llama-2, pooled** | **5.84 / 9.38, max 25.63** (n = 2,258; 95 % interval of the mean ± 0.11) | | **5.85 / 9.00, max 26.76** (n = 2,260; ± 0.10) |
| **Qwen2.5, pooled** (lm_w1-4qz) | **4.22 / 6.30, max 23.50** (n = 3,097; ± 0.06) | | **4.36 / 6.47, max 30.09** (n = 3,099; ± 0.07) |

In the same sessions Llama-2's decision costs the same busy and overloaded (5.84 against 5.85 ms). Qwen2.5's is 0.14 ms slower
overloaded, in each of the four sessions (busy 4.19-4.27, overloaded 4.30-4.43), the direction T143 also read (4.11 / 5.98 busy,
4.31 / 6.38 overloaded).

**Why T144's busy arms read higher.** Both parts of the decision are about 10 % slower there: the lookup round trip 4.48 / 4.47 ms
(T146 busy 3.96-4.25, T136 4.20 / 4.23) and the arithmetic 1.96 / 1.96 ms (T146 busy 1.75-1.83, T136 1.72 / 1.78). The arithmetic
runs in the scheduler process and never touches the drive, so the likely cause is host-side work beside the engine -- the
evictor ran only in T144 -- not the load. Not tested.

**Slide 4 from 10-14:** the decision busy 5.84 / 9.38, max 25.63, and overloaded 5.85 / 9.00, max 26.76 (T146, the same four
sessions); the Qwen2.5 card 4.22 / 6.30 busy and 4.36 / 6.47 overloaded. "LMCache alone" under each (1.09; 1.18-1.21) already came
from T146's never-load arms, the same sessions. Idle and light (2.82 / 3.71, 2.77 / 3.59) are unchanged (T145, T144). The bottom
line reads: the decision averages 2.82 ms idle and 5.84 ms loaded, worst 26.76.

## Busy and overloaded run the same batch

Both loads cap the engine's batch at B = 4; overloaded only lengthens the line outside it. vLLM's own engine stats (every 10 s)
in T156's Llama-2 arms:

| T156 arm | requests running: mean, max | waiting in line: mean | prompt tokens/s |
|---|---|---|---|
| lm_k1lc_s8b4 (busy) | 3.56, max 4 | 3.0 | 3,601 |
| lm_k1lc_s32b4 (overloaded) | 3.66, max 4 | 22.5 | 3,623 |
| lm_k2lc_s8b4 (busy) | 3.50, max 4 | 2.9 | 3,603 |
| lm_k2lc_s32b4 (overloaded) | 3.63, max 4 | 22.6 | 3,640 |

The terms paid after admission (the CPU load, the GPU hit, recompute, the decision) see the same few running requests at both
loads; the extra wait (median 6.3 s busy, 42.3 s overloaded on Llama-2) is subtracted before T156 and T158 / T159 read a term.

**The CPU-load cells.** Slide 4's Llama-2 cells read 23-31 busy and 10-22 overloaded (T156). Each is the arm's recompute price
minus the saving, about ± 17 us per token. Busy minus overloaded per session: k1 +9 ± 23, k2 +13 ± 23; over both sessions +11
[-6, +28] us per token. Qwen2.5: k1 -5 ± 13, k2 +1 ± 14; over both -2 [-12, +8]. Neither model shows a difference between the two
loads; on Qwen2.5 the order flips in one session.

## The batch moves the terms (Llama-3, T142: B = 4 against B = 8, same sessions)

The only banked arms at B = 8 are T142's Llama-3 coin arms (two sessions, hits s / l, both loads; three j1 arms ran on the previous
arm's files, flagged in the T142 note -- the pattern holds in j2 alone). From B = 4 to B = 8, per matched cell:

* recompute price: 165-258 to 227-319 us per token, up 17 to 43 % in all eight cells;
* the decision: 4.86-5.66 to 5.58-6.38 ms, up 0.24 to 1.13 ms in all eight;
* the SSD load: 25-69 to 26-77 us per token, no consistent direction (-8 to +16; the drive, not the batch, sets it on Llama-3);
* the CPU load and the GPU hit: never measured at B = 8.

The GPU KV cache is 65,536 tokens on both Llama-2 and Qwen2.5 in these arms (vLLM: "Maximum concurrency for 8,192 tokens per
request: 8.00x"), so a batch of 8 fits.
