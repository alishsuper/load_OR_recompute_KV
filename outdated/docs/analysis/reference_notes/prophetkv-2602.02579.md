# ProphetKV — User-Query-Driven Selective Recomputation (arXiv 2602.02579v3, 02/2026)

**File** `2602.02579v3_ProphetKV.pdf` · Harbin Inst. of Technology Shenzhen + Beijing Yanrong ·
**[read: abstract, §1 intro, eval setup]**

| axis | answer |
|---|---|
| tiers | **none** — zero SSD/NVMe/disk/DRAM-tier mentions in the entire paper |
| lossless? | **no** — 96–101% of full-prefill accuracy at 20% recomputation |
| decides fetch-vs-recompute? | no — decides *which tokens* to recompute for quality |
| hardware | heterogeneous cluster: A100, H100, L20; TTFT table on H100 |
| headline | +8.8–24.9% accuracy on RULER, +18.6–50.9% on LongBench over CacheBlend/EPIC/KVShare at 20% recompute |
| code | not stated |

**Relation to us:** pure **reuse-generation** (CacheBlend line), one more entry in RELATED_WORK §4.
Its contribution is the *token-selection criterion*: it names a "crowding-out effect" where globally
salient but query-irrelevant tokens eat the recomputation budget, and fixes it by ranking tokens on
semantic relevance to the user query.

**No threat.** The word "recomputation" is the only overlap. ProphetKV recomputes *for cross-attention
quality*, inside a load that always happens, with no storage tier anywhere in the paper. We recompute
*instead of* loading, for latency, on a congestion signal. This is the cleanest example yet of the
two senses of "recompute vs load" that RELATED_WORK §4 already separates — worth citing precisely
because the title collides with ours and a reviewer will ask.

**Leads:** cites **EPIC** and **KVShare** as SOTA position-independent reuse — neither is in
reference_papers.

---

# ADDENDUM — full read, 2026-08-27. No change to the verdict; two numbers worth holding.

- **Up to 5× over full recomputation** at a 20% recompute ratio for 8K and 16K contexts (H100,
  Table 2) — *"where the computation is dominated by attention over long sequences."* **For 4K
  contexts the speedup shrinks.** Another instance of the general pattern: reuse pays as context
  grows, which is the same axis LMCache's §8.7 crossover measures.
- **Their own appendix concedes the ordering:** *"Full Reuse achieves the lowest TTFT since it does
  not perform any cross-attention recomputation; however, its accuracy is significantly [degraded]."*
  Clean confirmation that in the PIC line the recompute ratio is a **pure quality purchase** — it
  only ever *adds* latency. Our recompute *removes* latency. The clearest possible statement of why
  the shared word "recompute" means opposite things in the two lines.
