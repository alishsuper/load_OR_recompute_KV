# T188: LMCache's own lookup at one in flight on Qwen2.5 and Llama-3 (registered 2026-10-21, before any arm ran)

## Why

Slide 6 reads LMCache's own index lookup per request (the "LMCACHE ALONE" column) from never-load arms, where our rule is off and
LMCache's lookup is timed by the term timers (`term_lookup_calls`, `term_lookup_us`, `term_lookup_us_max`). Llama-2 has such arms
at one in flight (T145 / T148: 0.62-0.69 ms); Qwen2.5 and Llama-3 at one in flight have only the coin arms (T174, T176), whose
`term_lookup` counters stay at zero because there the lookup runs through our scheduler path and is recorded as the round trip
(`rtt_us`, the slide's first column). So the two cells read "--" and no offline reading can fill them. The user, 10-21: "slide 6
lmcache alone don't have some values, why?" -> "go".

## The design: `scripts/t188_lookup_alone.sh <qwen|llama3> <suffix>`

T177's runner verbatim except the named lines (`tests/test_t188_lookup_alone.py` diffs it): both phases (Qwen2.5-7B on one GPU,
Llama-3-8B TP=2 on Llama-2's two GPUs), one cell per session:

| arm | treatment |
|---|---|
| `lm_<sfx>{q,t}n_s1b4` | never-load (LMCACHE_MIN_RETRIEVE_TOKENS=8192), the term timers on, disk on, our copy (RLKV_FUSED_COPY_FIX=1) |

at T174's light cell: `light_p8` (one request in flight, 8 s apart), B = 4, 400 requests, the page cache not evicted (as T174, T176
and T177). Sessions qwen m0 and llama3 m0 (cells forward) -- names no file carries. Launcher `scripts/gated_t188_launch.sh`, after
T186's FINISHED marker (the tail of the queue: T183 -> T180 -> T182 -> T184 -> T185 -> T186 -> T188; T187 is the name T186's note
reserves for a changed fit).

Why `light_p8` and not `light_p15` (idle): both are "one in flight"; the slide's row is "one in flight (idle and light)" and Llama-2's
cell spans both. One arm per model at 8 s apart costs 53 minutes of requests; the 15-s cell would cost 100 minutes for the same
per-request quantity. One value per model, labelled "light".

Not "ten minutes": the first estimate (10-21 17:05) said about ten minutes of engine per model. The one-in-flight cells run 400
requests at 8 s apart, so each arm is about an hour with its engine start and cool-down; the user's "go" was given on the shorter
figure and is corrected in the same message that registers this.

## What is read (fixed now) -- `tools/search_time_reading.py lm_m0qn_s1b4 lm_m0tn_s1b4`

Per arm: LMCache's lookup alone, mean and max ms per request from the term timers (`term_lookup_us` over `term_lookup_calls`;
`term_lookup_us_max`). **No bar: a reading, not a test.** Reported beside it: the arm's mean TTFT (never-load at one in flight), a
check against T174 / T176's coin arms at the same cell, which load half their hits.

**Expectation, stated before the run:** 0.6-1.2 ms per request, as under load on every model (0.81 on Qwen2.5 busy, 1.14-1.23 on
Llama-3), likely at the low end at one in flight (Llama-2 reads 0.62-0.69 at one in flight against 1.09-1.24 busy). A value far
above the loaded one would say the lookup, not the load, waits on something at idle -- worth a look, not a verdict.

**Valid per arm:** T167's checks for a never-load arm (>= 300 answers of 400, the fix's banner, never-load at 8,192, no rule
banner), the term-timers banner, `term_lookup_calls` > 0.

## Cost

Two arms, about 2.6 hours after T186's gate (two engine starts, 53 minutes of requests each, the cool-downs); drive writes about
0.4 TB (every hit stored once: 57 KB per token on Qwen2.5, 128 KB on Llama-3, 400 requests each) on a drive at 108 % of its rated
wear with no faults (the user: run on, report any SSD issue at once). Qwen2.5 on one GPU, Llama-3 on both.

## On the slide

Slide 6's two "--" cells become the measured values (one decimal, labelled light) with the footnote amended; the 10-20
searching-time note (`results/notes/searching_time_reading_2026-10-20.md`) gets a section for them.
