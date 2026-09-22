# Cache-Craft — Managing Chunk-Caches for Efficient RAG (SIGMOD 2025, Adobe Research)

**File** `[4] 3725273.pdf` · Agarwal, Sundaresan, Mitra et al., Adobe Research + IIT Bombay/Kanpur ·
Proc. ACM Manag. Data 3(3), Article 136 · 28 pp (arXiv 2502.15734 v1 = 15 pp, `reference_papers/top10/cache-craft-2502.15734.pdf`) · **[read: full text 2026-08-27 (addendum below); re-read in full 2026-09-02 on the arXiv version, every quotation verified — one number corrected, see the last section]**

> ### ⚠ The strongest published counter-argument to a naive reading of claim 1. Read the pipelining section.

| axis | answer |
|---|---|
| tiers | **GPU + CPU memory + SSD**, frequency-ordered placement (hot→GPU, warm→CPU, cold→SSD) |
| lossless? | **no** — reuses chunk-caches out of position and recomputes a small fraction of tokens to restore quality (the CacheBlend idea, same year, independent, production-grade) |
| decides fetch-vs-recompute? | **no — it decides how far ahead to preload.** See the formula below |
| hardware | 8× A100 80 GB (EC2 p4de.24xlarge); LLaMA-3-8B and 70B (TP=4); **real Adobe production workloads (Sys-X, Sys-Y) + LMSys** |
| headline | −51% redundant computation vs SOTA prefix caching, −75% vs full recompute; 1.6× throughput, 2.1×/2× lower end-to-end latency |
| code | not released |

## Why it is the sharpest challenge to us

They state our problem and then **engineer it away instead of deciding around it**:

> *"The latency of loading precomputed KV-caches into GPU memory **must not negate the savings from
> bypassing recomputation**, requiring efficient system design and implementation."*

Their answer is **layer-wise preloading** (Algorithm 2), whose preload depth is set by an explicit
compute/load ratio:

```
L_p ← max(1, (L−1)·(1 − T_prefill / T_load) + 1)
```

While the GPU computes layer *l*, chunk-caches for layer *l+1* stream in from host memory or SSD,
overlapped with both the prefill of missed chunks and the recomputation of hit chunks. Measured
result: **SSD load overhead 0.32 s → 0.12 s**, and they explicitly compare against full recompute
*"in the fastest scenario, i.e., when the system is idle"* and report their effective prefill time is
still shorter — **for CPU and for SSD**.

**So a reviewer can say: "SIGMOD'25 already showed SSD-tier reuse beats recompute once you pipeline
it layer-wise."** We need an answer, and we have one, but it must be stated precisely:

1. **Scope claim 1 to the stock path, explicitly.** Our measured ceiling is on vLLM's shipped
   `OffloadingConnector`, which LMCache's own paper describes as *"per-layer and per-16-token
   transmission ... unable to fully utilize the loading bandwidth."* Cache-Craft's number comes from a
   custom engine with layer-wise preloading and a cost-model-driven preload depth. Both facts are
   citable; together they say the gap is an *implementation* gap in the shipped stack, which is
   exactly what makes it worth fixing rather than a law of nature.
2. **Their overlap consumes queue time.** They note CPU loading overhead is 0 s "because loading time
   is already less than queue time" — i.e. the pipelining is paid for out of the queue's slack. That
   is the same resource our idle-gating budgets explicitly, and it is precisely why a *congestion*
   signal matters: under load the slack disappears, and Cache-Craft's masking degrades exactly where
   our rule fires. **Ask whether their evaluation ever runs at a QPS where queue slack is gone.**
3. **They are lossy; we are not.** Their comparison spends output quality; ours cannot.

## The workload fact worth stealing

> *"In our production workloads, we found that exact prefix caching applies to only a small
> fraction (**8%**) of requests and **18%** of total prefill tokens."*

An Adobe-production number for how little pure prefix caching buys in real RAG. Best available
citation for why the RAG/document axis (not prefix reuse) is the right workload — better than
anything we currently cite. Also: 9,600 GPU-hours/month ≈ $50,000 on 8×A100 for their redundant
prefill, a clean cost framing.

**Action:** add to RELATED_WORK §1 (it is a genuine three-tier peer, not just RAG-axis) **and** §4.
Add a defensive paragraph on pipelining vs deciding — this is the objection most likely to come from
a systems reviewer.

---

# ADDENDUM — full read, 2026-08-27 (all 28 pp)

## ⚠⚠ 1. They explicitly reject our queue-slack rebuttal. My earlier defence was wrong.

The earlier note argued: *their masking is funded by queue slack, and under congestion that funding
disappears.* **Cache-Craft anticipates exactly this and claims the opposite** (§3.5):

> *"For example, the loading time required for 5 RAG chunk-caches corresponding to a request in
> Sys-X takes 0.03 s from CPU and 0.59 s from SSD. In Sys-X, a typical queue wait time is 0.32 s,
> allowing for preloading chunks from either CPU or SSD without impacting latency significantly.
> **For higher loads, the queue time can completely mask the loading time, even from the SSD.**"*

Their reasoning is straightforward and not obviously wrong: **queue wait time grows with load, so
there is *more* wall-clock time to hide a transfer in, not less.** Any version of our rebuttal that
says "under load the slack vanishes" will be met with this sentence. **Retract it from
RELATED_WORK §4 and from the 08-27 handout.**

### The rebuttal that actually survives — and it is an experiment, not an argument

Their claim is about *time*. It ignores *bandwidth*. Under higher load, more requests preload
concurrently, so aggregate demand on the shared SSD→GPU path rises at the same time queue time does.
Masking improves only if **queue time grows faster than per-request available transfer bandwidth
falls**. That is an empirical question on a specific interconnect, and it is exactly what our
contention measurements can answer.

Worse for them, and better for us: the preload traffic they hide in the queue is *not free* — it
competes with the prefill of requests already executing. That is our claim-2 externality (a hit buys
p50 and sells p95) and it is the mechanism their queue-time argument does not price. **IMPRESS
independently supports us here**: AS-like disk reuse has p99 **9.3 s vs ReComp's 3.9 s**, and
IMPRESS states that disk reuse *"may fail under heavy request loads … due to the bottleneck of
disk I/O."* So FAST'25 and SIGMOD'25 disagree with each other about whether load helps or hurts
tier reuse. **That disagreement is ours to settle, and it is the same shape as the PCR-vs-PBKV
prefetch-timing disagreement.** Two independent contradictions in the literature, one measurement
apparatus.

## ⚠ 2. Cache-Craft DOES decline a load — on a deadline, not on a cost model

Missed on the first pass (§3.5):

> *"If the caches are available in GPU memory when the request is ready to be executed, Cache-Craft
> uses it; **otherwise, it defaults to prefill from scratch starting from input text tokens**."*

That is a third distinct form of the fetch-or-recompute decision, and the map should carry all three:

| system | when it declines the load | signal |
|---|---|---|
| **MTDS** | predicted transfer time > predicted recompute time | a *cost model* (nominal bandwidth) |
| **IMPRESS** | never declines; loads an important *subset* | token *importance* (lossy) |
| **Cache-Craft** | the preload did not finish before dispatch | a **deadline miss** (implicit, reactive) |
| **ours** | — | congestion, on a *measured* transfer cost |

Cache-Craft's is the weakest of the three as a *decision* (it is a fallback, not a choice — it never
declines to *start* a load, so the bandwidth is spent either way, and a missed deadline means the
system paid the transfer *and* the recompute). **That is a real and quotable weakness**, and it is
the strongest argument for deciding *before* spending the bytes rather than after.

## 3. Their own workload data undercuts the SSD tier's importance for them

> *"In Sys-X, **20.6% of chunks were accessed over 1 month, with 85% of requests hitting only 13.5%
> of chunks.** By 3 months, chunk accesses increased to 24%, but 85% of requests still accessed just
> 14.8% … these stable, highly reused chunks (**119 GB** for LLaMA-3-70B) fit comfortably within the
> **135 GB free GPU memory** budget."*

**Their hot set fits in GPU memory.** So Cache-Craft's SSD numbers describe the cold tail of a
workload whose working set is GPU-resident on 4× A100-80GB. Our regime — 16 GiB GPU, 65 GiB DRAM,
400 GiB SSD, working set far exceeding GPU — is the regime where the tier decision actually binds,
and their own data says it does not bind for them. **This is the cleanest scoping argument we have
against Cache-Craft, and it is better than the queue-slack one I had.**

## 4. Quality cost is larger than "a small fraction of recomputation" suggests

At the headline operating point they recompute **30% of tokens** and retain **~90% of the base
ROUGE F1** — i.e. roughly a **10% quality loss**, not the ≤0.002 F1 that CacheBlend reports. Their
throughput/latency headlines (1.6× throughput, 2.1×/2× latency for 8B/70B) are quoted at that
operating point. Worth stating precisely: their speedup is bought with measurable quality.

## 5. Implementation facts worth having
- **A wrapper around vLLM** (Xformers backend, Triton), with a **per-chunk hash table** (16-token
  blocks) rather than vLLM's whole-prefix hashing — that is what enables position-independent chunk
  access. If we ever want chunk-level rather than prefix-level reuse in our harness, this is the
  design to copy.
- Production RAG retrieves **5–15 chunks per query**; **60–98% of prompt tokens** come from retrieved
  chunks (25 sessions of Sys-X). Good corroboration for our RAG workload geometry.
- Continuous batching via **ORCA**, token budget 150k, arrival patterns from public traces.

---

# SECOND FULL READ — 2026-09-02 (quote-verification pass on arXiv v1; one correction, three additions)

All quotations verify against the arXiv text (the §3.5 block differs from the ACM typesetting by a few
articles; substance identical). **One number in the first-pass note was wrong:**

## ⚠ Correction: the SSD load overhead is 0.59 s → 0.27 s → 0.12 s, not "0.32 s → 0.12 s"

§5.3.2: *"Cache loading takes 0.03s from the CPU and 0.59s from the SSD … With an average queue wait
time of 0.32s (for Sys-X), asynchronous preloading eliminates CPU overhead and reduces SSD overhead
to 0.27s, as 0.32s overlaps with queue time. Through layer-wise preloading, loading only the first 24
(out of a total of 32) layers in advance further reduces SSD overhead to 0.12s."* The 0.32 s is the
**queue wait**, not the SSD overhead. Fixed above by this note; the RELATED_WORK row never carried
the number.

## 1. Their SSD delivers 16 GB/s — 13× our Crucial

§5.1.1: *"an 8 TB NVMe SSD with a read throughput of 16 GB/s"*, PCIe 4.0 ×16 at 64 GB/s, on a
p4de.24xlarge. Five chunk-caches load in 0.59 s at that rate. On our 1.2 GB/s device the same bytes
take ~8 s, which is longer than their **high-load queue wait**. So:

## 2. The queue-masking claim now has numbers, and they are a ratio

§5.3.1: wait time is *"≈7.15s on average"* at high load (120 QPM, 70B) and *"≈2.15s"* at medium. Their
SSD load is 0.59 s. **Load/queue = 8 % at high load, 27 % at medium.** The claim "queue time can
completely mask the loading time even from the SSD" holds when that ratio is small. On a saturated
consumer NVMe our per-lookup wait is 4–12 s, i.e. the ratio is ≥ 1 at their own queue waits. This is
the quantitative form of the rebuttal in addendum §1: masking is a function of load/queue, and their
device keeps the ratio an order of magnitude below ours. Cite the two numbers side by side.

## 3. Two smaller facts
- *"Cache-Craft provides 3× reduction in the 99th percentile TTFT latency"* vs Prefix-Cache on the
  Sys-X trace (§5.4.1) — a p99 number to set beside IMPRESS's 9.3 s vs 3.9 s.
- Code: the paper says *"plan to open-source it"* (§1); nothing public as of 09-02. Keep "not released".

## Re-read 2026-09-23 against the three questions (GPU price / decision cost / per-level)

**Q1 — does a GPU-side quantity enter the decision? YES-MODELLED. Cache-Craft is the only one of the four I
re-read that puts a GPU time term in a formula, and we should stop implying no one does.**
- Eq. 16 sets the preload depth from the ratio of a GPU time to an I/O time (§3.4.2):
  `L_p = (L − 1)(1 − T_prefill / T_load) + 1`, and the paper defines the terms — *"where 𝐿 is the total number
  of layers, 𝑇𝑝𝑟𝑒𝑓𝑖𝑙𝑙 is prefill computation time and 𝑇𝑙𝑜𝑎𝑑 is KV loading time."* The rule branches on the
  comparison: *"When 𝑇𝑙𝑜𝑎𝑑 > 𝑇𝑝𝑟𝑒𝑓𝑖𝑙𝑙 , preloading 𝐿𝑝 layers minimizes wait times by eliminating layer
  execution gaps. If 𝑇𝑝𝑟𝑒𝑓𝑖𝑙𝑙 ≥ 𝑇𝑙𝑜𝑎𝑑 , preloading just one layer is sufficient due to the longer prefill time."*
- Provenance: the paper never says either term is sampled while serving. There is no estimator, no EMA, no
  profiler described for them; they are used analytically. So **yes-modelled**, not yes-measured — but the
  distinction rests on an absence in their text, so state it as such and do not over-read it.
- Caveat that matters: Eq. 16 sets *how deep to preload*, not *whether to use the tier*. The only place
  Cache-Craft gives up a load is a race against the queue, with no arithmetic (§3.5): *"If the caches are
  available in GPU memory when the request is ready to be executed, Cache-Craft uses it; otherwise, it
  defaults to prefill from scratch starting from input text tokens."*
- Queue time is used as a **reported production average that justifies the design**, never as a runtime input:
  *"In Sys-X a typical queue wait time is 0.32s, allowing for preloading chunks from CPU or SSD without
  impacting latency significantly. For higher loads, queue time can completely mask the loading time even from
  the SSD."* (The 0.32 s / 7.15 s pair is already the rebuttal in §2 above; unchanged.)
- Verdict: **yes-modelled**.

**Q2 — cost of deciding: ABSENT for the online path, and the design deliberately moves the expensive part
offline so the question never has to be answered.**
- The split is stated (§3.1): *"Cache-Craft operates in two phases: online and offline. The metadata
  computation is performed in the offline phase, and the determination of its "usefulness" is performed in the
  online phase, while serving a new request 𝑈 ′ ."*
- The online path is not trivial and is never timed. Per request it does a hash-table probe — *"The system
  first queries the Metadata Store, a CPU-memory-based hash-table, to determine which chunks have their
  chunk-caches available."* — then scores variants (β′, CCI, CFO), then runs **Algorithm 1 over layers** with a
  per-layer sort and an entropy argmax to pick the focused chunks and the recomputation cut-off layer. None of
  that is measured, bounded or mentioned as a cost.
- The framing is masking, not accounting (abstract): *"how to efficiently store and evict chunk-caches in the
  hardware for maximizing reuse while masking any overheads."*
- Verdict: **absent**.

**Q3 — hit spanning levels: PER-LEVEL. The strongest per-level answer of my four, though nothing decides
where to stop across levels.**
- Placement is per chunk-cache and frequency-ordered (§3.5): *"the most frequently used chunk-caches are
  stored in GPU, less frequently ones in CPU, and infrequent ones in SSD"* — so one request's chunks genuinely
  sit at different levels, and the paper handles them as such: *"allowing for preloading chunks from CPU or
  SSD"*.
- The per-level prices are measured, separately, in the same sentence (§5.3.2): *"Cache loading takes 0.03s
  from the CPU and 0.59s from the SSD"*, and Fig. 29 is exactly a per-level load-cost figure (*"Cache loading
  overhead in Cache-Craft from different memory hierarchies"*).
- There is a real stopping point, but it is on the **layer** axis and it is a depth, not a level: *"Through
  layer-wise preloading, loading only the first 24 (out of a total of 32) layers in advance further reduces
  SSD overhead to 0.12s."*
- What it does **not** do: decide to take a prefix's first N chunks from DRAM and recompute the tail rather
  than reach the SSD. Every available chunk is fetched from wherever it lives; only the timing is managed.
- Verdict: **per-level** (spans levels and prices them per level; no cross-level stopping decision).

**What this changes for us.** Two edits. (1) Any sentence of ours shaped "no one puts a GPU time into the
fetch arithmetic" must be narrowed — Eq. 16 does, for preload depth. The defensible form is *no one sources
that GPU term from the engine's measured state, and no one lets it decide whether to touch the tier at all*.
(2) Cache-Craft is a stronger Q3 answer than its rank-8 position suggests; if we build a per-level story it is
the work to beat on placement, and its weakness is that placement is frequency-ordered and static, with no
decision about where a given hit should stop.
