# The five terms, estimated from the banked arms (2026-10-07)

The user, 10-07: the professors will want "the estimation of each of those five values". The model (docs/notes/handoff_2026-09-21_five_term_plan.md §3):

    TTFT(cut) = W(g) + t_dec(g) + T_GPU(h_G; g) + [cut ≥ C]·T_CPU(h_C; g) + [cut = S]·T_SSD(h_S; g, d) + T_rec(L − loaded; g)

Per term: the roofline floor (idle hardware, `tools/roofline.py`, measured ceilings: 70.6 TFLOPS per 3090, 13.47 GB/s host-to-GPU,
6.11 GB/s SSD read) and the per-request distribution measured in the arms, by state. **median / P90**, max where it matters.
Tool: `tools/five_terms.py` (reads each arm's per-lookup `RLKV-DEC` lines and LMCache's own `Retrieved ... cost` lines, joined by
request id). States: idle = one request in flight, issued 15 s apart (T145); light = 8 s apart (T144); anchor = up to 8 offered, B=4
(T144 control, T146); deep waiting = up to 32 offered, B=4 (T136, T146). "evicted" = every load read the device (T143–T145,
device share 1.00); T136, T142 and T146 ran with the page cache on.

## Llama-2-7B, two RTX 3090s (524,288 B of KV per token), long hits (3,328 / 6,656 tokens)

| term | floor | idle | light | anchor | deep waiting |
|---|---|---|---|---|---|
| T_rec, µs/token (the price the engine read per request) | 144 (105.0 compute + 38.9 all-reduce) | 222 / 230 | 222 / 230 | 266 / 302 (T144) · 278 / 298 (T146) | 270 / 314 (T136) · 277 / 297 (T146) |
| T_SSD, µs/token (pure-SSD loads, LMCache's retrieve) | 86 | 192 / 396 | 316 / 494 | 429 / 1,450, max 1,964 | 335 / 1,643, max 2,025 (device share 0.79–0.82) |
| T_CPU, µs/token | 19.5 | not valid: LMCache's timer reads 10.0–11.0 on 2–16 pure-CPU loads per state, **half the link's floor** | | | |
| T_GPU, µs per cached token | 0.28 HBM read; the suffix's attention over it 6.4 | not timed; 5–10 % of lookups had GPU-resident tokens | | | |
| t_dec, ms per request: LMCache's lookup alone (never-load arms, mean / max) | none | — | — | 1.09 / 9.18 | 1.18–1.21 / 6.0–7.1 |
| t_dec with the rule, ms per request (total; the medians of its two parts: lookup round trip, arithmetic) | none | 2.79 / 3.71 (1.94, 0.82) | 2.75 / 3.59 | 5.09 / 8.99, max 17 (3.51, 1.53; T146) | 5.31 / 9.47, max 26.8 (3.70, 1.52) |

Short hits (1,536 / 3,328) at the light load: T_rec 121 / 137, T_SSD 146 / 466.

## Qwen2.5-7B, one RTX 3090 (57,344 B per token)

| term | floor | anchor | deep waiting |
|---|---|---|---|
| T_rec, µs/token | 194 | 258 / 306 (T143) · 268 / 281 (T146) | 258 / 309 (T143) · 271 / 278 (T146) |
| T_SSD, µs/token (evicted, T143) | 9.4 | 17 / 21, max 40 | 17 / 21, max 48 |
| T_CPU, µs/token | 4.26 | not valid: LMCache's timer reads 2.4–2.5, below the floor | |
| T_GPU, µs per cached token | 0.06 HBM read; attention over it 9.8 | not timed; 2–3 % of lookups | |
| t_dec, ms: LMCache's lookup alone (never-load, mean) | none | 0.76 | — |
| t_dec with the rule, ms (total; lookup, arithmetic medians) | none | 3.91 / 6.10, max 22 (2.99, 0.86) | 3.94 / 6.49, max 29 (3.01, 0.84) |

## Llama-3-8B, two RTX 3090s (131,072 B per token; page cache on, device share 0.54–0.93)

T_rec 248 / 311 (anchor), 252 / 322 (deep), floor 150. T_SSD 30 / 125 (both loads), floor 21.5. T_CPU timer 2.9–3.0 against a floor of
4.87 (not valid). t_dec with the rule 4.97 / 8.57 ms (anchor), 5.15 / 8.69 (deep).

## What the estimates show

1. **The SSD term is the one the state moves most, and only where the KV is large.** Llama-2: median 2.2× its floor idle, 3.7× at a
   light load, 5× at the anchor load; P90 4.6× → 17×. Qwen2.5: 1.8× its floor and the same at both loads -- at 57 kB per token the
   drive is never the bottleneck. Idle, Llama-2's load already costs 2.2× its floor: the per-chunk path (open, read, copy), not the
   drive's bandwidth.
2. **The recompute price moves with the batch, not the queue:** Llama-2 1.5× its floor (144) at batch 1 (idle, light), 1.9× at B=4; anchor
   and deep waiting read the same (T130's finding, again). Qwen2.5 1.3–1.4×.
3. **Two independent estimates of T_rec agree at idle and light load.** The coin's TTFT gap per hit token is T_SSD − T_rec when nothing
   waits: idle 191 − (−14.5) → T_rec ≈ 205 µs/token; light 316 − 88 → ≈ 228; the engine's own price read 222–234. At the anchor load
   they part: a load there also makes requests wait, so the TTFT gap (+280 to +339) exceeds T_SSD − T_rec. That excess is W, the
   wait term, and proposition 3's externality.
4. **The decision is not free, and most of it is LMCache's own lookup round trip.** Without the rule (the never-load arms) that
   lookup averages 1.1–1.2 ms at load on Llama-2 and 0.8 on Qwen2.5. With the rule and its measurement installed, the same round trip
   averages 3.8–4.0 ms on Llama-2 at the same loads, and the rule's arithmetic adds about 1.5 ms (median): about 5 ms per request,
   P90 9–10 ms, worst 27 ms -- above our 10 ms bar only in the tail. Which part of the installed path adds the extra ~2.7 ms to the
   round trip is not split yet. Against never-load in T146 it did not show in TTFT (+6 ms at the anchor load), but it is on every
   request's path.
5. **The CPU term has no valid measurement.** LMCache's own retrieve timer reports CPU hits at 18–20 GB/s on one GPU, above the
   13.47 GB/s the link carries: its clock stops before the asynchronous host-to-GPU copy ends. The floor (19.5 µs/token Llama-2, 4.3
   Qwen2.5) is the best estimate we have; an earlier native-offload arm read 9.5–11.6 GB/s (≈ 25 µs/token on Llama-2).
6. **The GPU term is not timed.** Few lookups carry GPU-resident tokens (2–10 %). Its floor -- one HBM read of the cached KV plus the
   suffix's attention over it -- is paid by every cut, so it changes TTFT but never the decision.

## Caveats

* T_rec here is the engine's running price (an EMA of per-request samples, `rlkv_sched_rule._p_observe`, T114's definition): its P90
  understates the per-request tail. Slide 4 shows 341–343 µs/token at B=4 from vLLM's prefill histogram on the GPU-term sessions'
  CPU-tier arms; the histogram estimator assumes every hit was loaded, so it cannot be applied to the never-load and rule arms
  (it reads 509–521 there). The two values come from different estimators on different arms and are not reconciled yet.
* T_SSD is LMCache's own per-rank timer, the request's load taken as the slower rank, on loads with no CPU part. It includes the copy to
  the GPU. T136 and the Llama-3 arms ran with the page cache on.
* The idle state exists for Llama-2 only; Qwen2.5 and Llama-3 have the anchor and deep-waiting states.
* W (the wait for a batch slot) is not one of the five terms but dominates TTFT at these loads (Llama-2 anchor: 7.6 s mean TTFT).

## What would close the two gaps (proposals, not run)

* **T_CPU:** a timer that synchronises on the copy (a serving-path change, side branch and smoke first), or as a cheaper first step
  an idle microbenchmark of LMCache's CPU retrieve with `torch.cuda.synchronize()`.
* **T_GPU:** an arm whose requests repeat a document back to back, so vLLM's prefix cache serves it, against the same requests with
  the prefix cache off: the TTFT difference per cached token.

## Average, tail and worst, and the hit rate (added 2026-10-07 after re-reading the meeting records; the slide-4 table)

The 09-21 record asks whether a load time is "the worst one or the average one" (Q2) and the 09-30 minutes ask for the hit rate in
the cost. Per request, pooled over each state's two sessions: **mean / P90**, the mean as a multiple of the floor, and the worst
request (max). Llama-2 states: idle = T145, light = T144 long hits (one request in flight, every load from the device), anchor = T144's
control (every load from the device), deep waiting = T136 (page cache on: the device served 0.79–0.82 of the loaded bytes). Floors:
recompute 144 = 105.0 + 38.9 (compute + all-reduce, measured ceilings), SSD 85.9, CPU 19.5; the GPU hit 0.28 (HBM read) + 6.4 (the
suffix's attention over it) per cached token.

| Llama-2 | idle | light | anchor | deep waiting |
|---|---|---|---|---|
| recompute, us/token | 222 / 230, 1.5×, max 234 | 223 / 230, 1.5×, max 234 | 272 / 302, 1.9×, max 461 | 277 / 314, 1.9×, max 469 |
| SSD load, us/token | 220 / 396, 2.6×, max 524 | 322 / 494, 3.7×, max 675 | 655 / 1,450, 7.6×, max 1,964 | 667 / 1,643, 7.8×, max 2,025 |
| SSD load P90 as a multiple of the floor | 4.6× | 5.8× | 16.9× | 19.1× |
| decision, ms per request (the rule's lookup + arithmetic) | 2.82 / 3.71, max 6.97 | 2.77 / 3.59, max 4.92 | 6.44 / 10.27, max 25.34 | 5.97 / 9.23, max 26.39 |
| LMCache's lookup alone (never-load arms, T146), mean ms | — | — | 1.09 | 1.18–1.21 |
| requests with a cached prefix beyond the GPU | 50 % | 50 % | 57 % | 57 % |
| of those: SSD part / CPU part / GPU part | 99 / 1 / 5 % | 99 / 1 / 5 % | 99 / 2 / 6 % | 99 / 2 / 6 % |

P99 of the SSD load: 486, 591, 1,813, 1,950 us/token; of the decision: 4.74, 4.25, 16.18, 16.44 ms.

| Qwen2.5 (T143, every load from the device) | anchor | deep waiting |
|---|---|---|
| recompute, us/token (floor 196.0) | 260 / 306, 1.3× | 260 / 309, 1.3× |
| SSD load, us/token (floor 9.4) | 18 / 21, 1.9×, max 40 | 18 / 21, 1.9×, max 48 |
| decision, ms per request | 4.11 / 5.98, max 18.95 | 4.31 / 6.38, max 26.51 |
| requests with a cached prefix beyond the GPU; of those SSD / CPU / GPU part | 75 %; 67 / 41 / 3 % | 75 %; 67 / 41 / 3 % |

**What the averages add.** The mean SSD load sits well above its median under load (Llama-2 anchor: 655 against 429): a minority
of loads takes several times longer, and the average pays for them. The hit rates are the workload's, not a general property: on
this Llama-2 workload nearly every cached prefix beyond the GPU lives on the SSD (99 %), so the SSD term carries the decision; on
Qwen2.5 four in ten carry a CPU part, the term that still has no valid timer.
