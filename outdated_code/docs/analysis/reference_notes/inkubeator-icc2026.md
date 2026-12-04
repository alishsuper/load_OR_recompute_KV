# InKubeator: Pre-warming In-Memory KV Caches from Disk for Elastic LLM Serving (IEEE ICC 2026)

Muthukumar, Gough, Nadig — Purdue · DOI 10.1109/ICC59461.2026.11587970 · `reference_papers/InKubeator_…pdf` (6 pp) ·
**[read: full text 2026-09-02]** · **built on LMCache + vLLM** (llm-d / Kubernetes setting)

| axis | answer |
|---|---|
| problem | **cold start** of an autoscaled vLLM pod: empty KV cache, no queue, first request pays full prefill |
| mechanism | (i) offline: persist canonical KV to a shared disk (local NVMe / SATA SSD / Ceph PVC) through a modified LMCache; (ii) **at pod startup, prefetch the whole on-disk cache into pinned host DRAM before the pod is marked Ready**; (iii) runtime hits bypass prefill, blocks page DRAM→HBM on demand |
| tiers | disk → pinned DRAM → HBM; A100 (DDR4, SATA SSD) and H100 (DDR5, NVMe); Llama 3.1 8B and 70B (AWQ-INT4); HotpotQA, N = 8…64 prompts |
| result | TTFT **−48 % to −82.3 %** (70B on A100: 3.67 → 0.65 s); startup cost linear in cache size — **~185 s for 45 GB**, amortised after ~61 warm requests; host memory bandwidth (DDR4 vs DDR5), not storage, bounds the prefetch |
| decision | none — everything is warmed, before Ready; no gating of *when* beyond "before the first request" |
| caveat they state | *"When a cache miss occurs, the system must fetch from disk, and in the worst cases, this can lead to page cache thrashing, causing the warm run's performance to drop to that of a cold run."* |

## What it means for us
- **A third member of the warming family, at a different time**: LMCache §5.2 and Shared RAG-DCache warm *during queue wait*
  (their own summary: *"Existing caching systems focus on runtime, queue-based optimizations"*); PBKV warms on *idle capacity*;
  InKubeator warms **once, at boot, everything**. Our Part B warming is runtime, tier-mediated and idle-gated — cite InKubeator
  as the startup-time endpoint of the axis.
- **Page-cache thrashing named as a failure mode of disk-backed LMCache** — a second independent witness after IMNS for the
  confound T34a's device-read sampling measures.
- It composes with LMCache (our target) and could be a client of our admission rule for *what* to persist; not a competitor.

**Verdict for the ten:** not admitted (no decision, DRAM-resident after warm-up, cold-start scope). Recorded in `_considered`.
