# T182: the rule under a production trace -- Mooncake FAST'25, conversation, the trace's own arrivals (registered 2026-10-20, before any arm ran)

## Why

Every comparison in the 10-26 deck on the correct copy (T167, T168, T177, T178) runs our synthetic workload (hiloc: two documents
per prompt) under a closed-loop schedule. The obvious objection is external validity. Prof. Du shared the FAST'25 Mooncake paper on
10-19; its repo releases three anonymized production traces of Kimi's traffic (`FAST25-release/traces`): per request the arrival
timestamp, the input and output lengths and the remapped 512-token prefix-block hashes -- real arrivals, real lengths, real prefix
reuse, no text. The user, 10-20: "let's do it anyway ... queue it after t181".

**What T97 already did (2026-10-03/05), and what this adds.** T97 built `tools/trace_workload.py` -- the trace's prefix-block
structure with OUR corpus text (distinct blocks, disjoint slices; a shared block is a shared prompt head, character for character)
-- and ran the Llama ladder (shipped / K=4096 / the rule) on `mcconv1000s` (Llama-2, the "spread" order, a closed-loop schedule;
`results/notes/t97_production_trace_four_sessions_2026-10-05.md`: a tie at the anchor, no stable sign under deep waiting). Two things
have changed since: every one of those loads went through LMCache's broken fused-layout copy (T162; fixed 10-15, T163), and the
trace's arrival times were recorded but never replayed ("the client's schedule sets the load"). T182 is T97's workload tool on the
correct copy, on Qwen2.5, with the trace's own timing: the three-arm comparison of T167 (slide 3), open-loop at the trace's arrivals.

This is NOT a comparison with Mooncake (its scheduler is not open source; its numbers are a dummy 70B model on DRAM over RDMA across
16 nodes). The trace is the workload; the question is ours.

## The workload (tools/trace_workload.py, extended; data/workload/mcconv1500q/manifest.json)

`tools/trace_workload.py mcconv1500q --trace conversation_trace.jsonl --n 1500 --start 1000 --max-tokens 8000 --tokenizer
Qwen/Qwen2.5-7B-Instruct --order trace --cpu-tier-tokens 279620 --target-rate 1.0`. The tool gained, additively (tests in
`tests/test_trace_workload.py`): a per-request `arrival_s` (the trace timestamp in seconds from the window's first request),
a tokenizer given as a hub id, the CPU tier in the serving model's tokens, and a `replay` block with the `--time-scale` that
reaches the target rate.

| choice | value | why |
|---|---|---|
| trace | `conversation_trace.jsonl` (12,031 requests, one hour) | a conversation returns to its prefix minutes later, so the reuse reaches the drive; the tool-and-agent trace re-reads seconds apart (only 4-10 % of its re-read blocks would leave the CPU tier) |
| window | trace rows 1000-3930: the first 1,500 requests from row 1,000 that fit 8,000 tokens, in trace order; 1,431 rows over the window left out, none truncated | T97's steady-state start and its over_window=drop (a truncated turn would read as a 100 % hit); the engine serves --max-model-len 8192 as in every Qwen arm |
| text | T97's: our corpus in disjoint 512-token slices per distinct block, Qwen2.5's tokenizer | the same hash -> the same prompt head: a prefix hit where the trace has one, and none it does not |
| what the window holds | mean 3,345 input tokens (p50 2,730, max 7,975); 1,499 requests with a hit (p50 512 tokens: the shared system prompt, one hot block); **334 requests re-read their own session** (p50 3,072, p90 6,656 hit tokens; 197 below 4,096, 137 at or above); 35 % of input tokens re-read; 7,071 distinct blocks = 208 GB of Qwen2.5 KV stored | the T140 check: of the 334 session re-reads, 2 % have their source within the GPU's 65,536 tokens and 40 % within the CPU tier (279,620 tokens at 57,344 B per token for 16 GB) -- **58 % come from the drive** (p50 523,831 tokens between a request and its source); the 208 GB fit the 400 GB LMCache disk, so nothing is evicted |
| arrivals | the trace's offsets x 1.586 (`--time-scale`), open-loop: the window spans 945 s in the trace (1.586 requests/s); replayed at a mean of 1.0 request/s | T167's Qwen busy arms achieved 0.6 (never-load) to 1.1 (loading) requests/s on 6.8k-token prompts; at 3.3k tokens and 1.0/s the trace's bursts queue and drain |
| decode | not replayed: 16 answer tokens, as every arm of ours (the trace's output lengths are in the trace, not the prompt) | TTFT is the measure |

## The design: `scripts/t182_trace_replay.sh qwen <suffix> [order]`

T167's runner verbatim except the named lines (tests/test_t182_trace_replay.py diffs it): Qwen2.5-7B TP=1 (one GPU), B = 4, disk on
(LMCache disk 400 GB), the CPU tier 16 GB, RLKV_FUSED_COPY_FIX=1 in every arm, the page cache not evicted (as T167), the 1,500
requests replayed open-loop by `bench_client.py --arrivals trace --time-scale 1.586` (the client's new mode: each request's own
`arrival_s`; open-loop only; the Poisson path unchanged byte for byte). TIME_SCALE is asserted against the manifest at start.

| arm | treatment |
|---|---|
| `<sfx>qn_mc` | never-load (LMCache's threshold at the context, 8,192) |
| `<sfx>qz_mc` | the scheduler-side rule (T117), measure mode, the timers |
| `<sfx>qa_mc` | LMCache as shipped (loads every hit) |

Two sessions: r9 (cells forward) and s9 (reverse) -- names no file carries. Launcher `scripts/gated_t182_launch.sh`, after T181's
FINISHED marker (T181 holds both GPUs; this needs one). The gate runs the full suite first.

## What is read (fixed now) -- `tools/t182_analysis.py lm_r9 lm_s9`

Per request joined by id, ms, 95 % interval (T167's reading). The better fixed policy in a session is the one with the lower mean TTFT.
- **(1) The rule matches the better fixed policy:** CONFIRMS if (the rule - the better) <= +300 ms in both sessions; REFUTES if
  > +300 ms in both; INCONCLUSIVE otherwise.
- **(2) The rule beats the worse fixed policy:** CONFIRMS if (the rule - the worse) < -300 ms in both sessions; REFUTES if >= -300 in
  both; INCONCLUSIVE otherwise.
- **Reported, not judged:** the better fixed policy per session; the P95s; the rule's decisions (recompute / CPU cut / load-all / ties).

**Valid per arm:** >= 1,350 answers (of 1,500); the fix's banner; never-load at 8,192; as shipped without the rule; not stopped by its
effect gate. A session with an invalid arm is not read.

**Expectation, stated before the run:** on Qwen2.5 a quiet drive serves a load far below recompute (slide A2: 21 us against 260 per
token), so as shipped should be the better fixed policy and the rule should tie it ((1) CONFIRMS) and beat never-load ((2)
CONFIRMS), as in T167 -- by less than T167's three seconds, since only 334 of the 1,500 requests carry a session hit and the rest
re-read one GPU-resident block. The trace adds what T167 lacked: bursts that queue, hits that return after minutes from the drive,
prompts of 0.5-8k tokens. If the drive congests under the bursts, the rule's decisions should show recomputes where as shipped waited.

## Cost

About 5 hours after T181's gate: six arms of about 25 minutes (1,500 requests at 1.0/s) with their 20-minute cool-downs. Drive
writes about 0.21 TB per arm (every distinct block stored once), about 1.3 TB in all -- on a drive at 104 % of its rated wear with
no faults (the user: run on, report any SSD issue at once). One GPU; the other idles.
