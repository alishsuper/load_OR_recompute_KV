# CacheSlide — Cross Position-Aware KV Cache Reuse (FAST'26)

**File** `fast26-liu-yang_CacheSlide.pdf` · Liu, Gu et al., SJTU + Inspur + PKU + Huawei Cloud ·
USENIX FAST'26 · **[read: abstract, §1 intro, eval setup, storage sections]**

| axis | answer |
|---|---|
| tiers | GPU + DRAM, **SSD only as a spill target** (2 TB NVMe); a dirty-page eviction component reduces disk write fragmentation. Not a managed three-tier cache |
| lossless? | **no** — combines new and cached KVs with *learned weights* (Weighted Correction Attention) |
| decides fetch-vs-recompute? | no — decides *how few tokens* to recompute to correct positional drift |
| prefetch signal | none |
| hardware | 1× A100 80 GB (2× for 70B), 500 GB DRAM, 2 TB NVMe, PCIe Gen 4; **vLLM 0.8.5**; Mistral-7B, MPT-30B |
| headline | 3.11–4.3× latency, 3.5–5.8× throughput vs PDC/PIC baselines on agent benchmarks |
| code | **OPEN SOURCE — https://github.com/SJTU-Storage-Lab/CacheSlide** |

**The contribution** is a workload observation: agent prompts are neither position-dependent (PDC)
nor position-independent (PIC) but **Relative-Position-Dependent (RPDC)** — reusable segments keep
their relative order while absolute positions shift. They name the failure mode of naive reuse
**Positionally Misaligned KV Drift (PMKD)** and fix it with Chunked Contextual Position Encoding.

**Relation to us:** reuse-generation line (RELATED_WORK §4), agent axis. Its storage content is
*write*-side (avoid spilling dirty pages to SSD), the mirror of our *read*-side question. It never
asks whether a load pays; SSD appears only as overflow.

**Why it still matters to us — two practical reasons:**
1. It is **vLLM-based and open source**, which puts it in the same runnable class as LMCache and
   SGLang HiCache. If a third composition target is ever wanted, this is a candidate (§7 table).
2. FAST'26 is the venue our own work is closest to in framing. Two of the four FAST'25/'26 KV papers
   in this corpus (IMPRESS, CacheSlide) are storage-venue KV-reuse papers — that is where this
   community is publishing, and neither of them makes the fetch-or-recompute decision.

**Leads:** cites **EPIC** and **ContextCache** — not in reference_papers.

---

# ADDENDUM — full read, 2026-08-27

**It evaluates on HotpotQA — the workload in our own queue.** Fig. 13: Mistral-7B and MPT-30B with
**Reflexion on HotpotQA**, batch size 8. CacheSlide gets **49.6%** higher throughput than CacheBlend
and **45.2%** than EPIC, and reduces throughput **standard deviation by 58.6–77.4%**; on MPT-30B,
75–82.2% over CacheBlend. **Directly relevant to the queued HotpotQA multi-document arm** — this is a
published baseline on that dataset with an agent framework, and the variance-reduction claim is worth
noting since our own measurements fight variance.

**Its SSD content is entirely write-side, confirmed.** The dirty-page eviction component: prioritises
spilling **clean** pages; when a dirty page must go, evicts the one with more selected tokens, then
coalesces via overwrite-based aggregation. Results: write stalls **−66.9–73.5%** (batch 4→16), SSD
**write amplification −3.11–3.62×**, layer-wise parallel latency **−26.7–51.5%** (batch 2→6), GPU
storage **1.63–1.9×** lower than PromptCache. Nothing here contests the read-side fetch decision —
but **write amplification is a real cost of our store-admission policy that we do not currently
measure.** If a reviewer asks what admitting blocks costs the device, WAF is the metric and this is
the citation.
