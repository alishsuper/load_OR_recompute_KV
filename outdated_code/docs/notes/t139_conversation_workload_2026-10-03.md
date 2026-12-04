# T139 -- the rule on a multi-turn conversation workload (registered 2026-10-03 00:40, before any arm ran)

## Why
Every arm so far comes from one generator (rag_workload.py: Wikipedia documents, SQuAD questions, two documents per request),
so a cached prefix is exactly one or two documents long. A labmate raised "different datasets" (user, 10-01). The TEXT of a
prompt does not change our timings -- loading and recomputing both cost per token -- but the STRUCTURE of reuse does. A
conversation is the other common structure: turn t's prompt is turn t-1's prompt plus the reply plus the next user message, so
the cached prefix GROWS and one run carries many hit lengths. MTDS and CachedAttention (two of the ten closest works) evaluate
on ShareGPT.

## The workload: data/workload/sgchat1200 (tools/conv_workload.py, tests/test_conv_workload.py)
* Source: RyokoAI/ShareGPT52K, file sg_90k_part1.json (CC0), the RAW conversations -- the widely used "cleaned" file is cut
  to 2,048 tokens per conversation, which removes the long histories. Scraped HTML is stripped from the replies.
* A request per human turn: prompt = every earlier turn (the DATASET's replies) + this user message, as plain text
  `USER: ...\nASSISTANT: ...`; each turn's prompt extends the previous one character for character (verified on the built file).
* Conversations are kept while the prompt fits 8,000 Llama-2 tokens, with at least 6 turns and a final prompt of >= 2,500.
* 150 conversations are interleaved round-robin: a conversation's next turn arrives exactly 150 requests later. The first 150
  start mid-conversation (a server sees conversations already under way; their first request has no hit); a finished
  conversation's slot goes to a new one.
* Measured on the built file (manifest): 1,200 requests from 246 conversations; in the first 1,000 (what an arm serves) the
  mean prompt is 2,821 tokens (max 7,999), 690 requests have a hit (69 %), hit lengths p10 / p50 / p90 = 768 / 2,560 / 5,888
  tokens, 514 below 4,096 and 176 at or above; 70 % of prompt tokens are reusable.
* Past both budgets by construction: between a conversation's turns at least 360,106 tokens pass through the engine (the GPU's
  KV holds 65,536) and at least 70,392 NEW tokens are stored (the CPU tier holds ~65,500 per rank) -- so the previous turn
  should be on the SSD. The CPU margin is slim (7 %); the tier split per lookup (hC / hS) is logged and REPORTED, not assumed.

## The arms (T118's Llama half, verbatim machinery, on this workload; one session, suffix v1)
LMCache as shipped / LMCache's own threshold K=4096 / the scheduler-side rule, at the anchor load (stoch_a) and under deep
waiting (stoch_a_w32), B=4, 1,000 requests per arm, control beside treatment per load. Runner scripts/t139_conv_rule.sh,
launcher scripts/gated_t139_launch.sh (waits on "=== T137 FINISHED"), reader tools/t118_analysis.py --p-floor 100.

On the two-document workload K=4096 declined the one-document hits and loaded the rare two-document ones. Here it declines the
514 hits below 4,096 tokens and LOADS the 176 at or above -- exactly the hits T136 found slowest to load on this machine.

## Registered before the run
* VALID as T118: every arm banks with hits, timers on, the per-request join intact, the rule deciding with a fresh split on
  >= 95 % of lookups, p inside 100-700 us/token (the effect gate's band since 10-01), the controls not deciding.
* **PASSES** if the rule ties or beats K=4096 on the mean TTFT at both loads (rule - K <= +300 ms): the rule's result is not
  specific to the two-document structure. **FAILS** if the rule loses to K by more than +300 ms at t >= 3 at either load --
  then the paper reports where the rule holds.
* Predictions (a failed one is a finding): (a) rule - K < 0 at both loads; (b) the rule recomputes the long hits (>= 3,328
  tokens) and K's loss to the rule sits in the requests whose hit K loaded (V split by decision class, as T118); (c) the hits
  are on the SSD: hC = 0 on >= 90 % of the rule arm's lookups. If (c) fails -- recent chunks still in CPU memory -- the hit is
  a disk PREFIX with a CPU SUFFIX, the reverse of the order the rule's arithmetic assumes; that would be reported as a limit of
  the rule, with the split.
* One session for the 10-09 deck; sessions 2 and 3 after the meeting. One session is never called a replicated result.

## What it is not
Not a quality benchmark (the model's own answers are discarded) and not a production trace (arrivals follow our two load
schedules; T97 is the production-shaped trace).
