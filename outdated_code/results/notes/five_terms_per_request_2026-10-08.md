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

## The formulas behind the floors (10-08 21:30, for slide 4)

Inputs. Llama-2-7B's config: 32 layers, hidden 4096, MLP width 11,008, 32 heads that all carry K and V (no grouped-query
attention), fp16 = 2 bytes per number. The workload's hit: 6,656 tokens. The peaks measured on this box (roofline note): GPU
matrix multiply 70.6 of 71 TFLOPS per 3090 (the floor uses 70, the low end of the 70.0-71.2 measured); host-to-GPU copy 13.47 of
15.75 GB/s per link (86 %); SSD sequential read 6.11 of 6.6 GB/s (93 %); HBM 936 GB/s (vendor). `tools/roofline.py` is the code.

* KV bytes per token = 2 (K and V) × 32 layers × 4096 × 2 B = 524,288 B (512 KiB); each GPU holds half, 262,144 B.
* Recompute, compute part: linear weights per layer = 4 × 4096² = 67.1 M (attention projections) + 3 × 4096 × 11,008 = 135.3 M
  (MLP) = 202.4 M; × 32 layers = 6.48 B; 2 FLOPs per weight = 12.95 GFLOP per token. Attention: QK^T and AV each 2 × 4096 per
  earlier token, averaged over positions = 2 × 32 × 4096 × 6,656 = 1.74 GFLOP. Total 14.70 GFLOP ÷ (2 GPUs × 70 TFLOPS = 140
  TFLOPS) = 105.0 us per token.
* Recompute, all-reduce part (TP=2 over PCIe, no NVLink): twice per layer the two GPUs sum their activations, hidden × 2 B =
  8 KiB (8,192 B) per token each time; 2 × 32 × 8,192 = 524,288 B per token ÷ 13.47 GB/s = 38.9 us. Floor 105.0 + 38.9 = 144.
* SSD load: 524,288 B ÷ 6.11 GB/s = 85.9 us per token (85.8 at exactly 6.11; the note's rate carries more digits).
* CPU load: 262,144 B (each GPU's half) ÷ 13.47 GB/s (its own link) = 19.5 us per token.
* GPU hit: HBM read of the half on each GPU, 262,144 B ÷ 936 GB/s = 0.28 us per cached token. Attention of the uncached tail over
  a cached token: 4 × 4096 FLOPs per layer per (new, cached) pair = 524,288 FLOPs over 32 layers; × the tail's tokens ÷ 140 TFLOPS.
  The 6.4 us of the five-terms note corresponds to a tail of about 1,700 tokens (back-solved here; the tail is the prompt's
  uncached part in this workload).
* Decision: no formula -- a round trip to LMCache's index plus the pricing of three cuts, on the host; measured only.
