# T198: the preload under the Mooncake conversation trace, Llama-3 (registered 2026-10-26, before any arm ran)

## Why

Part 2's preload results all ran on our synthetic workload (hiloc4800T3L) at a scheduled load. Part 1 was also tested under the trace's
own arrivals (slide 12's trace rows). This is the same test for the preload: does the wait hide a load when requests arrive as the
Mooncake conversation trace has them? Under T190's replay on Llama-3 the rule ties LMCache as shipped (2.38 s a request) and a request
waits **1.2 s** before admission on the mean (T190's arms, vLLM's queue-time histogram: 1.18 / 1.19 s) -- a third of the busy load's
3.5 s. The user, 10-26, offered three runs to make part 2 stronger: "All three". This is the third.

## The design: `scripts/t198_trace_preload.sh llama3 <suffix> [forward|reverse]`

T190's runner verbatim except the named lines (`tests/test_t198_trace_preload.py` diffs it): Llama-3-8B TP=2, the trace re-tokenized
for it (`data/workload/mcconv1500t`, 1,500 requests, open loop at the trace's arrivals x the manifest's time scale: 0.9 requests/s),
B = 4, disk on, our copy in every arm; the arm letter is `t` (T190's runner took the phase's first letter, `l`, for Llama-3):

| arm | treatment |
|---|---|
| `lm_<sfx>tz_mc` | the rule alone |
| `lm_<sfx>tp_mc` | the rule + the plain preload at arrival (T185's env) |
| `lm_<sfx>to_mc` | the rule + the gated timing choice (T193's env) |

Sessions **k4 (cells forward) and m4 (reverse)** -- names no file carries. Launcher `scripts/gated_t198_launch.sh`, after T197's
FINISHED marker and T175's answer check on Llama-3. No serving-path change.

## The bars -- `tools/analyze_preload_conversation_trace.py lm_k4 lm_m4`

Per request joined by id, ms.

1. **The timing choice never hurts under the trace:** CONFIRMS if (o - z) <= +300 ms in both sessions; REFUTES if > +300 in both;
   INCONCLUSIVE otherwise.
2. **The wait hides a load under the trace's arrivals:** CONFIRMS if (p - z) < -300 ms in both sessions; REFUTES if >= -300 in both;
   INCONCLUSIVE otherwise.

Reported beside, never judged: (o - z) against (p - z), the mean queue wait per arm, the preload's counters, the timing choice's share
preloaded and its gate, T190's rule arms (2,367 / 2,387 ms).

**Expectation, stated before the run:** (1) CONFIRMS -- the gated choice ties or beats the rule alone, as it tied the plain preload on
Llama-3 at the busy load (T187). (2) uncertain, more likely INCONCLUSIVE or REFUTES than CONFIRMS: the wait is a third of the busy
load's, and under the trace 139-146 of the rule's 317 priced hits were CPU parts already (T190), leaving fewer disk loads to hide; a
gain under 300 ms a request is the likely size. A REFUTES on (2) is the "only where it pays" half: a short wait leaves little to hide.

**Valid per arm:** T182's checks (>= 1,350 answers of 1,500, the fix's banner, arrival lag) and the arm's banners; the effect gate's
in-run checks.

## Cost and schedule

Six arms of 1,500 requests, about 5 hours with the cool-downs (T190's Llama-3 half: 14:20 to 19:05); drive writes about 4 TB. After
T197 (ends about 01:30 Tue 10-27): about 02:15 to 07:15 Tue.

## On the slide

A row on slide 18 (the trace), with its verdicts.
