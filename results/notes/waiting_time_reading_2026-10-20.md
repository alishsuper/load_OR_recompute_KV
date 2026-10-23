# The waiting-queue time per request on three models, read offline (2026-10-20 19:30)

The 10-09 reading (`results/notes/waiting_time_reading_2026-10-09.md`) gave Llama-2's four states and a Qwen2.5 card from the
pre-fix arms. The user, 10-20: "would it make sense to have the table like that for qwen and llama-3?" -- the same reader
(`tools/wait_time_reading.py`: vLLM's own `request_queue_time_seconds` and `time_to_first_token_seconds` histograms from each
banked arm's `logs/metrics_<arm>.prom`; quantiles interpolated inside the buckets, the first edge 0.3 s) on the banked Qwen2.5 and
Llama-3 arms at each state, all run since the copy fix (10-15), the co-tenant arms excluded (a shared drive is another state).
Per state the range across arms. Nothing ran.

## Qwen2.5-7B, hits of 3,328 tokens (the hit's SSD load 0.07 s at every state and the CPU-to-GPU hop 0.02 s both sit below the
## histogram's first edge, so the last column is the share waiting longer than 0.3 s)

| state | arms read | wait: mean | P50 | P90 | TTFT mean | wait's share of TTFT | waiting longer than 0.3 s |
|---|---|---|---|---|---|---|---|
| idle (one in flight, 15 s apart) | T174 lm_x9q/y9q_s0b4 | 0.00 s | < 0.3 | < 0.3 | 1.28-1.30 s | 0 % | 0 % |
| light (one in flight, 8 s apart) | T174 lm_x9q/y9q_s1b4 | 0.00 s | < 0.3 | < 0.3 | 1.29-1.30 s | 0 % | 0 % |
| busy load (up to 8 offered) | T167 lm_e6/f6 qn/qz/qa_s8b4, T173 lm_x8q/y8q_s8b4 | 2.35-4.47 s | 2.35-6.42 | 4.82-9.30 | 3.70-6.74 s | 63-67 % | 77-80 % |
| overloaded (up to 32 offered) | T173 lm_x8q/y8q_s32b4 | 27.7-28.1 s | 31.1-32.1 | 39.1-39.3 | 29.7-30.0 s | 93.5-93.6 % | 97.0-97.1 % |

The busy range is the policy: the arms that load every hit (the rule, LMCache as shipped) wait 2.35-2.36 s with a TTFT of
3.70-3.72 s, the coin arms (half the hits loaded) 3.52-3.54 s, the never-load arms 4.47 s with a TTFT of 6.72-6.74 s -- loading
feeds back into the wait, because a loaded request leaves the GPU sooner.

## Llama-3-8B, hits of 6,656 tokens (the hit's SSD load from slide 3: idle 0.23 s, light 0.22 s, busy 0.45 s, overloaded 0.41 s;
## the CPU-to-GPU hop 0.045 s; at idle and light the load sits below the first edge, so those cells are the share waiting longer than 0.3 s)

| state | arms read | wait: mean | P50 | P90 | TTFT mean | wait's share of TTFT | requests waiting longer than the whole SSD load | waiting longer than 0.3 s |
|---|---|---|---|---|---|---|---|---|
| idle (one in flight, 15 s apart) | T176 lm_e9t/f9t_s0b4 | 0.00 s | < 0.3 | < 0.3 | 1.37-1.43 s | 0 % | 0 % | 0 % |
| light (one in flight, 8 s apart) | T176 lm_e9t/f9t_s1b4 | 0.00 s | < 0.3 | < 0.3 | 1.37-1.43 s | 0 % | 0 % | 0 % |
| busy load (up to 8 offered) | T175 lm_u9t/v9t_s8b4, T177 lm_g9/h9 tn/tz/ta_s8b4 | 2.78-4.75 s | 3.08-6.53 | 5.00-9.32 | 4.60-7.29 s | 60-65 % | 77.7-81.1 % | 78.1-84.7 % |
| overloaded (up to 32 offered) | T176 lm_e9t/f9t_s32b4, T177 lm_g9/h9 tn/tz/ta_s32b4 | 23.5-37.6 s | 24.3-42.8 | 36.0-48.6 | 25.3-40.2 s | 92.6-93.6 % | 96.6-97.5 % | 96.8-97.6 % |

The ranges are the policy again: busy, the loading arms wait 2.78-2.83 s (TTFT 4.60-4.69), the coin arms 3.82-3.88 s, never-load
4.73-4.75 s (TTFT 7.28-7.29); overloaded, the loading arms 23.5-23.7 s, the coin arms 30.5-30.7 s, never-load 37.6 s.

## Llama-2-7B (unchanged from the 10-09 reading, for the slide)

| state | wait: mean | P50 | P90 | TTFT mean | wait's share of TTFT | requests waiting longer than the whole SSD load |
|---|---|---|---|---|---|---|
| idle | 0.00 s | < 0.3 | < 0.3 | 1.78 s | 0 % | 0 % |
| light | 0.00 s | < 0.3 | < 0.3 | 0.87-1.68 s | 0 % | 0 % |
| busy load | 4.66-5.14 s | 6.14-6.64 | 9.23-9.38 | 6.99-7.81 s | 65-67 % | 67-75 % |
| overloaded | 39.8-40.4 s | 43.3-43.8 | 49.9-53.6 s | 42.3-43.0 s | 94 % | 95.5-95.9 % |

## What it says, on three models

* **The wait is the same shape on every model:** none at one in flight; under the busy load about two thirds of the time to
  first token (60-67 %), three requests in four waiting longer than 0.3 s; overloaded, 93-94 % of TTFT and nearly every request.
  The wait is the load's queue, not the model's: Llama-2 (512 KB per token), Llama-3 (128 KB) and Qwen2.5 (57 KB) wait 4.7-5.1,
  2.8-4.8 and 2.4-4.5 s at the busy load.
* **The hit's load fits inside the wait for most requests on every model:** on Llama-3 77.7-81.1 % of busy requests wait longer
  than their hit's whole SSD load (0.45 s), 96.6-97.5 % overloaded; on Qwen2.5 the load (0.07 s) is below what the histogram can
  resolve, and 77-80 % wait longer than 0.3 s; on Llama-2, 67-75 % and 95.5-95.9 %.
* **Loading feeds back into the wait** where loading is the better policy: on Qwen2.5 and Llama-3 the loading arms wait about
  half of never-load's (2.35 against 4.47 s; 2.8 against 4.75 s), because a loaded request leaves the GPU sooner. On Llama-2 the
  rule rarely loads, so its arms wait like never-load's.

## Addendum 2026-10-23 22:40: the longest wait, as the histogram bounds it (the user: "include three number mean p90 and max")

vLLM reports the wait as a histogram (edges 0.3, 0.5, 0.8, 1, 1.5, 2, 2.5, 5, 10, 15, 20, 30, 40, 50, 60, 120 ... s), not each
request's wait, so the longest wait of an arm is known only to its bucket: the highest non-empty one. Per state, the upper edge
of that bucket over all the arms the tables above read (`tools/wait_time_reading.py`'s parser on each `logs/metrics_<arm>.prom`;
the arms per state as listed above):

| model | idle | light | busy load | overloaded |
|---|---|---|---|---|
| Llama-2-7B | < 0.3 s (all 400 in the first bucket) | < 0.3 s | < 20 s (eight arms' longest in 10-15 s, lm_w2lz's in 15-20, lm_x1lc's in 5-10) | < 60 s (every arm's longest in 50-60 s, 92-156 requests there) |
| Qwen2.5-7B | < 0.3 s | < 0.3 s | < 15 s (seven arms' longest in 10-15 s, one to three requests there; lm_f6qz's in 5-10) | < 50 s (both arms' longest in 40-50 s, 52-59 requests there) |
| Llama-3-8B | < 0.3 s | < 0.3 s | < 15 s (every arm's longest in 10-15 s, one to three requests there) | < 60 s (the never-load arms' longest in 50-60 s, one request each; the six others in 40-50 s) |

So the worst wait is two to three times the mean at the busy load (a P90 of 5-9 s, a max under 15-20 s) and 1.3-1.5x the mean
overloaded (a max under 50-60 s against means of 24-40 s): the tail is a burst's last request, not an outlier.

## Addendum 2026-10-23 23:10: one number per cell, in milliseconds (the user: "the number in the cell must be mean p90 and max
## ... don't include any range")

Pooled over every arm the tables above read at the state (the histograms summed; the arms per cell: Llama-2 2 / 6 / 10 / 8,
Qwen2.5 2 / 2 / 8 / 2, Llama-3 2 / 2 / 8 / 8 at idle / light / busy / overloaded). The wait: vLLM's `request_queue_time_seconds`
-- the mean exact, the P90 interpolated inside its bucket, the max the upper edge of the highest non-empty bucket. The TTFT: the
client's per-request records (`results/.../<arm>.json`, the `ttft` of every request without an error; Llama-3 lacks 4-27 of 8,000
at a state) -- mean, P90 and max exact. Script: the session's `wait_pooled.py` on `tools/wait_time_reading.py`'s parser.

| model | state | requests | wait mean | wait P90 | wait max | TTFT mean | TTFT P90 | TTFT max | wait > the hit's SSD load | wait > 0.3 s |
|---|---|---|---|---|---|---|---|---|---|---|
| Llama-2-7B | idle | 800 | 0.02 | < 300 | < 300 | 1,786 | 2,154 | 3,214 | 0 % | 0 % |
| Llama-2-7B | light | 2,400 | 0.02 | < 300 | < 300 | 1,296 | 1,769 | 1,788 | 0 % | 0 % |
| Llama-2-7B | busy load | 10,000 | 5,050 | 9,338 | < 20,000 | 7,627 | 9,958 | 17,988 | 73 % | 79 % |
| Llama-2-7B | overloaded | 8,000 | 39,996 | 51,516 | < 60,000 | 42,598 | 52,826 | 61,319 | 96 % | 97 % |
| Qwen2.5-7B | idle | 800 | 0.02 | < 300 | < 300 | 1,295 | 1,592 | 1,624 | n/a | 0 % |
| Qwen2.5-7B | light | 800 | 0.02 | < 300 | < 300 | 1,299 | 1,597 | 1,628 | n/a | 0 % |
| Qwen2.5-7B | busy load | 8,000 | 3,175 | 8,264 | < 15,000 | 4,889 | 8,364 | 12,768 | n/a | 78 % |
| Qwen2.5-7B | overloaded | 2,000 | 27,894 | 39,160 | < 50,000 | 29,824 | 41,042 | 47,166 | n/a | 97 % |
| Llama-3-8B | idle | 800 | 0.02 | < 300 | < 300 | 1,410 | 1,712 | 1,765 | n/a | 0 % |
| Llama-3-8B | light | 800 | 0.02 | < 300 | < 300 | 1,409 | 1,714 | 1,769 | n/a | 0 % |
| Llama-3-8B | busy load | 8,000 | 3,548 | 8,513 | < 15,000 | 5,657 | 8,985 | 13,547 | 79 % | 80 % |
| Llama-3-8B | overloaded | 8,000 | 28,847 | 45,675 | < 60,000 | 30,958 | 48,127 | 52,727 | 97 % | 97 % |

n/a: the hit's SSD load (Qwen2.5 0.07 s; Llama-3 at one in flight 0.22-0.23 s) sits below the histogram's first edge, 0.3 s.
At one in flight the wait is 0.02 ms a request: the scheduler admits every request in the step it arrives. Under the busy load
the wait is two thirds of the TTFT on every model (5,050 of 7,627 ms; 3,175 of 4,889; 3,548 of 5,657), overloaded 93-94 %.
Pooling mixes the policies at a state (the loading arms wait less than never-load's, above), which is why the earlier tables
carried ranges; the slide carries the pooled number and points here.

The wait's share of the TTFT's mean (the pooled wait mean over the pooled TTFT mean), idle / light / busy / overloaded:
Llama-2 0 % / 0 % / 66 % / 94 %; Qwen2.5 0 % / 0 % / 65 % / 94 %; Llama-3 0 % / 0 % / 63 % / 93 % (10-23 23:30, for slide 16's second table).
