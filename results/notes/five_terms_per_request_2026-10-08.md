# The five terms per request: one 6,656-token Llama-2 hit (2026-10-08)

Derived from `results/notes/five_terms_estimates_2026-10-07.md` (the per-token means per state, Llama-2-7B on two RTX 3090s) and
`results/notes/roofline_2026-09-30.md` (the floors and the measured ceilings). Nothing here is a new measurement: each per-token
mean is multiplied by the workload's hit length, 6,656 tokens; the decision is paid once per request and is copied as it is.
Written for the 10-09 deck's slides 4 and 6 (the user, 10-08 20:40: the per-token table and the per-request table answer
different questions, so each gets a slide). "Busy load" is the user's 10-08 word for the load the earlier notes call the anchor
load: bursts of up to 8 offered.

| per request, 6,656-token hit | idle | light | busy load | deep waiting |
|---|---|---|---|---|
| recompute (222 / 223 / 272 / 277 us per token) | 1.48 s | 1.48 s | 1.81 s | 1.84 s |
| SSD load (220 / 322 / 655 / 667 us per token) | 1.46 s | 2.14 s | 4.36 s | 4.44 s |
| CPU load, floor (19.5 us per token) | 0.13 s | 0.13 s | 0.13 s | 0.13 s |
| GPU hit, floor (0.28 + 6.4 = 6.68 us per cached token) | 0.044 s | 0.044 s | 0.044 s | 0.044 s |
| decision, paid once per request | 2.82 ms | 2.77 ms | 6.44 ms | 5.97 ms |

Arithmetic: 222 × 6,656 = 1,477,632 us = 1.48 s; 272 × 6,656 = 1.81 s; 220 × 6,656 = 1.46 s; 655 × 6,656 = 4.36 s; 19.5 × 6,656 =
0.13 s; 6.68 × 6,656 = 0.044 s.

**The crossing.** Idle, loading this hit from the SSD (1.46 s) and recomputing it (1.48 s) cost the same; at the busy load loading
costs 4.36 s against 1.81 s, 2.4 times more. The decision is 0.2 % (idle) to 0.4 % (busy) of the request's time on either path on
this hit; on a 256-token hit (57 ms to recompute idle) the same 6 ms is a tenth.

**The floors' evidence** (roofline note, measured ceilings): GEMM 70.6 of 71 TFLOPS per 3090; pinned host-to-GPU copy 13.47 of
15.75 GB/s (86 %); SSD sequential read 6.11 of 6.6 GB/s (93 %). Floors, Llama-2: recompute 144 = 105.0 (14.70 GFLOP per token over
two GPUs at 70.6 TFLOPS) + 38.9 (the all-reduce); SSD 85.9 (524,288 B per token over 6.11 GB/s); CPU 19.5 (each GPU's half over its
13.47 GB/s link); GPU hit 0.28 (one HBM read at 936 GB/s) + 6.4 (the suffix's attention over the cached tokens).
