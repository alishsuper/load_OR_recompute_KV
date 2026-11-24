# The searching time per request on three models, read offline (2026-10-20 19:45)

The 10-09 reading (`results/notes/searching_time_reading_2026-10-09.md`) gave Llama-2's three states and one Qwen2.5 row. The
user, 10-20: "searching time is done only for llama-2.7?" -- the same reader (`tools/search_time_reading.py`: the scheduler's
decision line per request carries the lookup's round trip `rtt_us` and the pricing time `rule_us`; the never-load arms carry
LMCache's own lookup timer `term_lookup_*`) on the banked Qwen2.5 and Llama-3 arms at each state, all run since the copy fix,
co-tenant arms excluded. Per state the range across arms. Nothing ran. Milliseconds per request, measured in the scheduler at
admission.

## Qwen2.5-7B (one GPU)

| state | arms | the lookup round trip: mean / P50 / P90 / max | the pricing: mean / P90 / max | both, mean | LMCache's lookup alone (never-load arms) |
|---|---|---|---|---|---|
| one in flight (idle and light) | T174 lm_x9q/y9q_s0b4, _s1b4 (the coin) | 1.88-1.99 / 1.83-2.02 / 2.41-2.59 / 2.79-4.00 | 0.78-0.79 / 0.94-1.00 / 1.09-1.40 | 2.66-2.77 | 0.67 (T188 lm_m0qn_s1b4, light, 10-25; max 1.18) |
| busy load (up to 8) | T167 lm_e6/f6qz_s8b4 (the rule), T173 lm_x8q/y8q_s8b4 (the coin) | 3.01-3.11 / 2.95-3.04 / 3.82-4.09 / 7.59-14.50 | 1.37-1.52 / 2.60-2.83 / 12.61-19.07 | 4.40-4.63 | 0.81 (T167 lm_e6/f6qn_s8b4; max 4.11-6.38) |
| overloaded (up to 32) | T173 lm_x8q/y8q_s32b4 (the coin) | 3.01-3.10 / 3.00-3.06 / 4.04-4.27 / 7.24-9.15 | 1.48-1.57 / 2.45-2.62 / 25.45-28.23 | 4.49-4.67 | 0.79 (T146 lm_w1/w4qn_s32b4; max 3.77-5.08) |

## Llama-3-8B (two GPUs)

| state | arms | the lookup round trip: mean / P50 / P90 / max | the pricing: mean / P90 / max | both, mean | LMCache's lookup alone (never-load arms) |
|---|---|---|---|---|---|
| one in flight (idle and light) | T176 lm_e9t/f9t_s0b4, _s1b4 (the coin) | 2.08-2.12 / 2.04-2.15 / 2.61-2.84 / 3.77-5.57 | 1.05-1.08 / 1.28-1.36 / 1.71-1.88 | 3.14-3.19 | | 0.67 (T188 lm_m0tn_s1b4, light, 10-25; max 1.46) |
| busy load (up to 8) | T177 lm_g9/h9tz_s8b4 (the rule), T175 lm_u9t/v9t_s8b4 (the coin) | 4.12-4.25 / 3.55-3.64 / 6.61-6.98 / 12.30-23.62 | 1.85-2.03 / 2.59-2.99 / 4.35-10.39 | 5.97-6.26 | 1.14 (T177 lm_g9/h9tn_s8b4; max 7.68-8.30) |
| overloaded (up to 32) | T177 lm_g9/h9tz_s32b4 (the rule), T176 lm_e9t/f9t_s32b4 (the coin) | 4.02-4.29 / 3.45-3.58 / 6.33-7.19 / 11.92-18.51 | 1.86-1.99 / 2.65-2.96 / 7.97-14.53 | 5.87-6.28 | 1.17-1.23 (T177 lm_g9/h9tn_s32b4; max 10.36-12.70) |

## Llama-2-7B (unchanged from the 10-09 reading, for the slide)

| state | the lookup round trip: mean / P90 / max | the pricing: mean / P90 / max | both, mean | LMCache's lookup alone |
|---|---|---|---|---|
| one in flight (idle and light) | 1.73-1.97 / 2.28-2.51 / 3.63-4.09 | 0.72-0.84 / 0.98-1.11 / 1.24-1.48 | 2.45-2.82 | 0.62-0.69 |
| busy load (the rule) | 3.96-4.25 / 6.11-7.18 / 15.26-16.55 | 1.75-1.83 / 2.95-3.20 / 6.77-11.73 | 5.71-6.08 | 1.09-1.24 |
| overloaded (the rule) | 3.93-4.21 / 6.00-6.67 / 11.50-24.80 | 1.74-1.79 / 2.80-2.90 / 9.49-13.25 | 5.67-5.99 | 1.17-1.18 |

## T188: LMCache's lookup alone at one in flight (added 2026-10-25 08:10)

Registered 10-21 (`docs/notes/t188_lookup_alone_2026-10-21.md`): one never-load arm per model at the light cell (`light_p8`, one
request in flight, 8 s apart, B = 4, 400 requests), the term timers on, our copy on. No bar: a reading. Reader
`tools/search_time_reading.py` (`term_lookup_us` over `term_lookup_calls`; `term_lookup_us_max`).

| model | arm | valid | LMCache's lookup alone: n / mean / max | mean TTFT |
|---|---|---|---|---|
| Qwen2.5-7B | lm_m0qn_s1b4 (session qwen m0, 10-25 07:08-08:05) | 400 of 400 answered, 0 failed; never-load at 8,192; the fix's banner; no rule banner; term_lookup_calls 400; ARM VERDICT PASS | 400 / **0.67** / 1.18 ms | 1,523 ms |
| Llama-3-8B | lm_m0tn_s1b4 (session llama3 m0, 10-25 08:31-09:28) | 398 of 400 answered, 2 failed; never-load at 8,192; the fix's banner; no rule banner; term_lookup_calls 399; ARM VERDICT PASS | 399 / **0.67** / 1.46 ms | 1,627 ms |

As expected (0.6-1.2 ms, at the low end at one in flight): Qwen2.5's 0.67 ms at one in flight against 0.81 busy, as Llama-2's
0.62-0.69 against 1.09-1.24. Slide 13's Qwen2.5 one-in-flight cell carries **0.67**.

Llama-3 (09:28): **0.67** ms at one in flight against 1.14 busy and 1.17-1.23 overloaded -- the same halving as Llama-2's and
Qwen2.5's. T188 is complete (`=== T188 FINISHED (worst runner exit 0) ===`, 09:28): slide 13's last dash carries **0.67**, and every
cell of LMCache's lookup alone is measured on all three models, 0.62-1.24 ms.

## What it says, on three models

* **The same two pieces, the same size, on every model:** 2.7-3.2 ms per request at one in flight (the lookup 1.9-2.1 ms, the
  pricing 0.8-1.1), 4.4-6.3 ms under load (worst 17-28), with no dependence on the model's size: Qwen2.5 on one GPU is the cheapest
  (one worker to ask: 3.0-3.1 ms lookup under load), the two-GPU models about 4.0-4.3 ms (two workers answer the scheduler's round trip).
* **LMCache's own index lookup is 0.6-1.2 ms of it** (0.8 on Qwen2.5, 1.1-1.2 on Llama-3, 0.6-1.2 on Llama-2): the rest of the
  round trip is our side channel between the scheduler and the worker, cost we can shrink.
* **Milliseconds against seconds** on every model: 6 ms against a hit's recompute of 0.7 s (Llama-2 6,656 tokens at 272 us), 0.9 s
  (Qwen2.5 3,328 at 260) or 1.7 s (Llama-3 6,656 at 262); under load it is paid inside a wait of seconds (slide 7).
