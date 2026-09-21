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

"The four times" is read here as: time from GPU, time from CPU, time from SSD, time to recompute. (To confirm with the user.)

## 3. Each question against what we have today (checked in the code and the proposal, 09-21)

**Q1 — only the SSD.** Fair as a completeness question; the content half-exists. Proposal §3.3 already lists the three directories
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

## 4. To-do list (draft for the advisor)

1. **Complete the model: four times, not two.** For one hit, write the time from GPU, from CPU memory, from SSD, and to recompute;
   a hit is a prefix that may span the levels; the decision is the minimum. State for each time whether it is a recent average or a
   worst case. *(writing; 1 page + 1 slide)*
2. **Measure the four times, average and tail.** Per-level load time and recompute time as mean / P50 / P95 / P99, first from the
   banked logs, then on the A100; plus how well the rule's predicted load time matches the actual one. *(analysis, then one run)*
3. **Put GPU load into the recompute time.** Measure prefill time per token against GPU load (running batch, waiting requests, step
   budget); replace the constant with the value measured at the hit. *(offline sweep, then code)*
4. **Fix the decision point and document it.** Move the decision from the workers' disk lookup to the scheduler side, where LMCache
   applies its own token threshold: one decision per engine, GPU state visible, no re-written chunks. One timeline figure: where and
   when, in the life of a request. *(code + tests + figure)*
5. **Measure the decision time.** Lookup plus the four-time calculation, in µs per hit and as a share of TTFT, in-run; report the
   probe's cost with it. *(small instrumentation; rides on the runs of item 2)*
6. **Bring the experiments up on the A100.** Same two models and workload; re-measure p, R and the break-even per level (a faster GPU
   moves every threshold); then LMCache as shipped vs its fixed threshold vs the rule, under steady and under alternating light /
   heavy load. *(needs from the advisor: which server, its storage, dates, whether shared)*

Carried over, unchanged: two more T110 sessions (one banked, three registered); the alternating-load design draft
(`slides/09212026/NOVELTY1_alternating_load_design_draft.md`) — now part of item 6.
