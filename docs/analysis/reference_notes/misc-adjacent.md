# Adjacent / off-axis papers in the corpus — one-liners

**SpliceLeak** (2606.21842) `[23]` — **security. [FULL READ 08-27; my earlier summary was wrong —
see the correction.]** First end-to-end side-channel attack on *non-prefix KV cache fusion*,
evaluated on **production vLLM + LMCache**. Two phases: structural fingerprinting of a victim's
hidden prefix length to single-token precision from one TTFT measurement, then an LLM-driven
extraction agent that recovers semantics token-by-token right-to-left, ≤63 requests/token, up to
100% extraction in bounded-entropy settings, through continuous-batching noise. They also propose
**SpliceDefense** (Quantized routing + **Constant-Time Boundary Fusion**).

> ### ⚠ CORRECTION — what the +104 ms actually is
> I earlier described it as *"a deterministic load-vs-recompute latency void"*. **That is wrong.**
> The **Step-Wave Effect** is a *chunk-boundary alignment* penalty: RAG chunk fusion forces
> *"deterministic attention re-computation for any unaligned residual tokens at the fusion
> boundary"*, and the resulting latency follows a **bipartite linear model** — a fixed **chunk
> routing cost (intercept)** plus an **unaligned tail prefill cost (slope)**. The +104 ms is that
> intercept, not the gap between the load path and the compute path.
>
> **What it therefore does and does not support.** It is *not* direct corroboration of claim 1's
> load-vs-recompute gap — do not cite it that way. It *is* good evidence that **recomputation-related
> timing differences on our exact substrate (vLLM + LMCache) are large, deterministic, and
> recoverable under production continuous-batching noise**, which is a real if narrower point: the
> timing structure our rule keys on is measurable in the wild by an adversary with a stricter
> reliability bar than a benchmark. Cite it for measurability, not for the crossover.
>
> Fair limitation to acknowledge in our own paper: a rule that switches between loading and
> recomputing per request adds another deterministic timing channel, and SpliceDefense's
> Constant-Time Boundary Fusion is the shape of the mitigation.

**KV Cache Optimization Strategies survey** (2603.20397) `[21]` — Xu, Khaira & Singh. Five-part
taxonomy; §"Hybrid Memory Solution" is the multi-tier section. It has no open-problems section, so it
cannot be cited for our gap, but it is a clean map of the multi-tier subfield and it names **three
systems we do not have** (see the missing-papers list): InfiniGen, LayerKV, INF2.

**Cost-Governed RAG** (2607.12188) `[29]` — Snowflake. Per-tenant cost attribution across retrieval
and generation; codebook-oblivious vector index (TurboVec); 99.96% attribution accuracy over 100
simulated tenants. **Off-axis** (FinOps/governance, not serving latency). Only relevance: if we ever
want to price the recompute-vs-fetch trade in dollars rather than milliseconds, this is the cost-model
citation.

**Prompt Context Caching** (IJISAE, Vishram & Singh) `[7]` — application-level caching of *prompt
text* segments (deterministic hashing, TTL, version invalidation) between app and inference endpoint.
Not KV cache at all; simulated workloads; low-tier journal. **Do not cite.**

**Thesis Proposal: Efficient KV Cache Reuse for Multi-Document RAG** (2026.eacl-srw.11) `[8]` —
Zhang & Ilvovsky, HSE University. An **EACL Student Research Workshop thesis proposal** on
document-level KV reuse across queries and sessions, resolving position + context misalignment, with
theoretical conditions under which reuse "remains stable and close to full recomputation", and
validation extended to noise-robustness and legal-domain workloads. No systems content, no tiers, no
results yet. → *Why it matters:* it is direct evidence that **multi-document RAG KV reuse is being
staked out as a PhD topic right now**, and it is the same workload geometry as our queued HotpotQA
multi-document arm. Not a competitor; a timing signal.

**Multi-tier dynamic storage (in-press copy)** `Multi-tier_dynamic_storage_of_KV_cache_for_LLM_inf.pdf`
— the pre-typeset version of `s40747-025-02200-4.pdf`. Same paper; see `mtds-s40747-2026.md`. Kept
both because they are not byte- or text-identical (30 pp vs 17 pp); the published one is authoritative.

**CacheBlend, ACM version** `3790254-...pdf` — the EuroSys'25 published version (27 pp) of the arXiv
v3 already read (`[2]`, 16 pp). Genuinely different text; keep both, cite the ACM one.
