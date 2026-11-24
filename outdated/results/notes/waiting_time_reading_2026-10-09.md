# The waiting-queue time per request, read offline (2026-10-09 10:00)

**Why.** Prof. Du, 10-09 meeting: under load a request sits in vLLM's waiting queue before it is admitted to the running queue;
the cache check and the load could start during that wait, so the load's cost is paid while the request would otherwise sit
idle -- "whether you want to preload, by how much time, then you shorten the loading" before comparing it with recompute. The
first question is how much wait there is, per state of the machine, against how long a hit's load takes there. Nothing ran for
this note: every banked arm's metrics snapshot (`logs/metrics_<arm>.prom`) carries vLLM's `request_queue_time_seconds`
histogram, the time each request spent in the WAITING phase (arrival to scheduling), and `time_to_first_token_seconds`.
`tools/wait_time_reading.py` reads them (tests/test_wait_time_reading.py). Quantiles are interpolated inside the histogram's
buckets (edges 0.3, 0.5, 0.8, 1, 1.5, 2, 2.5, 5, 10, 15, 20 ... s), so they are approximate to a bucket's width; waits below the
first edge, 0.3 s, are unresolved and reported as such.

## Llama-2-7B, hits of 6,656 tokens (the five-terms states; the hit's SSD load at each state from the per-request note: light
## 2.14 s, busy 4.36 s, overloaded 4.44 s; the CPU-to-GPU hop 0.047 s, T148)

| state | arms read | wait: mean | P50 | P90 | TTFT mean | wait's share of TTFT | requests waiting longer than the whole SSD load | waiting longer than 0.3 s |
|---|---|---|---|---|---|---|---|---|
| idle (one in flight, 15 s apart) | T145 lm_m1l/m2l_s1b4 | 0.00 s | < 0.3 | < 0.3 | 1.78 s | 0 % | 0 % | 0 % |
| light (one in flight, 8 s apart) | T147 lm_v1/v2lg0/1_s1b4, T148 lm_x1/x2lc_s1b4 | 0.00 s | < 0.3 | < 0.3 | 0.87-1.68 s | 0 % | 0 % | 0 % |
| busy load (up to 8 offered) | T146 lm_w1-w4 lz/ln_s8b4, T147 lm_v1lg0_s8b4, T148 lm_x1lc_s8b4 | 4.66-5.14 s | 6.14-6.64 | 9.23-9.38 | 6.99-7.81 s | 65-67 % | 67-75 % | 78-82 % |
| overloaded (up to 32 offered) | T146 lm_w1-w4 lz/ln_s32b4 | 39.8-40.4 s | 43.3-43.8 | 49.9-53.6 | 42.3-43.0 s | 94 % | 95.5-95.9 % | 97 % |

## Qwen2.5-7B, hits of 3,328 tokens (the SSD load 0.06 s and the CPU hop 0.014 s both sit below the first edge)

| state | arm | wait: mean | P50 | P90 | TTFT mean | wait's share | waiting longer than 0.3 s |
|---|---|---|---|---|---|---|---|
| busy, the rule (loads every hit) | lm_w1/w4qz_s8b4 | 2.31-2.32 s | 2.29-2.30 | 4.80-4.81 | 3.65-3.68 s | 63-64 % | 77 % |
| busy, never-load | lm_w1/w4qn_s8b4 | 4.46-4.47 s | 6.41-6.42 | 9.29-9.30 | 6.71-6.74 s | 66-67 % | 78-79 % |
| overloaded, the rule | lm_w1/w4qz_s32b4 | 19.1-19.2 s | 19.2 | 31.9-32.1 | 20.6 s | 93 % | 97 % |
| overloaded, never-load | lm_w1/w4qn_s32b4 | 35.7 s | 42.7 | 48.5 | 38.0 s | 94 % | 97 % |

## What it says

1. **Under load the wait IS the time to first token.** At the busy load the wait is two thirds of TTFT (5.1 of 7.7 s); overloaded,
   94 % (40 of 42.5 s). The terms we measured this week -- the load or the recompute of the hit, 1.8-4.4 s -- are the other
   third, or the other sixteenth. At one in flight (idle, light) there is no wait at all: every request is admitted within the
   histogram's first 0.3 s, as Prof. Du said of the light-load case.
2. **At the busy load three requests in four wait longer than their hit's whole SSD load** (74 % against 4.36 s), overloaded 96 %.
   A load started at arrival would be finished before admission for those; the quarter admitted at once (the first of each
   burst) gain nothing and keep today's decision.
3. **The staging route needs no GPU memory and turns the expensive term into the cheap one.** Prefetch from the SSD into CPU
   memory during the wait, load from CPU memory at admission: the visible cost of the hit falls from the SSD hop (4.36 s at the
   busy load, never worth it against 1.81 s of recompute) to the CPU hop (0.047 s, T148: always worth it). On Llama-2 at the busy
   load the decision flips from "never load" to "load" for three hits in four, and the GPU holds nothing early -- Prof. Du's
   memory caveat answered by the tier in between. The CPU tier's capacity (16 GB here, 3.5 GB per hit) becomes the bound.
4. **Loading feeds back into the wait.** On Qwen2.5 the rule's loads halve the wait against never-load (busy 2.3 vs 4.5 s,
   overloaded 19 vs 36 s): loaded requests reach their first token sooner and leave the running queue sooner, so the queue
   drains faster. A preload that hides loads shortens the very waits it relies on; the equilibrium wait, not today's, is the
   quantity a preload decision must predict. On Llama-2 the rule and never-load show the same waits because the rule loads
   almost nothing there.
5. **What one load costs the others becomes the limit.** Preloads for waiting requests add reads to the drive while the running
   ones load; at the busy load the engine admits about 0.56 requests per second with half of them hits, roughly 1 GB/s of
   preload traffic against a 6.1 GB/s drive on paper -- but the measured load already runs at 7.6 times its floor there because
   reads queue behind each other, so preloads compete with each other and with the running loads. That is T92's question, now
   with a reason to answer it: the preload budget is bounded by the externality.

## What this reading cannot say, and the next step

The histogram is of the existing policy's queues; a preload changes the queue it is read from (point 4), and the drive's
response to the added reads (point 5) is not in it. It also cannot say how much a preload would actually shorten TTFT: that
needs an arm. The searching time Prof. Du asked to count, LMCache's lookup at about 1.1 ms plus our pricing, is three orders
below the waits here, so under load it is free in the waiting phase and only matters where there is no wait, which is where
proposition 2 already says not to pay it.

Next, to discuss before any build (the user's rule after a meeting): (a) a design note for the preload decision -- start the
SSD-to-CPU prefetch at arrival when the predicted wait exceeds the transfer time, with the externality as the budget; (b) the
cheapest sufficient experiment -- a prefetch-at-arrival arm beside the rule at the busy load on Llama-2 (hiloc4800L), two
sessions, judged on TTFT and on the drive's queue; (c) the model's third assumption ("the load finishes before the prefill starts,
so the paths add") replaced by a wait term W_q the scheduler reads per request, which vLLM already reports.
