# KVDrive — Holistic Multi-Tier KV Cache Management (arXiv 2605.18071, 05/2026)

**File** `2605.18071v1.pdf` · Lin, Mi, Hong, Guo et al., HKUST + XJTU · 25 pp, ACM format ·
`reference_papers/top10/kvdrive-2605.18071.pdf` · **[read: full text 2026-08-27 (addendum below); re-read in full 2026-09-02, every quotation verified — all verify]** — was **[unread]** in
RELATED_WORK §2, now read.

| axis | answer |
|---|---|
| tiers | **GPU HBM + host DRAM + SSD** — a real, deliberate three-tier system ("extending beyond DRAM-only offloading ... incorporates SSD as a third tier") |
| phase | **decode**, not prefill. It fetches *critical KV entries per decoding step* for long-context attention |
| metric | **generation throughput** (tokens/s), not TTFT |
| lossless? | **no** — built on sparse/critical-entry selection; accuracy "preserved", not identical |
| decides fetch-vs-recompute? | **no** — recompute is never a runtime option (one incidental mention in 13k words) |
| prefetch signal | "importance-guided warm-up" during prefill = a one-time attention-informed fill, not a congestion- or idle-triggered decision |
| hardware | three servers: L20 48 GB, H20 96 GB, **RTX 4090 24 GB workstation**; Llama-3-8B-1048K, Qwen-3-8B, Phi-4-Mini-128K |
| headline | up to 1.74× throughput over SOTA; 1.23–1.53× on H20/4090 |
| code | not stated; all baselines reimplemented in their own framework |

## Relation to us — the axis that separates us cleanly

KVDrive is the strongest *three-tier* system in the corpus, and it is **not a competitor**, because
it lives on the other side of a split worth making explicit in the paper:

> **Decode-side offloading** (KVDrive, and the sparse-attention offloading line generally) moves
> *one sequence's own* KV between tiers, every decoding step, to fit a long context. The question is
> "which entries do I need next?" — a *sparsity* question, and recompute is not available (the
> tokens are already generated).
>
> **Prefill-side prefix/document reuse** (ours, PCR, IMPRESS, RAGCache, LMCache) moves *another
> request's* KV between tiers, once, before prefill. The question is "is this hit worth taking?" —
> an *admission* question, and recompute **is** always available, because prefill can just run.

The recompute alternative is what makes cached-block value negative in our setting and structurally
non-negative in theirs. That is also why the classical flash-admission transfer (§6) works for us.

**Action:** promote from `[unread]` to `[read]` in §2, and add the decode/prefill split above as a
short paragraph — it retires the "but multi-tier KV cache management is already solved" objection
in one move, for KVDrive and for the whole offloading line.

**Also worth noting:** it validates our hardware class — a consumer RTX 4090 24 GB is one of its
three evaluation servers, and it reports the 4090 reaching 3× the throughput of an H20 baseline.
Useful precedent when defending our 2× RTX 3090 setup.

---

# ADDENDUM — full read, 2026-08-27. Original assessment holds; three details worth keeping.

1. **Confirmed lossy, but placement is lossless.** All KV entries are *"first persisted to SSD as the
   full backing store"* — nothing is deleted — yet decoding computes with **Top-K sparse attention**
   (§ "computing the new token with sparse attention"; they note *"discarding non-critical entries
   generally leads to only minor accuracy [loss]"*). So the tiering is lossless and the *attention*
   is approximate. Precise wording matters if we cite them.
2. **Their warm-up is SnapKV repurposed for placement.** Importance scores come from the attention of
   the prompt's final **observation window (16–64 tokens)** over all prefix keys, aggregated across
   heads and layers, and used to decide initial HBM/DRAM/SSD placement — *"Unlike SnapKV, which
   leverages observation windows for KV compression, our approach repurposes the same insight for
   tiered placement."* A clean example of an importance signal used for **placement rather than
   deletion** — the nearest thing in the corpus to a principled warm-fill policy.
3. **SSD-aware layout is genuinely useful engineering to know about.** Two-level packing: *extents*
   (contiguous SSD blocks) built by **semantic-contiguity packing** (entries attended together stored
   together) plus **layer–head partitioning** (each {layer, head} gets a dedicated SSD segment,
   extents contiguous within it), turning random access into sequential transfer. If our SSD tier
   ever shows random-access penalties, this is the published fix.

---

# SECOND FULL READ — 2026-09-02 (quote-verification pass; assessment unchanged, four facts added)

All quotations verify. Nothing in the paper moves it toward our axis: no fetch-vs-recompute decision,
no TTFT metric, no bound. Four facts worth holding:

1. **The SSD tier costs them 40 % of throughput.** §9.3: *"when using SSD as a component of the storage
   hierarchy, KVDrive sustains high throughput with only a 40% reduction compared to the DRAM-only
   configuration, while supporting larger batch sizes."* The drives are *"NVMe U.2 SSDs"* (§9.1), bandwidth
   unspecified. Their FlexGen-style memmap strawman drops to *"<1 token/s"* (Finding 3) — the SSD tier
   is a capacity extension paid for in throughput, never a per-request choice.
2. **Prefill is untouched.** Fig. 22: *"KVDrive matches the performance of the full-attention baseline
   (Original) across all context lengths"* on prefill latency — their tiering acts only in decode.
   Confirms the decode/prefill split in the main note is the paper's own framing.
3. **Roofline argument for GPU-side attention (§6.3)**: with ~80 % of critical entries served from the
   in-GPU cache, operational intensity stays above the CPU–GPU bandwidth knee. A reusable argument
   shape if we ever discuss where the decision should execute.
4. **Scale of the artifact**: ~9,000 lines Python, 1,000 C++, 3,000 CUDA; numpy.memmap for the SSD
   tier; models also include Qwen3-14B. Cites IMPRESS, Strata, and Ren et al. (CHEOPS'25, an I/O
   characterization of NVMe offloading) — the last is cited by three of our ten and should be in the
   corpus if it is not.
