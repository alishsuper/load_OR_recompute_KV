# LLM-Prefetch: Accelerating Long-Context LLM Inference via Explicit Prefetching (ISCAIT 2026)

Shu Wang — USTC · DOI 10.1109/ISCAIT69154.2026.11477382 · `reference_papers/LLM-Prefetch_…pdf` (5 pp) · **[read: full text
2026-09-02]** · vLLM v0.13.0 + native CPU connector, 2,097 LOC; H20-96GB, 1 TB DDR5; Qwen2.5-32B / 72B; **Aliyun Bailian traces**

| axis | answer |
|---|---|
| tiers | **GPU ↔ host DRAM only** — no SSD |
| signal | a **frontend** event ("user started typing") sent to the engine as a `PrefetchRequest` hint; speculative promotion of the session's host-resident KV into a **30 %-of-GPU quota** |
| bandwidth discipline | **all transfers serialised on one CUDA stream; on-demand migrations preempt prefetch at chunk boundaries** — *"restricting speculative I/O to transient idle windows"*; non-preemptive admission (a full quota drops new hints rather than evicting valid ones); three-tier eviction (timed-out prefetch → LRU → valid prefetch last) |
| workload facts | 67.3 % multi-turn; mean thinking time **275.2 s** vs LRU retention **72.2 s** under load → **63.7 % of sessions evicted before the user returns**; history = 71.9 % of prompt tokens; inputs mean 10.7K, max 100K |
| result | GPU prefix hit rate **3 % → 46 %** (32B); TTFT **−36 % / −38.6 %** at peak load (7.97 → 5.10 s; 6.42 → 3.94 s); TPOT −11.9 % |
| decision | none — prefetch or not, never "recompute instead of loading" |

## What it means for us
- **Prefetch timing, again — and on the idle-window side.** With PBKV and MORI this makes three systems that prefetch only in
  idle windows and let demand traffic preempt; AttentionStore, PCR and LMCache §5.2 prefetch on arrival into the queue. C7's
  framing "the literature disagrees about prefetch timing; we measured which side is right under tier saturation" now has three
  named members on each side.
- **Its signal is external** (user intent from the frontend), which no tier-side system has; ours is a measured congestion
  signal. Different axis, complementary.
- **Two leads on C3's axis, from its bibliography**: *LPC — "Learned prefix caching for efficient LLM inference"* (Yang, Li, Li,
  Lloyd, NeurIPS 2025) and *LCR — "Toward Robust and Efficient ML-Based GPU Caching for Modern Inference"* (Chen et al.,
  2509.20979: learning-augmented caching with consistency/robustness guarantees). LLM-Prefetch calls them *"learning-based
  eviction strategies … orthogonal to our work"*. C3 says "no competitor found"; these two must be read before C3 is called
  anything but WEAK.

**Verdict for the ten:** not admitted (GPU↔DRAM, no SSD, no decision, workshop venue). Recorded in `_considered`.
