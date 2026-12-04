# T190: the rule under the Mooncake conversation trace on Llama-3 and Llama-2 (registered 2026-10-21, before any arm ran)

## Why

T182 (registered 10-20) replays the Mooncake FAST'25 conversation trace on Qwen2.5: real arrivals, real prompt lengths, real prefix
reuse, open-loop, with T167's three arms. The user, 10-21: "why do we need t182? ... we don't have it for other models" -> "just add
the tasks for llama-3 and llama-2 after t188. i guess it's not urgent, but let's keep it running over Saturday night so we don't
keep engine idle". This is T182 on the two other models, so slide 9's trace-replay row exists for all three. Not urgent: it runs at
the tail of the queue, after T188 (Saturday).

## The workloads (tools/trace_workload.py, as T182; one per serving model's tokenizer)

| name | model | tokenizer | CPU tier in tokens | target rate | why that rate |
|---|---|---|---|---|---|
| `data/workload/mcconv1500t` | Llama-3-8B | `models/llama-3-8b-hf` | 262,144 (16 GB per rank at 64 KB per token per rank) | 0.9 requests/s | T177's Llama-3 busy arms achieved 0.60 (never-load) to 0.92 (loading) |
| `data/workload/mcconv1500l` | Llama-2-7B | `models/llama-2-7b-hf` | 65,536 (16 GB per rank at 256 KB per token per rank) | 0.55 requests/s | T167's Llama-2 busy arms achieved 0.55 (never-load, the rule) and 0.40 (as shipped) |

Both: the conversation trace from row 1,000, the first 1,500 requests that fit 8,000 tokens in the serving model's tokens, trace
order, T97's text (our corpus in disjoint 512-token slices per distinct block), over-window rows dropped, 16 answer tokens. The
`--time-scale` that reaches each target rate is recorded in the manifest's `replay` block and read by the runner at start; the
request sets differ from T182's by the tokenizer (what fits 8,000 tokens), so the three models' trace rows are the same trace,
not the same request list. On Llama-2 the rate is the never-load arm's capacity: LMCache as shipped (0.40 at the busy load) falls
behind the trace, as it does on our workload; that is the trace's verdict, not an artefact.

## The design: `scripts/t190_trace_two_models.sh <llama3|llama> <suffix> [forward|reverse]`

T182's runner verbatim except the named lines (`tests/test_t190_trace_two_models.py` diffs it): the two phases (Llama-3-8B and
Llama-2-7B, both TP=2 on the two GPUs, LMCache disk 200 GB per rank), their workloads, the time scale read from each manifest, the
names, the reading. B = 4, disk on, the CPU tier 16 GB per rank, RLKV_FUSED_COPY_FIX=1 in every arm, the page cache not evicted.

| arm | treatment |
|---|---|
| `<sfx>{t,l}n_mc` | never-load (LMCache's threshold at the context, 8,192) |
| `<sfx>{t,l}z_mc` | the scheduler-side rule (T117), measure mode, the timers |
| `<sfx>{t,l}a_mc` | LMCache as shipped (loads every hit) |

Four sessions: llama3 r0 (cells forward) and v0 (reverse); llama t0 (forward) and u0 (reverse) -- names no file carries. Launcher
`scripts/gated_t190_launch.sh`, after T188's FINISHED marker.

## What is read (fixed now) -- `tools/t190_analysis.py --phase llama3 lm_r0 lm_v0`; `--phase llama lm_t0 lm_u0`

T182's reading per model (its reader, the arm letter per phase). Per request joined by id, ms, 95 % interval; the better fixed
policy in a session is the one with the lower mean TTFT.
- **(1) The rule matches the better fixed policy:** CONFIRMS if (the rule - the better) <= +300 ms in both sessions; REFUTES if
  > +300 ms in both; INCONCLUSIVE otherwise.
- **(2) The rule beats the worse fixed policy:** CONFIRMS if (the rule - the worse) < -300 ms in both sessions; REFUTES if >= -300 in
  both; INCONCLUSIVE otherwise.
- **Reported, not judged:** the better fixed policy per session against the busy-load one on our workload (Llama-3: as shipped,
  T177; Llama-2: never-load, T167); the P95s; the rule's decisions.

**Valid per arm:** T182's checks (>= 1,350 answers of 1,500, the fix's banner, never-load at 8,192, as shipped without the rule, not
stopped by its effect gate). A session with an invalid arm is not read.

**Expectation, stated before the run:** Llama-3, where loading is 3-7x cheaper per token, (1) and (2) CONFIRM with as shipped the
better policy, as at both synthetic loads. Llama-2, where the trace's hits are shorter and more varied than our 6,656-token ones
(p50 about 3,000 tokens), is the open question: never-load should stay the better fixed policy, and the rule, which recomputes most
hits there, should tie it; a flip to as shipped would say the trace's shorter hits load cheaply enough to pay, and slide 9 would
carry it. The +300 ms bar is T182's; on Llama-2 the means may reach tens of seconds under the trace, where a fixed bar is tighter
than the session spread (T183's lesson) -- if (1) comes out INCONCLUSIVE on Llama-2 with the rule within 1 % of the better policy,
the note says so and a 1 %-of-the-mean re-run is the follow-up, as T189 is for the overloaded load.

## Cost

Twelve arms, about 12 hours after T188's gate (Llama-3 arms about 28 minutes of requests at 0.9/s, Llama-2 about 45 minutes at
0.55/s, LMCache as shipped on Llama-2 longer; the cool-downs), about 15 TB written on a drive at 109 % of its rated wear with no
faults (the user: run on, report any SSD issue at once). Both GPUs throughout.

## On the slide

Slide 9 gets a trace-replay row per model (Llama-2 after its overloaded row, Llama-3 after its), "T190, runs Sat" until it banks;
the closing slide's queue table carries T190.
