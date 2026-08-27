# I/O for LLM Inference: A Survey of Storage and Memory Bottlenecks

**File** `I_O_for_LLM_Inference.pdf` · Rajarshi Chowdhury, **Oracle America** · 46 pp / 19k words ·
**[read: abstract, §1, §3.3 storage-tier offloading, §4.3 compression/eviction, §9 open challenges]**

**What it is:** a data-movement-lens survey. Decomposes inference I/O into **weight I/O, KV cache
I/O, activation I/O** and maps every optimization to the memory-hierarchy level it targets via
roofline analysis. Not a competitor — a **framing citation**, and a good one.

## The sentences we can use

- *"offloading is a **last resort** that must be paired with quantization and compute-transfer
  overlap"* (§3.3, closing Table 4 on per-tier bandwidth penalties) — third-party support for the
  posture behind claim 1, from a storage-vendor survey rather than from us.
- *"Any offloading to host memory is an order-of-magnitude hit unless carefully hidden."*
- The ridge-point arithmetic: compute grew ~18× (V100→B200) while HBM bandwidth grew ~9×; every
  current GPU generation is memory-bandwidth-starved at decode. Clean framing for "the transfer, not
  the math, is the binding constraint" without leaning on Meng et al. alone.
- §4.3's distinction between **quantization** ("lossless in the capacity sense — every token remains")
  and **eviction** ("not degradation but amnesia"). This is a sharper vocabulary than we currently use
  for separating our lossless setting from the H2O/StreamingLLM line, and it comes with the reason
  eviction methods "have seen limited adoption in production."

## The honest negative

Its §9 poses **seven open problems** — sub-linear KV growth, expert caching as online paging, data-
movement energy, I/O-optimal reasoning budget, decode-optimal bandwidth:compute ratio, bytes-per-token
benchmarking, multimodal token I/O. **None of them is our question.** A 2026 I/O survey that walks
the whole hierarchy does not list "decide whether to fetch a cached KV or recompute it" as an open
problem. Two readings, and we should be candid about which we believe:
- charitable: the survey is organized around *bytes moved*, and a fetch-or-recompute rule is a
  scheduling question that falls between its chapters;
- uncharitable: the question is not seen as important by this community.

Either way it is evidence that we cannot cite a survey to establish that our gap is a recognized one.
**KVP naming multi-tier as future work remains our best "the field names this gap" citation.**

**Useful secondary:** its §7.2 (CXL/memory pooling) and §7.5 (unified memory, edge) are the cleanest
short summaries of the hardware directions HyMCache and the edge papers assume.

---

# ADDENDUM — full read, 2026-08-27

**§8.1 disclaims its own numbers, in a way that helps us.** On the I/O waterfall table:

> *"These are **analytical estimates** … **none is measured from production runs** … first-order
> data-movement projections that bound achievable behavior rather than benchmarked end-to-end
> latencies. **Kernel-launch overhead, imperfect bandwidth utilization, and engine-specific
> scheduling will move real numbers somewhat.**"*

The three terms it names as unmodelled — kernel-launch overhead, imperfect bandwidth utilisation,
engine scheduling — are exactly the terms MTDS's `V/B_w` omits and CacheTune's `t_o` captures. A
survey conceding that byte-count models miss them is a clean citation for *why measured beats
modelled* in this domain.

**§8.1's other finding worth borrowing:** stacking optimisations makes *"the dominant bottleneck keep
flipping"* — INT4 weights shift dominance to KV, INT4 KV shifts it back to weights, speculative
decoding flips it again — *"a moving target that static categorizations cannot track."* That is a
general argument for adaptive rather than statically-configured policies, which is our thesis one
level up.

**§6.3** is a compact summary of disaggregation (Splitwise, DistServe, Mooncake) with a useful
magnitude: the inter-node prefill-KV transfer is **1.3 GB for Llama-3 70B at 4K context**.
