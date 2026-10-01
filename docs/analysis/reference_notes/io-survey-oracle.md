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

---

# ADDENDUM — 2026-10-01: the professor shared it as the ROOFLINE reference; a second PDF version

**Two versions on disk.** `IO-for-LLM.pdf` (shared by the professor 10-01; 39 pp, 15.9k words, created 2026-03-05) is the
EARLIER version; `I_O_for_LLM_Inference.pdf` (46 pp, created 2026-06-05) is the one this note was written from. Quotes
re-grepped in the 39-page text on 10-01:

* present in both: *"offloading is a last resort that must be paired with quantization and compute-transfer overlap"*; *"Any
  offloading to host memory is an order-of-magnitude hit unless carefully hidden behind compute"*; *"not degradation but
  amnesia"*; *"a moving target that static categorizations cannot track"*; *"1.3 GB for Llama-3 70B at 4K context"*.
* **ABSENT from the 39-page version: the §8.1 disclaimer** quoted in the 08-27 addendum (*"analytical estimates … none is
  measured from production runs … Kernel-launch overhead …"*). It may be cited only against the 46-page file. When talking to
  the professor about HIS copy, do not quote it.

**What it gives us for the roofline (new use, 10-01).** All grepped in the 39-page text:

* the model itself: *"Throughput = min(π, β · I)"*, *"The ridge point I∗ = π/β marks the crossover: below it you are
  memory-bound, above it compute-bound"*; prefill at B = 1, N = 2048 is *"compute-bound, as expected"*, decode is *"∼300×
  below the ridge point"*. Our T_rec floor (peak compute) and load floors (bytes / tier bandwidth, its Table 4 form) are this
  model applied to the two paths -- say so on the roofline slide, in its symbols.
* *"effective sustained bandwidth is typically 70–85% of peak"* (Table 1 caption) -- consistent with our measured ceilings.
* KV bytes per token per layer = 2 · n_kv · d_h · (b_kv / 8): Table 2 lists Llama-2 7B (MHA) at 16,384 and the GQA models at
  4,096; by the same formula our Qwen2.5-7B (4 KV heads) is 2,048. *"Attention design dominates KV I/O regardless of model
  scale."* -- the citable reason our two models differ: Llama-2's KV is ~9x Qwen's per token (524,288 vs 57,344 bytes).
* §8.2: *"attention is memory-bound during prefill even when FFN layers are compute-bound"* (on the H100, ridge ~295). On our
  3090 (ridge 75.9) the attention kernel is compute-bound too; see results/notes/roofline_2026-09-30.md, "Ridge points".
* footnote 4: the A100 40 GB's ridge point *"I∗ ≈ 201"* -- matches ours (200.6).
* a companion toolkit (Zenodo, DOI in its footnote 1) that computes these profiles from a HuggingFace config -- a possible
  cross-check for tools/roofline.py; not downloaded.

**Unchanged:** a framing citation, not a competitor; it does not enter the ten closest works. It still never poses loading a
stored KV prefix against recomputing it (its "recompute" is activation recomputation, §5.2), and KV offloading to host memory
or SSD is two short paragraphs (§4.5).
