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
