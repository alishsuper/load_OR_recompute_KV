# The searching time per request, read offline (2026-10-09 10:50)

**Why.** Prof. Du, 10-09: "how do we count the searching time?" -- the cost of finding out whether a hit exists and where
its KV sits, before the decision. Nothing ran for this note: the scheduler's decision line per request (RLKV-DEC) carries the
lookup's round trip (`rtt_us`: the scheduler asks LMCache's index on the worker over a socket and waits for the reply) and the
pricing time (`rule_us`: our rule's arithmetic over the three cuts); the never-load arms, which run no rule, carry LMCache's own
lookup timer (`term_lookup_*`). `tools/search_time_reading.py` reads them (tests/test_search_time_reading.py). vLLM's own GPU
prefix match -- one hash lookup per 16-token block -- is not timed by us and is microseconds per request.

## Llama-2-7B (ms per request, measured in the scheduler at admission)

| state | arms | the lookup round trip: mean / P50 / P90 / max | the pricing: mean / P90 / max | both, mean | LMCache's lookup alone (never-load arms) |
|---|---|---|---|---|---|
| idle (one in flight, 15 s apart) | T145 lm_m1l/m2l_s1b4 | 1.92-1.97 / 1.88-1.98 / 2.45-2.51 / 3.63-4.09 | 0.81-0.84 / 1.06-1.11 / 1.39-1.48 | 2.73-2.82 | -- |
| light (one in flight, 8 s apart) | T148 lm_x1/x2lc_s1b4 | 1.73-1.77 / 1.72-1.74 / 2.28-2.30 / 3.65-3.72 | 0.72-0.76 / 0.98-1.02 / 1.24-1.35 | 2.45-2.52 | -- |
| busy load (up to 8) | T146 lm_w1-w4lz_s8b4 (the rule) | 3.96-4.25 / 3.48-3.65 / 6.11-7.18 / 15.26-16.55 | 1.75-1.83 / 2.95-3.20 / 6.77-11.73 | 5.71-6.08 | 1.09-1.24 (max 7.45-9.18) |
| busy load, the coin | T148 lm_x1/x2lc_s8b4 | 3.23 / 3.38-3.47 / 4.05-4.06 / 5.95-7.63 | 1.35-1.44 / 2.00-2.19 / 2.94-3.74 | 4.58-4.67 | -- |
| overloaded (up to 32) | T146 lm_w1-w4lz_s32b4 | 3.93-4.21 / 3.58-3.78 / 6.00-6.67 / 11.50-24.80 | 1.74-1.79 / 2.80-2.90 / 9.49-13.25 | 5.67-5.99 | 1.17-1.18 (max 6.00-8.98) |

## Qwen2.5-7B

| state | arms | lookup round trip: mean / P50 / P90 / max | pricing: mean / P90 / max | both, mean |
|---|---|---|---|---|
| busy load, the rule | lm_w1/w4qz_s8b4 | 2.96-2.97 / 2.97-2.99 / 3.74-3.79 / 6.71-7.83 | 1.23-1.30 / 2.40-2.48 / 16.58-18.19 | 4.19-4.27 |
| overloaded, the rule | lm_w1/w4qz_s32b4 | 3.05-3.06 / 3.01-3.04 / 4.01-4.03 / 7.30-8.09 | 1.32-1.37 / 2.39-2.47 / 23.59-25.19 | 4.37-4.43 |

## The answer, in four parts

1. **What it is.** Two pieces, paid once per request on the scheduler side at admission: the lookup, a round trip to LMCache's
   index on the worker (which chunks exist, in which tier), and the pricing, our arithmetic over the three cuts. The GPU prefix
   match is vLLM's own and costs microseconds.
2. **How big.** At one in flight about 2.5 ms per request, 1.8 of it the round trip; under load about 6 ms, the round trip 4 and
   the pricing 1.8, with a worst request of 17 ms (Llama-2) to 25 ms (Qwen's pricing tail). LMCache's own index lookup, read in
   the arms that run no rule, is 1.1-1.2 ms under load: the rest of the round trip is our side channel, the worker publishing the
   tier split the scheduler reads, which is cost we add and can shrink. These are the numbers behind the decision row of the
   five-terms slide (2.8 ms idle, 6.4 busy, worst 26).
3. **Against the terms.** Per request it is milliseconds against seconds: the 6 ms under load is 0.3 % of a 6,656-token hit's
   recompute (1.8 s) and 0.1 % of its SSD load (4.4 s); it is a tenth of a 256-token hit's recompute (57 ms). It is the one term
   that does not scale with the hit's length, which is why proposition 2 says to skip the check where even the best case cannot
   pay: at light load, on short hits.
4. **Where it is paid, after the 10-09 meeting.** Under load the request has waited seconds in line before admission
   (results/notes/waiting_time_reading_2026-10-09.md: 5 s at the busy load, 40 s overloaded), so a lookup done at arrival costs
   nothing visible; at light load there is no wait and the lookup sits on the critical path, which is the case proposition 2
   already handles. The searching time therefore belongs where the decision belongs: in the waiting phase under load, skipped at
   light load on short hits, and in both cases bounded by the measurements above.

## Addendum, 2026-10-14: LMCache's lookup alone where the table read "--"

The 10-09 table had no never-load arm at one in flight, and no Qwen2.5 column at all, so the slide's "LMCache alone" cells read
"--" for those two rows. Both exist in arms banked since or not read then, now read by the same tool
(`tools/search_time_reading.py`, the term timers' term_lookup_calls / term_lookup_us / term_lookup_us_max, the highest value over
the engine's processes):

| state | never-load arms (timers on) | LMCache's lookup alone: mean | max |
|---|---|---|---|
| Llama-2, one in flight (idle and light) | T149 lm_z1lg / lm_z2lg_s0b4, _s1b4 | 0.62-0.69 ms | 1.26-1.45 ms |
| Qwen2.5, busy load | T146 lm_w1-w4qn_s8b4 | 0.76-0.82 ms | 3.99-7.38 ms |
| Qwen2.5, overloaded | T146 lm_w1-w4qn_s32b4 | 0.78-0.80 ms | 3.77-5.21 ms |

The same tool reads the Llama-2 rows already in the table (lm_w1ln_s8b4 1.09, lm_w1ln_s32b4 1.18). LMCache's own index lookup is
0.6-0.7 ms of the ~1.8 ms round trip at one in flight, and 0.8 ms of Qwen2.5's ~3 ms round trip under load: the rest is our side
channel in every row.
