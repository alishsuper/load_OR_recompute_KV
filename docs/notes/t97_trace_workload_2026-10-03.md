# T97 — the rule on a production-shaped trace (registered 2026-10-03, before the launch)

**Question (risk 13).** On production traffic, does the SSD tier matter at all — and where it does, does the ladder (LMCache as
shipped / K=4096 / the scheduler-side rule) keep the shape it has on our generated workloads?

**Source.** The Mooncake FAST'25 open traces (kvcache-ai/Mooncake, `FAST25-release/traces`, Apache-2.0): per request a
timestamp, `input_length`, `output_length` and the prompt's prefix-block hash ids (512 tokens per block; a block id is a hash of
the whole prefix, so a shared id means a shared prompt head). No text. `tools/trace_workload.py` keeps the structure and puts
our Wikipedia text under it: every distinct block id gets its own disjoint slice of a token stream, so the engine sees exactly
the reuse the trace records, no more and no less (test: `tests/test_trace_workload.py`).

**What the traces say before any arm (measured 10-03, `data/traces/mooncake/`, local copies, gitignored):**

| trace | requests | > 7,900 tokens | hits that are a HOT prefix only (system prompt / tool description) | session reuse (a conversation's own earlier turn) |
|---|---|---|---|---|
| conversation | 12,031 | 46 % | 81 % of hits (one 512-token system prompt) | 18 % of requests; hit p50 5.6–6.7k tokens |
| tool-agent | 23,608 | 23 % | 94 % of hits (three prefixes, one 2,560 tokens deep) | 5–6 % of requests |

In the trace's own order 9 hits in 10 have their source within 65k tokens — but those are the hot prefixes, re-requested every
few milliseconds; they live in any engine's GPU cache. The tiers decide about the session reuse: long hits (p50 ~2,560–6,600
tokens after the window selection) on a minority of requests. That is the production shape: **hot prefixes are the GPU's;
the tier question is the long-session tail.** This sentence needs no GPU and goes in the deck's "different datasets" answer.

**Workload `mcconv1000s`** (`tools/trace_workload.py mcconv1000s --trace conversation_trace.jsonl --n 1000 --start 1000 --order spread`):
the first 1,000 requests from trace row 1,000 that fit the 8k window (998 left out, said in the manifest — the long half of the
trace; p90 27k tokens; no 8k-window model serves it; nothing truncated, because a truncated turn equals its truncated
predecessor). Order SPREAD: sessions interleaved so ≥ 131,072 tokens and ≥ 65,536 NEW tokens pass between a turn and the turn it
reuses (past the GPU's KV and the CPU tier; T139's construction); the hot system prompt is exempt; forced 0. Built: mean 3,293
tokens, max 7,885; 999 hits of which 802 are the system prompt alone and **197 are session reuse** (p10/p50/p90 1,024 / 2,560 /
6,656 tokens; 121 below 4,096, 76 at or above); first 300 requests: 23 session hits (13 / 10 around K). Decisions per rule
arm ≈ 200, not ~700 as on T139 — REPORTED.

**Arms (as T118's Llama half, `scripts/t97_trace_rule.sh`, two sessions p1 p2 back to back behind T140):** shipped / K=4096 /
the rule × {anchor 8 offered, deep waiting 32 offered} at B=4, disk on, timers on, 1,000 requests per arm.

**VALID** as T118: every arm banks with hits, timers on, joins intact, the rule deciding, p in 100–700, the controls not
deciding. **PASSES if** the rule ties or beats K=4096 on the mean at both loads (rule − K ≤ +300 ms) in both sessions.
**FAILS if** it loses by > +300 ms at t ≥ 3 at either load. The decision count, the tier split of the hits (hC / hS) and the
share of requests the GPU alone served are REPORTED, not assumed. Reader: `tools/t118_analysis.py lm_p1 --phase llama --p-floor 100`.

**Not run, said plainly:** the tool-agent trace (too little session reuse per 1,000 requests: 46–65) and the trace order
(the spread changes only the interleaving; the conversation trace's session sources are already 97 % beyond the GPU budget).
