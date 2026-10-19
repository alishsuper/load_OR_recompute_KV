# `reference_papers/` inventory — 62 unique PDFs

**Built 2026-08-27.** The folder is **gitignored** (190 MB); this inventory and the per-paper notes
beside it are the tracked record. `[N]` prefixes are the labmate's numbered reading list — preserved.

**Dedup pass:** 70 → 62 files (253 MB → 190 MB). Removed 6 byte-identical and 2 text-identical
duplicates: `PCR.pdf`, `2510.10129v2-CacheClip….pdf`, `2310.07240v6_CacheGen.pdf`,
`Learning to Evict from Key-Value Cache.pdf`, `Adaptive Multi-Objective Tiered Storage Configuration.pdf`,
`KVDrive A Holistic….pdf`, `LMCache.pdf`, `2404.12457v2_RAGCache.pdf` — each an exact copy of a file
that remains. **Deliberately kept:** CacheBlend arXiv v3 + ACM EuroSys version (16 vs 27 pp), MTDS
in-press + published (30 vs 17 pp), ML System Extensibility paper + slides.

## Tier A — read in this pass, notes written

| file | paper | note |
|---|---|---|
| `fast25-chen-weijian-impress.pdf` | IMPRESS (FAST'25) | `impress-fast25.md` ⚠ |
| `s40747-025-02200-4.pdf` | MTDS (Complex & Intell. Syst. 2026) | `mtds-s40747-2026.md` ⚠⚠ |
| `fast25-qin.pdf` | Mooncake (FAST'25), the peer-reviewed sibling of the 2407.00079 preprint; shared by Prof. Du 10-19 | `mooncake-fast25-qin.md` — read 10-19, 20 quotations grepped + the repo (conductor = an indexer; Algorithm 1 not released; SSD offload = capacity rules); relevant, retires nothing |
| `[4] 3725273.pdf` | Cache-Craft (SIGMOD'25) | `cache-craft-sigmod25.md` ⚠ |
| `Efficient Serving for Dynamic Agent Workflows.pdf` | PBKV (2605.06472) | `pbkv-2605.06472.md` ⚠ |
| `[10] 2605.24022v1.pdf` | CacheTune (2605.24022) | `cachetune-2605.24022.md` ⚠ |
| `2605.18071v1.pdf` | KVDrive (2605.18071) | `kvdrive-2605.18071.md` |
| `fast26-liu-yang_CacheSlide.pdf` | CacheSlide (FAST'26) | `cacheslide-fast26.md` |
| `2601.12904v1_FusionRAG.pdf` | FusionRAG (SIGMOD'26) | `fusionrag-2601.12904.md` |
| `2602.02579v3_ProphetKV.pdf` | ProphetKV | `prophetkv-2602.02579.md` |
| `2603.08739v1-Adaptive Multi-Objective….pdf` | Kareto (ZJU + Alibaba) | `kareto-2603.08739.md` |
| `02_LMCache.pdf` | LMCache paper (2510.09665) | `lmcache-paper-2510.09665.md` |
| `I_O_for_LLM_Inference.pdf` | I/O survey (Oracle) | `io-survey-oracle.md` |
| `Some Related Thinking…PI….pdf` + `Unified_Distributed_Tensor_Runtime.pdf` | the PI's proposal | `pi-proposal-context.md` |
| `strata-2508.18572.pdf` | Strata (2508.18572, SGLang, Stanford/NVIDIA) | `strata-2508.18572.md` — targeted read 09-02, not top-10 |
| `cachedattention-2403.19708.pdf` (+ top10/) | CachedAttention / AttentionStore (ATC'24) | `cachedattention-2403.19708.md` — full read 09-02, top-10 #9 |
| `cheops25-io-offload-nvme-2025.pdf` | Ren et al., CHEOPS'25 (I/O characterization, emulated NVMe) | `cheops25-io-offload-nvme.md` — full read 09-02, not admitted |
| `H3_Hybrid_Architecture_…pdf` | H3 (SK hynix, IEEE CAL 2026) | `h3-hbm-hbf-cal2026.md` — full read 09-02, background for HBF |
| `InKubeator_…pdf` | InKubeator (ICC 2026, on LMCache) | `inkubeator-icc2026.md` — full read 09-02, warming family (startup) |
| `LLM-Prefetch_…pdf` | LLM-Prefetch (ISCAIT 2026) | `llm-prefetch-iscait2026.md` — full read 09-02, idle-window prefetch; leads LPC/LCR |
| `lcr-ml-gpu-caching-2509.20979.pdf` | LCR / LARU: learning-augmented GPU cache eviction | `lcr-2509.20979.md` — full read 09-02, not admitted; C3/C4/C6 co-citation |
| `cachescout-2608.14624.pdf` | CacheScout (LMCache group, vLLM v0.11): agent-aware GPU eviction + gated idle prefetch | `cachescout-2608.14624.md` — full read 09-02, not admitted; C7 gate ablation, Part B cost-weighted eviction |
| `dual-blade-2604.26557.pdf` | Dual-Blade (Sogang/Samsung): page-cache vs NVMe-direct dual path on FlexLLMGen | `dual-blade-2604.26557.md` — full read 09-02, not admitted; page-cache cliff witness, stack-vs-device regime |
| `unified-kv-pooling-2606.14779.pdf` | Unified KV Pooling (Korea U/KT): striping + SPDK passthrough on LMCache's SSD path | `unified-kv-pooling-2606.14779.md` — full read 09-02, not admitted; C2 price caveat, kernel-path cluster |
| `top10/cacheflow-2604.25080.pdf` | CacheFlow (UIUC/NUS, on vLLM+LMCache): 3D two-pointer restore, batch-aware I/O allocation | `cacheflow-2604.25080.md` — full read 09-02, ADMITTED #2 (displaces CacheTune); narrows C2 |
| `bounded-state-restoration-2608.17826.pdf` | Bounded-State Restoration: LMCache whole-plan restore stages the whole hit; serial FS loads | `bounded-state-restoration-2608.17826.md` — full read 09-02, not admitted; C9 LMCache-path witness |
| `kvcache-cache-in-the-wild-atc25.pdf` | KVCache Cache in the Wild (SJTU/Alibaba, ATC'25): production KV$ trace characterization | `kvcache-cache-in-the-wild-atc25.md` — full read 09-02, not admitted; NEW RISK R13 (DRAM suffices for GQA chat/API) |
| `lpc-learned-prefix-caching-neurips25.pdf` | LPC (Princeton, NeurIPS 2025): learned GPU prefix-cache eviction in vLLM | `lpc-neurips25.md` — full read 09-03, not admitted; C4 canonical proxy case; C3 re-graded |
| `py-kvcache-2609.11744.pdf` | py-kvcache (VU Amsterdam / IBM Zurich, arXiv 2609.11744, code public; vLLM KV Offload connector, real NVMe) | `py-kvcache-2609.11744.md` — full read 09-20, **the closest work to C10**: declines an SSD hit on an OFFLINE-calibrated break-even length; its code prices a modelled queue + GPU backlog; concedes a static length cannot see queueing; rank 1 by the rule, re-rank owed |
| (nine PDFs, 09-20 sweep) | Bidaw (FAST'26), Mooncake v4, Where Should the KV Cache Live? (2609.16215), Price of Anarchy (2606.17081), ParetoBandit (2604.00136), AdaptCache (2509.00105), write-aware LRU-K for HBF (2609.07175), HBFlex (2609.18675) + shipped systems (LMCache `min_retrieve_tokens`, Dynamo KVBM, SGLang HiCache) | `sweep_2026-09-20.md` — T100; every sentence-changing claim re-checked at source |
| `FairCache_Demystifying_….pdf` | FairCache (ECNU/NUS/Alibaba, IEEE TPDS 2026, code public; vLLM 0.6.2 + LMCache): multi-tenant fairness scheduler with a profiled I/O price | `faircache-tpds2026.md` — full read 09-14, not admitted; the paper the professors matched our fetch rule to — it schedules tenants and evicts, never decides load-vs-recompute |

## Tier B — read, covered in consolidated notes

`gpu-eviction-line.md`: `[18]` H2O · `[20]` StreamingLLM · `[19]` SnapKV · `[17]` LOOK-M ·
`[14]` LaProx (2605.07234) · `[15]` AnDPro · `[22]` VASE (2606.03928) · `[26]` ChunkAttention

`pic-reuse-generation-line.md`: `[12]` PromptCache · `[5]` TurboRAG · `[9]` KVLink ·
`[24]` Native PIC encoder (2602.01519) · `[11]` REFRAG (Meta) · `[16]` CacheGen · `2412.15605` CAG

`misc-adjacent.md`: `[23]` SpliceLeak · `[21]` KV Cache Optimization survey · `[29]` Cost-Governed RAG ·
`[7]` IJISAE prompt caching · `[8]` HSE thesis proposal · the two kept duplicate-versions

`background-infra.md`: `[30]` Attention · `[31]` LLaMA · `[25]` vLLM · `[27]` SGLang · `[28]` FA3 ·
Alpa · Beyond Data and Model Parallelism · MGPUSim · TrioSim · Maya · ML System Extensibility (×2) ·
3 tutorial blog decks

## Tier C — already `[read]` in RELATED_WORK before this pass, not re-read

`[1]` PCR (2603.23049) · `[13]` KVP (2602.10238) · `[3]` RAGCache (2404.12457) ·
`[2]` + `3790254` CacheBlend (arXiv + EuroSys'25) · `[6]` CacheClip (2510.10129) ·
`2604.08585` QCFuse · `2505.10951` SubGCache · `2503.04973` Beyond RAG ·
`2504.11765` Shared RAG-DCache · `2605.03375` Tutti · `Predictive Multi-Tier…` (2604.26968, the
Bayesian multi-tier paper)
