# RL-Driven Multi-Tier KV Cache Manager for vLLM — Implementation Spec

## Context for the implementer

This runs on a real server with GPU, CPU/DRAM, and NVMe SSD available —
not a mocked or simulated environment. Every phase below should produce
runnable code validated against actual hardware behavior (real transfer
latencies, real occupancy, real TTFT), not synthetic stand-ins. Where a
step *can* be validated with mocks first (to catch interface bugs cheaply
before burning GPU time), that's called out explicitly — but the
deliverable for each phase is real-hardware validated.

**Before writing any RL code**, fill in the hardware/software profile
below — it constrains sizing, latency assumptions, and which vLLM APIs
are actually available.

```
GPU: 2x NVIDIA RTX 3090, 24GB HBM each. PCIe-connected (no NVLink;
     `nvidia-smi topo -m` reports NODE, not NVx). Driver 595.71.05.
     Scope decision: single-GPU only for all experiments (see below) —
     every target model (Llama3.1-8B, Qwen2.5-8B, Llama2-7B) fits in
     24GB, so tensor parallelism is out of scope for this project.
CPU: AMD Ryzen Threadripper 3960X, 24 cores / 48 threads.
DRAM: 188GB total, ~183GB available. Pinned-vs-pageable for the DMA
     path is TBD — must confirm during Phase 0 whether
     OffloadingConnector/TieringManager require cudaHostAlloc'd pinned
     buffers for the DRAM tier, and if so, budget accordingly (pinned
     memory is not swappable and reduces usable DRAM for the rest of
     the system).
     DRAM tier budget: 65% of total physical DRAM (~122GB ceiling).
     This is a deliberate choice, not just a safety number — it's well
     above PCR's own DRAM:GPU-HBM ratio (~2.7x HBM on both their
     platforms, which would suggest ~65GB for our single 24GB GPU), so
     expect the DRAM tier to comfortably hold this project's workload
     working set with real headroom to spare; if so, the tiering
     problem may need a deliberately larger/more-repetitive workload
     (more unique documents, lower reuse ratio) to keep real eviction
     pressure on the SSD tier, otherwise PROMOTE/DEMOTE decisions
     become close to moot and RL has less to differentiate on.
     122GB out of 188GB leaves only ~66GB for the OS and any other
     user's job — this is the resource the "Shared-Hardware Etiquette"
     section below exists to protect. The 122GB figure is a ceiling on
     what we're willing to pin, never a static grab: actual pinned
     allocation at runtime must be checked against real-time free
     memory (see below), and shrunk if another job is already using
     DRAM.
SSD: Root filesystem on nvme0n1 (Kingston SFYRD2000G, 2TB, ext4,
     ~1.6TB free at profiling time). Measured with `fio`
     (`--direct=1`, bypasses page cache) in Phase -1:
     - Sequential write: ~4.86GB/s (1M block size)
     - Sequential read: ~3.52GB/s (1M block size)
     - Random 4K read: ~87.7MB/s, ~21.4K IOPS
     This beats PCR's reported ~3GB/s seq read / ~500MB/s seq write on
     both axes — likely a newer NVMe generation than PCR's test rig.
     The random-read number matters more for KV-block-granularity
     spill/prefetch than the sequential number; log both when comparing
     against PCR's aggregate figures.
     Note: nvme1n1 (932GB), sda, sdb (1.8TB each) exist but are
     NTFS-formatted, unmounted, and explicitly NOT to be touched —
     decided to use root-fs free space only for the SSD tier, no
     reformatting.
     SSD tier will therefore share I/O with the OS disk — a caveat to
     note when interpreting SSD-tier latency numbers (background OS
     I/O can add noise vLLM's paper setup wouldn't have on a
     dedicated device).
vLLM version: 0.26.0 (pinned; installed via pip into project venv at
     `.venv/`, no system CUDA toolkit needed — confirmed: torch 2.11.0
     built against CUDA 13.0 bundled as pip deps, driver 595.71.05
     supports it, `torch.cuda.is_available()` returns True and
     `torch.cuda.get_device_name(0)` correctly reports "NVIDIA GeForce
     RTX 3090" when GPU scoping (`config/hw_scope.py`) restricts
     `CUDA_VISIBLE_DEVICES`).
OffloadingConnector / TieringManager: CONFIRMED present and usable in
     vLLM 0.26.0 (pinned — see below). Real class names/module paths,
     found by reading the installed package source directly:
     - `vllm.distributed.kv_transfer.kv_connector.v1.offloading_connector.OffloadingConnector`
       — constructor `(vllm_config, role, kv_cache_config)`; builds an
       `OffloadingConfig` and delegates to `OffloadingSpecFactory`.
     - The spec's placeholder name "TieringManager" maps to
       `vllm.v1.kv_offload.tiering.manager.TieringOffloadingManager`
       (constructor: `primary_tier: CPUPrimaryTierOffloadingManager,
       secondary_tiers: list[SecondaryTierManager] | None`). This *is*
       the GPU/DRAM/SSD orchestrator — primary_tier is the DRAM tier
       (direct GPU access), secondary_tiers is where our SSD tier
       plugs in.
     - SSD tier = `vllm.v1.kv_offload.tiering.fs.manager.FileSystemTierManager`
       (registered under tier type `"fs"` in `SecondaryTierFactory`),
       constructor takes `root_dir: str` (this is exactly where the SSD
       tier budget/path from the hardware profile plugs in) plus
       `n_read_threads`/`n_write_threads` (default 16/16 each).
     - **Wiring it up end-to-end** (confirmed via
       `vllm.v1.kv_offload.tiering.spec.TieringOffloadingSpec`
       docstring + `OffloadingSpecFactory`/`SecondaryTierFactory`
       registration, both read directly from source):
       ```python
       from vllm.config import KVTransferConfig
       kv_transfer_config = KVTransferConfig(
           kv_connector="OffloadingConnector",
           kv_role="kv_both",
           kv_connector_extra_config={
               "spec_name": "TieringOffloadingSpec",  # default is CPUOffloadingSpec (DRAM-only, no SSD) — this is effectively PCR's "CCache" baseline for free
               "cpu_bytes_to_use": <DRAM tier budget in bytes>,  # from hw_etiquette.preflight().dram_budget_bytes
               "eviction_policy": "lru",  # or "arc" — worth comparing against as a non-RL reference point
               "secondary_tiers": [
                   {"type": "fs", "root_dir": "<path on nvme0n1 free space>"}
               ],
           },
       )
       ```
       Passed to `vllm.LLM(..., kv_transfer_config=kv_transfer_config)`
       or the equivalent `EngineArgs` field.
     - Useful side effect: `spec_name` defaulting to `CPUOffloadingSpec`
       (DRAM tier only, no `secondary_tiers`) gives a DRAM-only
       comparison point structurally equivalent to PCR's "CCache"
       baseline without extra implementation work — worth using as a
       fourth reference point alongside native vLLM/PCR/Bayesian in
       Phase 1.
     - Not yet confirmed: exact block-granularity semantics of
       `cpu_bytes_to_use` vs. vLLM's own `--gpu-memory-utilization`
       block size, and whether `tokens_per_hash`/`blocks_per_chunk`
       (in `OffloadingCacheConfig`) need to match `queue_inspector.py`'s
       chunking assumptions — resolve in Phase 0 while writing the
       dummy-block transfer script.
Closest PCR platform for comparison framing: Platform B (2x RTX 4090
     24GB, 128GB DRAM, 128 cores, 4TB NVMe) is the closer match on GPU
     HBM class (24GB per GPU) and NVMe presence. This server has more
     DRAM (188GB vs 128GB) but far fewer cores (24c/48t vs 128 cores)
     and a smaller SSD (1.6TB usable vs 4TB) — core count differences
     matter less here since GPU HBM size and PCIe topology (both:
     no NVLink) are the dominant factors driving tiering behavior, not
     CPU core count. Single-GPU-only scoping (see above) also means
     this server's numbers are not directly comparable to either PCR
     platform's *dual-GPU* results, only to the per-GPU-class
     behavior.
```

---

## Objective

Implement an RL-driven multi-tier KV cache manager for vLLM that performs
**semantic look-ahead prefetching** (SSD → DRAM → GPU HBM) and **cascade
demotion** (GPU → DRAM → SSD) to reduce Time-To-First-Token (TTFT).

The project's primary baseline and point of comparison is **PCR**
(see below): PCR already implements a strong heuristic version of
look-ahead prefetching. This project's contribution is to replace PCR's
heuristic tier/prefetch decisions with a learned RL policy operating over
the same signals, and to show it beats PCR on TTFT and/or hit rate.

> **CORRECTION (2026-08-10).** "Beats PCR" overstates what this project
> can support — see the correction under "Baseline Paper: PCR" below. PCR
> is a three-technique system whose headline 2.47x is never attributed to
> its eviction policy, and we implemented two of the three. The accurate
> objective: **show a learned policy beats LRU and our reimplementation of
> PCR's look-ahead eviction on live TTFT, and measure how much of the
> clairvoyant Belady headroom it captures.** The Belady bound is the
> honest yardstick — it is measured on this hardware (143ms over LRU at
> t=-4.22), it caps every policy, and it does not depend on how faithful
> anyone's reimplementation of anyone's paper is.

---

## Baseline Paper: PCR

**Wenfeng Wang, Xiaofeng Hou, Peng Tang, Hengyi Zhou, Jing Wang, Xinkai
Wang, Chao Li, Minyi Guo. "PCR: A Prefetch-Enhanced Cache Reuse System
for Low-Latency RAG Serving." arXiv:2603.23049.**
https://arxiv.org/abs/2603.23049

PCR targets the same problem this project does: prefill-stage TTFT in
RAG serving, driven by low cache hit rates, CPU–GPU transfer overhead,
and slow SSD spill I/O. It introduces three techniques, each of which
maps directly onto a module in this project:

1. **Prefix-tree caching with look-ahead LRU** — uses pending requests in
   the scheduler queue to decide what to keep, not just recency. This is
   the heuristic that `queue_inspector.py` + `tier_tracker.py` need to
   replicate structurally before the RL agent can improve on it.
2. **Layer-wise overlapping** — pipelines KV-cache loading and GPU
   compute across CUDA streams to hide transfer latency. Relevant to
   `async_executor.py`'s non-blocking DMA design — PCR's overlap
   technique is a reasonable model for how transfers should be
   structured regardless of who's making the promote/demote decision.
3. **Queue-based prefetching** — proactively loads relevant KV caches
   from SSD to DRAM before they're needed, using queue lookahead. This
   is the mechanism `rl_controller.py`'s PROMOTE actions are meant to
   generalize/improve on.

PCR reports up to 2.47x TTFT speedup over prior KV-cache reuse methods
in its own experiments — treat this as a reported figure to validate
independently on this server's hardware/workload, not as a number to
assume holds here.

> **SECOND RE-READ (2026-08-12) — three findings the first read missed, one
> of which reframes our own chunk-eviction work.**
>
> **RESOLVED BY MEASUREMENT (2026-08-12, later).** Chunk-granular PCR was
> implemented as a v2 ranker and compared against the per-block arm on
> hiloc1200: capture 23.3% vs 24.7%, load ops +4.1% vs +4.2% -- effectively
> identical. Under FAITHFUL recency the cache's own batch aging keeps windows
> run-clustered, so PCR's gentle protection-reordering barely disturbs
> contiguity at either granularity. The fidelity gap is therefore immaterial
> for PCR itself, while remaining material for learned scorers, which reorder
> aggressively across runs (m_single: +23% ops). Our historical PCR numbers
> stand.
>
> 1. **PCR evicts CHUNKS, not blocks — 256 tokens (= 16 vLLM blocks), from a
>    prefix tree, leaf nodes only.** Quotes: *"our chunk size is typically
>    larger than the block size of vLLM (256 vs. 16 in the our setting)"*;
>    *"eviction is restricted to the leaf nodes of the tree."* Leaf-only
>    chunk eviction preserves prefix contiguity BY CONSTRUCTION — you can
>    only trim a cached prefix from its tail. So PCR structurally avoids the
>    fragmentation that cost our per-block learned arm 109ms, though the
>    paper never articulates contiguity as the reason. Consequences: (a) our
>    `PCRLookAheadLRU` reimplementation is per-BLOCK and therefore NOT
>    faithful on granularity; (b) our chunk-granular Belady work is not a
>    novel DESIGN — PCR ships it — our contribution is the measured
>    MECHANISM (+23.7% load ops for +2.3% bytes; contiguity worth ~31ms).
> 2. **The look-ahead window is 4 requests** (*"waiting requests within a
>    preloading window (set to 4)"*), not the 8–32 our analyses assumed.
>    At q_mean ~2.3 the live difference is small, but fidelity claims and
>    task #19's horizon framing should cite 4.
> 3. **Their look-ahead LRU governs DRAM only; their SSD never fills.** At
>    4TB against a ~1TB working set, SSD eviction never binds in the paper.
>    Our headline experiment — their eviction logic on a BOUNDED SSD tier —
>    extrapolates the policy into a regime the paper never runs it in. Keep
>    the arm, state the caveat.
> 4. **Their hit rates are LOW: 18.26% (Llama2-7B), ~10% SSD reuse (Qwen).**
>    Our big-tier reproduction measured 84.8% — not comparable: our pcr_ds1
>    overshot the paper's repetition target (measured 0.555 vs target 0.4,
>    see its manifest), so our reproduction workload is substantially more
>    cacheable than theirs. The 1.87x should be read with that in its favor
>    noted.

> **CORRECTION — paper read from source (2026-08-10).** Everything above
> was written from the abstract. Nobody on this project had read the
> evaluation section; `baselines.py:127` says as much ("reimplemented from
> the paper description... no code released"). Read now. Two facts change
> what our PCR arm can honestly be called.
>
> 1. **Look-ahead LRU eviction is never ablated on its own.** PCR's
>    Table 1 attributes **17.74%** to layer-wise overlapping and a further
>    **20.86%** to queue-based prefetching (Llama2-7B, 0.5 req/s). The
>    eviction policy is folded into the prefix-tree caching component and
>    carries no isolated number anywhere in the paper. **PCR therefore
>    never claims "look-ahead LRU beats LRU"** — which is precisely the
>    claim every sweep in this document has been testing. The 2.47x is a
>    system result against four *systems* (vLLM, LMCache, CCache,
>    SCCache), not a policy result against an eviction order.
> 2. **Technique 2 was never implemented here at all.** Layer-wise
>    overlapping is the largest single named contributor and it is CUDA-
>    stream pipelining of KV load against prefill compute — not a policy.
>    It exists in this project only as a design note. Our PCR arm is
>    technique 1 + technique 3, i.e. the two components that together are
>    *not* the headline result.
>
> **Consequence.** Our arm should be named for what it is — PCR's
> look-ahead eviction + queue prefetch — and never reported as "PCR" full
> stop. No result in this document refutes PCR. What the later sections do
> establish is a mechanism the paper itself does not measure: the
> look-ahead pays in proportion to the fraction of block reuses falling
> inside its queue horizon (see "TASK #19 RESOLVED"), which is why the
> same arm wins by 211ms on `short200` and by nothing on `loaded1200`.

**Implication for `baselines.py`:** implement PCR's look-ahead LRU +
queue-based prefetching as the primary baseline (replacing the generic
"Look-Ahead LRU" originally sketched — PCR's version is more specific
and is the one to beat). Keep Standard LRU as a second, weaker baseline
for context. If PCR's authors have released code, check for it before
reimplementing from the paper description; if not, implement from the
paper's description of the three techniques above and note any
ambiguities resolved by assumption.

---

## Reproducibility & Comparability with PCR (critical — read before Phase 1)

To make results comparable to PCR's own reported numbers, match its
experimental methodology as closely as this server's hardware allows.
Where hardware differs, that's fine — but the *workload, metrics, and
protocol* should match so any TTFT delta is attributable to the method,
not to a different experimental setup.

### PCR's exact setup (from §6.1 of the paper)

**Hardware (2 platforms tested):**
- Platform A: 2x NVIDIA A6000 (48GB each), 256GB host DRAM, 96 CPU
  cores, 4TB NVMe SSD.
- Platform B: 2x NVIDIA RTX 4090 (24GB each), 128GB host DRAM, 128 CPU
  cores, 4TB NVMe SSD.
- Both: PCIe 4.0, ~32GB/s theoretical / ~24GB/s real bidirectional
  bandwidth per GPU. SSD: ~3GB/s sequential read, ~500MB/s sequential
  write.
- → Record this server's equivalent numbers (GPU model/count/HBM, DRAM,
  PCIe generation and measured bandwidth, SSD sequential read/write) in
  the hardware profile block at the top of this doc, and note the
  closest-matching PCR platform for comparison framing.

**Models:** Llama3.1-8B, Llama3.2-3B, Qwen2.5-8B, Qwen2.5-14B,
Llama2-7B, Llama2-13B. (Llama3/Qwen2.5 use GQA — smaller KV cache;
Llama2 uses MHA — larger KV cache. Qwen2.5-14B and Llama2-13B ran on 2
GPUs; the rest fit on 1.) → Pick at least one GQA model (e.g.
Llama3.1-8B or Qwen2.5-8B, whichever fits this server's single-GPU HBM)
and, if capacity allows, one MHA model (Llama2-7B) to reproduce the
paper's observation that MHA models see larger prefetching gains due to
bigger KV cache size.

**Workload:** RAG-style — Wikipedia dataset as the retrieval corpus,
SQuAD dataset for queries, documents/queries embedded with MiniLM, top-2
documents retrieved per query. Two dataset sizes: 1,000 and 2,000
inputs (2 documents + 1 query each). Average input length ≈6.8k tokens,
with 40% and 35% KV-reuse repetition ratio respectively. 2,000 sampling
iterations per dataset (dataset 1: full sampling + 1,000 rounds of
oversampling with replacement; dataset 2: full sampling, no
oversampling). Output length fixed at 16 tokens (prefill-focused, not
decode-focused). Request arrivals modeled as a Poisson process.
Request rates tested: 0.5 to 1.0 req/s.
→ Reproduce this workload construction exactly where feasible — same
corpus (Wikipedia + SQuAD), same embedding model (MiniLM), same top-k
(2), same dataset sizes and repetition ratios. This is the single
biggest lever for comparability: a different RAG workload with a
different repetition ratio will produce TTFT numbers that aren't
comparable to PCR's reported figures regardless of how faithfully the
system is implemented.

**Metrics reported:** mean TTFT, TTFT P95/P99, mean E2EL (end-to-end
latency), E2EL P95/P99. → Instrument for all six, not just mean TTFT,
so results are comparable to PCR's Figure 14–16 and Table 1.

**Baselines PCR itself compared against:** vLLM (native, GPU-only
block-level prefix caching), LMCache (prefix reuse + prefetching via
vLLM's connector mechanism), CCache (vLLM + CPU memory extension only),
SCCache (CCache + SSD extension). → This project doesn't need to
reimplement all four, but including at least a native-vLLM point and
the PCR reimplementation gives a sanity check: if your PCR
reimplementation's speedup over native vLLM roughly matches the paper's
reported 2.13x–2.47x (Llama-8B, RTX 4090, Workload 1/2 at higher
request rates) or its 36.4%/50.9%/3.9%/14.2% TTFT reduction vs. SCCache
across the four models, the reimplementation is validated as faithful
before the RL agent is compared against it.

### What this means for the plan

Add an explicit **Phase 1a — Reproduction Check** before moving to
Phase 2: run the PCR reimplementation against the matched workload and
confirm its speedup over a native-vLLM baseline falls in the same
ballpark as the paper's reported numbers (exact match isn't expected —
different hardware, and the paper doesn't release code — but an
order-of-magnitude or qualitative mismatch signals a bug in the
reimplementation, not a hardware difference). Only proceed to RL once
this check passes; otherwise the RL agent will be learning against a
broken or unrepresentative baseline.

---

## Second Baseline Paper: Predictive Multi-Tier Memory Management

**Sanjeev Rao Ganjihal. "Predictive Multi-Tier Memory Management for KV
Cache in Large-Scale GPU Inference." arXiv:2604.26968.**
https://arxiv.org/abs/2604.26968

This paper targets a broader six-tier hierarchy (GPU HBM, CPU DRAM,
CXL, NVMe via GPUDirect Storage, RDMA fabric, parallel filesystems) and
is architecture-variant-aware (handles MLA and other non-MHA attention
schemes for KV sizing). The piece most relevant to this project is its
**Bayesian reuse predictor**: it models KV block reuse using Beta
conjugate priors over (block-type, transition-type) pairs to drive
promotion/demotion decisions proactively, rather than waiting for a
cache miss — reported at 70-84% cache hit rates and 1.4-2.1x projected
TTFT reduction. It also uses head-granular, RoPE-aware eviction scored
via EMA per-attention-head importance, reported at 25% miss-rate
reduction over LRU.

> **CORRECTION — paper read from source (2026-08-10).** This paper is not
> a measured system, and the spec above reads as though it were.
>
> - Its headline numbers are **analytical projections**, in its own words:
>   *"analytical projections combining validated component behavior with
>   published hardware specifications"*, and *"these cluster-scale
>   projections are analytical and carry no error bars."* The 1.4-2.1x
>   TTFT reduction was never measured on hardware.
> - What IS measured is component-level validation on trace replay, giving
>   the 70-84% hit rates.
> - The "25% miss-rate reduction over LRU" attributed above does not
>   appear in the abstract. If it is in the body it belongs to the
>   head-granular RoPE-aware EMA eviction — **which we did not implement**.
>   Our arm is the Beta-prior block-level predictor only, with four
>   classes.
>
> **Consequence.** "Our policy beats the Bayesian baseline" is a much
> weaker sentence than it looks: the comparison is against our own
> four-class reimplementation of one component of a projection paper. It
> is a legitimate control arm — a statistical predictor structurally
> unlike LRU — and should be described that way, not as a published
> system we outperformed.

**Scope note:** this project's tier hierarchy is the simpler
GPU HBM / DRAM / NVMe SSD three-tier setup, not the full six-tier
CXL/RDMA/filesystem hierarchy this paper covers — only the *prediction
mechanism* (Bayesian reuse prediction as an alternative to hard-coded
recency) is relevant here, not the full system.

> **SEE ALSO the Related Work section below**, which records what reading the
> method section turned up: their Beta priors are over 16 (block-type,
> transition-type) pairs with AGENTIC semantics (`system_prompt`,
> `tool_context`, `agent_handoff`, ...), none of which exist in a RAG
> retrieval workload. Our arm substitutes `(fastest tier, bucketed access
> count)`, so it is a Beta-conjugate predictor over behavioural classes rather
> than their method — and the finding "Bayesian ties LRU" is about ours, not
> theirs.

**Implication for `baselines.py`:** add a second baseline that
implements (a simplified version of) the Bayesian reuse predictor —
Beta-conjugate-prior modeling of block reuse probability driving
promote/demote decisions — as a second point of comparison alongside
PCR. This gives the RL agent two qualitatively different heuristics to
beat: a deterministic queue-lookahead policy (PCR) and a statistical
predictive policy (Bayesian).

---

## Related Work — the four papers, and where this project actually sits

Added 2026-08-10. Every claim below was checked against the paper itself, not
an abstract summary; where a claim could not be verified at source it says so.
That discipline exists because this project spent six weeks building baselines
from abstracts and had to retract the framing (see the CORRECTION blocks
above). Anything unverified here is a liability, not a placeholder.

### The axis that actually separates these papers

The obvious taxonomy — "who else does RL on KV caches" — is the wrong one. The
sharper split is **what generates the reuse**, because that determines whether
a method's signal even exists in another's workload:

| | reuse comes from | granularity | eviction is |
|---|---|---|---|
| KVP (2602.10238) | one sequence's own decoding | token, per attention head | **lossy** |
| PCR (2603.23049) | RAG documents shared across requests | block | lossless |
| Bayesian (2604.26968) | agentic workflow structure | block | lossless |
| PBKV (2605.06472) | agent call graphs | block | lossless |
| this project | RAG documents shared across requests | block | lossless |

The lossy/lossless line is the one that makes KVP incomparable as a baseline,
and the agentic/RAG line is the one that makes the Bayesian predictor and PBKV
only partly transferable. Both are elaborated below.

### 1. PCR (arXiv:2603.23049) — the closest system, and the intended comparison

Covered in full above, including the correction that its 2.47x is a system
result never attributed to its eviction policy, and that we implement two of
its three techniques. **Do not describe it as "the system the RL agent needs to
beat".** The defensible comparison is against our reimplementation of its
look-ahead eviction, named as such.

Method is a deterministic heuristic: look-ahead LRU over vLLM's scheduler
queue, queue-based prefetching, layer-wise CUDA-stream overlap. No learned
policy. It is the only one of the four that shares this project's workload
(RAG document retrieval) *and* its three-tier hierarchy, which is why it is the
experimental baseline and the others are not.

### 2. Predictive Multi-Tier Memory Management (arXiv:2604.26968)

Covered above, including the correction that its headline numbers are
analytical projections carrying, in its own words, "no error bars". Two further
findings from reading the method section, both of which change what our arm is:

**Its Beta priors are over 16 (block-type, transition-type) pairs, and the
categories are AGENTIC SEMANTICS**, not statistics:

```
block types       system_prompt, tool_context, user_context, intermediate_reasoning
transition types  same_tool_repeat, tool_switch, reasoning_step, agent_handoff
```

quote: *"For each of the |B|x|T|=16 pairs, we maintain a Beta distribution"*,
capturing *"the semantic role of the cached content"* and *"the nature of the
state transition"*.

**Our `BayesianReusePredictor` conditions on `(current fastest tier, bucketed
access count)` instead.** That is a different predictor that happens to share
the Beta-conjugate machinery. The substitution was not arbitrary — *none of
their block types or transition types exist in a RAG retrieval workload*; there
are no tool calls, no agent handoffs, no reasoning steps to condition on. But
it has a consequence this document previously got wrong:

> The earlier conclusion "Bayesian ties LRU; the remaining limit is
> granularity, 2,340 blocks sharing four classes" is a statement about OUR
> hit-count variant, NOT about the published predictor. The published
> predictor's signal is workload structure we do not have. **The honest
> statement is that their method is not testable on this workload by
> construction**, and our arm should be described as "a Beta-conjugate reuse
> predictor over behavioural classes", not as their method.

Its related work does explicitly claim the cross-request block-level territory:
*"Prior work on attention-aware eviction... operates at the token level within
a single request, not at the cache-block level across requests"* (naming H2O,
SnapKV, StreamingLLM) — so it and KVP are staking out opposite sides of the
same line.

### 3. KVP — "Learning to Evict from Key-Value Cache" (arXiv:2602.10238)

**Moschella, Manduchi, Sener (Apple), ICML 2026.** Code:
`github.com/apple/ml-learning-to-evict` (Apple sample-code license — reimplement,
do not copy). **This is the nearest RL prior art and the reason "we apply RL to
KV cache eviction" is NOT an available novelty claim.**

What it does: a lightweight RL agent *per attention head* (112 of them: 28
layers x 4 KV heads) ranks tokens within one sequence's own KV cache by
predicted future usefulness, evicting the lowest-ranked to meet a memory
budget. Plackett-Luce ranking, Gumbel-Sort sampling, REINFORCE with an RLOO
baseline, reward = oracle-normalised AUC over all cache budgets. Trained
**entirely offline** on pre-computed generation traces, with no live inference
in the loop, and the policy is **query-independent** (key, value and position
only).

**It is not comparable as a baseline, for a reason stronger than "not
multi-tier": its eviction is LOSSY and ours is LOSSLESS.** A token KV entry
KVP drops is gone, and the model's output changes — which is why it is
evaluated on RULER-128K and OASST2 with an accuracy-shaped reward. A block we
evict cascades to SSD and is still there; the worst case is a reload or a
recompute of the identical tensor, and **our output is bit-identical whatever
the policy does.** "Miss" does not denote the same event in the two papers, so
there is no shared axis. It belongs in related work, never in a results table.

**Its own text names this project's setting as the gap**, which is the single
most useful citation available to us — two quotes, both verified at source:

> Related Work, Memory Hierarchy Management: *"the learned ranking it produces
> provides a principled, data-driven signal for such hierarchical management:
> the lowest-ranked entries are natural candidates for being moved to slower
> memory, representing a **powerful synergy** between our approaches."*

> Future Work: *"A powerful extension would be to explore **joint, end-to-end
> optimization** of all policies, which could capture these complex dynamics at
> the cost of **requiring online training**."*

So the authors of the nearest prior art explicitly identify (a) hierarchical
placement driven by a learned ranking, and (b) joint end-to-end optimisation
requiring online training, as things they do not do. That is exactly this
project's territory, stated by them rather than asserted by us.

**Method-level debt.** Stage 2's plan is to port their Plackett-Luce /
Gumbel-Sort / RLOO machinery (see `kvp-reference-implementation` notes). If we
do that, the learning algorithm is theirs and the contribution must rest on
setting, action space and objective — not on the optimiser. Our current arm is
not even their method: it is behaviour cloning of windowed Belady, a standard
imitation technique with no novelty of its own.

### 4. PBKV (arXiv:2605.06472) — the closest joint-decision system

**"Efficient Serving for Dynamic Agent Workflows with Prediction-based KV-Cache
Management."** Drives **both eviction and prefetching from one shared
predictor** — verified: *"utilizes the predictions conservatively during both
cache eviction and prefetching"* — forecasting upcoming agent invocations by
fusing historical workflow statistics with the target workflow's context.
Multi-step lookahead, not next-step only.

Reports up to **1.85x over LRU** and **1.26x over KVFlow** (its SOTA
comparison) across three workflow benchmarks. Predictor-driven, not RL: closer
to a forecaster than a policy optimising a reward.

**Why it matters here:** it is independent evidence that the joint
promote+demote design — this project's clearest remaining novelty — is a real
and worthwhile idea rather than a speculative one. It gets there with a
forecaster over agent call graphs, not RL over a PCIe budget, and its workload
is agentic rather than RAG.

> **UNVERIFIED — resolve before citing.** A secondary summary describes PBKV as
> two-tier, GPU (Radix Tree) + host DRAM (HiCache). The abstract mentions only
> GPU memory management and names neither. HiCache is SGLang's hierarchical
> cache, so the claim is plausible and probably comes from the implementation
> section, but it has not been read at source. **Do not state PBKV's tier count
> in a write-up until someone reads §Implementation.** Also unread: whether
> KVFlow (its SOTA baseline) is a fifth paper this project should engage with.

### The gap — stated as BUILT vs PLANNED, because the difference is the paper

The tempting version of this table marks four "Yes" columns for this project.
Two of them would be false today. Marking them honestly is what makes the table
usable as a plan instead of a press release.

| | 3-tier GPU/DRAM/SSD | reward-driven RL | cross-request queue lookahead | RAG semantic state |
|---|---|---|---|---|
| PCR | yes | no — deterministic heuristic | yes | partial (queue-aware, not embedding-aware) |
| Bayesian (2604.26968) | broader, 6-tier | no — Beta conjugate priors | partial (category-based) | no — fixed categorical block types |
| KVP (2602.10238) | no — single tier | yes | no — single sequence | no — K/V/position only |
| PBKV (2605.06472) | no — see UNVERIFIED above | unclear — predictor, not clearly RL | yes, multi-step | no — agent call graphs |
| **this project, BUILT** | **yes** | **NO — imitation only** | **yes** | **NO — 8 block features, no embeddings** |
| **this project, PLANNED** | yes | Stage 2 (RLOO, ported from KVP) | yes | not scheduled |

Two columns are empty today:

- **RL.** Everything run so far is behaviour cloning of windowed Belady. No
  policy-gradient method has been trained, and no learned policy had run in the
  engine at all until 2026-08-10. Until Stage 2 lands, "RL-driven" is the
  project's name, not its status.
- **RAG semantic state.** The feature set is eight block-level signals
  (`lru_rank, hits, hits_rel, interval_rel, block_pos, req_len_rel, queued,
  queue_pos`). There are no chunk embeddings anywhere in the codebase. The
  spec's State Space section describes embeddings as designed; nothing
  implements them.

### What the contribution can honestly rest on

Ranked by how much of it exists:

1. **Joint promote/demote as one decision under a shared bandwidth budget.**
   No paper here does this with RL, and KVP names it as future work requiring
   online training. PBKV shows a forecaster version works. **Not built** — our
   arm ranks eviction victims only. This is the strongest claim and the biggest
   gap between ambition and code.
2. **Optimising TTFT rather than miss count.** The DISSOCIATION experiments
   showed these come apart under load, and Belady — provably optimal for
   misses — is not necessarily optimal for latency in a multi-tier hierarchy
   with three different miss costs. Genuine, and partly measured.
3. **Methodology already banked:** the Belady-bounded evaluation on real
   hardware, the derived capture gate, and #19's finding that PCR's advantage
   is governed by reuse distance in requests — a mechanism PCR's own paper does
   not measure.
4. **The transfer itself** (learned ranking, lossy intra-sequence -> lossless
   cross-request multi-tier). Real but thin alone: known method, new setting.

---

## Why RL Instead of Either Baseline (Framing for the RL Agent Design)

Both baselines above are strong, but neither jointly optimizes
promotion and demotion, and neither learns from reward signal. This
project's differentiation:

1. **Joint action vs. separate pipelines.** PCR and the Bayesian
   predictor each treat "bring data in" (prefetch/promote) and "push
   data out" (evict/demote) as separate logic paths. The RL agent
   should model both as a single decision in one MDP step — action
   space already reflects this (`PROMOTE`, `DEMOTE`, `RETAIN` are all
   available per chunk, per step), but `rl_controller.py`'s policy
   should be built to actually weigh promote-value against demote-cost
   jointly under a shared PCIe bandwidth budget, not pick actions
   independently per chunk.
2. **Reward-driven vs. rule-driven.** Neither baseline optimizes
   directly against a reward signal — PCR follows queue-lookahead
   recency rules, the Bayesian predictor follows a fitted reuse
   probability. The RL agent optimizes the reward function defined
   above (TTFT stall time, cache hits, PCIe congestion) directly, and
   should in principle be able to learn behaviors neither heuristic
   encodes explicitly (e.g., pinning a foundational RAG document in
   HBM despite low recent access frequency, if reward signal supports
   it).
3. **Semantic state awareness.** Both baselines operate on block IDs,
   token hashes, or block-type/transition-type categories — not on
   semantic content. The RL agent's state space already includes
   pending chunk embeddings (see State Space above); this is the
   concrete mechanism by which it can differentiate from both
   baselines on RAG workloads where document-level semantic similarity
   predicts reuse better than recency or coarse transition statistics.

These three points should inform how `rl_controller.py` is written and,
later, how the paper/report frames results against both baselines — not
just "RL beat baseline X on TTFT" but specifically which of these three
mechanisms explains the gap.

---

## Shared-Hardware Etiquette (mandatory — read before running anything)

This server is shared with other users, primarily doing model training.
Nothing in this project should be able to starve, OOM, or silently
degrade someone else's job. This is not optional politeness — it's a
correctness requirement on the same level as the reward function being
measured against real signals: an experiment that harms concurrent
users is not a valid experiment on shared infrastructure, and the DRAM
tier budget above (65% of total DRAM, ~122GB ceiling) is aggressive
enough that this check is what makes that number safe to use rather
than reckless.

**Build `hw_etiquette.py` in Phase -1**, used as a gate before *every*
run (baseline eval, RL training episode batch, TTFT benchmark sweep) —
not just once at project start:

- **GPU check:** query `nvidia-smi --query-compute-apps` for processes
  on the GPU index we intend to use (GPU 0, per the single-GPU scoping
  decision). If another user already has a process resident there,
  abort with a clear message rather than colliding — do not assume GPU
  0 is permanently "ours."
- **DRAM check:** read current free memory (`/proc/meminfo` or
  equivalent) at launch time and compute the actual pinned-allocation
  budget as `min(122GB ceiling, current_free - safety_margin)`, where
  `safety_margin` (start at 20GB, tunable) is always left for the OS
  and other users regardless of what the ceiling allows. Never pin the
  static 122GB figure blindly — it's a ceiling, not a target.
- **CPU check:** read load average against the 48 available threads
  before launching CPU-heavy steps (MiniLM embedding computation, RL
  training loop). If load is already high, throttle our process via
  `nice`/`cpuset` rather than compete at equal priority — our
  experiments are not more important than someone else's training run.
- **Disk check:** confirm free space on the root filesystem stays above
  a floor (e.g. 200GB) before writing SSD-tier spill data or
  downloading datasets (Wikipedia can be large); avoid filling the
  shared disk.
- **Long-running re-check:** for RL training runs that last hours, the
  check must re-run periodically (not just at launch) and be able to
  shrink the DRAM pin or pause work mid-run if another user's job
  starts up — a clean launch-time check isn't enough if contention
  appears an hour into training.
- Log every check's outcome (pass/throttled/aborted) with a timestamp,
  so it's possible to later explain a slow or aborted run by pointing
  at concurrent usage rather than guessing.

**Exit criterion for this piece specifically:** `hw_etiquette.py` can be
pointed at a synthetic "busy" GPU/DRAM/CPU state (mocked) and correctly
aborts or throttles, and is wired as a precondition into Phase 0's
transfer script and every later phase's run scripts — not a standalone
tool nobody actually calls.

---

## Module Breakdown & File Structure

| File | Responsibility |
|---|---|
| `queue_inspector.py` | Hooks into vLLM's `Scheduler.waiting` queue. Extracts semantic embeddings/hashes of incoming RAG context chunks before prefill begins. |
| `tier_tracker.py` | Maintains a global logical map of KV cache block locations across GPU HBM, Host DRAM, and NVMe SSD. |
| `rl_controller.py` | Decision-making agent (lightweight contextual bandit or PPO policy). |
| `async_executor.py` | Interfacing wrapper for vLLM's `OffloadingConnector` and `TieringManager` to execute non-blocking DMA memory transfers. |
| `baselines.py` | Reference implementations (Standard LRU and Look-Ahead LRU) for comparative evaluation. |
| `hw_etiquette.py` | Pre-flight and mid-run check gating GPU/DRAM/CPU/disk usage against other users' concurrent load (see "Shared-Hardware Etiquette"). Required precondition for every run script from Phase 0 onward. |

Each module should expose a narrow, testable interface — define these
interfaces (function signatures, expected inputs/outputs, error modes)
as the first step of each phase, before implementation.

---

## RL Agent Specification

- **State Space (S):** pending RAG chunk embeddings (top-N queue depth),
  occupancy ratios of HBM/DRAM/NVMe, cache hit/miss history.
- **Action Space (A):** chunk-level actions per iteration —
  `PROMOTE(chunk_id, target_tier)`, `DEMOTE(chunk_id, target_tier)`,
  `RETAIN(chunk_id)`. The policy should evaluate promote/demote actions
  jointly within a step (not as independent per-chunk decisions) since
  they compete for the same PCIe bandwidth budget — see "Why RL Instead
  of Either Baseline" below.
- **Reward Function (R):**
  `R = -alpha * PrefillStallTime + beta * CacheHits - gamma * PCIeBusCongestion`
  - Define measurement methodology for each term against real hardware
    signals (not estimates) before training starts.
  - Treat alpha/beta/gamma as tunable hyperparameters; log their values
    with every training run.

---

## Execution Phases

### Phase -1 — Install & Pin (do this before Phase 0)
Goal: get a working, version-pinned vLLM install with tiering support
on this specific server, since nothing is installed yet.
- Create an isolated Python env (venv — no conda/mamba present on this
  system) with Python 3.12 (system default) or a version vLLM's target
  release requires.
- Install a recent vLLM release via pip (its wheels bundle the CUDA
  runtime deps needed for the installed driver — no system CUDA
  toolkit is present, and none should be required for a pip install).
  Confirm the driver (595.71.05) supports the CUDA version vLLM's wheel
  targets.
- `git grep`/read vLLM's source for `OffloadingConnector` and
  `TieringManager` (or their current equivalent class names — these
  have moved/been renamed across vLLM releases) to confirm they exist
  and are usable in the installed version. If not present or unstable,
  either pin to an older/newer version where they are, or note that
  they'll need to be vendored/patched — update the hardware/software
  profile block at the top of this doc with the actual pinned version
  and API stability finding.
- Restrict all vLLM/CUDA_VISIBLE_DEVICES usage to a single GPU (index
  0) throughout the project, per the single-GPU scoping decision above
  — set this once (e.g. in a shared env/config module) rather than
  per-script, so it can't drift between phases.
- Re-measure SSD throughput with `fio` (not `dd`) against the root
  filesystem's free space, both sequential and random, to get numbers
  comparable to PCR's reported ~3GB/s seq read / ~500MB/s seq write —
  the `dd`-based number in the hardware profile above is a rough
  page-cache-assisted estimate, not a clean device benchmark.
- Build `hw_etiquette.py` (see "Shared-Hardware Etiquette" above) —
  this is Phase -1 work, not an afterthought, since Phase 0's transfer
  script is the first thing that will pin DRAM.
- **Exit criterion:** `python -c "import vllm; print(vllm.__version__)"`
  succeeds, a trivial single-GPU generate() call runs on GPU 0, the
  OffloadingConnector/TieringManager class names + constructor
  signatures for the pinned version are documented in this file, and
  `hw_etiquette.py` correctly aborts/throttles against a mocked busy
  state.

### Phase 0 — Environment Verification (do this first, before any RL code)
Goal: validate that `async_executor.py`'s assumptions about
`OffloadingConnector` / `TieringManager` hold on this server before the
RL agent depends on them.
- Run `hw_etiquette.py` as a precondition before the transfer script —
  do not pin DRAM or touch GPU 0 without a passing check first.
- Write a small standalone script that moves a dummy KV block through
  GPU → DRAM → SSD → DRAM → GPU using the real connector/manager APIs.
- Log actual transfer latencies and any failure modes (pinned memory
  requirements, alignment constraints, API version mismatches).
- **Exit criterion:** transfers succeed and latencies are logged for all
  tier-pair directions, with `hw_etiquette.py` invoked (and passing) as
  a precondition each time the script runs.

#### Phase 0 STATUS: ✅ EXIT CRITERION MET — but ONLY via `vllm serve`

**Headline finding (drives all later phases): the offline `LLM` API never
exercises the promotion path. The online server does.** Same tiering
config, same model, same hardware — the only difference is offline
`LLM(...)` vs `vllm serve`. Everything from Phase 1 onward must be built
against the server path, or the RL agent's PROMOTE action is untestable.

Verified on real hardware via `vllm serve` + `phase0_serve_probe.py`
(populate on one server process, kill it, then reuse from a brand-new
server against the warm 1,918-block SSD tier so GPU and DRAM both start
empty and a hit can only come from SSD):

| Direction | Bytes | Time | Effective |
|---|---|---|---|
| GPU → DRAM (store/demote) | 34.8 MB | 2.71 ms | ~12.8 GB/s |
| DRAM → GPU (load/promote) | 28.5 MB | 4.81 ms | ~5.9 GB/s |

Plus SSD-tier lookup latency, which only ever appeared on the server
path: `kv_offload_tiering_lookup_sync_delay` ~0.64 ms/lookup and
`tiering_lookup_async_delay` ~26 ms/lookup (2 lookups).
`kv_offload_load_size_count=1` confirms a single real promotion
transfer rather than a counter artifact.

**Caveat worth carrying into Phase 1:** the SSD-warm request was still
*slower* in wall clock than a never-seen prompt (0.256s vs 0.157s). For
a 0.5B model with a ~2.5k-token prompt, recomputing the KV is cheaper
than fetching it through SSD→DRAM→GPU. This is expected and is exactly
why PCR uses 7B-14B models at ~6.8k tokens — the tiering tradeoff only
pays off once recompute cost exceeds transfer cost. **Do not draw any
TTFT conclusions from the 0.5B smoke-test model.** Phase 1 must use the
real target models (Qwen2.5-8B / Llama2-7B) before any speedup claim.

**Metrics gotchas that produced two false readings during this work
(both caught and corrected — read before trusting any scrape):**
- Prometheus emits a `<metric>_created` series whose value is a **unix
  timestamp**, not a measurement. Summing it yields ~1.79e9, which reads
  convincingly as "1786 MB transferred." Only `_total` series carry
  real values.
- `kv_offload_total_bytes{transfer_type=...}` and
  `kv_offload_{load,store}_bytes` report the **same** transfers under
  two names; summing both double-counts (reported 57 MB for a real
  28.5 MB transfer).
- In-process wall-clock "warm vs cold" timing cannot distinguish a GPU
  prefix-cache hit from a tier promotion, and
  `vllm:prefix_cache_queries` reads 0 in the offline path, so it can't
  disambiguate either. Always assert on `load_bytes`/`store_bytes`.

---

#### Phase 0 detail: environment gaps and the offline-API investigation

Scripts: `phase0_verify_tiering.py`, `phase0_verify_ssd_load.py`.

**Environment gaps found and fixed** (all were real blockers; none were
visible from the hardware profile alone):
1. No C compiler on the system at all — Triton JIT-compiles a sampling
   kernel at runtime even under `enforce_eager`. Fixed via
   `sudo apt install build-essential`.
2. No `Python.h` — `python3.12-dev` was missing, so Triton's compile
   step failed even with gcc present. Fixed via
   `sudo apt install python3.12-dev`.
3. No `CUDA_HOME` — no system CUDA toolkit exists, but vLLM's pip deps
   ship one under `site-packages/nvidia/cu13`. Now set automatically in
   `config/hw_scope.pin_gpu()`.
4. `ninja` not on PATH — it's in `.venv/bin`, but scripts run as
   `.venv/bin/python3 foo.py` (no `activate`), so PATH lacked it. Now
   prepended in `pin_gpu()`.
5. flashinfer 0.6.14's bundled CCCL headers are incompatible with nvcc
   13.3.73 ("CUDA compiler and CUDA toolkit headers are incompatible").
   Worked around with `VLLM_USE_FLASHINFER_SAMPLER=0` — affects only the
   optional fused sampling kernel, orthogonal to KV tiering.
6. `llm.get_metrics()` asserts unless `disable_log_stats=False` is passed
   to the offline `LLM` API.

**VERIFIED — store/demote path (GPU → DRAM → SSD):** works, on real
hardware. 777.8 MB moved across 26 transfers in one run
(`vllm:kv_offload_total_bytes{transfer_type="GPU_to_CPU"}`), 3,956 real
block files written to the SSD tier in
`FileSystemTierManager`'s documented
`<base>_r<rank>/<hhh>/<hh>_g<group>/<hash>.bin` layout. vLLM's
`_swap_blocks_kernel` Triton kernel fires during inference, confirming
real DMA rather than a no-op.

**Offline `LLM` API — load/promote path never engages** (root cause of
the Phase 0 blocker; resolved by switching to `vllm serve`, see status
block above). Evidence gathered before the fix:
- `vllm:kv_offload_total_bytes{transfer_type="CPU_to_GPU"}` stayed
  exactly 0 in every configuration tried, while the GPU_to_CPU
  counterpart incremented normally.
- `vllm:kv_offload_load_bytes` / `load_time` never appear in
  `get_metrics()` output at all, though `store_bytes` / `store_time` do.
- Decisive cross-process test (`phase0_verify_ssd_load.py`): populate
  1,918 blocks onto SSD, exit the process (destroying GPU + DRAM tiers),
  then request the identical prompt from a brand-new engine where a hit
  could ONLY come from SSD. Result: **0.212s vs 0.156s for a
  never-before-seen control prompt** — i.e. the warm request was
  *slower*, so it fully recomputed and never read SSD.
- Ruled out: tier directory mismatch (both processes resolved to the
  same `Qwen_Qwen2.5-0.5B-Instruct_5fda4a92eb14` path), and
  `PYTHONHASHSEED` instability (now pinned to 0 in `pin_gpu()`, as
  `FileSystemTierManager`'s own docstring requires for cross-process
  block-hash stability).
- Also note: in-process "warm" re-requests DO come back faster
  (~0.10s vs ~0.14s), but prefix-cache counters
  (`vllm:prefix_cache_queries`) read 0 in the offline path, so that
  speedup cannot be attributed to a tier promotion rather than GPU
  prefix caching. Wall-clock alone is not sufficient evidence here.

**Resolution:** switching to `vllm serve` fixed it — the confirmed
hypothesis is that the offline API does not pump the async job polling
(`get_finished_jobs()` / `on_schedule_end()`) that promotions depend on.
Corroborating detail: the `kv_offload_tiering_lookup_*` metrics, which
are emitted when the *secondary* (SSD) tier is queried, never appeared
at all in offline runs — the offline path wasn't even asking the SSD
tier. On the server they appear immediately.

**Consequences for the project architecture:**
- `queue_inspector.py` must hook the server's scheduler, not an offline
  `LLM` object. Budget for driving vLLM as a subprocess + HTTP client
  (or an in-process `AsyncLLM`) in every phase from 1 onward.
- `serve_env.sh` holds the env vars a CLI-launched server needs, since
  `config/hw_scope.pin_gpu()` is never imported in that path. The two
  must be kept in sync.
- Prefer scraping Prometheus `/metrics` over `llm.get_metrics()` — the
  server exposes strictly more (the tiering lookup metrics above), and
  it's the only place load metrics show up at all.

### Phase 1 — Baseline & Instrumentation
Files: `tier_tracker.py`, `queue_inspector.py`, `baselines.py`

#### Phase 1 ARCHITECTURE DECISION (settled empirically — read first)

**Our code must run INSIDE the EngineCore process, injected via
`spec_module_path`. There is no in-process engine option.**

Chain of constraints, each verified rather than assumed:
1. Promotions only fire on the async/server path (Phase 0 finding).
2. `EngineCoreClient.make_client` raises `NotImplementedError` for
   "asyncio without multiprocessing" — so AsyncLLM (which is what
   `vllm serve` uses internally) **always** puts EngineCore in a
   subprocess. There is no in-process AsyncLLM to fall back on.
3. Therefore `Scheduler.waiting` is unreachable from the driving
   process — ruling out the obvious "hook the scheduler from our own
   script" design.
4. `SchedulerOutput` (what the KV-connector API hands us) contains only
   *scheduled* requests, not the waiting queue — so the connector API
   alone cannot do PCR-style queue lookahead either.
5. **Working foothold:** `OffloadingSpecFactory` imports an arbitrary
   module named by `kv_connector_extra_config.spec_module_path`, and
   that import happens inside EngineCore. From there, monkeypatching
   `Scheduler.schedule` exposes `self.waiting`.

Verified working (`rlkv_engine_ext.py`, probe): our class is
constructed inside the engine subprocess, and under 12 concurrent
~2.8k-token requests the hook observed
`waiting=11 peek=['cmpl-...:2805tok', ...]` — request IDs plus prompt
token counts, which is exactly the raw material `queue_inspector.py`
needs.

Practical requirements this imposes:
- `PYTHONPATH` must include the project root so the engine subprocess
  can import our module (`serve_env.sh` handles this).
- Any `Scheduler.schedule` wrapper **must** forward `*args/**kwargs` —
  0.26.0 calls `schedule(self._should_throttle_prefills())`, and
  hardcoding `(self)` crashed the engine with a `TypeError`.
- Log-based observation must count *every* call, not just interesting
  ones; otherwise "hook never fired" and "condition never occurred" are
  indistinguishable (this ambiguity cost a debug cycle).

#### Phase 1 progress
- [x] `tier_tracker.py` + `test_tier_tracker.py` — 25 tests passing, no
      GPU needed. Key design point learned from Phase 0: a block can be
      resident in **multiple tiers simultaneously** (vLLM copies rather
      than moves, and cascades GPU→DRAM→SSD), so residency is a set, not
      a scalar; occupancy is tracked in both blocks and bytes because
      capacities are configured in bytes but eviction policies operate
      on block counts.
- [x] Engine-substrate decision (above).
- [x] End-to-end sanity run on the real target model (Qwen2.5-7B-Instruct,
      RTX 3090, `pcr_ds2`, 30 requests @ 0.5 req/s, `enforce_eager`).
      Pipeline validated: 30/30 requests OK, 0 failures, all six PCR
      metrics populated, `max_arrival_lag_s = 0.000` (client held the
      Poisson schedule exactly).

      | Metric | mean | p50 | p95 | p99 |
      |---|---|---|---|---|
      | TTFT | 2.122s | 1.735s | 3.312s | 3.490s |
      | E2EL | 4.280s | 3.347s | 8.373s | 8.766s |

      GPU KV cache 122,752 tokens (~15x concurrency at 8k); KV offload
      store 11.6 GB, 12,662 block files cascaded to SSD.

      **TRAP FOUND — `--limit N` destroys the reuse structure.** The run
      recorded `load = 0.0 MB`: zero promotions. Cause is not the engine
      (Phase 0 proved promotions work on the server path) but the
      workload slice — `--limit 30` takes the first 30 of a *shuffled*
      2,000-request stream, and ds2's repeats are spread across the full
      stream, so both members of a repeated pair essentially never land
      in a short slice. Confirmed: **0 repeat requests in the 30-request
      slice.** Consequences for Phase 1/3 measurement:
      - Never quote hit-rate or promotion numbers from a truncated run.
      - Either run the full 2,000 requests, or build a dedicated
        short workload whose reuse structure is self-contained
        (`rag_workload.py --n-requests N` re-derives the sample properly
        rather than slicing after the fact).
      - `achieved_rate` (0.416 vs nominal 0.50) is *not* client lag here
        — `max_arrival_lag_s` was 0. It is the trailing completion tail
        of the last requests; compare against `max_arrival_lag_s`, not
        against the nominal rate, when judging whether offered load was
        correct.

      Also note `--enforce-eager` was used for startup speed; it inflates
      absolute TTFT relative to a CUDA-graph-enabled production setup.
      Keep it constant across all baselines and the RL policy (it cancels
      in relative comparisons), but drop it before quoting absolute TTFT
      against PCR's published figures.

- [x] Short workload `short200` — 200 requests, 6,762 mean tokens,
      **39.5% KV reuse** (target 40%), built from the corpus cache in
      seconds. Reuse structure is self-contained, so baseline iteration
      no longer needs 2,000-request runs (and avoids the `--limit`
      trap above). Confirms the tuning law: 2.0 queries/doc → ~40%.

- [x] `baselines.py` + `test_baselines.py` — 22 tests passing, pure
      logic (no vLLM, no GPU), all three policies behind one
      `TieringPolicy` interface the RL controller will later implement:
      - `StandardLRU` — recency only, never prefetches. Weakest ref.
      - `PCRLookAheadLRU` — **primary baseline.** Look-ahead LRU
        (blocks needed by queued requests are evicted *last*) plus
        queue-based prefetching (promote needed blocks one hop toward
        GPU, ordered by how soon and how prefix-critical the use is).
      - `BayesianReusePredictor` — **secondary baseline.** Beta
        conjugate priors over (fastest tier, bucketed access count) as
        the stand-in for the paper's block-type/transition-type pairs;
        evicts lowest posterior reuse probability, prefetches highest.

      *PCR ambiguity resolved by assumption* (no code released): when
      several queued requests need the same block, it is scored by its
      earliest `(queue_position, block_index)` — soonest and most
      prefix-critical use wins.

      *Deliberate design choice, do not "fix":* `rank_eviction` and
      `select_prefetch` are separate, independent calls. Both baseline
      papers treat bring-in and push-out as separate pipelines, and
      that separation is exactly what the RL agent is meant to improve
      on. The RL policy implements the same interface but decides both
      jointly under one shared PCIe budget — so the asymmetry here is
      the thing being measured against, not an oversight.

      Tests assert the *contrasts* explicitly (PCR and LRU must disagree
      when queue information matters; only LRU declines to prefetch), so
      a policy silently collapsing into another fails a test rather than
      quietly vanishing into an unexplainable TTFT number.

- [x] `queue_inspector.py` — hooks `Scheduler.schedule` in-engine, converts
      pending requests into `QueuedRequest` records keyed on
      `Request.block_hashes` (the same identity the offloading layer stores
      under, so no extra compute and no competing notion of block identity).
- [x] Engine adapter (`rlkv_engine_ext.py`) — registers a `CachePolicy` into
      vLLM's mutable `_CACHE_POLICIES` registry, selected via
      `eviction_policy: "rlkv"`, dispatching to a `TieringPolicy`.

#### Phase 1 MEASUREMENT RESULT — harness validated, but NULL RESULT

Qwen2.5-7B-Instruct, RTX 3090, `short100` (100 req, 6,762 mean tokens,
38.0% KV reuse), 0.10 req/s Poisson, CUDA graphs on, 8GB DRAM tier.
All runs 100/100 OK, unsaturated, zero deferrals.

| Policy | TTFT mean | p50 | p95 | p99 | E2EL mean |
|---|---|---|---|---|---|
| stock vLLM (no RLKV) | **1.044** | 0.891 | 1.595 | 1.969 | 1.409 |
| Standard LRU | 1.070 | 1.010 | 1.609 | 1.969 | 1.435 |
| Bayesian reuse | 1.073 | 0.903 | 1.605 | 1.950 | 1.438 |
| PCR look-ahead LRU | 1.071 | 1.009 | 1.600 | 1.957 | 1.436 |

**The three policies are indistinguishable** — 0.003s spread on a 1.07s
mean, overlapping tails, and byte-identical load/store totals
(4062.7 MB / 24023.0 MB) and achieved rate (0.083) across all four. The
uniform ~2.6% gap to stock is adapter overhead, not a policy effect.

**Do not report this as "PCR ≈ LRU".** Two structural reasons the
experiment cannot discriminate, both of which must be fixed before any
policy claim:

1. **The metric cannot see the thing the policies change.** External
   prefix cache hit rate is 14.5% for all three policies and 14.4% for
   stock. The tempting reading — "eviction never binds, so order is
   irrelevant" — is *wrong*, and the arithmetic disproves it:

   ```
   KV bytes/block  917,532   (16 tok x 28 layers x 4 kv-heads x 128 dim x 2 x fp16)
   100 req x 6,762 tok       -> 423 blocks/req -> 42,264 block-touches
   UNIQUE blocks             -> 26,203         (38.0% reuse)
   8GB DRAM tier             ->  9,362 blocks  = 35.7% of the unique set
   ```

   A tier holding 36% of the working set evicts constantly. Eviction
   *did* bind; the runs simply cannot show it. vLLM's "External prefix
   cache hit rate" aggregates DRAM **and** SSD, and a block evicted from
   DRAM cascades to the SSD tier rather than disappearing — it is still
   found on the next request. So the policies differ in *placement*
   (which tier serves the hit), not in hit-vs-miss, and the aggregate
   metric is constant by construction. NVMe is fast enough that the
   resulting TTFT delta is inside the noise floor.

   **Consequence for the sweep:** shrinking DRAM alone will not create
   divergence in this metric either, because the SSD backstop absorbs
   every eviction. The experiment needs **per-tier hit attribution**
   (DRAM-served vs SSD-served), which the adapter's `TierTracker`
   already computes and never logs.
2. **Only half of each policy is wired.** `CachePolicy` governs eviction
   only; `select_prefetch` is never invoked. PCR's queue-based
   prefetching (technique 3) and the Bayesian predictor's proactive
   promotion are both inert. What ran is PCR's look-ahead eviction
   ordering alone, which under zero eviction pressure reduces to LRU.

**Precondition for a meaningful comparison (revised).** The gate is
**DRAM-tier hit share diverging between policies**, not aggregate
external hit rate — the latter is blind to placement (see #1). Two
changes are required before any policy claim:

- Adapter emits `RLKV-STATS` periodically: DRAM hit rate, DRAM
  occupancy, evict/touch/insert counters. Without this the DRAM/SSD
  split is unobservable from outside the engine.
- DRAM tier sized *below the reused working set* so eviction pressure
  is severe enough that ordering decides which tier serves a hit
  (2GB = 2,340 blocks = 8.9% of the unique set).

Until DRAM-tier hit share is observed to differ across policies, TTFT
differences cannot be attributed to policy. This gates the RL work
exactly as Phase 1a does.

#### DRAM SWEEP RESULT (2GB) — pressure confirmed, GATE STILL NOT CLEARED

Same workload/rate/model as Phase 1, DRAM tier 8GB → 2GB (2,340 blocks =
8.9% of the 26,203-block unique set). All runs 100/100 OK, unsaturated,
`Waiting: 0` throughout, `evict_short=0`.

| Policy | TTFT mean | p50 | p95 | p99 | evicted | regret | regret_rate | ext hit |
|---|---|---|---|---|---|---|---|---|
| Standard LRU | 1.060 | 0.940 | 1.601 | 1.999 | 34,625 | 11,415 | 0.330 | 14.5% |
| PCR look-ahead | 1.062 | 0.939 | 1.609 | 2.021 | 34,625 | 11,415 | 0.330 | 14.5% |
| Bayesian reuse | 1.072 | 0.983 | 1.591 | 1.930 | 34,715 | 11,505 | 0.331 | 14.5% |

**What the sweep did establish.** Eviction pressure is now severe and
measurable: the tier sits pinned at 2,339/2,340, 34.6k evictions occur,
and **33% of them are undone** — the block is wanted again and reloaded.
Store traffic rose 24.0GB → 30.8GB from the extra churn while load stayed
at 4,062.7MB, exactly as the cascade model predicts. `regret_rate` is a
working discriminator; it simply reports that the policies are not
discriminable here. External hit rate is 14.5% across all three, i.e.
still blind, confirming the analysis in #1 above rather than refuting it.

**Why PCR ≡ LRU — structural, not a bug.** PCR's counters are identical
to LRU's *to the unit* (same evict_calls, evicted, regret, inserts), i.e.
the same eviction sequence. Cause, measured not assumed:

```
$ grep -oE "Waiting: [0-9]+" serve_pcr_lookahead_lru_dram2g.log | sort | uniq -c
    107 Waiting: 0
```

The scheduler's waiting queue was empty in **every** sample. PCR's
look-ahead protects blocks that *queued* requests will need; with nothing
ever queued, the look-ahead set is empty and PCR reduces to exact LRU by
construction. This is self-inflicted: 0.10 req/s was chosen to avoid the
queueing collapse that invalidated three earlier runs, but at ~11%
utilization requests are served on arrival and never back up. **Avoiding
saturation removed the very signal PCR needs.** Any queue-aware policy —
including the RL agent, which consumes the same `observe_queue` feed — is
untestable on an idle queue. This is now a workload requirement, not a
tuning knob.

**Why Bayesian barely moved — hypothesis REFUTED, real defect found.**
The guess was that the Beta posteriors tie inside the 256-block window so
the stable sort falls back to LRU order. `sim_bayesian_ties.py` replays
the workload's block structure through the real adapter and the real
predictor on CPU (no GPU; 42,208 block-touches, 38.0% reuse, regret_rate
0.345 vs 0.330 measured — faithful). It says otherwise:

| | LRU | Bayesian |
|---|---|---|
| calls where ranking differs from LRU order | 0.0% | **81.6%** |
| distinct score values per call | — | 1 in 17.3%, 2 in 72.5%, 3 in 10.3% |
| regret_rate | 0.335 | **0.345** |

The predictor is *not* tied — it reorders four calls in five — and it is
**worse than LRU**, by 558 extra regretted evictions. The final class
posteriors show why:

```
(DRAM, bucket 0)  mean=0.0000   alpha=1     beta=34143
(DRAM, bucket 3)  mean=0.9976   alpha=423   beta=1
(DRAM, bucket 2)  mean=0.9983   alpha=571   beta=1
(DRAM, bucket 1)  mean=0.9998   alpha=4739  beta=1
```

They are degenerate, and the cause is an ordering bug, not a modelling
limit. `TierTracker.lookup()` does `info.hits += 1` *before* the adapter
calls `policy.on_hit()`, so a block being hit for the very first time
already has `hits=1` and lands in bucket 1. **Bucket 0 can therefore
never receive a positive update** — it took 34,143 negatives and zero
positives — while any block that was ever hit sits in a bucket pinned at
~1.0. The posterior encodes the tautology "blocks that have been hit have
been hit," i.e. a single bit, and discards recency entirely when it
reorders. Worse, the ordering *among* buckets 1–3 is sample-size noise
(all ≈1.0), and it comes out inverted: bucket 3 (4–15 hits) sorts before
bucket 1 (exactly 1 hit), so the hottest blocks are evicted first.

**Fix applied and validated offline.** `BayesianReusePredictor` now uses
predict-then-observe episodes: a block enters a class, and the episode
ends either in a hit (success for the class it was in *before* the hit)
or an eviction with no further hit (failure for the class it was in). The
`_reused_since_store` set is gone — it conflated successive episodes.

| | LRU | Bayesian before | Bayesian after |
|---|---|---|---|
| regret_rate | **0.335** | 0.345 | 0.338 |
| calls reordering vs LRU | 0.0% | 81.6% | 85.7% |

The posteriors are no longer degenerate and now encode real workload
structure rather than a tautology:

```
(DRAM, bucket 3)  mean=0.0047   alpha=1     beta=212     hits 4-15
(DRAM, bucket 0)  mean=0.0752   alpha=2742  beta=33719   hits 0
(DRAM, bucket 1)  mean=0.1817   alpha=460   beta=2072    hits 1
(DRAM, bucket 2)  mean=0.9985   alpha=671   beta=1       hits 2-3
```

Bucket 0 now takes 2,742 successes against 33,719 failures instead of
zero and 34,143 — it learns rather than pinning at 0. Bucket 3 sitting
lowest is no longer sample-size noise: this workload reuses a document a
bounded number of times, so a block with 4+ hits really is exhausted and
gets evicted without another hit 212 times out of 212. The resulting
policy is sensible — evict never-hit blocks first, protect the 2–3-hit
band.

**It still does not beat LRU** (0.338 vs 0.335). The remaining limit is
granularity, not correctness: 2,340 blocks share **four** classes, and
within a class the order is LRU anyway, so every decision the predictor
makes overrides recency for hundreds of blocks at once. Beating LRU needs
per-block or per-document state, which is precisely what the RL agent's
richer feature vector is for. Treat the corrected Bayesian predictor as a
*working* baseline that ties LRU, not as a failed one — and note this
number is the bar the RL agent has to clear.

3 regression tests pin the fix (first hit credits bucket 0; bucket 0 can
learn both outcomes; eviction penalises the current class, not the
initial one). 85 tests pass.

**Revised precondition.** Add a third requirement to the two above:
- Arrivals must produce a non-empty scheduler queue. Raising the mean
  rate is the wrong lever (~0.15–0.17 req/s is the saturation ceiling on
  one 3090). Use **bursty arrivals** — N requests at once every T
  seconds, same safe mean rate — so a real backlog forms without
  exceeding sustainable throughput.
- Verify with `Waiting: >0` in the engine log *before* trusting any
  queue-aware comparison. Treat "queue was non-empty" as a run validity
  check alongside `saturated`.

#### BURSTY SWEEP (2GB, queued) — GATE CLEARED, LRU WINS

Bursts of 16 arrivals against `--max-num-seqs 4`, mean rate held at 0.10
req/s. All 100/100 OK, unsaturated, `evict_short=0`, identical 861s
duration and 0.116 achieved rate. **Not comparable to the tables above** —
capping admission changes TTFT from ~1.06s to ~8.8s and changes access
order; only the three arms here compare to each other.

Two things had to be fixed before this run could mean anything:
- **Admission cap, not just bursts.** vLLM admits straight to Running
  until GPU KV cache is exhausted (~18 concurrent at 6.8k tokens), so a
  burst below that never populates `waiting`. A first probe at burst=4
  against 4 slots gave 10x`Waiting: 0`, 1x`Waiting: 1` — the burst must
  *exceed* the cap. burst=16 vs 4 slots reaches `q_max=15`.
- **Stats emission must not be driven by eviction cadence.** It was, and
  a 32-request probe emitted exactly once at scheduler step 135,
  reporting `q_busy=0.081` measured over the run's opening window while
  the queue was still filling. Cumulative counters sampled early silently
  understate the run. Now emitted by a daemon timer, off the hot path.

`regret_rate` rises monotonically through a run, and the final snapshots
land at different eviction counts (32,927 / 34,128 / 34,671), so final
values are NOT comparable. Compared at matched progress instead:

| evictions | Standard LRU | PCR look-ahead | Bayesian |
|---|---|---|---|
| 10,972 | **0.1321** | 0.1368 | 0.1412 |
| 18,288 | **0.2130** | 0.2398 | 0.2476 |
| 25,604 | **0.2580** | 0.2789 | 0.2807 |
| 32,920 | **0.3015** | 0.3218 | 0.3280 |

| | LRU | PCR | Bayesian |
|---|---|---|---|
| q_busy | 0.187 | 0.078 | 0.142 |
| q_mean / q_max | 1.40 / 15 | 0.62 / 15 | 0.76 / 15 |
| TTFT mean | 8.887 | 8.864 | 8.791 |

**The gate is cleared: the policies finally diverge** (PCR is no longer
byte-identical to LRU — evict_calls 4,244 vs 5,234). **And plain LRU wins
at every matched point on the trajectory**, by ~2 points over PCR and
~2.6 over Bayesian. The ordering is stable across the whole run, not a
crossing or a tail artifact. TTFT cannot see any of this (8.79–8.89s,
0.1s spread on a number dominated by queue wait) — which is exactly why
`regret_rate` is the gate metric.

**Residual confound — do not treat this as a clean policy ranking.**
`q_busy` differs 2.4x across arms (0.187 / 0.078 / 0.142) despite
identical config, arrival seed, and duration. Queue occupancy is partly
an *effect* of the policy (eviction cost feeds back into scheduling
timing), but it is also plausibly a *cause* of the regret differences,
and this design cannot separate the two. Before claiming "LRU beats PCR",
either repeat each arm to get a variance estimate, or condition regret on
queue depth so the comparison is made within matched queue states.

> **CORRECTION (added after the prefetch work).** This table UNDERSTATES
> PCR and must not be cited as "LRU beats PCR". `observe_queue()`
> overwrites PCR's needed-set, and at the time it was called from exactly
> one place: inside `evict()`. Eviction fires when DRAM needs space, which
> is uncorrelated with the queue being non-empty — so at `q_busy=0.078`
> the large majority of evict calls observed an EMPTY queue, wrote
> `_needed = {}`, and left PCR's look-ahead protection inactive. PCR was
> not fully inert here (its evict_calls differ from LRU: 4,244 vs 5,234),
> but it ran far weaker than designed. Fixed by `_sync_policy_queue`; see
> the prefetch sweep below for numbers taken with the fix in place.

#### PREFETCH SWEEP (2GB, queued, technique 3 live) — LRU STILL WINS

First runs with PCR's queue-based prefetching actually executing. Same
config as the bursty sweep (2GB DRAM, `--max-num-seqs 4`, bursts of 16,
0.10 req/s mean). All 100/100 OK, unsaturated, `q_max=15`, identical
861.2s duration and 0.116 achieved rate.

| | Standard LRU | PCR look-ahead | Bayesian |
|---|---|---|---|
| **pf_issued** | **0** | **563** | **563** |
| q_busy | 0.118 | 0.093 | 0.100 |
| TTFT mean | 8.925 | 8.898 | 8.831 |

`regret_rate` at matched eviction counts:

| evictions | Standard LRU | PCR | Bayesian |
|---|---|---|---|
| 12,326 | **0.1257** | 0.1526 | 0.1693 |
| 20,996 | **0.2173** | 0.2223 | 0.2354 |
| 29,666 | **0.2902** | 0.3060 | 0.3100 |
| 34,001 | **0.3072** | 0.3236 | 0.3377 |

Prefetch demonstrably runs (563 promotions each for PCR and Bayesian, 0
for LRU — the correct contrast). **The ordering is unchanged: LRU wins at
every matched point past the opening.**

**This still does not isolate prefetch POLICY.** PCR and Bayesian each
issued *exactly* 563, identical to the unit, from different inputs
(pf_qb 67,889 vs 71,000, pf_ranked 6,272 vs 6,784). The budget never
binds — `pf_full=0`, and 563 over 49 scans is ~11.5 per scan against a
cap of 32 — so both policies simply prefetch EVERY available candidate
and the ranking they disagree on never selects anything. What differed
between these arms is eviction ordering alone: prefetch *presence*, not
prefetch *policy*.

Two numbers explain why prefetch barely moved the result:
- Only **9% of ranked candidates were on SSD** (563 of 6,272). A queued
  request's blocks are mostly novel, so queue-based prefetching has
  little to work with on this workload.
- 563 promotions against ~34,000 evictions is a **1.6% perturbation**.

**Noise floor, measured.** LRU does not prefetch, so it is an unchanged
control across the bursty and prefetch sweeps — and it is: 0.3015 →
0.3031 at matched count, so run-to-run noise is ~0.002. Against that,
PCR moved −0.0026 and Bayesian +0.0028. **Prefetch had no measurable
effect.**

#### BUDGET-4 SWEEP — policies finally select differently, LRU still wins

`RLKV_PREFETCH_PER_STEP=4`, everything else identical. All 100/100 OK,
unsaturated, 861.1–861.3s.

| | Standard LRU | PCR | Bayesian |
|---|---|---|---|
| **pf_issued** | 0 | **228** | **28** |
| q_busy | 0.107 | 0.180 | 0.110 |
| TTFT mean | 9.109 | 8.909 | 8.835 |

| evictions | Standard LRU | PCR | Bayesian |
|---|---|---|---|
| 13,281 | **0.1754** | 0.1796 | 0.2002 |
| 22,945 | **0.2303** | 0.2345 | 0.2544 |
| 32,609 | **0.2948** | 0.3099 | 0.3140 |

**This also explains the identical-563 result above, which was left
unexplained.** `_seen` prevents re-issuing a block, so the run total is
capped by the number of *distinct* queue-needed, SSD-resident,
not-in-DRAM blocks. At budget 32 both policies had enough per-scan
capacity (~11.5 available vs 32 allowed) to exhaust that pool, so both
converged on its size, 563. At budget 4 neither exhausts it, so what
surfaces depends on ranking — and **PCR's queue-position ordering finds
prefetchable blocks 8x more often than Bayesian's posterior ordering**
(228 vs 28). PCR nominates the earliest blocks of the soonest request,
which are shared document prefixes likely already cascaded to SSD;
Bayesian nominates high-hit-count blocks, which tend to still be in DRAM
and are filtered out before the residency check. First observed genuine
difference between the two prefetch policies.

**Corrected noise floor: ±0.004, not ±0.002.** LRU never prefetches, so
its spread across sweeps is pure run-to-run noise. At 32,600 evictions:

| sweep | LRU | PCR | Bayesian | PCR − LRU |
|---|---|---|---|---|
| bursty (no prefetch) | 0.3001 | 0.3206 | 0.3263 | +0.0205 |
| budget 32 | 0.3021 | 0.3185 | 0.3296 | +0.0164 |
| budget 4 | 0.2947 | 0.3098 | 0.3140 | +0.0151 |

LRU's own range is 0.0074, so the earlier ±0.002 estimate (from two
points) was too optimistic. Absolute cross-sweep improvements are
therefore NOT trustworthy — LRU moved −0.0054 between the last two
sweeps with no prefetch at all. **Only the within-sweep gap is
trustworthy**, since both arms share conditions: PCR's deficit to LRU
shrinks monotonically as prefetch improves (+0.0205 → +0.0164 →
+0.0151) but never closes, and at 3–5x the noise floor it is a real
deficit rather than measurement slop.

**Do not sweep `_PREFETCH_RANK_LIMIT` to chase this.** It is the actual
selection lever (the policy nominates the top 128 of ~1,400 candidates,
so it decides what is even checked), and tuning it would likely help
PCR — which is the problem. Tuning our own harness until a baseline we
built looks better is putting a thumb on the scale. "LRU beats PCR's
look-ahead eviction on this workload" is a legitimate finding with a
clean mechanism: only 9% of queue-needed blocks are SSD-resident, so the
look-ahead has almost nothing to act on.

> **CORRECTION — these three open-loop sweeps are out of regime and are
> RETIRED as policy evidence (2026-08-10).** The bursty, prefetch and
> budget-4 sweeps above all ran open-loop at 0.10 req/s mean, against a
> measured saturation ceiling of ~0.15-0.17 req/s on one 3090. PCR's own
> experiments run Poisson at **0.5-1.0 req/s on two-GPU platforms**
> (~0.25-0.5 per GPU — above our ceiling outright), and the paper states
> the gain comes from requests "experiencing long queuing compared to
> computing". Bursts of 16 against `--max-num-seqs 4` produce a spiky
> queue, not sustained backlog: `q_busy` was 0.078-0.187 here, i.e. the
> queue was EMPTY 81-92% of the time, and `observe_queue` fires from
> `evict()` which is uncorrelated with the queue being non-empty.
>
> So these tables measure a queue-aware policy with almost no queue to
> read. Their "LRU WINS" headings are kept for the record but must not be
> cited. The regime problem is fixed later by the **CLOSED-LOOP REGIME**
> section (`q_busy` 0.878-0.947, `q_mean` 2.26, modal `Waiting: 4`), and
> under that regime the ordering reverses: PCR beats LRU by 211ms
> (t=3.45, survives Bonferroni) on `short200`. Every policy claim in this
> document should be sourced from the closed-loop sweeps onward.
>
> The 9%-SSD-resident mechanism above does survive — it is a property of
> the workload, not of the arrival process — but it explains why
> *prefetch* had little to act on, not why LRU "won".

#### THE METRIC PROBLEM — flag before Phase 2

**TTFT cannot see any of this, in any config run so far.** 8.8–9.1s in
every bursty sweep (spread is queue noise); 1.044–1.073s at 8GB
non-bursty (0.003s spread). `regret_rate` is a proxy invented for this
project to get any signal at all — neither baseline paper reports it.

This is structural, not a tuning failure: PCR's look-ahead requires a
non-empty scheduler queue, and a queue makes TTFT queue-dominated. The
two requirements fight each other.

**Why this is a Phase 2 blocker.** The RL agent's reward is meant to be
TTFT. If no runnable config lets TTFT distinguish policies, the reward
signal is noise and training produces nothing regardless of agent
quality. Resolve before building `vLLMCacheEnv`.

The bounding measurement is the native-vLLM (no tiering) baseline that
Phase 1a requires and that has never been run. External hit rate is
14.5% and total KV load is ~4GB over 861s, so if tiered TTFT ≈ native
TTFT then NO policy over tiering can win on TTFT on this workload, and
the RL work needs a different workload (higher reuse, or a working set
much larger relative to the 123k-token GPU cache) before it is worth
training. If tiering does beat native, that margin is the headroom the
RL agent competes for.

NOTE: the existing "stock vLLM" control (`STOCK_vllm_lru`, 1.044s) is
stock *tiering* — vLLM's own `TieringOffloadingSpec` plus its built-in
LRU. That is the CCache/SCCache-equivalent reference point, NOT the
GPU-only baseline PCR's speedup is measured against.

#### NATIVE BASELINE — tiering VALIDATED, Phase 1a exit criterion NOT MET

Native vLLM with `--kv-transfer-config` omitted entirely: no connector,
no DRAM tier, no SSD tier, none of our hooks. Verified by `kv_transfer`
lines = 0 in both engine logs. 100/100 OK both configs.

**Config A — non-bursty, 8GB tier**

| | TTFT mean | p50 | E2EL | vs native (mean / p50) |
|---|---|---|---|---|
| native vLLM (NO tiering) | 1.214 | 1.530 | 1.573 | — baseline — |
| stock vLLM tiering | **1.044** | **0.891** | 1.409 | **1.16x / 1.72x** |
| ours: Standard LRU | 1.070 | 1.010 | 1.435 | 1.13x / 1.51x |
| ours: PCR | 1.071 | 1.009 | 1.436 | 1.13x / 1.52x |
| ours: Bayesian | 1.073 | 0.903 | 1.438 | 1.13x / 1.69x |

**Config B — bursty, `max-num-seqs 4`, 2GB tier**

| | TTFT mean | p50 | E2EL | vs native |
|---|---|---|---|---|
| native vLLM (NO tiering) | 10.221 | 9.993 | 12.953 | — baseline — |
| ours: Standard LRU | 9.109 | 9.139 | 11.439 | 1.12x / 1.09x |
| ours: PCR | 8.909 | 8.184 | 11.133 | 1.15x / 1.22x |
| ours: Bayesian | 8.835 | 8.259 | 11.084 | 1.16x / 1.21x |

**Tiering works.** First first-order effect measured in this project:
1.13–1.16x on mean TTFT and **1.72x at the median** in Config A. The
median is the honest cache number; the mean is dragged by requests that
miss regardless. (Native's mean 1.214 sits BELOW its own p50 1.530 — the
distribution is bimodal, fully-GPU-cached requests pulling the mean
down.) Config B also shows PCR and Bayesian beating LRU on TTFT
(1.15x/1.16x vs 1.12x) — the only place any policy has beaten LRU, and
the reverse of the `regret_rate` ordering. Do not lean on it without
repeats: `q_busy` differed across those arms.

**VERDICT: Phase 1a exit criterion NOT MET.** Our PCR reaches 1.13x over
native where the paper reports 2.13–2.47x. Per the criterion as written,
that ~2x shortfall is a flag for an unfaithful reimplementation.

**THE HEADROOM PROBLEM — the finding that most affects the RL plan.**
In Config A:

```
total tiering benefit (native -> stock)   0.170 s
spread across ALL THREE policies          0.003 s   (1.8% of the benefit)
our adapter overhead (stock -> our LRU)   0.026 s   (~9x the policy signal)
```

Nearly all of tiering's win comes from tiering *existing*, not from
*which policy* runs it. **The RL agent would compete for a ~0.003s slice
while carrying 0.026s of harness overhead — it cannot win on this
workload even with a perfect policy.** This is existential for Phase 2
and must be fixed before any training run.

**PROPOSED REVISION to the Phase 1a gate** (flagged, not silently
applied — the original criterion is above and unchanged until agreed).
The literal criterion is unachievable on this hardware for reasons
unrelated to policy quality:
- PCR technique 2 (layer-wise overlapping) is a transfer-scheduling
  optimisation, not a policy, and is not implemented.
- We run 0.10 req/s against PCR's 0.5–1.0; our saturation ceiling on one
  3090 is ~0.15–0.17.
- Our NVMe is faster than PCR's rig on both read and write, which
  compresses the penalty for bad eviction and therefore the gap between
  a clever policy and plain LRU.

Requiring the paper's absolute speedup means requiring their hardware
and request rate, which this server cannot provide. Proposed replacement
— faithfulness and fairness rather than absolute magnitude:
1. All three PCR techniques implemented, or each omission justified in
   writing (currently 2 of 3).
2. Each technique demonstrably ACTIVE, evidenced by counters, not
   assumed — `pf_issued > 0`, needed-set non-empty at eviction time.
   Both were silently inert until the prefetch work; this check is the
   direct lesson of bugs #5 and #6.
3. PCR beats native vLLM by a margin stable across repeat runs.
4. **PCR beats or matches plain LRU on the primary metric.** If our PCR
   loses to LRU, it is crippled and that IS worth blocking on. Currently
   contradictory: PCR loses to LRU on `regret_rate` but beats it on TTFT
   in Config B. Unresolved.

#### GPU KV CACHE SWEEP — the headroom lever works (2026-08-07)

Question: the GPU prefix cache absorbs the hot set before the tiers see
it (external hit rate 14.5%). Does shrinking it push traffic into the
tiers we manage? One policy (`standard_lru`), 8GB DRAM tier held
constant, non-bursty 0.10 req/s, so GPU cache size is the only variable.

```
GPU KV cache   tokens    GPU hit   External hit   TTFT mean   p50
~6.6GB (dflt)  123,008   ~18%      14.5%          1.070       1.010
3GB             56,160    5.8%     27.3%          1.077       1.011
1.5GB           28,080    2.9%     33.3%          1.083       1.010
native (none)  123,008   ~18%      --             1.214       1.530
```

Both runs 100/100 ok, `saturated: False` — no queueing collapse even at
1.5GB (the earlier 2GB collapse was at 0.5 req/s, not 0.10).

The two rates COMPOSE rather than compete. Verified against the source
rather than assumed — `scheduler.py:782`:
`connector_prefix_cache_queries = request.num_tokens -
num_new_local_computed_tokens`, i.e. the external denominator is exactly
the tokens the GPU cache missed. So tier-served share of all prompt
tokens = 18% GPU + (82% x 14.5%) = **11.9%** at default, versus 2.9% +
(97.1% x 33.3%) = **32.3%** at 1.5GB. 2.7x more traffic through the
tiers, and total coverage rose (29.9% -> 35.2%) because the 8GB DRAM
tier holds 9,362 blocks against 1.5GB GPU's 1,755. Cost: 13ms of TTFT.

**Eviction is invariant to GPU cache size.** The engine counters are
byte-identical across the two runs:

```
kv3g:   evict_calls=3754 evicted=20195 regret=3585 regret_rate=0.178 inserts=29557
kv1.5g: evict_calls=3754 evicted=20195 regret=3585 regret_rate=0.178 inserts=29557
```

Blocks are offloaded on completion, so the offload stream is
workload-determined. Shrinking the GPU cache does not change WHAT the
policy decides; it changes WHAT EACH DECISION IS WORTH.

#### ROOT CAUSE OF EVERY NULL RESULT — the SSD tier is unbounded

`FileSystemTierManager` has no capacity, no eviction, no policy — grep
`capacity|max_bytes|evict` in
`vllm/v1/kv_offload/tiering/fs/manager.py` returns nothing. It is a
write-through store that grows without limit. After ONE run (the script
wipes `data/ssd_tier` at startup):

```
23G  data/ssd_tier   26,183 .bin files   917,504 bytes each
```

917,504 B is exactly one 16-token block for Qwen2.5-7B
(28 layers x 4 KV heads x 128 dim x 2 x 2B x 16 tokens). 26,183 files
against a 26,203-block unique working set = the SSD holds **99.9% of
everything the workload ever touches**.

Therefore **a DRAM eviction never causes a recompute** — it demotes a
hit from DRAM speed to SSD speed. Every policy comparison in this
project has been contesting hit LATENCY, not hit RATE.

This single fact explains the entire chain of null results:
- All three policies within 0.003s of each other.
- External hit rate barely moving when DRAM went 8GB -> 2GB (that metric
  asks "was this block ever offloaded", which is ~always yes).
- `regret_rate` discriminating cleanly (0.295 / 0.313 / 0.318) while
  TTFT does not — regret correctly measures DRAM placement; DRAM
  placement is simply not worth much TTFT here.
- The byte-identical counters above.

It also invalidates a number quoted earlier in this document: the
~7ms-per-point-of-external-hit-rate slope is real, but it prices
hit-vs-recompute, and **the policy does not control that** — it controls
DRAM-vs-SSD. Do not use that slope to justify policy work.

#### THE BELADY BOUND — how much is available to ANY policy

`sim_tier_bound.py`. Replays the real 100-request trace (42,208
block-touches, 26,183 unique, 38.0% reuse) through a GPU LRU stage then
a bounded tier, comparing LRU against clairvoyant Belady/MIN. Models
cache MEMBERSHIP only — deliberately NOT the DRAM/SSD split, which is
already known to be worth 0.003s. `belady_misses` was validated against
an exhaustive brute-force optimal on 400 random traces: exact match.

Recompute cost 1.79 ms/block, derived from measurement rather than a
datasheet: native (82% of tokens recomputed, 1.214s) vs tiered-1.5GB
(64.8%, 1.083s) = 1,170 fewer recomputed tokens buying 131ms =
0.112 ms/token x 16.

```
 tier cap     GB |  LRU recomp    Belady     gap |  LRU cov  OPT cov | ms/req
     1170    1.0 |       39677     32681    6996 |    6.0%    22.6% |  125.4
     2340    2.1 |       38202     29305    8897 |    9.5%    30.6% |  159.4
     4681    4.2 |       35250     26183    9067 |   16.5%    38.0% |  162.5
     9362    8.4 |       29979     26183    3796 |   29.0%    38.0% |   68.0
    18724   16.8 |       26183     26183       0 |   38.0%    38.0% |    0.0
   100000   89.6 |       26183     26183       0 |   38.0%    38.0% |    0.0
```

**Peak headroom 162 ms/request at ~4GB of total tier capacity** — 6x the
26ms adapter overhead, 40x the +/-4ms noise floor. The bottom rows
independently confirm the diagnosis above: at >=16.8GB capacity LRU and
Belady produce identical miss counts, gap exactly zero. Today's tier is
effectively infinite, so **no policy can differ from any other**. The
null results measured capacity, not policy quality.

What matters is the RATIO, not absolute size: the gap peaks near
tier = 10-20% of working set and collapses past ~50%.

Strongest framing for the paper: **Belady reaches optimal coverage
(38%) with 4.2GB; LRU needs 16.8GB for the same point — a 4x
storage-efficiency gap** for a learned policy to attack.

Model cross-checks against hardware: predicted 38.0% coverage with an
infinite tier vs 35.2% measured at 1.5GB GPU cache.

Limits to carry forward: Belady is clairvoyant, so 162ms is a ceiling,
not a forecast; the ms column scales linearly with the 1.79ms/block
slope, itself from a single measurement pair; the GPU stage is LRU over
block hashes where vLLM uses weaker prefix-tree eviction (sim 6.0% vs
measured 2.9% GPU hits); 100 requests, so the PEAK LOCATION (~4GB) is
trace-dependent even though the existence of a large gap is not.

#### REVISED PLAN — what Phase 1a should actually gate on

The literal Phase 1a criterion ("PCR beats LRU on TTFT") failed for a
structural reason unrelated to policy quality, now identified. Retrying
it as written is pointless. Replacement gate:

> With BOTH tiers bounded, a clairvoyant Belady policy beats LRU on
> measured TTFT by >5x the noise floor (+/-0.004s).

**CORRECTION (2026-08-08): that noise floor is wrong.** +/-0.004s was
measured on `regret_rate` (values ~0.30), not on TTFT, and was carried
into TTFT sentences several times in this document. The correct figure
depends on the analysis: unpaired, the TTFT SE at n=100 is ~0.043s
(so ~0.13s resolution); PAIRED by request index it is 0.004-0.015s
(so ~0.01-0.03s resolution). See "PAIRED ANALYSIS" below. The gate
should read: **beats LRU with |t| >= 2 on the paired per-request
difference**, which at the observed paired SE means a real effect of
roughly 30ms or more.

That tests what the original was proxying for — can this harness resolve
policy quality at all — and it hands the RL work a defensible upper
bound, which is the first thing a reviewer will ask for.

Next step: capacity + eviction in a `FileSystemTierManager` subclass
under our `RLKVTieringSpec`, targeting ~4GB total tier.

**KNOWN HAZARD, design for it up front.**
`AsyncLookupManager._lookup_state[key]` caches lookup results
PERMANENTLY. Deleting an SSD file behind a cached positive lookup leaves
a stale hit, and the engine will try to load a block that no longer
exists. Either invalidate on eviction or make loads fail soft. This is
the same class of bug as the speculative-`tier.lookup()` poisoning
(bug #5) and it cost a full sweep to find last time.

**TWO CORRECTIONS to the hazard as stated (both found while building
the bounded tier):**
1. `_lookup_state` is NOT permanent. `AsyncLookupManager.cleanup()`
   (`async_lookup.py:175`) clears an entry once no live request
   references it. It is cached for as long as some in-flight request
   might act on it — which is still long enough to be dangerous, so the
   pin is still required, but the lifetime is bounded.
2. "make loads fail soft" is **not an available option**.
   `offloading/worker.py:341` reads
   `# we currently do not support job failures` / `assert
   transfer_result.success`. A failed load takes down EngineCore.
   Eviction must therefore be strictly race-free, which is why
   `bounded_fs_tier` goes OVER capacity rather than unlink a pinned
   block (counted as `evict_short`).

**CONSTRAINT LIFTED (user, 2026-08-07):** the 65%-of-RAM DRAM cap no
longer applies. Note this cuts against the experiment rather than for it
— a bigger tier moves toward the dead zone. Where the freed RAM helps is
the opposite approach to reaching the 10-20% ratio: grow the WORKING SET
and keep a realistically large tier ("a 200GB working set managed by a
32GB tier" reads far better than "we shrank the cache to 4GB", which a
reviewer will read as rigging the setup). Cost is wall-clock, not
memory: ~1,000 requests ≈ 3.5 h per policy arm at 0.08 req/s. Recommended
sequencing: develop the bounded tier at the cheap 4GB/23.5GB scale, then
one expensive large-scale run for the headline number.
The shared-hardware etiquette preflight is NOT affected and stays.

#### BOUNDED-TIER SWEEP — the plumbing worked, the result was still a null

First run in the project where policy choice could affect hit RATE rather
than only hit LATENCY. `bounded_fs_tier.BoundedFileSystemTierManager`
(4GiB = 4,681 blocks) sitting under a 2GiB DRAM tier, 1.5GB GPU KV cache,
0.10 req/s, `short100`. Policies drive BOTH tiers' eviction.

| policy | TTFT mean | p50 | SSD evicted | regret_rate | ext hit |
|---|---|---|---|---|---|
| standard_lru | 1.391s | 1.548 | 29,551 | 0.331 | 10.8% |
| pcr_lookahead_lru | 1.397s | 1.550 | 29,423 | 0.330 | 10.7% |
| bayesian_reuse | 1.421s | 1.555 | 29,229 | 0.355 | 10.2% |

The tier behaved exactly as designed: `evict_short=0` (never blocked by
a pin), `store_failed=0`, `unlink_failed=0`, `resident_peak=4937` against
a 4,681 cap. But LRU still won.

Two diagnostics on that null:
* **The ranking window costs most of the headroom.**
  `windowed_belady_misses` (sim_tier_bound.py) shows that restricting
  victims to the coldest 256 of 4,681 residents — which is what both
  `_EVICT_WINDOW` and `bounded_fs_tier._enforce_capacity` do — leaves only
  28.8% of the full Belady gain reachable (46.9 ms/req instead of 162.5).
  That is a large tax but NOT an explanation for a null: 46.9ms is well
  above the paired resolution.
* **Measured LRU coverage (10.8%) undershoots the simulation's prediction
  (16.5% at this capacity).** The sim models one flat cache; the real
  system is a two-tier inclusive hierarchy. This gap is the reason the
  oracle arm below is necessary — a simulation cannot settle it.

#### PAIRED ANALYSIS — the instrument was 4-68x better than we thought

Every arm replays the identical request file with the same seeded arrival
schedule, so request `index` identifies the same prompt in every run and
TTFTs can be **differenced per request** rather than pooled. Nearly all
variance in these runs is between requests (prompt length, how much of it
was already cached), not between policies, so differencing removes it.
`analyze_paired.py` is now the standard analysis.

```
                          diff       paired SE    t        vs unpaired
BOUNDED TIER
  lru - pcr             -0.0058s      0.0036    -1.63  ns      16.9x
  lru - bayes           -0.0297s      0.0143    -2.07  SIGNIF   4.0x
LOADED (burst=16, seqs=4)
  lru - pcr             +0.2005s      0.5524    +0.36  ns       1.4x
  lru - bayes           +0.2744s      0.5037    +0.54  ns       1.5x
UNLOADED, unbounded SSD (the original null)
  lru - pcr             -0.0006s      0.0010    -0.61  ns      68.0x
SANITY (an effect we know is real)
  native - tiered       +0.1435s      0.0306    +4.69  SIGNIF   2.2x
```

Consequences, in order of importance:

1. **Measurement was never the blocker.** Paired SE is 4-15ms, so this
   harness resolves ~10-30ms effects at n=100. The simulated headroom
   (46.9ms windowed) is comfortably detectable. The 26ms adapter overhead
   is common-mode across arms and cancels in the difference.
2. **Almost no TTFT comparison in this project has been significant**,
   including several reported as results. Re-read every earlier number
   in this document with that in mind.
3. **PCR ≡ LRU at low load, exactly as the structure predicts** — 0.6ms
   apart, t=-0.61. Its look-ahead reads an empty queue (`Waiting: 0`), so
   it degenerates to LRU by construction. It is not "worse"; it is the
   same policy.
4. **Bayesian is genuinely worse** with the bounded tier (-29.7ms,
   t=-2.07). The Beta posteriors are not extracting signal this workload
   contains.
5. **The loaded regime is statistically useless and should be retired.**
   PCR and Bayesian do look better there (+0.20s, +0.27s — the regime
   they are designed for), but t=0.36/0.54. Worse, even *tiering vs no
   tiering* (+1.11s, known real) fails to reach significance there.
   Queueing position is not reproducible across runs, so pairing does not
   rescue it (gain only 1.4x). Detecting 0.20s would need ~3,000
   requests/arm ≈ 7 h per arm. If load numbers are wanted for the paper,
   the fix is a closed-loop fixed-concurrency generator, not more samples.

#### THE ORACLE ARM — the decisive Phase 1a experiment

Two readings of the bounded-tier null demand opposite responses, and no
simulation can separate them:

* (a) the headroom is real, our policies are weak → build the RL agent;
* (b) the headroom is unreachable in a two-tier inclusive hierarchy with
  pinning, batching and a bounded ranking window → no policy pays, and
  the workload or the plumbing has to change.

`belady_oracle.py` settles it by playing perfectly *inside the real
engine*. Two passes over one workload: pass 1 runs `standard_lru` with
`RLKV_TRACE_OUT` set, hooking `Scheduler.add_request` to record every
request's prefix-ordered block hashes in arrival order (and doubling as
the comparison arm, so the future describes exactly the run it is
compared against); pass 2 runs `belady_oracle` with `RLKV_TRACE_IN`,
evicting the block whose next access is furthest away.

Design notes worth keeping:
* Cross-run block-hash stability depends entirely on `PYTHONHASHSEED`
  (already set in `serve_env.sh`). Without it vLLM seeds `NONE_HASH` from
  `os.urandom(32)` (`kv_cache_utils.py:112`) and the two passes land in
  disjoint key spaces. **This failure is silent** — the oracle would just
  miss every lookup and behave as LRU, i.e. produce another inexplicable
  null. Hence `coverage` in `RLKV-ORACLE` and the hard
  `check_trace_alignment()` gate. Read coverage before reading TTFT.
* Future knowledge is held as a per-key deque of remaining positions,
  consumed on arrival — NOT a global trace cursor, which would desync
  entirely the moment arrival order shifted between passes.
* `test_belady_oracle.py::test_matches_validated_simulator` drives the
  real `rank_eviction` through a cache simulation and requires the same
  miss count as `sim_tier_bound.belady_misses`, which was itself checked
  against exhaustive brute-force optimal. The live policy is chained to a
  known-correct reference rather than to an argument.

**Not a proven ceiling.** Belady is optimal for a single cache under
demand paging; this is a two-tier inclusive hierarchy, so no optimality
proof carries over. It is a strong policy with perfect information — and
it is bounded by the same 256-block ranking window as every other policy,
which is the point: it isolates policy quality from plumbing.

**How to read the outcome.**
* Oracle beats LRU by roughly the simulated ~47ms → (a). The RL target is
  validated with a measured ceiling, and Phase 2 starts against LRU.
* Oracle ties LRU → (b). Something structural absorbs the headroom;
  no policy work pays until it is found. Next suspects in order: the
  256-block window, the inclusive DRAM→SSD cascade, and GPU-prefix-cache
  absorption.
* Oracle LOSES to LRU → the wiring is wrong, not the theory. A
  clairvoyant policy cannot be worse than LRU unless it is not actually
  driving the decisions it appears to.

**VALIDATION PROBE (32 requests, 2026-08-08).** Ran before committing the
full hour, and it settled the two things it needed to.

*Determinism holds.* `consumed=12239 underrun=0` — every block of every
arriving request was found in the recorded trace. Had `PYTHONHASHSEED`
not made hashes reproduce, `underrun` would have equalled `consumed`.

*First signal, right magnitude:*
```
              arm       mean     p50     SE    n
probe_standard_lru      1.409   1.541  0.0516  32
probe_belady_oracle     1.368   1.548  0.0579  32
paired: diff=+0.0411s  SE=0.0282  t=+1.46  ns (oracle faster)
```
41.1ms against the windowed-Belady prediction of 46.9ms. Not significant
at n=32, but n=100 shrinks SE by sqrt(100/32)=1.77x, so the same effect
lands near t=2.6. Reading (a) — the headroom is real and reachable.

**A METRIC BUG, caught only because the probe was cheap.** The first
alignment check computed "fraction of ranked blocks with a known next
use" and screamed `ORACLE BLIND: only 13.3%` on a perfectly healthy run.
It conflated two different things:
* a key ABSENT from the trace — the real key-space mismatch;
* a key PRESENT but with its future spent — which is not missing
  information, it is the most useful answer Belady can get (evict this
  first), and at 15-38% reuse it is the MAJORITY of lookups.

So a healthy oracle necessarily reports mostly-exhausted lookups, and the
metric would have fired on every valid run forever. Replaced by
`recognition` (must be ~100%; every resident block arrived via a request
whose blocks came from this very trace, so there is no legitimate reason
to miss) and `underrun_rate` (must be ~0%, measured on the consume path).
`informed` still reports the has-a-future fraction, explicitly labelled
as tracking the workload's reuse rate rather than correctness.
`test_low_reuse_is_not_mistaken_for_blindness` pins it.

Worth noting the shape of this mistake, because it is the same one this
project keeps making in a different costume: a diagnostic whose failing
value is indistinguishable from correct behaviour. Bug #5, the
`regret_rate`-vs-TTFT noise floor mixup, and this are all the same error.

#### ORACLE RESULT (100 requests, 2026-08-08) — READING (a). HEADROOM IS REAL.

Trace health first, because nothing below counts without it:
`recognition=1.000, underrun_rate=0.000, unknown=0` over 40,941 consumed
blocks and 885,424 ranking lookups. The two passes share a key space
exactly; the oracle was genuinely clairvoyant.

```
                arm     mean      p50      sd      SE     n
oracle_belady_oracle    1.283    1.548   0.442  0.0442   100
 oracle_standard_lru    1.392    1.548   0.427  0.0427   100

paired:  diff = 0.1089s   SE = 0.0256   t = +4.25   SIGNIFICANT
```

**A perfect policy is worth 108.9 ms/request over LRU on this workload,
measured in the live engine.** That is the number Phase 2 was missing.

The whole causal chain is visible in the counters, not just the endpoint:

| | LRU | Belady oracle |
|---|---|---|
| external prefix hit rate | 10.8% | **18.1%** |
| DRAM `regret_rate` | 0.331 | **0.242** |
| DRAM blocks evicted | 35,302 | 30,610 |
| SSD stores | 34,828 | 31,083 |
| SSD evictions | 30,057 | 26,219 |
| SSD loads | 2,814 | 1,867 |
| TTFT mean | 1.392s | **1.283s** |

Better eviction choices → 68% more external hits → fewer misses to store
and re-evict → 27% fewer eviction mistakes → 109ms of TTFT. Note SSD
*loads* FELL while hit rate ROSE: the oracle keeps the right blocks in
DRAM too, so more hits are served from the fast tier.

**Reproducibility, measured for the first time.** Two independent LRU
runs 20 minutes apart:
`oracle_standard_lru - bounded_standard_lru = +0.0013s, SE=0.0011,
t=1.18, ns`. Agreement to 1.3ms. This validates the harness AND shows the
arrival-recording hook costs nothing measurable.

**Every prior policy captured ~none of it.** Against the oracle:
PCR -0.1135s (t=-4.57), Bayesian -0.1373s (t=-5.07), LRU -0.1089s
(t=-4.25). The spread among LRU/PCR/Bayesian (6-30ms) is a rounding error
against the 109ms that was actually on the table.

**The measured gain exceeds the windowed-Belady prediction (46.9ms) and
reaches 67% of the full-window one (162.5ms).** Not a contradiction: the
sim models ONE flat cache with one 256-block window per eviction, while
the live system gives the policy far more decision points — DRAM eviction
(2,148 calls), SSD eviction (`max(over*4, 256)`, so often wider than
256), and prefetch ranking (288 issued). Treat `windowed_belady_misses`
as a loose lower bound on reachable headroom, not a ceiling.

**PLANNING INPUT FOR PHASE 2 — n=100 is not enough for the RL arm.**
Paired SE on this comparison is 0.0256s, so |t|>=2 needs ~51ms. If the RL
agent captures half the oracle's edge (54ms) that is t≈2.1, right on the
line; a third (36ms) is t≈1.4 and would read as a null. Budget **200-300
requests per arm** for RL-vs-LRU (the `short200` workload already exists),
or expect to be unable to distinguish a genuinely good agent from nothing.

#### SIGNAL ANALYSIS — PCR WAS NEVER TESTED, AND LRU'S WINDOW IS NOISE

`analyze_policy_signal.py` scores each baseline's FEATURE against ground
truth from the recorded trace, at 30,569 real eviction decisions, every
arm ranking the SAME coldest-256 window. Each feature is given its best
possible form: Bayesian's reuse probabilities are calibrated with full
hindsight, and PCR is handed a queue of depth K drawn from the real
future. This separates "the paper's idea does not work here" from "our
setup never let it work".

```
               arm  mean next-use  never-again  = oracle
            oracle         39,213        96.7%    100.0%
       pcr_queue16         38,003        85.9%     88.0%
  bayes_calibrated         37,094        83.2%     83.2%
   lfu_fewest_hits         37,095        83.2%     83.2%
        pcr_queue4         36,799        78.6%     79.6%
        pcr_queue1         36,154        73.8%     73.8%
               lru         35,948        70.3%     70.3%
            random         35,922        70.2%     70.2%
```

Four findings, each of which changes what to do next:

1. **RANDOM TIES LRU (70.2% vs 70.3%).** Inside the coldest-256 window,
   recency carries essentially NO information — picking the coldest block
   is no better than picking any of the 256. LRU's entire value is
   choosing the window, not ordering within it. Meanwhile a never-again
   victim exists in that window on 96.7% of decisions and LRU finds one
   70.3% of the time. **The whole 70.3% -> 96.7% gap sits inside the
   window the engine already hands the policy.** This is the cleanest
   possible motivation for a learned ranker, and it means the window
   width is NOT the binding constraint we assumed.

2. **PCR HAS NOT BEEN TESTED.** Its `rank_eviction` returns
   `unneeded + needed`; with an empty queue `_needed` is empty and it
   returns its input unchanged — *byte-identical* to StandardLRU, not
   merely similar. Our measurable runs had `q_busy=0.04, q_max=1`, i.e.
   depth <=1, where it scores 73.8% against LRU's 70.3%. At depth 4 it
   reaches 78.6% and at depth 16 it is the best non-oracle arm measured.
   The tie with LRU was a TAUTOLOGY, not a result. This also explains the
   loaded-regime runs, where PCR led by 200ms but the variance was too
   high to prove it.
   *Caveat:* at depth 16 the needed-set (~6,752 blocks) exceeds cache
   capacity, so PCR runs mostly through its "evict the latest-needed"
   fallback — which is approximately a horizon-limited Belady. Depth 4 is
   the honest reading of PCR-as-deployed.

3. **BAYESIAN'S FEATURE IS REAL BUT OUR ONLINE VERSION IS NOT GETTING
   IT.** Calibrated, it scores 83.2% — well above LRU. So the loss of
   29.7ms in the live run is an implementation or class-churn problem,
   not proof the idea fails. Prime suspect: `_class_of` keys on
   `(fastest_tier, bucket(hits))`, and `fastest_tier` changes as blocks
   move, fragmenting the statistics that the Beta posteriors need.

4. **P(REUSE) IS NON-MONOTONIC IN ACCESS COUNT** — 0.241 at 0 prior
   accesses, 0.600 at 1, 0.536 at 2-3, and 0.167 at 4-15. Blocks accessed
   4+ times are the LEAST likely to be touched again, less even than
   never-accessed ones. Any monotone frequency heuristic (LFU, and LRU's
   implicit assumption) is actively wrong on this workload's tail.
   Note also that `bayes_calibrated` and `lfu_fewest_hits` score
   identically (83.2%) because bucket-0 blocks dominate the cold window,
   so both reduce to "evict something never touched".

#### BAYESIAN DIAGNOSIS — three separable faults, all ours

`analyze_bayesian_gap.py` drives the REAL `BayesianReusePredictor` against a
REAL `TierTracker` over the recorded trace, ablating one suspect at a time.
Same 30,569 decisions, same 256-block window as the signal analysis.

```
                 arm  mean next-use  never-again
              oracle         39,213       96.7%
    bayes_calibrated         37,094       83.2%   <- the feature's ceiling
    bayes_real_1tier         36,440       73.7%
                 lru         35,948       70.3%
    bayes_real_2tier         35,565       66.6%   <- what we shipped
```

The 16.6-point drop from ceiling to shipped decomposes cleanly:

**(a) Online learning costs 9.5 points (83.2 -> 73.7), and INVERTS the
order.** Final posteriors against the hindsight truth:

| class | learned | truth | observations |
|---|---|---|---|
| bucket 0 | 0.130 | 0.241 | 30,780 |
| bucket 1 | 0.111 | 0.600 | 3,794 |
| bucket 2-3 | **0.002** | **0.536** | 422 |

Ascending-by-score is the eviction order, so the policy evicts bucket 2-3
FIRST — the blocks most likely to be reused. Root cause: the conjugate
updates estimate P(reuse *before this cache evicts it*), not P(reuse).
Under a cache far smaller than the working set those collapse toward zero,
and the collapse is fastest for rare classes (422 observations against
30,780), so the ranking ends up driven by sample size rather than by reuse.

**(b) `fastest_tier` in the class key costs another 7.1 points (73.7 ->
66.6) and is what puts Bayesian BELOW LRU.** Caching is inclusive, so the
same block reads DRAM when hot and SSD when cold, splitting one class in
two — and the split lands the wrong way round: DRAM/0 scores 0.038 against
SSD/0's 0.093, so the policy preferentially evicts blocks resident in the
FAST tier, i.e. exactly the recently-used ones. This is our invention, not
the paper's: the class key is documented in `baselines.py` as "our stand-in
for the paper's block-type/transition-type". Fixing it repairs our
adaptation rather than improving on the paper.

**(c) Ties silence the policy 4 decisions out of 5.** 79.5% of ranking
calls see exactly ONE distinct score across all 256 candidates, so the
stable sort returns LRU order untouched; 20.1% see two. This confirms the
`sim_bayesian_ties.py` hypothesis and explains why the live arm landed so
close to LRU rather than wildly away from it.

**A limit that no fix removes:** even perfectly calibrated the feature caps
at 83.2% against the oracle's 96.7%. Ranking by P(reuse) cannot express
TIME-to-reuse, and Belady needs the latter — a block certain to be reused
20,000 accesses from now should go before one with 30% odds at 100
accesses. That gap is a genuine argument for a learned, time-aware ranker
rather than a better probability estimate.

**Also found: `on_miss` is never called.** The adapter only wires `on_hit`
(line 231) and `on_evicted` (lines 168, 328). `BayesianReusePredictor.on_miss`
exists and is dead code, so the `(SSD, 0)` class never receives the negative
evidence its design assumes.

#### CLOSED-LOOP REGIME — a queue that is finally measurable

`bench_client --concurrency N` (N workers pulling from one shared cursor)
replaces open-loop bursts. Calibrated per the rule below: `standard_lru`
run TWICE at concurrency 8 against `--max-num-seqs 4`, everything else
identical to the bounded sweep.

```
                arm     mean      p50      sd      SE     n
c8s4_standard_lru_a    6.805    6.731   1.633  0.1633   100
c8s4_standard_lru_b    6.885    6.706   1.551  0.1551   100

paired: diff = -0.0794s   SE = 0.0590   t = -1.35   ns
```

| regime | q_mean | q_max | mean TTFT | paired SE | run time |
|---|---|---|---|---|---|
| unloaded open-loop | 0.04 | 1 | 1.39s | 0.0011s (rerun) | 1204s |
| bursty open-loop | — | — | 9.11s | ~0.55s | 861s |
| **closed-loop c8/s4** | **2.26** | **6** | 6.85s | **0.0590s** | **128s** |

Three things at once: the queue is real (`q_busy` 0.041 -> 0.878, modal
`Waiting: 4`), the noise floor is ~9x lower than the bursty regime, and
runs are 9.4x FASTER — so n=200-300 now costs minutes, not hours. The
t=-1.35 on two identical runs also confirms no systematic drift between
reps.

**Is it enough for PCR? Borderline at n=100, comfortable at n=200.**
At SE=0.059 significance needs a 0.118s effect. If the oracle's edge holds
at ~7.8% of TTFT (109ms of 1.392s unloaded) it is worth ~0.53s here, and
`analyze_policy_signal.py` puts PCR at q_mean=2.26 around 22% of the
oracle's range — i.e. ~0.12s, exactly on the line. n=200 halves the bar.

**Design consequence: put the ORACLE in the loaded sweep too.** It
measures the headroom in this regime directly, so PCR's capture fraction
is measured rather than assumed — and the record pass doubles as the LRU
arm, so it costs one extra run.

#### LOADED SWEEP n=200 — PCR BEATS LRU. THE ORIGINAL PHASE 1a GATE IS MET.

Closed-loop c8/s4, `short200`, 4GiB SSD / 2GiB DRAM / 1.5GB GPU KV. All
four arms held a real queue (`q_busy` 0.909-0.947, `q_mean` 2.23-2.33,
`q_max` 6-7), so for the first time PCR's look-ahead had something to read.

```
                arm     mean      p50      sd      SE     n
 l200_pcr_lookahead    7.345    7.452   1.270  0.0898   200
 l200_belady_oracle    7.537    7.551   1.657  0.1172   200
  l200_standard_lru    7.556    7.553   1.361  0.0963   200
 l200_bayesian_reuse   7.582    7.603   1.478  0.1045   200

paired:
  lru    - pcr     +0.2107s  SE=0.0611  t=+3.45  SIGNIF  <- PCR wins
  pcr    - bayes   -0.2366s  SE=0.0824  t=-2.87  SIGNIF
  oracle - pcr     +0.1919s  SE=0.0888  t=+2.16  SIGNIF  <- see below
  oracle - lru     -0.0188s  SE=0.0927  t=-0.20  ns
  lru    - bayes   -0.0259s  SE=0.0641  t=-0.40  ns
```

**PCR beats LRU by 211ms, t=3.45.** The first statistically significant
policy win in this project, and it needed exactly what the signal analysis
predicted: a queue PCR could read (q_mean 2.25 vs 0.04) in a regime with a
usable noise floor. External hit rate 8.5% -> 10.7%. The literal Phase 1a
criterion is met on its own terms; the replacement gate was never needed.

Bayesian is indistinguishable from LRU here (-26ms, t=-0.40) — consistent
with the diagnosis above, where ties leave it silent on 79.5% of decisions.

**ORACLE CLOCK BUG — found, fixed, re-run.** `FutureTrace.consume` was
called from the `add_request` hook, so a request's block positions were
spent the moment it ARRIVED. A deque entry IS the "needed right now"
signal, so popping it at arrival made that request's own blocks read as
"not needed until much later" for the whole time it queued and prefilled.
At concurrency 1 the window is negligible and the n=100 result was sound;
at concurrency 8 it is ~6s, and the oracle spent it evicting blocks the
in-flight requests were about to demand. Fixed by holding blocks in an
`_inflight` map and consuming on `Scheduler._free_request` (fires once per
request, both the normal path at scheduler.py:1815 and the abort path).
Old result archived as `INVALID_arrivalclock_l200_belady_oracle.json`.

Effect of the fix: oracle 7.537s -> **7.408s** (129ms), `informed` 0.659
-> 0.925, external hit rate 10.4% -> **13.6%**.

#### THE DISSOCIATION — cache quality is not TTFT under load

Corrected numbers, same 200 requests, all four arms:

| arm | TTFT | ext hit | regret_rate | pf_issued |
|---|---|---|---|---|
| pcr_lookahead_lru | **7.345s** | 10.7% | 0.348 | 2,296 |
| belady_oracle | 7.408s | **13.6%** | **0.310** | 1,330 |
| standard_lru | 7.556s | 8.5% | 0.360 | 0 |
| bayesian_reuse | 7.582s | 8.0% | 0.356 | 230 |

```
  lru    - pcr     +0.2107s  SE=0.0611  t=+3.45  SIGNIF
  pcr    - bayes   -0.2366s  SE=0.0824  t=-2.87  SIGNIF
  oracle - bayes   -0.1740s  SE=0.1021  t=-1.70  ns
  oracle - lru     -0.1481s  SE=0.0884  t=-1.68  ns
  oracle - pcr     +0.0626s  SE=0.0748  t=+0.84  ns
```

**The oracle wins decisively on every CACHE metric and still does not beat
PCR on TTFT.** It has the best hit rate (13.6% vs 10.7%) and the lowest
regret (0.310 vs 0.348), exactly as a clairvoyant miss-minimiser should.
Yet per point of hit rate it buys far less latency than PCR does:

* oracle: +5.1 points of hit rate over LRU -> 148ms
* PCR:    +2.2 points of hit rate over LRU -> 211ms

That is the signature of hits landing in different places. Belady maximises
hit COUNT across all requests; PCR protects and prefetches specifically for
QUEUED requests, i.e. the ones on the critical path. Under queueing, where
a hit lands looks to matter more than how many you get.

**Status: supported, not established.** oracle-vs-pcr is t=0.84 — the two
are statistically tied, and this regime at n=200 resolves ~150ms. Settling
it needs n≈1,160 per arm (~28 min each at 0.7 req/s), or a sharper
instrument that measures WHERE hits land rather than inferring it from
TTFT. Do not present the dissociation as proven.

#### >>> THE DISSOCIATION IS REFUTED (n=1200, 2026-08-08) <<<

Powered run on `loaded1200` (307,758 unique blocks, tier scaled to 27,000
to hold the 8.8% ratio). It resolves ~62ms, and it kills the hypothesis.

```
                arm     mean      sd      SE      n    ext hit  regret  pf_issued
s1200_belady_oracle    7.891   1.174  0.0339   1200     12.5%   0.333     5,948
s1200_pcr_lookahead    8.022   1.092  0.0315   1200     10.5%   0.353     4,838
s1200_standard_lru     8.034   1.103  0.0318   1200     10.3%   0.356         0

  oracle - pcr   -0.1313s  SE=0.0309  t=-4.25  SIGNIF
  oracle - lru   -0.1430s  SE=0.0339  t=-4.22  SIGNIF
  pcr    - lru   -0.0118s  SE=0.0249  t=-0.47  ns
```

> **CORRECTION (2026-08-10) — THIS TABLE IS DRIFT-CONTAMINATED, and the
> contamination runs in a known direction.** The A-B-A control measured
> **93.8ms of within-session drift** (`standard_lru` run twice, 63 minutes
> apart, same config: 7.881 → 7.975, t=+5.68). Drift penalises LATER arms, and
> these three ran in order:
>
> ```
> standard_lru  18:59        belady_oracle  19:30 (+31m)      pcr  20:00 (+61m)
> ```
>
> At the measured ~1.5 ms/min, Belady carried ~46ms of drift penalty and PCR
> ~92ms. Detrending on that basis:
>
> | | as recorded | drift-adjusted |
> |---|---|---|
> | Belady − LRU | −143ms (t=−4.22) | ~−189ms — **understated; strengthens** |
> | PCR − LRU | −11.8ms (ns) | ~−104ms — **may REVERSE** |
>
> **So "PCR ties LRU at n=1200" may be an artifact of PCR having run last.**
> That would change the TASK #19 story below and change which regime the
> project needs. Treat it as a hypothesis: it extrapolates one day's drift rate
> to another, and drift is not guaranteed constant. It needs its own A-B-A
> before anyone believes it in either direction.
>
> What survives unconditionally: **Belady beats LRU.** Drift worked against the
> oracle and it won anyway, so the 143ms is a floor on its true edge, not an
> estimate of it.

**Belady's better cache metrics DO convert to TTFT.** The oracle wins by
131ms over PCR and 143ms over LRU, both at |t|>4. The n=200 hint that
pointed the other way (PCR nominally ahead of the oracle) was t=0.84 —
underpowered noise, exactly as hedged. **Retract the dissociation, and
with it the claim that PCR's 211ms "exceeded the eviction-only Belady
bound and must come from prefetching":** here the oracle issues MORE
prefetches (5,948 vs 4,838) and still wins on eviction quality.

**The oracle's effect was always there; only the power changed.**
148ms at n=200 (t=-1.68, ns) and 143ms at n=1200 (t=-4.22, SIGNIF) — the
same effect size, on different workloads, finally resolved. It captures
83% of the 171.9 ms/req the simulator prices for this configuration.

#### PCR'S WIN IS WORKLOAD-DEPENDENT, and the mechanism is visible

PCR beat LRU by 211ms (t=3.45) on short200 and by 12ms (t=-0.47, ns) here.
That is not a contradiction — the hit rates say why:

| workload | corpus | PCR ext hit | LRU ext hit | PCR advantage | PCR vs LRU |
|---|---|---|---|---|---|
| short200 | 100 docs | 10.7% | 8.5% | **+2.2 pts** | -211ms, t=3.45 |
| loaded1200 | 600 docs | 10.5% | 10.3% | **+0.2 pts** | -12ms, ns |

PCR's *cache* advantage collapsed; its hits did not stop converting. Its
look-ahead only pays when the 2-3 requests in the queue window need
OVERLAPPING blocks that are also resident. With 600 documents at top_k=2
instead of 100, consecutive requests rarely share documents, so the
protected set almost never intersects the eviction candidates. The
repetition ratio moved only 0.145 -> 0.118, so this is about inter-request
locality inside the queue window, not overall reuse.

Both measurements stand; they are different workloads. Report PCR as
conditional on queue-window locality rather than as a general win. (The
short200 result survives Bonferroni over that sweep's 6 comparisons:
p=0.0007 x 6 = 0.004.)

#### TASK #19 RESOLVED — PCR is governed by REUSE DISTANCE IN REQUESTS

`analyze_policy_signal.py --requests ... --cap-fraction ...` across five
workloads, scoring every arm at the same decisions:

| workload | reqs | reuse<=8 req | median dist | LRU | PCR@8 | Bayes | oracle |
|---|---|---|---|---|---|---|---|
| short100 @9% | 100 | **34.2%** | 13 | 66.5% | **76.9%** | 80.5% | 96.3% |
| short100 @18% | 100 | 34.2% | 13 | 70.3% | **81.8%** | 83.2% | 96.7% |
| loc100 @9% | 1200 | 10.9% | 62 | 45.7% | 47.9% | 74.5% | 90.4% |
| loc300 @9% | 1200 | 4.6% | 117 | 57.1% | 59.2% | 79.6% | 94.3% |
| loaded1200 @9% | 1200 | 2.5% | 150 | 65.8% | 66.5% | 81.8% | 96.1% |
| loaded1200 @18% | 1200 | 2.5% | 150 | 71.5% | 72.2% | 84.0% | 97.1% |

**PCR's advantage is the fraction of block reuses that fall inside its
look-ahead horizon, and nothing else.** It can see 2-16 requests ahead;
where the median reuse distance is 13 requests it gains 10-11 points, and
where the median is 150 it gains 0.7.

Three hypotheses this KILLS, all of which were plausible and two of which
this document previously asserted:
* NOT corpus size. loc100 uses the same 100-doc corpus as short200 and
  PCR is weak on it.
* NOT the reuse ratio. loc100 has the HIGHEST reuse of all five (65.1%)
  and PCR is weak on it, because those reuses sit 62 requests apart.
* NOT the tier/working-set ratio. PCR is strong on short100 at BOTH 9%
  and 18%, and weak on loaded1200 at BOTH. (Raising the ratio helps every
  policy a little; it does not change who wins.)

The earlier claim in this document that "corpus size controls
queue-window locality independently of aggregate reuse" was directionally
right about there being a locality axis and wrong about the variable.
Corpus size only mattered because it co-varied with request count.

**THE OFFLINE PROXY IS VALIDATED AGAINST LIVE TTFT.** short200 was run
specifically because it is the one workload where PCR demonstrably beat
LRU in the engine, so it tests whether this cheap CPU analysis predicts
the expensive measurement. It does. Comparing at PCR queue depth 2, which
matches the engine's measured q_mean of 2.3:

| workload | reuse<=8 | PCR@2 offline | live TTFT | implied |
|---|---|---|---|---|
| short200 | 15.2% | +2.0 pts | -211ms (t=3.45) | 105 ms/pt |
| loaded1200 | 2.5% | +0.1 pts | -12ms (ns) | 120 ms/pt |

Agreement to ~15% on the conversion rate, with the ordering correct. So
`analyze_policy_signal.py` can screen policy/workload combinations in
minutes instead of 30-minute GPU arms -- use it before spending engine
time. Caveat: it models EVICTION only, so it understates any policy that
also prefetches; treat its numbers as a lower bound for PCR and the RL
agent alike.

short200's full curve also lands monotonically between the others
(LRU 64.6%, PCR@2 66.6%, PCR@4 68.2%, PCR@8 70.6%, bayes 79.7%,
oracle 94.7%), as the reuse-distance model requires.

**Consequences for how we report, and for RL:**
1. The PCR baseline must be reported against reuse distance, not against
   a single workload. Picking loaded1200 alone understates PCR; picking
   short100 alone overstates it.
2. Our standard serving config (loaded1200) is one where PCR is
   STRUCTURALLY unable to help. "RL beats PCR there" would be a hollow
   claim; the honest comparison spans the range.
3. Bayesian's calibrated feature is strong EVERYWHERE (74.5-84.0%,
   i.e. 53-64% of the LRU-to-oracle range) and is unaffected by reuse
   distance. It, not LRU, is the bar a learned policy has to clear.
4. Which signal carries information INVERTS across workloads: at 65%
   reuse P(reuse | access count) is monotone and steep (0.374 -> 0.899),
   at 38% it is non-monotonic and misleading in the tail (0.241, 0.600,
   0.536, 0.167). No fixed heuristic wins everywhere -- which is a far
   stronger motivation for a learned policy than "we can approximate
   Belady".

**What this means for Phase 2.** The RL target is Belady-like miss
minimisation — 143ms over LRU, reproducible, and the honest ceiling. Queue
awareness is a conditional bonus, not the main prize. At n=1200 the
instrument resolves ~62ms, so an agent capturing half of Belady's edge
(72ms) lands at t≈2.3: measurable, but n=1200 should be the standard
comparison size, not n=100.

**POWER ANALYSIS — why repeated runs cannot settle this, only more
DISTINCT requests can.** The obvious cheap route is to re-run the same 200
requests several times and pool. It does not work, and the two identical
LRU calibration runs let us prove that rather than guess.

Decompose the paired SE. Two runs of the SAME policy differ only by
run-to-run noise: SE=0.0590 at n=100, so 0.0417 at n=200. The
oracle-vs-PCR paired SE is 0.0748 at n=200. Therefore

    heterogeneity = sqrt(0.0748^2 - 0.0417^2) = 0.0621

i.e. genuine per-request variation in how much each policy helps, and it
DOMINATES the noise. Averaging reps shrinks only the noise term:

| design | SE at n_req=200 |
|---|---|
| 1 rep | 0.0748 |
| 6 reps of the same 200 | 0.0644 (14% better — useless) |
| 6x as many distinct requests | 0.0305 |

Heterogeneity falls as 1/sqrt(distinct requests), noise as
1/sqrt(reps x requests). Only the first term matters here, so the
experiment needs ~1,200 distinct requests to resolve a ~60ms difference.

**Workload sizing rule that falls out of this.** More requests must NOT
mean a smaller tier/working-set ratio, or the effect being measured
shrinks as the power rises. `sim_tier_bound.py` puts the headroom peak
near 10-20%; short200 ran at 9.2%. So `corpus_size` scales WITH
`n_requests` (preserving the workload's reuse and repetition character),
and the tier scales with the resulting working set to hold the ratio.
Scaling requests alone against a fixed corpus would raise repetition and
change the workload; scaling requests without scaling the tier would drop
the ratio toward the dead zone where LRU and Belady are identical.

**Why it matters for Phase 2:** if it holds, the RL agent is not chasing
Belady — a clairvoyant miss-minimiser is NOT the ceiling for TTFT under
load, and an agent optimising measured TTFT directly can exceed it. Note
PCR's 211ms already exceeds the simulator's 161ms eviction-only Belady
bound, which is only consistent with value coming from prefetching
(2,296 promotions) that `sim_tier_bound.py` does not model at all.

**METHODOLOGICAL RULE ADOPTED:** before spending an hour on a policy
sweep, CALIBRATE THE INSTRUMENT — run the same policy twice at the
candidate config and compute the paired SE. Two LRU runs 20 minutes apart
agreed to 1.3ms here, and the loaded regime's 0.55s SE would have been
caught before three sweeps were spent in it.

**LRU IS EXACTLY WINDOW-INVARIANT — a window sweep costs half what it
looks like.** Both eviction paths take the first `n` entries of the
ranked window, and `StandardLRU.rank_eviction` returns its candidates
unchanged; the window is already coldest-first (`_resident` is an
OrderedDict maintained by `touch`, `evictable_blocks` likewise, and the
`by_str` dict in `evict()` preserves insertion order). Widening the
window only appends WARMER blocks past position `n`, which are never
reached. So the same LRU arm is a valid comparison at every window size,
and `RLKV_EVICT_WINDOW` (added 2026-08-08, default 256, read by both
`rlkv_engine_ext` and `bounded_fs_tier`) can be swept by re-running the
oracle alone.

#### Phase 1 BUGS FOUND (all but one were silent)

1. **Hot-path ranking cost (the stall).** `evict()` converted every
   evictable key to hex and built several 9,362-element dicts/sets per
   call — ~40k allocations to choose ~5 victims, on the scheduler's hot
   path. Symptom: GPU 0% util, 44 requests stuck in `Deferred`, 0 tok/s.
   Diagnosed by the fact that ALL policies failed identically (32/100,
   193.6 MB loaded, 1.7% external hit rate) — including `standard_lru`
   whose ranking is a no-op reorder — while `policy=none` matched stock
   exactly. Cost was in the plumbing, not any policy. Fixed with a
   256-block bounded ranking window (`evictable_blocks` is already
   coldest-first, so ranking beyond it cannot change the outcome) plus a
   memoized key converter.
2. **Key-space mismatch (silent).** `OffloadKey = block_hash +
   group_idx.to_bytes(4)`, but `Request.block_hashes` are raw
   `BlockHash` with no suffix. Hashing the full OffloadKey made the two
   spaces disjoint, so PCR's look-ahead never matched a cached block and
   PCR silently behaved as plain LRU — no error, no warning, just a null
   result that would have been reported as a finding.
3. **Multi-group `KeyError` (latent engine crash).** Stripping the group
   suffix makes the mapping many-to-one; a `str -> key` dict dropped all
   but one, and the rebuilt order then held the same key n times —
   `evict()` deleted it once and raised on the repeat. Qwen2.5-7B has a
   single KV cache group so runs never triggered it; any multi-group
   model would crash the engine. Caught by a unit test, not by a run.
4. **`/dev/shm` leak (shared-machine impact).** vLLM allocates an 8.6GB
   `SharedOffloadRegion` per engine and only unlinks it on clean
   shutdown. Repeated `kill -9` teardowns leaked 17 regions, filling
   /dev/shm to 95GB/95GB, after which EVERY engine start failed with
   `OSError: [Errno 14] Bad address` — for any user on the box, since
   tmpfs is real RAM. Fixed: SIGTERM + grace period in
   `run_baseline.sh`, post-run sweep, and a `check_shm()` preflight in
   `hw_etiquette.py` that aborts below 10% free.
5. **Async-lookup cache poisoning (would have degraded the ENGINE).**
   The first prefetch implementation asked `tier.lookup()` whether a
   block was on SSD. That path runs through `AsyncLookupManager`, which
   caches its answer in `_lookup_state[key]` permanently and never
   re-queries. Prefetch asks about blocks *before* they have been
   computed and cascaded, so the honest answer is "absent" — and it then
   sticks forever. Worse, the cache is shared with the engine, and its
   cleanup is refcounted per request and only runs for requests
   registered via `on_new_request`, which a speculative prefetch never
   is: the poisoned entries leaked for the whole run, so the engine's own
   later lookups would return a stale miss and skip promotions they
   should have made. Symptom: 5,908 distinct keys asked, 0 hits, 70
   scans, 0 prefetches. Fixed by checking
   `os.path.exists(file_mapper.get_file_name(key))` — the exact predicate
   vLLM's own `FileSystemTierManager.batch_lookup` uses, with no shared
   state (and `store_block` writes to a temp file then atomically
   replaces, so the path never exists for a half-written block). A test
   whose fake tier RAISES on `lookup()` guards against reintroduction.
6. **Queue view refreshed from the wrong place (silent).**
   `observe_queue()` overwrites the policy's needed-set and was called
   from exactly one site: `evict()`. Eviction fires when DRAM needs
   space, which is uncorrelated with the queue being non-empty, so at
   `q_busy≈0.05–0.08` almost every call wrote `_needed = {}`. Prefetch
   then ranked 0 of 5,064 candidates, and PCR's *eviction* protection was
   equally blind (see the CORRECTION on the bursty sweep). Fixed with a
   shared, version-gated `_sync_policy_queue` used by both eviction and
   prefetch, so they cannot hold different ideas of what is queued. It
   stays version-gated because `observe_queue` is ~13k operations —
   calling it per eviction rather than per step is bug #1.
7. **Instrumentation that could not fail loudly (twice).** (a) The
   RLKV-STATS line was emitted from `evict()`, so its sample window
   depended on eviction cadence: a 32-request probe emitted once at
   scheduler step 135 and reported `q_busy=0.081` measured over the run's
   opening while the queue was still filling. Moved to a daemon timer.
   (b) A key-space diagnostic read a sample from the candidate dict
   *before* the empty-dict guard, so it raised `StopIteration` — which
   the prefetch hook's `except Exception` swallows, making a broken
   diagnostic look exactly like a working one. Both are the same lesson
   as the silent bugs above: a measurement that cannot fail loudly will
   eventually report a number that is quietly wrong.
- [x] RAG workload harness — `rag_workload.py` (builds the dataset) and
      `bench_client.py` (open-loop Poisson load + the six PCR metrics).
      Smoke-validated end to end: 6,121 mean input tokens (target 6,800)
      and 35.0% repetition ratio (target 40%) from a 40-doc corpus.

      **Three construction traps, each of which silently destroys KV
      reuse rather than failing loudly:**
      1. *Canonical document order.* Reuse is prefix-based, so if one
         query retrieves (doc7, doc3) and another (doc3, doc7), the
         token streams diverge at position 0 and share nothing. We sort
         retrieved doc ids. Verified: 21/21 same-key request pairs share
         the full document section as a common prefix, 0 failures.
      2. *Documents first, query last.* Query-first would make every
         prompt diverge immediately.
      3. *Count tokens with the serving model's tokenizer*, not MiniLM's
         and not whitespace — "6.8k tokens" is otherwise meaningless.

      **Two measurement traps in `bench_client.py`:**
      1. *TTFT requires `stream: true`.* A non-streaming request returns
         only when the whole completion is done — that measures E2EL and
         mislabels it TTFT. The TTFT clock stops on the first chunk
         carrying actual text (not SSE keep-alives or role-only chunks).
      2. *Load must be open-loop.* Poisson arrivals must fire on schedule
         regardless of whether earlier requests finished. A closed-loop
         client throttles itself to server speed, so the queue never
         builds and the P95/P99 tails PCR reports cannot appear. The
         client records `max_arrival_lag_s` and warns when it falls
         behind, since that silently lowers the offered load below the
         nominal rate and breaks comparability.

      **Deviation from PCR to report with any result:** PCR does not
      state its Wikipedia corpus size, and corpus size is the main lever
      on repetition ratio (smaller corpus → same docs retrieved more
      often → higher repetition). We therefore treat PCR's *reported
      ratios* (40% / 35%) as the target to match and tune corpus size to
      hit them; the measured ratio is recorded in each manifest.

      **Which "repetition ratio"? PCR's ds1 description is internally
      inconsistent under the obvious reading, and this needs resolving
      before any comparability claim.** Two candidate definitions:
      - *Repeat-request ratio*: fraction of requests whose doc-pair was
        seen before.
      - *KV-reuse ratio* (what we adopt as primary): fraction of prompt
        tokens servable from a previously-seen prefix. This is the
        quantity that actually predicts cache hit rate, so it's the
        meaningful one for a KV-cache paper.

      The inconsistency: ds1 is "1,000 inputs, full sampling + 1,000
      rounds of oversampling with replacement" — 1,000 base + 1,000
      duplicates. Every duplicate reuses *both* its documents, so
      token-level reuse has a hard floor of 1000/2000 = **50%**, before
      counting collisions among the base queries. PCR reports **40%**.
      No corpus-size choice can reach 40% while keeping 1,000 rounds of
      oversampling; the floor is structural.

      Options (decide before quoting a PCR-relative speedup):
      (a) Keep PCR's stated sampling and report our measured ratio,
          noting we run at a *higher* reuse rate than PCR — which
          flatters any cache-based method, ours included, so it must be
          disclosed.
      (b) Solve for the oversampling count that hits the stated ratio:
          `K = rN/(1-r)`; for r=0.40, N=1000 → **K=667**, not 1000.
      (c) Conclude PCR measures something else again (e.g. block-level
          hit rate in their own cache), and treat their 40%/35% as not
          directly reproducible — in which case comparability rests on
          the workload construction, not on matching the ratio.
      Recommendation: build both (a) and (b), and report TTFT against
      the (b) variant as the headline since it matches PCR's stated
      ratio, with (a) as a sensitivity check.

      **Built workloads (Qwen2.5-7B tokenizer, 2,000 requests each):**

      | Workload | Corpus | Mean tokens | KV reuse | Repeat-req |
      |---|---|---|---|---|
      | `pcr_ds1` | 500 docs | 6,762 | 69.5% | 55.5% |
      | `pcr_ds2` | 1,000 docs | 6,762 | 40.4% | 13.8% |

      Input length now matches PCR almost exactly (6,762 vs ~6,800).
      `pcr_ds1` came out at 69.5% against its 40% target exactly as the
      structural analysis above predicts (50% oversampling floor + a
      small 500-doc corpus adding collisions on top) — it is best
      treated as a deliberately HIGH-reuse workload, not as PCR ds1.
      `pcr_ds2` at 40.4% is, usefully, a close match for the ratio PCR
      reports for its *dataset 1* (40%).

      Empirical tuning lever, from these two points: reuse tracks the
      queries-per-document ratio. 2.0 queries/doc → ~40% reuse;
      2 queries/doc with oversampling → ~70%. To hit 35%, raise corpus
      size (lower queries/doc) from the ds2 configuration.

      The Wikipedia corpus is now cached on disk
      (`data/workload/_corpus_cache/minchars20000.jsonl`), since
      articles ≥20k chars are rare enough that collecting a few hundred
      means scanning tens of thousands of rows. Re-tuning the ratio no
      longer re-streams Wikipedia.

      Sizing note: `--min-doc-chars` must exceed
      `(target_input_tokens - 64) / top_k` tokens (~4 chars/token) or
      documents truncate short and mean input undershoots — this is what
      produced 6,121 vs 6,800 in the smoke run; default raised to 20k.
- [ ] Baseline TTFT/hit-rate measurements **on Qwen2.5-8B, not the 0.5B
      smoke-test model** (see Phase 0 caveat: at 0.5B the tiering
      tradeoff is inverted and numbers are meaningless).
- Build `tier_tracker.py`'s block-location map and unit-test it against
  mocked tier-transition events (fast iteration, no GPU needed for this
  part).
- Build `queue_inspector.py` hooking into the real `Scheduler.waiting`
  queue.
- Implement two baselines in `baselines.py`:
  1. PCR's look-ahead LRU + queue-based prefetching (primary baseline —
     see "Baseline Paper: PCR" above).
  2. A simplified Bayesian reuse predictor (Beta conjugate priors over
     block reuse) driving promote/demote decisions (secondary baseline
     — see "Second Baseline Paper" above).
  Keep Standard LRU as a third, weakest reference point.
- Run all baselines against a real RAG-style prompt workload on the
  server.
- **Exit criterion:** baseline TTFT and cache hit-rate numbers for all
  three baselines are measured on real hardware — these become the
  numbers the RL policy must beat.

### Phase 1a — PCR Reproduction Check (gate before Phase 2)
Goal: confirm the PCR reimplementation from Phase 1 is faithful before
using it as the bar the RL agent must clear.
- Reproduce PCR's workload construction as closely as possible (see
  "Reproducibility & Comparability with PCR" above): Wikipedia + SQuAD,
  MiniLM embeddings, top-2 retrieval, matching dataset size and
  repetition ratio.
- Run the PCR reimplementation and a native-vLLM-only baseline (no
  DRAM/SSD tiering) side by side on this workload.
- Compare the resulting speedup (PCR reimpl. vs. native vLLM) against
  the paper's reported range (2.13x–2.47x on Llama-8B/RTX 4090, or the
  36.4%/50.9%/3.9%/14.2% reduction vs. SCCache across the four tested
  models) — expect differences due to different hardware, but flag any
  qualitative or order-of-magnitude mismatch as a likely bug in the
  reimplementation.
- **Exit criterion:** PCR reimplementation's relative speedup over
  native vLLM is in a plausible range given hardware differences. Do
  not proceed to Phase 2 until this passes — an unfaithful PCR baseline
  invalidates any later RL-vs-PCR comparison.

> **RESOLVED (2026-08-10, later the same day) — 1a PASSES on part (a), and
> the CORRECTION below is itself corrected.** The reproduction was re-run with
> the tier sized to hold the whole working set (300GB, `pcr_ds1`, 2,000
> requests built to the paper's §6.1 spec):
>
> ```
> arm         TTFT     p50    E2EL    hit rate   regret
> native     8.206   8.234  12.597       —         —
> pcr_big    4.396   4.012   6.048     84.8%     0.650
> lru_big    4.352   3.926   6.199     84.8%     0.650
>
> PCR over native vLLM                       1.87x  (2.05x at p50)
> residual consistent with missing technique 2 (x1.177) -> 2.20x
> paper reports                              2.13-2.47x
> ```
>
> **State this carefully.** We MEASURED 1.87x, which is 12% BELOW the paper's
> 2.13x floor. The 2.20x imports *their* Table 1 ablation for layer-wise
> overlapping, measured on their hardware and model. So the defensible claim is
> **"we measured 1.87x, and the residual is consistent with the one component we
> did not implement"** — NOT "we reproduced 2.13-2.47x". A referee will accept
> the first and challenge the second. Closing that gap by measurement rather
> than argument is one of the two reasons task #37 still exists.
>
> **The cause of the original 1.13x failure is confirmed as CACHE SIZING, not
> fidelity.** Same code, same workload, tier 8.6% -> ~100% of the working set:
> 1.13x -> 1.87x. So the CORRECTION below was right that the criterion could
> not be met at 8.6%, and WRONG that it was unreachable by construction — it
> over-weighted the missing technique 2 (worth ~18%) against tier sizing
> (worth ~65%).
>
> **The control arm proves the mutual-exclusivity claim rather than arguing
> it.** `lru_big` is indistinguishable from `pcr_big`: 84.8% hit rate both,
> regret 0.650 both, evicted within 0.6%, TTFT 44ms apart with plain LRU
> nominally ahead. At ~100% cache ratio eviction never binds, so no policy can
> differ from any other — which is why reproducing the system claim and
> studying eviction policy CANNOT be done in one configuration.
>
> **Unplanned finding.** 84.8% external hit rate was reached with plain LRU and
> no prediction at all, purely by sizing the cache to the working set. The
> Bayesian paper (2604.26968) reports 70-84% hit rates as a headline result of
> its predictor. Those numbers look like a property of cache sizing rather than
> of prediction.
>
> Part (b) — faithfulness of the EVICTION COMPONENT — remains open and cannot
> be closed by reproduction, since PCR never ablates it. That rests on the
> Belady bound and TASK #19, as described below.

> **CORRECTION (2026-08-10) — this exit criterion is unreachable by
> construction, and was never achievable.** Matching PCR's 2.13-2.47x over
> native vLLM requires all three techniques. We implemented two.
> Layer-wise overlapping (technique 2, ablated at 17.74% in PCR's Table 1)
> is CUDA-stream pipelining of KV load against prefill compute and does
> not exist in this codebase. A reproduction check that omits the largest
> named contributor cannot pass, and its failure would carry no
> information about whether techniques 1 and 3 are faithful.
>
> **Replacement gate, and what it buys.** Faithfulness of the eviction arm
> is instead established against the **Belady bound**, which is stronger
> than a reproduction check because it is an upper bound no policy can
> exceed: on `loaded1200` the oracle beats LRU by 143ms (t=-4.22) and our
> look-ahead arm by 131ms (t=-4.25), and on `short200` the look-ahead arm
> beats LRU by 211ms (t=3.45). Both arms sit inside the bound, both move
> in the direction the mechanism predicts, and the offline proxy predicts
> the live measurement (see "THE OFFLINE PROXY IS VALIDATED AGAINST LIVE
> TTFT"). That is the evidence that the arm behaves like a look-ahead
> policy should.
>
> **What this costs the project.** We can no longer claim to beat *PCR*.
> The defensible claim is against (a) LRU, (b) our reimplementation of
> PCR's look-ahead eviction + queue prefetch, (c) our reimplementation of
> the Beta-prior predictor, all measured against (d) the clairvoyant
> Belady ceiling. Implementing layer-wise overlapping would restore the
> stronger claim; it is orthogonal to the policy question and would help
> every arm including ours, so it is a fairness fix, not a win.

### Phase 2 — RL Environment Setup
Goal: `vLLMCacheEnv` + feature extraction, built against live scheduler
state (not mocks), since real occupancy ratios and congestion signals
are available on this server.
- Define `vLLMCacheEnv` (Gym-style or custom) wrapping `tier_tracker.py`,
  `queue_inspector.py`, and `async_executor.py`.
- Feature extraction for the state space defined above.
- Dry-run the environment with a random policy to confirm step/reset
  semantics and reward computation are correct before training.

#### The capture gate — where "~43%" comes from (derived 2026-08-09)

`rl_agent.evaluate` reports `capture`, the fraction of the LRU→Belady miss gap
an agent closes, and both Stage 0 and Stage 1 were judged against "~43%". That
number had no recorded derivation and was driving every stop/go decision, so
here it is, from the live paired n=1200 settle sweep (`logs/settle_sweep.out`):

```
belady_oracle − standard_lru        diff=-0.1430s  SE=0.0339  t=-4.22  SIGNIF
belady_oracle − pcr_lookahead_lru   diff=-0.1313s  SE=0.0309  t=-4.25  SIGNIF
pcr_lookahead_lru − standard_lru    diff=-0.0118s  SE=0.0249  t=-0.47  ns
```

Belady's whole edge over LRU is 143.0ms (and 2.2pp of external hit rate: 12.5%
vs 10.3%). An agent capturing fraction `f` of it lands at `f × 143.0`ms, so
significance at |t| ≥ 2 needs `f ≥ 2·SE / 0.1430`:

| paired SE used            | required capture |
|---------------------------|------------------|
| 0.0249 (pcr−lru, observed)| **34.8%**        |
| 0.0339 (belady−lru)       | **47.4%**        |

> **SECOND CORRECTION (2026-08-10, later) — the CEILING is also wrong. It is
> 98.2ms, not 143ms, and the two corrections compound: the real gate at current
> compute cost is 71–104%, i.e. unreachable by any policy.** See "THE CEILING
> IS 98ms AND DRIFT IS NON-LINEAR" below. The 63–76% figure derived immediately
> after was computed against the old 143ms ceiling; it is superseded.

> **CORRECTION (2026-08-10) — this gate ignores the policy's own compute cost,
> and that cost is a first-order term. The real gate is 63–76%.**
>
> Measured live: the learned arm's ranking costs 195.7us against LRU's 0.6us.
> Over the ~30,579 rankings a 1,200-request run makes, that is **6.0s of
> scheduler-thread occupancy**, and at closed-loop concurrency 8 the conversion
> to per-request latency is `6.0s x 8 / 1200` = **40ms/request**. The A-B-A run
> confirms it end-to-end: detrended, the learned arm is 69.4ms SLOWER than LRU
> (t=+4.65) while its cache metrics are identical (hit 10.2% vs 10.3%, regret
> 0.355 vs 0.356) — it loses on compute, not on decisions.
>
> So the agent does not compete for 143ms; it competes for what is left after
> paying for itself:
>
> ```
> net win = 143ms x capture - 40ms
> significance needs 50-68ms   =>   capture must be 63-76%
> ```
>
> Best capture measured to date is 12% on this workload and 27% LOO mean.
>
> **RUN IT BACKWARDS — this is the actionable part.** Cutting ranking cost from
> 196us to 20us drops the tax to 4ms and returns the gate to ~38-50%. That
> recovers ~36ms, a quarter of Belady's entire edge, for pure engineering with
> no ML. **At the current margin, making the policy cheap is worth more than
> making it smarter**, and most of the 196us is likely the per-candidate
> `tracker.get` loop rather than the 8-32-1 matmul (~17us). Any joint
> promote/demote policy will be MORE expensive per decision, so it must clear a
> proportionally larger bound just to break even.

So the gate is a RANGE, 35–47%, and ~43% is a defensible midpoint rather than a
constant. Which end applies depends on how correlated the agent's per-request
TTFT is with LRU's — a policy that mostly agrees with LRU pairs more tightly
and needs less capture to clear significance.

**The other thing this sweep says: PCR does not beat LRU at n=1200** (11.8ms,
t=-0.47, ns). In the loaded regime the published baseline is statistically
indistinguishable from plain LRU, so "beat PCR" and "beat LRU" are the same
bar. PCR's real effect (211ms, t=3.45) is on `short200` — its own operating
regime, which issue #19 established is governed by reuse distance in requests.
No Bayesian arm was run at n=1200; it exists only at n=200.

#### THE LIVE FEATURE GAP — closed (2026-08-10, task #36)

Every capture number this project has quoted came from simulation. No learned
policy had ever run in the engine, and the reason was a wiring gap: three of
the eight features had no live source at all. `on_ssd_store` called
`TierTracker.on_store` with no provenance and `touch` called `lookup` with no
`req_id`, so `block_pos`, `req_len_rel`, `interval_rel` and the
distinct-request count would have been CONSTANTS in the engine while varying
in training — the exact defect `TestTrainServeGaps` exists to catch, walked
into by the features added to fix the previous one.

**The obvious fix was wrong.** `block_idx`/`req_blocks` look like
`enumerate(job_metadata.keys)` and `len(...)` — the store batch is ordered and
per-request. But vLLM's default is `OffloadPolicy.BLOCK_LEVEL`, "offload only
newly-computed blocks as they arrive; prefix-hit blocks are skipped"
(`vllm/v1/kv_offload/base.py`), and `TieringOffloadingManager.prepare_store`
returns `keys_to_store`, a SUBSET of what it was given. On a cache-warm
request the store batch is the prompt's TAIL: a request whose first 400 of 420
blocks were prefix hits stores 20 keys, and enumerate/len rescales those onto
[0,1], reporting blocks 95–100% of the way through a prompt as spanning the
whole of it. It inverts the feature exactly where it matters, only on warm
requests, so a cold smoke test would pass.

**Fix.** `queue_inspector.BlockProvenance` captures `Request.block_hashes` —
the full ordered prompt — at the scheduler hook, first-writer-wins to match
`on_store`'s first-store-only rule. It reads BOTH `waiting` and `running`:
capturing only `waiting` would make `block_pos` present or absent as a
function of QUEUE DEPTH, a feature that silently changes meaning with load.
`req_id` comes from `JobMetadata.req_context` (stores) and the `ReqContext`
argument (touch). Coverage is reported as `prov_cov` on the `RLKV-STATS` line
— the run-validity check for a learned policy the way `q_busy` is for PCR.

**The equivalence test then found the same bug on the TRAINING side.**
`rl_env` built provenance from `_seq`, the GPU-miss residue, justified by a
comment claiming it mirrored `list(job_metadata.keys)` — the same
rescaled-tail shortcut. Both sides are now prompt-relative. Measured impact
before changing it:

| workload | GPU hit rate | blocks where the two definitions differ |
|---|---|---|
| short100 | 6.0% | 5.3% |
| loc100 | 3.8% | 3.0% |
| loc300 | 1.3% | 1.3% |
| loaded1200 | 0.4% | 0.4% |

Mean \|Spearman\| vs next-use is **identical to three decimals in all eight
cells** under both definitions, because 1,755 GPU blocks is ~4 requests while
median reuse distance is 13–150 requests, so the GPU prefix cache almost never
hits. **Stage 1 therefore does not need re-running.** The correction would
matter with a larger GPU KV cache or shorter reuse distances, where the GPU
hit rate is what makes the definitions diverge — record it as a condition to
re-check, not a settled non-issue.

**Still not done:** no learned policy has yet run in the engine. This removes
the blocker; it does not clear it.

#### THE CEILING IS 98ms AND DRIFT IS NON-LINEAR (2026-08-10, task #39)

Five arms in one session — `LRU, Belady, LRU, PCR, LRU` — with three anchors so
that drift could be *tested* rather than assumed. It invalidated its own
detrending method, which is why five arms were run instead of three.

**1. Drift is a saturating curve, not a ramp.** The three anchors, identical
policy and config:

```
18:16   7.8624
19:17   7.9765     segment 1:  +114.2ms   t=+6.54
20:19   7.9467     segment 2:   -29.8ms   t=-1.61  ns
                   difference: -143.9ms   t=-4.28   NON-LINEAR
```

The machine slows sharply through the first hour, then plateaus. **A-B-A
detrending interpolates the baseline as `(A1+A3)/2`, which is only valid for
linear drift. It is not valid here.** Both detrended numbers below therefore
carry a directional caveat: a concave curve puts the true mid-segment baseline
ABOVE the linear midpoint, so a policy measured mid-segment is systematically
penalised.

**2. The mechanism is power capping, not thermal throttling.** Measured under
load at 83C: SM clocks 1740 of 2100 MHz, 349.4W against a 350W limit, `SW
Power Cap: Active`, `HW/SW Thermal Slowdown: Not Active`. Leakage current rises
with temperature, so a fixed power budget buys progressively fewer MHz until
the card reaches equilibrium. Now recorded per stats line via
`_gpu_telemetry()` — drift is OBSERVED rather than inferred.

**3. Detrended results.**

```
belady_oracle   -98.2ms   SE=0.0308   t=-3.19   SIGNIF
pcr_lookahead   +16.9ms   SE=0.0213   t=+0.80   ns
```

**The ceiling is 98.2ms, not the 143ms this document has quoted throughout.**
The old figure was measured against an anomalously slow anchor: 08-08's LRU
(8.034) is the slowest of six LRU runs, 105ms slower than the next-slowest
first-arm measurement. Belady's decisions were IDENTICAL on both days (12.5%
hit, 0.333 regret, to three decimals) — same decisions, worse anchor, 45ms of
phantom advantage.

**PCR's null is CONFIRMED, not reversed.** The earlier hypothesis that drift
had hidden a PCR win is refuted. It was predicted in advance from the
drift-free metrics — PCR captures only ~5-9% of Belady's cache-quality gap
(+0.1pp of +2.1pp hit rate; -0.002 of -0.023 regret), so a null was forecast at
-5 to -9ms and +16.9ms ns is consistent. **First time the cache-metric veto has
been used as a forward predictor rather than a retrospective check, and it
worked.** TASK #19's reuse-distance explanation stands.

**4. The gate, with both corrections compounded.**

```
                                  ceiling  tax    capture needed
current policy (196us -> 40ms)      98ms   40ms      71-104%   IMPOSSIBLE
cheap policy   ( 20us ->  4ms)      98ms    4ms       35-67%   hard
cheap + high-locality regime       ~200ms   4ms       17-33%   plausible
```

At the current ranking cost **no policy, not even a perfect one, can reach
significance on this workload.** Cutting hot-path cost is no longer the
highest-ROI item; it is a precondition. And no single fix suffices — cheap
policy alone still demands 35-67% against a measured 12-27%.

#### THE EQUILIBRIUM PROTOCOL — replaces detrending

Do not model drift; avoid it. Segment 2 above shows drift at equilibrium is
-29.8ms at t=-1.61, statistically indistinguishable from zero and bounded by
roughly +/-37ms, against 114.2ms in the rising phase — **a ~4x reduction in the
confound, and the difference between an experiment that can detect a 35-65ms
effect and one that cannot.**

1. Run one throwaway warm-up arm (~30 min); DISCARD it.
2. Run every policy arm in the flat region.
3. Keep the anchors, but now they must AGREE. Disagreement is a run-validity
   failure, not something to correct for.
4. Check `gpu_sm_mhz` on the stats line: an arm whose clocks are still falling
   was not measured at equilibrium.

Stronger variant, untested: lock clocks below the throttle point
(`nvidia-smi --lock-gpu-clocks`, ~1700MHz) so the mechanism never engages. No
warm-up arm and no drift from the first second, at some peak throughput and
probably elevated permissions. Worth testing before the next sweep.

**This also explains the project's erratic history.** Most sweeps started cold,
so the FIRST arm always got the fastest machine — and the first arm was usually
`standard_lru`. Every policy that ran later was measured against a control that
had an unearned advantage.

#### THE LEVER SURVEY IS COMPLETE (2026-08-12) — every identified lever measured

The semantic-features funnel (#44) was the last untested lever. Stage B's
kill-test passed (each column |rho| ~0.5, stronger on thin-history), but stage
C settled it: 12-feature imitation lands at capture +26.9% (sd 1.4) and priced
win -2.5ms versus the 8-feature +3.6ms — statistically indistinguishable,
pointing slightly negative. The kill-test's own caveat was the tell read
forward: doc identity predicts next-use, but the behaviorals already encode
it (incremental ridge R^2 +0.013 was the honest number). Stage D was not run:
the gate failed, and RLOO's known uplift (~+16ms) lands at the same plateau.

    optimizer      imitation -> RLOO, mechanically verified; plateau +19.5ms
    features       8 behaviorals -> plateau; +4 semantic -> no gain
    action space   chunk vs block: contiguity ~31ms of 268; chunk-PCR == block-PCR
    environment    v2 validated; exit test sign-correct, b_chunk within 4.8ms
    compute        196 -> 85.7us; live tax ~36ms, priced
    regime         hiloc1200 = the largest available ceiling (268ms)
    promotion      ceiling 20.7ms, costs more than it earns; rejected
    bar            +100ms priced; best achieved +19.5ms

CONSISTENT FROM SIX ANGLES: on stock vLLM's transfer path, in the
highest-headroom regime available, a per-block learned eviction policy —
imitation or RL, behavioral or semantic features — cannot clear a
live-detectable TTFT win. Not because the optimizer fails (it demonstrably
works) but because priced headroom net of fragmentation and compute tops out
near +20ms for this policy class, and the signal available to any per-block
scorer is largely exhausted by recency plus position in this regime.

WHAT REMAINS: the write-up. Its assets: six diagnosed train/serve gaps, a
validated recency-faithful simulator with a priced reward, the
drift-controlled live methodology, the measured Belady bound, the
capture-is-not-TTFT demonstration (hit rate up, latency down, mechanism to
1ms), RL-beats-imitation-5x-and-both-plateau, and a negative result with
every escape route measured shut. Optional: #37 by measurement; the MHA fork.

### Phase 3 — RL Training (not yet detailed — flag for follow-up)
- Contextual bandit or PPO policy training loop against the live
  environment.
- Checkpointing strategy (real-hardware runs are slower to iterate than
  mocked ones — checkpoint aggressively).
- Comparison against the Phase 1/1a baselines (PCR, Bayesian predictor,
  Standard LRU, native vLLM) on the same matched workload — reporting
  the same six metrics used in Phase 1a (mean/P95/P99 TTFT and E2EL) so
  results are directly comparable to both this project's own baselines
  and, transitively, to PCR's published numbers.

---

## Open Questions to Resolve Before Coding Starts

- [x] Hardware/software profile (see top of doc) filled in — 2x RTX
      3090 24GB (single-GPU scope decided), Threadripper 3960X 24c/48t,
      188GB DRAM, SSD tier = root-fs free space on nvme0n1 (no
      reformatting of idle NTFS drives).
- [x] Which PCR model(s) this server can run — single-GPU 24GB fits
      Llama3.1-8B, Qwen2.5-8B, and Llama2-7B comfortably in fp16/bf16
      with room for KV cache; Qwen2.5-14B/Llama2-13B are out of scope
      (would need TP, decided against). Recommend Qwen2.5-8B (GQA) +
      Llama2-7B (MHA) as the two reproduction models.
- [x] Whether `rl_controller.py`'s joint promote/demote optimization is
      scoped for the initial version — yes, scope it in from the start
      (see "Why RL Instead of Either Baseline" point 1); it's the core
      differentiator vs. both baselines and retrofitting it later means
      redesigning the action-selection loop twice.
- [x] `OffloadingConnector` / `TieringManager` API surface confirmed for
      the pinned vLLM version (0.26.0) — see hardware/software profile
      block above for real class names, constructor signatures, and a
      working `KVTransferConfig` wiring example, all read directly from
      installed package source.
- [ ] RAG workload / prompt set to use for baseline and training
      evaluation — plan defaults to PCR's exact construction (Wikipedia
      + SQuAD + MiniLM); confirm dataset access in Phase -1.
- [ ] Reward hyperparameters (alpha, beta, gamma) — starting values and
      tuning approach.
- [ ] Success criteria: target TTFT reduction vs. PCR, Bayesian
      predictor, and Standard LRU baselines.
- [ ] Whether PCR's authors have released reference code, or the
      implementation will be from the paper description alone — check
      in Phase 1 before reimplementing.
- [ ] Level of fidelity for the Bayesian-predictor baseline — full
      six-tier/RoPE-aware version from the paper, or the simplified
      three-tier reuse-prediction core only (recommended).
- [ ] Confirm access to the Wikipedia and SQuAD datasets and the MiniLM
      embedding model used in PCR's workload construction.
