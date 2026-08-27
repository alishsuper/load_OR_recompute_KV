# FusionRAG — From Prefix Cache to Fusion RAG Cache (SIGMOD 2026, arXiv 2601.12904)

**File** `2601.12904v1_FusionRAG.pdf` · Wang, Xie, Zhang et al., Hangzhou Dianzi + **Tsinghua** +
Approaching.AI · Proc. ACM Manag. Data 4(1), Article 41 · **[read: abstract, §1, pipeline section, eval setup]**

| axis | answer |
|---|---|
| tiers | **three-tier DISK–CPU–GPU hierarchy**, stated as such |
| lossless? | **no** — offline stage embeds cross-chunk information into each chunk; online stage recomputes <15% of tokens |
| decides fetch-vs-recompute? | **no** — it *overlaps* loading with computation to eliminate GPU idle time |
| hardware | 4× **NVIDIA L20 (48 GB)**, 1 TB DRAM, **7 TB NVMe SSD**; five open-source models incl. Qwen2.5-7B |
| headline | up to 70% higher normalized-F1 vs baselines at equal recompute ratio; **TTFT 2.66–9.39× vs full attention** |
| code | not released (they note using SDPA for sparse prefill) |

**Its two-stage idea:** the novelty is *offline* — bake information from related chunks into each
chunk's precomputed KV so that less online repair is needed. Online it is CacheBlend-line selective
recomputation.

**Relation to us — same shape as Cache-Craft.** It has a real disk tier and it answers the load-latency
problem by **pipelining**: they show a baseline "where the GPU remains idle during KVCache loading"
and eliminate that idle by overlapping I/O with computation. Again: masking, not deciding. Again:
lossy. Again: no congestion signal — the overlap is a static pipeline, not a response to load.

**Worth noting for our hardware defence:** 4× L20 48 GB with 7 TB of NVMe is a mid-range configuration,
and it is the second paper (with KVDrive) to use L20-class GPUs. The "you need H100s to be relevant"
objection is weaker than it looks — the recent three-tier literature runs on L20, A10, RTX 4090.

**Action:** RELATED_WORK §4 row, and add to the pipelining-vs-deciding paragraph alongside Cache-Craft.

---

# ADDENDUM — full read, 2026-08-27

**⚠ The most useful thing in this paper for us — they argue overlap granularity stops mattering once
I/O dominates** (§ "Discussion on Asynchronous Loading Strategies"):

> *"Prior works propose **layer-wise** KVCache loading strategies that asynchronously preload layer
> ℓ+1 while the GPU executes layer ℓ … FusionRAG adopts **request-level** asynchronous loading …
> RAG systems often manage large-scale knowledge bases in bandwidth-constrained storage systems …
> **When T_load ≫ T_prefill (i.e., I/O bandwidth becomes the bottleneck), layer-wise and
> request-level overlap converge in behavior.**"*

**This is the bandwidth-ceiling argument, made by a SIGMOD'26 paper, against Cache-Craft's own
mechanism.** It says directly: once the transfer dominates, no amount of pipelining cleverness helps,
because you are bandwidth-bound, not latency-bound. That is the rebuttal to the pipelining objection
in citable form — and it comes from a system that itself pipelines. Use this rather than the retracted
queue-slack argument.

**Architecture (§ asynchronous scheduler):** three asynchronous components — Scheduler (matching +
**heat-based tiering**: cold GPU→host→disk), KVCache Loader (background), Inference Engine
(continuous batching). Request-level rather than layer-wise overlap. Reference point: Qwen2.5-7B-
Instruct (28 layers), 27K tokens on an L20, per-layer compute ≈0.07 s.

**Results:** 77.9% hit rate via Alternative Path matching; eliminates **82.3%** of redundant
recomputation (baseline recomputed one chunk **4,036 times** across prefix contexts); Fig. 19 sweeps
text length 10K–25K on **both host memory and SSD** against FullAttention, CacheBlend@15% and
FusionRAG@0%/15%. The SSD-vs-host-memory pair of panels is the closest published analogue to our
tier comparison — worth reproducing the shape.
