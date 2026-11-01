# Strata — Hierarchical Context Caching for Long Context Language Model Serving (arXiv 2508.18572)

Xie (SJTU), An (CMU), Mailthody, Xu, Zhao, Kozyrakis et al. (Stanford & NVIDIA) · v1 2025-08-26 ·
`reference_papers/strata-2508.18572.pdf` (13 pp) · **[read: abstract, §3.2 resource orchestration, §5.1
setup, §5.3.4 disk micro-benchmark, refs — 2026-09-02]** · found via HBF Sucks? ref [22]

**Verdict: not top-10** under the ranking rule (decision / real SSD / composes with LMCache / bound): it
fails all four. Recorded in `data/related_top10.json` `_considered`. **It is the SGLang-side comparator**
if meeting point 5 (SGLang validation) is ever pursued.

| axis | answer |
|---|---|
| what | hierarchical KV caching on **SGLang**: GPU-assisted I/O that decouples GPU and CPU memory layouts (page-first layout in CPU memory, fixes fragmented paged transfers), plus **cache-aware request scheduling** that treats CPU–GPU bandwidth as a first-class resource, balances compute with I/O when batching, and handles **delay hits** (requests for the same context queuing behind an unresolved miss) |
| tiers | **GPU HBM + CPU DRAM (1 TB pinned; 400 GB on GH200).** §5.1: *"Disk storage is not used in all benchmarks due to limited support in baseline systems."* Disk appears only in a micro-benchmark (§5.3.4: page-first layout cuts an 8192-token disk load up to 4×) |
| decision | **no fetch-vs-recompute policy.** It schedules and overlaps. Its framing sentence: existing works *"either regard KV cache loading from CPU to GPU as negligible … or else opt for recomputation when the cost is justified [20]"* — and **[20] is Cake**, which does not decide either. A peer reads Cake as a decision paper; the decision the literature believes exists is still unbuilt with a measured signal |
| result | up to **5× lower TTFT than vLLM + LMCache**, 3.75× over TensorRT-LLM, on long-context benchmarks; H200 and GH200; "deployed in production environments at a leading AI company" |
| code | no repository link in the paper; SGLang-HiCache was reimplemented by them as a baseline |

## What it means for us

- **On LMCache**: another published TTFT win *over* vLLM+LMCache, from the layout/scheduling side, DRAM
  tier only. Does not touch the SSD regime or the decision. Co-citable with PEEK as "TTFT wins on the
  GPU/DRAM side"; not a competitor on our axis.
- **On SGLang (meeting point 5)**: if the professors want an SGLang validation, Strata/HiCache is the
  system to compose with, and the comparison would be on the CPU→GPU path where our tier signal does not
  exist. That argues *against* spending effort there unless SGLang gains an SSD tier we can saturate.
- **On Cake**: Strata's misreading of Cake as "recompute when justified" is worth one sentence in the
  related-work discussion — the field assumes the decision has been made somewhere.
