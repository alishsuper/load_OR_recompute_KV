# Background / infrastructure PDFs — no related-work content, do not spend reading time

These are in `reference_papers/` as context for the PI's proposal (see `pi-proposal-context.md`) or as
standard citations. Listed so nobody re-reads them looking for a competitor.

**Foundational, cite-only**
- `[30] 1706.03762v7.pdf` — Attention Is All You Need
- `[31] 2302.13971v1.pdf` — LLaMA
- `[25] 2309.06180v1.pdf` — **PagedAttention / vLLM** (our substrate's origin paper)
- `[27] 2312.07104v2.pdf` — **SGLang** (relevant to the SGLang HiCache target in RELATED_WORK §7)
- `[28] 2407.08608v2.pdf` — FlashAttention-3

**Parallelism / distributed training** (the PI's proposal context)
- `2201.12023v3.pdf` — Alpa: automating inter- and intra-operator parallelism
- `1807.05358v1.pdf` — Beyond Data and Model Parallelism (Jia & Zaharia)

**Simulators and runtimes** (the PI's group's neighbourhood)
- `MGPUSim_...pdf` — multi-GPU performance modeling
- `3695053.3731082.pdf` — **TrioSim**: lightweight simulator for large-scale DNN workloads on multi-GPU
- `3767295.3769366.pdf` — **Maya**: optimizing DL training workloads using GPU runtime emulation
- `03_3713082.3730392-Towards ML System Extensibility.pdf` (8 pp paper) **and**
  `slides292-toward ML system extensibility.pdf` (40 pp slides) — same work, two artifacts, **both
  kept deliberately**
- `Unified_Distributed_Tensor_Runtime.pdf` — the PI's proposal deck; see `pi-proposal-context.md`

**Tutorial blog posts — not papers, no citation value**
- `Attention Is All You Need_ A Deep Dive ... Medium.pdf` (644 words of extractable text)
- `Transformer_Architecture_Deep_Dive.pdf` (image-only slide deck, 0 extractable words)
- `LLM Transformer 架構與 KV Cache 深度解析.pdf` (image-only slide deck, 0 extractable words)

*Suggestion:* the three image-only decks and the Medium export are the only files here with no
research value. If the folder ever needs slimming, start there.
