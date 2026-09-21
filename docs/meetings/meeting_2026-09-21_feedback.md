# Meeting Mon 2026-09-21 09:00 — the professors' feedback on the adaptive-threshold proposal

Relayed by the user the same day. Deck shown: `slides/09212026/v2/` (five slides, one novelty). The questions below were asked on
**slide 3** ("The novelty: an adaptive token threshold", `load iff h > h* = Q / (R·p − k)`).

## 1. Outcome

- **The A100 is approved for the experiments.** (Storage on that server, dates and sharing: not yet known — ask the advisor.)
- The idea was not rejected or matched to another paper this time. Every question asks for the MODEL to be completed.
- The advisor asked for a **short to-do list** (§4).

## 2. The questions, as relayed

| # | question | 
|---|---|
| Q1 | Why is the comparison only against the time from the **SSD**? What about the time from **CPU** memory? From the **GPU**? |
| Q2 | The load time you use — is it the **worst** one or the **average** one? |
| Q3 | The recompute time — do you consider the **GPU load**? (The professors care about GPU load, not only SSD load.) |
| Q4 | The **decision time** — the calculation of the four times — matters; check it. |
| Q5 | Specify clearly **where and when** exactly this decision happens. |

"The four times" = time from GPU, time from CPU, time from SSD, time to recompute — **confirmed by the user (09-21)** — and the
**decision time is a FIFTH term, added on top**.

**The professors' principle (user, 09-21): no term is dropped because it is small.** *"It doesn't matter if some of these are small;
under some GPU load the value of some of those times might be huge, so we need to consider that."* Every one of the five terms is
therefore a quantity measured as a function of load, never a constant and never "≈ 0". This overrides three phrasings of ours:
"a GPU hit is free" (proposal §3.3), "`t_chk ≈ 0` is a safe assumption" (A3), and "the CPU level is far from break-even" (§3 Q1
below, written before the user's clarification — read it as a hypothesis to test, not as a result).

Two checks made the same day say the principle is sound here, not only in general:
- **The decision sits on the scheduler's critical path.** LMCache's lookup is a blocking round trip from the scheduler to every
  worker (`lmcache_lookup_client.py`: `send_and_recv_all`, then `min(results)`), answered by a THREAD inside each worker process —
  the process that is busy driving the GPU. Our 6–14 µs is the dictionary walk alone, measured offline; it excludes exactly the part
  that load can stretch, and while the scheduler waits for it no running request advances.
- **Averages hide the tail already, in banked data.** T110, Llama-2, the rule's arm (`tools/wait_arm_trace.py lm_f1l_fin`): whole
  loads of one document (3,328 tokens, n = 54) — **median 0.39 s, mean 2.60 s, p90 5.84 s**; the fixed-threshold arm's two-document
  loads (n = 170): median 3.66 s, mean 3.98 s, p90 8.81 s. The "recompute 1.00 s / 2.00 s" beside them is the constant
  300 µs × tokens — not measured under GPU load, which is Q3. The tool does not yet split a load by the level that served it.

Next meeting: **next week, between Tue 2026-09-29 and Fri 2026-10-02** (day not fixed). A100 details: the user got access on 09-21
and will provide them.

## 3. Each question against what we have today (checked in the code and the proposal, 09-21)

**Q1 — only the SSD.** (Written before the user's clarification in §2: read "expected result" below as a hypothesis to test.) Fair as a completeness question; the content half-exists. Proposal §3.3 already lists the three directories
(GPU block table → `LocalCPUBackend` → `LocalDiskBackend`) and says a GPU hit "is free and never reaches us". What is missing: the
inequality is written for ONE tier. It should be written per tier, `t_load,τ = t_set,τ + (Q_τ + h_τ·k) / R_τ`, with the hit a prefix
that can span tiers (GPU part free, CPU part over PCIe, SSD remainder). Expected result, to be MEASURED not asserted: GPU is never a
decision; the CPU tier sits in the slide's "idle and fast" regime (PCIe rate × p ≫ k); the SSD is the only tier near break-even —
which is why the slide showed only the SSD, but that is an output of the model, and the slide presented it as its scope. On the A100
`p` is smaller, so every tier's margin `R·p − k` shrinks: the CPU tier must be re-checked there. Data already banked: T110's logs hold
LMCache's own "Retrieved … cost" line for every load, and about half of Llama's loaded bytes were DRAM hits.

**Q2 — worst or average.** Neither extreme: the rule uses a **recent average** — an EMA (0.9 / 0.1) of the per-read service rate
(`_note_service`) and, since T110, an EMA of the wait finished loads suffered (`_fin_end`). It is an expected-value rule and we report
mean TTFT. The question is apt: on our own stack loading improved p50 by 1.77 s and worsened p95 by 33.9 s, so the tail is where
loads hurt. Owed: say "recent average" on the slide; report P50 / P95 / P99 beside every mean; show the rule's prediction error
(priced load time vs the load's actual wall time — both are in the serve logs); name the risk-averse variant (price at an upper
quantile) as an option, not a claim.

**Q3 — GPU load.** The strongest point, and it lands on a limit we wrote down ourselves: `p` is a CONSTANT
(`RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300`, the step-level value T30 measured offline), because "the hook runs inside LMCache's worker
and cannot see vLLM's scheduler" (gate module, T46 comment); proposal A8 says `W` is not visible there either. So today the rule
adapts to the drive and is blind to the GPU. GPU load enters three ways, all in the same direction (a busy GPU makes a load worth
MORE, a busy drive makes it worth LESS):
  1. effective prefill time per token rises when the step budget S is shared with other prefills and decodes;
  2. `W`: a request that must wait for the GPU anyway can hide an early-started load inside that wait (proposal §3.1, third line);
  3. the externality: a declined hit adds `h` tokens of prefill to a busy GPU and delays the others — measured on our stack as a convex
     curve (T68/T80: about 1 s per deferral near the rule, about 4.4 s beyond +20).
The rule the professors are asking for compares two MEASURED loads, the drive's and the GPU's, at the moment of the hit. Wording
caution: the rule would READ the scheduler's state; it still reorders, delays and drops nothing.

**Q4 — decision time.** Half measured. The directory check is 6 / 11 / 14 µs for a one-document / two-document / full-prompt hit
(p99 < 30 µs; proposal §3.3; offline, on LMCache's own class, excluding the inter-process round trip). The rule's own arithmetic
(`_wait_declines`: one dictionary read per hit chunk, a handful of multiplications, under a lock) has never been timed; expected tens
of µs against 77 ms to recompute ONE chunk. Owed: time it in-run (the whole scheduler → worker → scheduler lookup, and the rule inside
it), report µs per hit and as a share of TTFT. The real cost of deciding is information, not arithmetic, and must be said with it:
a probe costs 5–7 s under full writes, bounded to one per S seconds.

**Q5 — where and when.** The answer exists but was not on the slide.
  - WHEN: once per request, at the scheduler step that first takes the request from the waiting queue — inside the connector's
    `get_num_new_matched_tokens`, AFTER vLLM's own GPU prefix match, BEFORE KV blocks are allocated and before any byte moves. The
    load itself then runs in `start_load_kv`, inside the first forward step (synchronous: `enable_async_loading: False`).
  - WHERE, prototype: in every tensor-parallel worker, at LMCache's `LocalDiskBackend.batched_contains` (the lookup server); a
    decline returns 0 hit chunks, i.e. a MISS; the scheduler takes the minimum over workers.
  - WHERE, proposed: on the scheduler side, at the line where LMCache already compares the hit with `min_retrieve_tokens`
    (`lmcache/integration/vllm/vllm_v1_adapter.py:1457`, LMCache 0.5.4). One decision per engine (no rank split), the hit count is
    kept so declined chunks are not re-written (T110's +40 % writes), and it is the process that can see B, S, G and the waiting
    queue — so **Q3 and Q5 are answered by the same move**. The drive's state (R, Q) is measured in the workers and has to be carried
    to the scheduler (the lookup reply, or the /dev/shm file the admission latch already uses).

## 4. To-do list (for the advisor; v2 after the user's clarification, 09-21)

Goal for the next meeting (Tue 09-29 – Fri 10-02): the complete model, and each of its five terms measured under load.

1. **Complete the model: five terms.** For one cache hit — time from GPU, time from CPU memory, time from SSD, time to recompute,
   plus the time to decide. A hit is a prefix that can span the levels, so the decision is how far down to load and where to start
   recomputing. No term is assumed small: each is a function of the load on the GPU and on the drive. *(writing: 1 page + 1 slide)*
2. **Measure each term against load, average and tail.** Sweep GPU load (running batch, waiting requests) and drive load; report
   every term as mean / P50 / P95 / P99 — first from the logs already banked, then on the A100. Deliverable: one table showing which
   terms grow under load, and by how much. *(analysis now; runs once the A100 is up)*
3. **Put GPU load into the recompute time.** Today it is a constant per token. Measure prefill time per token against GPU load and
   use the value seen at the hit. *(offline sweep, then code + tests)*
4. **Measure the decision time inside the engine, under load.** The cache lookup plus the five-term calculation, per hit, in µs and
   as a share of TTFT — including what it costs the OTHER running requests, because the scheduler waits for it. Report the probe's
   cost with it. *(small instrumentation; rides on the runs of item 2)*
5. **Fix and document where and when the decision happens.** Once per request, when the scheduler first takes it from the waiting
   queue, after the GPU prefix match and before any byte moves. Move it from the workers to the scheduler side, where LMCache applies
   its own token threshold: one decision per engine, GPU state visible, declined chunks not re-written. One timeline figure.
   *(code + tests + figure)*
6. **Bring the experiments up on the A100.** Same two models and workload; re-measure all five terms there (a faster GPU moves every
   break-even); then LMCache as shipped vs its fixed threshold vs the rule, under steady and under alternating light / heavy load.
   *(starts when the server's details are in: storage, dates, sharing)*

Order: 1 → 2 (banked logs) and 4's instrumentation in parallel → 6 → 3 and 5 → the comparison runs. Items 1, 2 (first half) and 4
(instrumentation) need no engine time.

Carried over, unchanged: two more T110 sessions (one banked, three registered); the alternating-load design draft
(`slides/09212026/NOVELTY1_alternating_load_design_draft.md`) — now part of item 6.

## 5. The plan agreed the same day

Target the **Fri 2026-10-02** end of the window; partial is fine ("we present what we have that moment"); the A100 is skipped for
now; drive wear is not an input to the plan. The task-level plan — the five-term model as a formula, the facts verified in the code,
eight proposed tasks with their order, the calendar and the process reminders — is the handout for the task-creating session:
`docs/notes/handoff_2026-09-21_five_term_plan.md`.
