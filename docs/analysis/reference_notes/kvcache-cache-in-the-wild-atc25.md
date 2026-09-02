# KVCache Cache in the Wild: Characterizing and Optimizing KVCache Cache at a Large Cloud Provider (USENIX ATC 2025)

Jiahao Wang, Jinbo Han, Xingda Wei, Sijie Shen, Dingyan Zhang, Chenguang Fang, Rong Chen, Wenyuan Yu, Haibo Chen — SJTU +
**Alibaba (Aliyun Tongyi)** · `reference_papers/kvcache-cache-in-the-wild-atc25.pdf` (19 pp) · **[read: full text 2026-09-02;
quotes grepped]** · trace sample public: github.com/alibaba-edu/qwenbailian-usagetraces-anon (the "Qwen-Bailian" trace LCR and
LLM-Prefetch use)

> ### The production-trace characterization behind half the corpus. Two of its findings bear on us directly: reuse timing is
> predictable per request category (fuel for learned policies), and — the uncomfortable one — for GQA chat/API workloads a
> DRAM cache of 2–4× HBM already reaches the ideal hit rate, "without the need for … SSD". Our tier exists only where the
> working set exceeds DRAM; the paper must say in which workloads that is.

| axis | answer |
|---|---|
| traces | Trace A = to-C chat (Text 78 %, Search 15 %, File, Multimodal; ~47–51 % multi-turn); Trace B = to-B API (multi-turn < 0.1 %). One week each, Feb 2025 / Dec 2024; salted 4-token hashes; the same model serves each trace |
| reuse | ideal (infinite-cache) hit rate **62 % (A) / 54 % (B)** — below the 80 %+ of synthetic studies; *"10 % of KV$ blocks contribute to 77 % of the reuses"*; 19 % (A) / 4 % (B) of user requests give > 90 % of hits; cross-user hits rare; in B, **single-turn API requests give 97 % of hits** via shared system prompts |
| timing | reuse time short: 80 % within 10 min (A), within 10 s (B); per (type, turn) category the reuse-time distribution is **exponential and stable hour to hour and day to day** → predictable from the last hour; single-turn next-turn probability 0.5, multi-turn 0.8 |
| lifespan | ephemeral: 90 % of blocks dead after 612 s (A) / 0.3 s (B); *"the P99 lifespan of KV$ in to-B workloads is 97 seconds"* |
| capacity | GQA models: Trace A needs ≤ 4× the HBM reserved for KV (Llama3-70B) — *"typically achievable in modern serving clusters without the need for more storage hierarchies like remote memory or SSD"*; Trace B: *"a KV$ with capacity 2 × of the GPU HBM per-GPU is sufficient to approach an ideal hit rate"*, i.e. GPU alone may do, *"eliminating the cost and complexity of deploying and managing a CPU-RDMA-SSD storage hierarchy"*. But *"MHA models do require a huge amount of KV$ cache"* |
| policy | workload-aware eviction: GDFS retrofitted with the fitted exponential reuse probability per category, a lifespan regulator, head-block preference, **no frequency** (LFU pollutes: hot-then-dead blocks). In vLLM with a CPU–GPU cache + a Mooncake-style global scheduler; 8× A800; hit rate +1.5–3.9 % over the best baseline, queued TTFT −28–42 % |
| on Cake | *"some KV$ optimizations [Cake] cache the tail tokens of requests to hide KV$ load time … reusing intermediate parts in the cache yields minimal benefits for multi-turn conversations"* |
| stated limits | one week; *"new workloads like reasoning … emerging"* left to future work; long-context tail observed (> 12,000 tokens) |

## What it means for us
- **RISK (new, R13): the tier may be unnecessary for the common workload.** On these traces a DRAM cache of 2–4× HBM is enough
  for GQA chat/API. Our SSD tier — and every decision above it — is worth anything only where the reusable working set exceeds
  DRAM: MHA models (their own caveat), reasoning and agentic contexts (CacheFlow: > 20K tokens per request; their tail > 12K),
  long-document/RAG corpora (Cache-Craft, IMPRESS), and boxes with little DRAM (our 65 GiB against a 400 GB footprint; Dual-
  Blade's 16 GB edge). The motivation section must name the regime and cite this paper against itself; a reviewer will.
- **C3 / the learned line**: a profiled (not learned) policy, trained from the last hour's reuse log, evaluated **inside vLLM**
  on replayed production traces — another in-engine evaluation that names no simulator gap. Reuse predictability is the fact
  KVP, LCR and LLM-Prefetch all cite; it is real, and it is per *category*, not per block.
- **C2 (CacheFlow paragraph)**: their spatial-locality finding is a production-trace caveat on the Cake line — tail-first
  loading helps only if the whole prefix is cached; caching tails alone loses multi-turn reuse. One clause.
- **A public production trace we could replay** (bench_client is synthetic): the one experiment that would answer R13 on our
  own box is a Qwen-Bailian replay at our DRAM size. Lead, not queued.
- **LFU is wrong for KV$** (ephemeral hot blocks) — supports our recency/idle-based signals over frequency ones.

**Verdict for the ten:** not admitted (characterization + GPU/CPU eviction; no SSD, no decision). Recorded in `_considered`.
Required citation in the motivation and in C3.
