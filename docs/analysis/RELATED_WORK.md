# Related Work — the full map

**Created 2026-08-20. Revised 2026-08-27** after a full-text pass over the 62-PDF
`reference_papers/` corpus (gitignored; see `reference_notes/INVENTORY.md` and the per-paper
notes beside it). Every entry marked **[read]** was verified at source (paper or repo) during
this project; **[abstract]** = only the abstract checked; **[unread]** = do not cite until read.
This discipline exists because 2 of 9 tier claims were wrong on first pass (PCR "DRAM-only",
Tutti "needs GDS") — see CONTRIBUTION_OPTIONS §9.4. **See §0 before writing any novelty sentence.**

Our system for reference: vLLM 0.26 stock OffloadingConnector, GPU 16 GiB → DRAM 65 GiB →
SSD 400 GiB, RAG workload, client-side idle-gated warming (no engine modification).

---

## 0. Claims this corpus retired (read first)

**Attribution, so nobody double-counts.** Two of the three rows below were **already** established
in `NOVELTY.md` before this pass: **IMPRESS** was found by the user and read at source (its
retraction wording is in NOVELTY §"Consequences — these wordings must change everywhere"), and
**MTDS** was read at source on 2026-08-26 22:55 ("it narrows us. Concede it first."). They are
restated here because this is the map people read first — **not** as new findings. The genuinely new
retirement from the 08-27 pass is **row 3 (PBKV)**, which had zero mentions in any project doc, plus
the **Cache-Craft** objection in §4 and the KVDrive/CacheTune full reads that close NOVELTY's
MUST-READ list.

| we used to say | what the corpus says | what remains ours |
|---|---|---|
| "**No one decides whether a hit is worth taking.**" *(already conceded in NOVELTY 08-26)* | **MTDS** (China Telecom, *Complex & Intelligent Systems* 12:104, Jan 2026) does exactly this — a Selective KV Cache Loader that classifies every request into Full Load / Partial Load / **No Load**, where No Load fires when "the transfer time for the match exceeds the recomputation time". Lossless, on vLLM, GPU+DRAM+SSD, A10-class GPUs | The **signal**: MTDS compares *this request's* load vs recompute in isolation, using a nominal-bandwidth model (`V/B_w`) it explicitly admits ignores setup overhead and chunking. Ours acts on **queue congestion**, on a **measured** transfer cost. And nobody bounds the decision against a **clairvoyant optimum** |
| "**An SSD hit being worse than recompute is a new observation.**" *(already retracted in NOVELTY)* | **IMPRESS** (FAST'25) states it in its abstract — "reusing them does not always reduce TTFT" — measures SSD→GPU I/O at **51–98% of TTFT**, and reports baselines whose I/O time "sometimes exceed[s] ReComp's TTFT". **MTDS** and **Cache-Craft** (SIGMOD'25) both state it too | The effect is now **co-citable, not novel**. What is ours is the **lossless** treatment (IMPRESS pays in dropped tokens) and the **quantified ceiling** |
| "**Idle-gating the warming is our insight.**" **← new on 08-27** | **PBKV** (2605.06472) argues it from our exact asymmetry — "a prefetch always pays its cost while the benefit materializes only when the prediction is correct" — and restricts prefetching to "otherwise-idle GPU space and PCIe bandwidth", gated to pure-decode batches, dosed as `Bandwidth × StepDuration` | PBKV is GPU↔DRAM only, engine-side, and never faces the tier asymmetry. It is **independent validation of our mechanism** and a powerful ally against PCR's queue-depth trigger — worth more to us as a citation than it cost us as a claim |

**Also retired:** the sentence "our substrate is vLLM's shipped stack, therefore not a strawman" needs
LMCache's own words attached — their paper says vLLM's built-in CPU offloading uses "per-layer and
per-16-token transmission and is unable to fully utilize the loading bandwidth". That helps us (it is
third-party evidence the shipped path is improvable) and disciplines us (part of any win is
transfer-efficiency headroom someone else already named).

### ⚠ The best citation in the corpus, found on the 08-27 full read: LMCache asks for our rule

LMCache's own paper (2510.09665, §8.4) — the deployment SOTA, the system we compose with:

> *"the **loading delay may even surpass the prefill delay**, particularly when the input context is
> short or model is small … **Thus, adaptive decisions between KV cache loading and prefilling need
> to be made** when KV cache resides in a remote storage server."*

And §8.7 **measures the crossover**: at 32 Gbps, loading beats prefill *only above 256K tokens*; at
64/128 Gbps it always wins — *"LMCACHE's KV cache loading **should be adaptive**"*. They name the
mechanism, measure the crossover, and do not implement the rule. **This supersedes KVP's future-work
line as our "the field names this gap" citation** — it is on our exact axis, from the incumbent.

Two disciplines it imposes: (a) their §8.8 lesson runs the *other* way — Company C gets **22–32%
lower TTFT** loading from a ~1 GBps object store — so scope our claim to *where* the hit fails to pay;
(b) their prefill is measured on **B200**, where prefill is fast. On 3090s prefill is slow, which
favours the *cache*. Say that first: our hardware is favourable to loading and we still find regimes
where it loses.

**The defensible one-sentence contribution after this pass:**

> The fetch-or-recompute decision exists in the literature as a nominal-bandwidth heuristic (MTDS) and
> as a lossy token diet (IMPRESS); the idle-gated prefetch exists as an agent-workflow heuristic
> (PBKV). **We measure what these decisions are actually worth — against a clairvoyant bound, on a
> measured rather than modelled transfer cost, on the tier where the asymmetry is largest — and we
> show that the field's two answers to prefetch timing (PCR: when busy; PBKV: when idle) disagree,
> and which one the hardware supports.**

---

### ⚠⚠ THE TWO CLOSEST WORKS — read both before writing any contribution sentence (added 2026-09-02)

They are closest for **opposite** reasons, and they do not overlap. Cake is nearest by **substrate and
question**; MTDS is nearest by **mechanism**. Our position sits between them.

| | **Cake** — *Compute or Load KV Cache? Why Not Both?* | **MTDS** — Selective KV Cache Loader |
|---|---|---|
| cite | Jin, Liu, Zhang, Mao (Michigan) · **ICML 2025**, PMLR v267 · arXiv 2410.03065 | China Telecom · *Complex & Intelligent Systems* 12:104, Jan 2026 |
| substrate | **extends LMCache + vLLM, ~1,000 LOC** — the same composition point we use | vLLM, GPU+DRAM+SSD, 4× A10 |
| tiers | GPU ~2 TB/s → CPU ~25 GB/s → **disk 0.5–4 GB/s, ~26 TB** | GPU + DRAM + SSD in the box — but **the loader prices only the DRAM→GPU PCIe hop**; the SSD is the eviction sink and never enters Eq. 9 (full re-read 09-02) |
| the decision | **never decides.** Bidirectional scheduling: compute forward from the first chunk, load backward from the last, meet in the middle | **decides.** Full Load / Partial Load / **No Load**, where No Load fires when transfer time exceeds recompute time. Lossless |
| signal | none — it is a scheduler | **nominal PCIe-bandwidth model** (`T_saved ≤ V/B_w`, `B_w` = PCIe), which they admit ignores setup and chunking overhead. Declines a **DRAM** hit under PCIe contention, never an SSD hit under saturation |
| result | 2.6× TTFT vs compute-only and I/O-only | TTFT −25–31%; beats vLLM, Mooncake **and** LMCache — attributed by the authors to *hit rate*; the loader's own value is never isolated |
| ceiling | **none** — says "optimal" seven times and proves nothing: no bound, no oracle, the merge point is emergent. (The "does not formulate a theoretical optimality bound" sentence quoted here before 09-02 is **not in the paper** — a summariser wrote it; corrected on the full read) | none |
| code | **not published** (checked PMLR + OpenReview, 09-02) | not published |
| eval regime | **the disk does not exist**: a delay simulator pauses each chunk transfer for size/bandwidth (§5.1), 7–100 Gbps; **every KV precomputed** (100 % hits, no writes); GPU share emulated by token budget; 4K–16K contexts on 2×A100 / H100 | 4× A10 24 GB, 64 GB DRAM, 2 TB SSD |

**Cake's own limitations section names our rule as future work** — the second incumbent to do so after
LMCache §8.4/§8.7:

> *"There is a single scenario where Cake underperforms compared to compute-only methods … **when the
> sequence is short**."*
> *"For future work … **If one resource significantly outperforms the other, Cake could adaptively fall
> back to a single-resource mode**, utilizing only the more efficient resource to minimize overhead."*

**And Cake's own tables lose on both sides** (full read 09-02): Table 4, 2×A100 at 7 Gbps / 100 % —
**0.99×** vs compute-only at 4k and parity across the row; Table 5, GQA models at 16k — **0.98×** (Llama-3.1-8B)
and **0.80–0.99×** (Llama-3.1-70B) vs I/O-only. §5.4 prescribes the fallback a second time. Its gain over
the *better* single resource is ≤2× by construction and runs 0.80–2.0× in its grid: **choose first (ours),
split only when balanced (Cake)** — complementary, not competing.

**What remains ours against both:**
1. **The signal.** Cake does not decide; MTDS decides on a nominal model. We decide on **measured
   congestion**.
2. **The ceiling.** Neither bounds the decision. C2's priced lanes — and lane 4 in particular — are
   unclaimed by either.
3. **A real saturated device.** Cake never touches a device (simulated delay, 100 % precomputed hits, no
   writes); MTDS has a 2 TB SSD in the box but its decision never looks at it — the loader prices the PCIe
   hop, and the SSD is only where evictions go. We saturate a real consumer NVMe at a 400 GB working footprint, where the wait is
   CPU-bound and the tail explodes (p99 5.9 → 61–78 s), and we destroyed a drive establishing it.

**Discipline this imposes:** never write "no one decides whether a hit is worth taking" (MTDS does — a DRAM hit, on PCIe; say "no one declines an SSD hit on a measured device signal" instead) and
never write "no one has considered compute-versus-load" (Cake's title is exactly that). The defensible
sentence is about the **signal** and the **bound**, not the existence of the question.
See `reference_notes/cake-2410.03065.md` and `reference_notes/mtds-s40747-2026.md`.

## 1. True three-tier peers (GPU / DRAM / SSD)

| work | what it is | relation to us | could our rules improve it? |
|---|---|---|---|
| **PCR** (2603.23049) **[read]** | prefix-tree cache + look-ahead LRU over the pending queue + **queue-based SSD→DRAM prefetch**; vLLM, RAG. ~15% avg TTFT, up to 2.47× | **nearest neighbour.** We reproduced its 1.87× and showed its eviction ≡ LRU (44 ms). It triggers prefetch on *queue depth* — the opposite of our measured optimum | **yes in principle** — its prefetch timing is the thing we measure to be backwards; no public code found, so the comparison stays analytical |
| **Cake** (ICML'25, arXiv 2410.03065) **[read full 09-02]** | *"Compute or Load KV Cache? Why Not Both?"* — **extends LMCache + vLLM (~1,000 LOC)**; GPU/CPU/**disk**; bidirectional scheduling computes forward from the first chunk while loading backward from the last until the pointers meet. 2.6× TTFT vs compute-only and I/O-only | **closest by substrate and question.** It answers "why not both?" by *never deciding* — and its own limitations concede both loses "when the sequence is short", proposing our adaptive fallback as FUTURE WORK (twice: §5.3, §5.4). Claims optimality, proves no bound; the disk is a **delay simulator** (§5.1) with every KV precomputed; loses **0.99×** vs compute-only at 4k/7 Gbps and **0.80–0.98×** vs I/O-only on GQA models (Tables 4–5) | **no public code** (PMLR + OpenReview checked 09-02), so the comparison stays analytical — and reimplementing a scheduler to beat it is a losing move. Cite as the parallelism baseline and separate on regime |
| **MTDS** (Complex & Intell. Syst. 12:104, 01/2026) **[read full; quotes verified 09-02]** | GPU+DRAM+SSD on **vLLM** (the loader prices only the DRAM→GPU PCIe hop; the SSD is an eviction sink absent from its cost model); a *Selective KV Cache Loader* predicts load time vs recompute time per request and picks Full Load / Partial Load / **No Load**. Lossless. 4× A10 24 GB, 64 GB DRAM, 2 TB SSD; beats vLLM, Mooncake **and** LMCache. TTFT −25–31% | **nearest neighbour on the decision axis** — the one paper that declines a hit. Cold-start rule is `T_saved ≤ V/B_w`, a *nominal* PCIe model they admit ignores setup and chunking overheads | **no code published.** Their Eq. 9 rule is ~10 lines against our harness — run it as an arm beside our rule and the Belady bound |
| **HBF Sucks?** (arXiv 2608.11668, 08/2026) **[read full 09-02]** | *"A faster storage device should make serving faster. We find the opposite."* Swaps the SSD tier of a Mooncake-style offload stack for package-local High-Bandwidth Flash — **in simulation** (TokenSim + 3D-ICE, 8× H100/B200, four 2-h Qwen-Bailian traces, 2028–2030 hardware). E2E 2–5.5× worse; **writes outnumber reads on every trace (1.14–4.90× by bytes)**; thermal limit binds at 202 GB/s per stack; wears out at 0.56× the SSD pool. Bounds the **device-speed lever** (ΔT/T ≤ f, f≈1 % of E2E) | **corroboration, not competition.** Its three findings on the write side are our T21 / keeper / cool-down motivations measured elsewhere, and its synthesis names *reuse-aware admission, write budgeting, thermal-aware coordination* as required and builds none. Its SSD pool is 55–219 GB/s — never a bottleneck, so it has no per-lookup wait and no decision. ⚠ a reviewer may quote "f≈1 %" against "tier I/O matters": that is an E2E number (its own Fig. 4 has TTFT 2.65× worse); ours is TTFT on a 1.2–3.3 GB/s device | **yes, all three** — it is the paper that says so. Not runnable (simulated, projected hardware); cite for the write/read ratio, the thermal ceiling, and the "fixed-bandwidth scheduler mispredicts" sentence against nominal models |
| **IMPRESS** (FAST'25) **[read full; quotes verified 09-02]** | GPU+CPU+disk prefix KV store; loads only *important* tokens. Built on **FlexGen** with **pre-warmed caches** — single-stream, no arrival process, no queue; 2 TB Intel SSD at ~5 GB/s and the hit still loses to recompute. 1× A100 80 GB, OPT-6.7B/13B/30B. 1.2–2.8× TTFT, <1% accuracy drop | co-citation for claim 1: measures SSD→GPU I/O at **51–98% of TTFT** and reports baselines exceeding recompute. **Lossy** — buys the win with token retention of 25–50% | not directly; it is the lossy answer to our question |
| **Cache-Craft** (SIGMOD'25, Adobe) **[read full; quotes verified 09-02; SSD is 16 GB/s, load/queue 8 % at high load]** | GPU+CPU+SSD chunk-cache store for production RAG; **layer-wise preloading** with depth `L_p = f(1 − T_prefill/T_load)`. 8× A100, LLaMA-3-8B/70B. −51% redundant compute vs prefix caching | **the sharpest objection to us:** it hides the SSD load rather than declining it, and reports beating recompute even "when the system is idle". Note their masking is paid out of *queue slack* — the resource that vanishes under the congestion our rule keys on | no code; the defence is scope (stock vLLM path) + the congestion regime |
| **LMCache** (repo + paper 2510.09665) **[read full; quotes verified 09-02]** | production KV layer: CPU RAM + local disk + remote (Redis/Mooncake/S3/GDS); on vLLM **and SGLang**. Paper evaluates **v0.3.6**; its one low-bandwidth arm is a **15 Gbps remote server (§8.4) = 1.9 GB/s, our SSD tier's bandwidth** — and that is where it calls for the adaptive rule. Connector API has a **defer** lever (`get_num_new_matched_tokens` → None, re-queue) but no **decline** lever. Paper: 1.9–8.1× TTFT, 2.3–14× query rate vs vLLM's *own* CPU offloading, on **8× H100 with 500 GB DRAM — no SSD arm** | deployment SOTA; Tutti's own baseline. Its paper calls stock vLLM offloading "per-layer and per-16-token … unable to fully utilize the loading bandwidth" — cite this for why our substrate is improvable | **PRIMARY TARGET — composition running next.** Our warming is client-side, needs zero LMCache changes; tier-mediation finding says its tier is exactly what warming needs |
| **Mooncake** (2407.00079 + repo) **[abstract+repo]** | disaggregated KVCache pool over cluster CPU/DRAM/SSD; production (Kimi) | production anchor citation | in principle yes (it exposes a store our warming would populate) — but multi-node; **not runnable on one 2×3090 box** |
| **Bayesian multi-tier** (2604.26968) **[read]** | 6 tiers, Beta-conjugate reuse prediction | closest "predictive multi-tier management" — but its end-to-end numbers are **analytical projections**; we measure | nothing to run |

## 2. Partial-tier / characterization

| work | tiers | relation |
|---|---|---|
| **Tutti** (2605.03375) **[read]** | GPU↔SSD, bypasses DRAM; −78.3% TTFT vs GDS-LMCache; **needs no GDS** | the direct rebuttal to claim 1 ("SSD fetch can be made fast") — which is why claim 1 is scoped to the stock path and the crossover sweep matters. Code availability unknown |
| **HyMCache** (2607.18141) **[read]** | CXL DRAM+SSD hardware rack | prefetches an **arrived** request's own prefix (reactive, no speculation); flushes writes "when read pressure is low" = our idle-gating hard-coded at device level. Complementary; needs CXL hardware |
| **Meng, Lee & Zhang** (2601.19910) **[read]** | GPU+DRAM, GQA | defines κ_crit; 99% of latency on transfers, GPUs at 28% TDP; **never tests the recompute counterfactual**; §7 proposals unimplemented. **Our framing citation, not a competitor** |
| **HotCarbon '26** (Mao & Zhou) **[read]** | GPU+DRAM, energy | offloading saves energy above ~90% KV-utilization threshold; assumes offloading *avoids* recompute; GQA only |
| **CHEOPS '25** (Ren et al.) **[read-summary]** | model+KV → NVMe | pure I/O characterization (block sizes, libaio vs POSIX); no policy, no recompute comparison |
| **KVSwap** (2511.11907) **[unread]** | on-device disk offloading | flagged, unread |
| **KVDrive** (2605.18071) **[read full; quotes verified 09-02]** | GPU HBM + DRAM + **SSD** | the strongest three-tier system in the corpus, and **not a competitor** — it is *decode-side* (sparse critical-entry fetch per decoding step) and measures **throughput**, not TTFT. Lossy. L20 / H20 / **RTX 4090**. Up to 1.74×. See the decode-vs-prefill split below |
| **CacheTune** (2605.24022) **[read full; quotes verified 09-02]** | GPU+CPU+**SSD/HDD** | *hardware-aware adaptive recomputation ratio*: "HDD-based reuse benefits from a larger recomputation ratio, since direct reuse can make I/O the dominant cost". **2.34–2.36× TTFT on I/O-bound SSD/HDD.** Evaluated on 2× A100-40GB (HDD) and **2× RTX 4090-24GB (SSD)** — the closest hardware match to our box. Lossy (PIC line): the ratio is spent on cross-chunk quality, and is chosen per *medium* (static) not per *request* (dynamic) |
| **DUAL-BLADE** (2604.26557), **CacheFlow** (2604.25080) **[unread]** | SSD-path engineering | not in `reference_papers/`; cite-with-care only after reading |

**The split that retires the "multi-tier KV is already solved" objection.** Two different problems
share the phrase:

> **Decode-side offloading** (KVDrive, InfiniGen, the sparse-attention line) moves *one sequence's own*
> KV between tiers, every decoding step, to fit a long context. The question is "which entries do I
> need next?" — a *sparsity* question — and **recompute is not available**, because those tokens are
> already generated.
>
> **Prefill-side prefix/document reuse** (ours, PCR, MTDS, IMPRESS, RAGCache, Cache-Craft, LMCache)
> moves *another request's* KV between tiers, once, before prefill. The question is "is this hit worth
> taking?" — an *admission* question — and **recompute is always available**, because prefill can just
> run.

The recompute alternative is what lets a cached block have **negative** value in our setting and
structurally non-negative value in theirs. It is also why the classical flash-admission transfer (§6)
applies to us and not to them.

## 3. GPU-only scheduling / eviction (adjacent, not peers)

| work | relation |
|---|---|
| **PEEK** (2607.02525) **[read]** | radix tree over pending queue, admits "cluster pioneers"; up to 7.9× TTFT on vLLM. **Single-tier, no prefetching, no idle-gating** (verified in full text). The TTFT-headline adjacent work we must position against, never race |
| **SAE-Cache** (2605.18825) **[read]** | online-learned semantic eviction, GPU-only; trails LRU 12–34% on single-turn workloads = in-the-wild instance of our compute-tax finding |
| **KVP** (2602.10238) **[read]** | per-head RL agents rank tokens for **lossy** deletion within one sequence; GPU-only; reward = future attention from offline traces. **Why RL works there and not here**: lossy ⇒ a real quality gradient exists; our lossless setting has only latency signal, whose ceiling we measured. Names multi-tier as its own future work |
| **The GPU-only eviction line** **[read]** | H2O (2306.14048), StreamingLLM (2309.17453), SnapKV (2404.14469), LOOK-M (2406.18139), LaProx (2605.07234), AnDPro, VASE (2606.03928), ChunkAttention (2402.15220). All lossy, all single-tier, all scoring token importance. **This line is the structural proof the advisor asked for**: learned scoring works there because a *quality gradient* exists (AnDPro holds 96% accuracy at a 3.44% budget); our lossless decision has no quality dimension at all and only a latency signal whose noise floor (±2–2.5 pp) is comparable to the effect size. See `reference_notes/gpu-eviction-line.md` |
| **EvicPress, ForesightKV** **[abstract/unread]** | compression+eviction line; engage only if a reviewer raises them. **CacheTune was mislisted here — it is a multi-tier SSD/HDD TTFT system; moved to §2** |

## 4. RAG-axis caching

Two lines share the "RAG KV cache" name. **Tier-serving** (where a document's KV lives and what
happens on a hit) is our axis. **Reuse-generation** (how to reuse a chunk's KV out of position, by
recomputing some tokens) is background: every paper in it changes the model's output. Checked
08-27 on the labmate's list; full-text reads are marked.

| work | what it does | tiers | lossless? | decides fetch-vs-recompute? | code | relation to ours |
|---|---|---|---|---|---|---|
| **RAGCache** (2404.12457 → ACM TOCS) **[read]** | per-document KV in a knowledge tree; PGDSF eviction (clock + freq × cost ÷ size); speculative pipelining overlaps vector search with prefill; Mistral-7B, LLaMA2-7B on one A10G | GPU + host DRAM (192 GiB). **No SSD/disk anywhere in the paper** | yes | no — always loads | none | strongest classical prior on our workload; decides *what to keep*, we decide *whether to fetch*. Slide 3b of the 08-28 deck |
| **Shared RAG-DCache** (2504.11765) **[HTML read]** | per-document KV on a disk shared by several LLM instances; a generator prefetches KV for queries that have waited in the queue past a threshold; custom engine (not vLLM); OPT-1.3B/2.7B/6.7B and Llama-3.2-1B on 2× RTX 2080 SUPER (8 GB), 970 EVO NVMe | GPU + CPU RAM + NVMe — **the only one of the six with a real disk tier** | **no**: documents are encoded independently, "we do not calculate cross-attention between the documents"; accuracy below plain RAG at top-k > 1 | no — always loads; asserts load + cached prefill is "typically much less" than prefill | none | nearest thing to a "multi-tier RAG KV cache with SSD". Reports its own caching "sometimes incurred overhead that offset its benefit" when one GPU is shared (295 s vs 208 s), attributed to GPU saturation, not to the tier. 12–29% gains on 1–7B models on 8 GB cards; no fetch-or-recompute rule; no architecture comparison |
| **CacheBlend** (2405.16444, EuroSys'25) **[HTML read]** | position-independent chunk reuse; recomputes 5–18% of tokens per layer for cross-chunk attention; the recompute ratio is chosen so T_recompute = T_load, which hides slower storage; Mistral-7B, Yi-34B, Llama-70B on A40, NVMe at 4.8 GB/s | GPU + CPU RAM + NVMe | near: ≤ 0.002 F1 / Rouge-L loss, not bit-identical | partly — picks *how much* to recompute to hide the load; never declines a load | in LMCache | prior art for "recompute against load time", but the recompute is for **quality**, sized to the load, and **in addition to** the load. Ours recomputes **instead of** loading, for the **queue's latency**, on a congestion signal |
| **CacheClip** (2510.10129) **[HTML read]** | CacheBlend line; a 135M auxiliary model picks the tokens to recompute; Qwen2.5-14B on L20 | GPU (+ CPU for the aux model); no disk | no (79–95% of full-attention quality at 20% recompute) | no | none | reuse-generation; not a tier system |
| **QCFuse** (2604.08585, 03/2026) **[HTML read]** | CacheBlend line on SGLang; query-centric token selection, 40% recompute; Llama3.1-8B, Qwen3-8B, Mistral-7B on one A100 | precomputed KV on SSD, anchor tokens in CPU RAM | no (≈ full computation at 40% recompute) | no — loads unconditionally | not stated | reuse-generation; stores on SSD but never asks whether the load pays |
| **SubGCache** (2505.10951) **[HTML read]** | graph-RAG: clusters queries, precomputes the KV of one representative merged subgraph per cluster and reuses it for every query in the cluster; Llama-3.2-3B, Llama-2-7B, Mistral-7B, Falcon-7B on 2× A100 | GPU only | no — the context itself is swapped for the cluster's representative | no | none | different problem: changes what the model reads |
| **Beyond RAG / task-aware KV compression** (2503.04973) **[HTML read]** | compresses the corpus KV 30× task-aware and reasons over it instead of retrieving; Llama-3.1-8B, Qwen2.5-7B | not a serving paper; no tiers, no loading discussed | no (lossy compression) | no | none | orthogonal: replaces retrieval, not caching |

**What the six add up to.** None **of these six** decides whether a hit is worth taking — a claim
that must now be stated with that scope, because **MTDS (§1) does**, outside this set. The one with a real
SSD tier and a serving loop (Shared RAG-DCache) loads unconditionally, on 1–7B models and 8 GB
GPUs, and reports its own overhead offsetting its benefit without naming the tier as the cause.
The CacheBlend line is the closest *phrase* ("recompute vs load") but recomputes for quality,
sized to hide the load, never instead of it. **PromptCache (2311.04934), TurboRAG (2410.07590),
CacheGen (2310.07240), KVLink (2502.16002), REFRAG (2509.01092), ProphetKV (2602.02579), Native-PIC
encoder (2602.01519), CAG (2412.15605)** **[read — see `reference_notes/pic-reuse-generation-line.md`]**:
same reuse-generation background. Two cautions from that pass — **REFRAG is from Meta and headlines
30.85× TTFT**, so apply the PEEK rule and never race a TTFT number; and **KVLink requires training**,
which is the line's endpoint and the thing a serving-layer contribution must stay clear of.

**The pipelining objection, and our answer.** The strongest systems response to claim 1 is not to
decide — it is to *hide*. **Cache-Craft** (SIGMOD'25) sets preload depth from `1 − T_prefill/T_load`
and drives SSD overhead from 0.32 s to 0.12 s, claiming it beats recompute even "when the system is
idle". **FusionRAG** (SIGMOD'26, DISK–CPU–GPU, 4× L20 + 7 TB NVMe) removes GPU idle by overlapping
I/O with compute. **LayerKV** (via the 2603.20397 survey) picks how many layers to keep on the GPU so
that `offload time ≤ prefill time`. A reviewer will say the problem is an engineering one, already
solved.

Three-part answer, all of it citable:
1. **Scope.** Our ceiling is measured on vLLM's shipped `OffloadingConnector`, which LMCache's own
   paper describes as per-layer, per-16-token, and bandwidth-underutilising. The gap is an
   implementation gap in the stack people actually run — which is what makes it worth fixing.
2. **Bandwidth, not time — the queue-slack rebuttal is dead, do not use it.** Cache-Craft
   **explicitly anticipates it**: *"For higher loads, the queue time can completely mask the loading
   time, even from the SSD."* Their reasoning holds on its own terms — queue wait grows with load, so
   there is *more* wall-clock time to hide a transfer in. What their argument omits is that
   concurrent preloads contend for one SSD→GPU path: masking improves only if queue time grows
   faster than per-request available bandwidth falls, and the hidden traffic still competes with
   executing prefills (our claim-2 externality). **The literature already disagrees with itself here**
   — IMPRESS (FAST'25) reports AS-like disk reuse at p99 **9.3 s vs ReComp's 3.9 s** and says disk
   reuse *"may fail under heavy request loads"*, while Cache-Craft (SIGMOD'25) says load makes
   masking better. **That contradiction is ours to settle, and it is a measurement, not an argument.**
3. **Their hot set fits in GPU memory — the better scoping argument.** Cache-Craft's own workload
   data: 85% of Sys-X requests hit **13.5% of chunks**, a stable **119 GB** hot set inside a **135 GB**
   free GPU budget on 4× A100-80GB. Their SSD numbers describe a cold tail. Our regime (16 GiB GPU,
   working set ≫ GPU) is where the tier decision binds, and by their own data it does not bind for them.
4. **They are lossy; we are not.** Cache-Craft's headline is quoted at 30% recompute and **~90% of
   base ROUGE F1** — roughly 10% quality loss. We have no such currency, so hiding is our only
   alternative to deciding, and hiding has a bandwidth ceiling.
5. **And Cache-Craft does decline loads — badly.** *"If the caches are available in GPU memory when
   the request is ready to be executed, Cache-Craft uses it; otherwise, it defaults to prefill from
   scratch."* That is a **deadline miss**, not a choice: it never declines to *start* the transfer, so
   a miss pays the bytes **and** the recompute. The strongest argument for deciding before spending
   the bandwidth rather than after.

## 5. Agentic / client-side

**Keepalive Economics** (2607.19214) **[read]**: client-side prefix replay against provider
TTLs — closest *mechanism* to our warming, but no contention (elastic remote cache) and no
occupancy decision.

**PBKV** (2605.06472) **[read — was `[abstract]`, and that under-read was costly]**: prediction-based
KV management for dynamic agent workflows, 8× A6000, 1.85× over LRU. **It is the closest published
work to our idle-gated warming, and it argues for it from our exact asymmetry:**

> "Conservative prefetching is motivated by the asymmetry that **a prefetch always pays its cost while
> the benefit materializes only when the prediction is correct**. PBKV therefore **restricts
> prefetching to otherwise-idle GPU space and PCIe bandwidth**."

Mechanically: never evicts active cache for a prefetch; activates prefetching **only on pure-decode
batches** (>90% of batches); doses the transfer as `S_bw = Bandwidth × StepDuration` from runtime
averages — the same shape as our `pcie_dose` budget. **What it gives us is worth more than what it
costs**: an independent group reaching the same design on a different workload, and a citable ally
against PCR. The literature now openly disagrees about prefetch timing — **PCR prefetches on queue
depth (when busy), PBKV prefetches only when idle** — and our measurement is the arbitration. It has
**no SSD tier**, so it never meets the tier asymmetry, and it is engine-side where we are client-side.
**KVFlow** **[abstract]**: workflow-step prediction for agent caches.

## 6. Classical flash-cache admission (the prior art for our store-admission result)

**Flashield** (NSDI'19), **CacheLib**, **CacheSack** (ATC'22), **Baleen** (FAST'24)
**[read-summaries]**: learned/counted admission to protect flash. Our `touch>=3` result is
a domain *transfer*; the domain difference is the **recompute alternative** (their misses
must be fetched; ours can be recomputed, so cached-block value can be negative).

---

## 7. Which systems could we actually improve, besides LMCache?

Criteria: has a tier our client-side warming can populate · accepts stock API traffic ·
code runnable on 2×RTX 3090.

| target | verdict |
|---|---|
| **vLLM + stock OffloadingConnector** | **already done — and worth stating in the paper.** Our substrate IS vLLM's official offloading stack; trough improved it 48.4% pre-v4 (re-measuring on the healthy tier this weekend) with zero engine changes — and v4 adds two root-caused fixes to this stack's shipped tiering. That is a system people run today |
| **LMCache** | primary external target (composition queued) |
| **SGLang HiCache** | **the best second target**: hierarchical (DRAM/disk) cache in SGLang, open source, single-node, OpenAI-compatible API — our client harness points at it unchanged. Cost ≈ LMCache's (separate venv + 3 arms) |
| Mooncake | in principle, but needs a cluster — cite, don't run |
| PCR | no public code found — analytical contrast only |
| Tutti / HyMCache | code unknown / CXL hardware — cite and scope |

**Is LMCache alone enough?** For the paper's claim, *nearly*: "improves stock vLLM
offloading (48.4%) **and** composes with LMCache (+X%)" is already a two-system
demonstration, because our own baseline is not a strawman — it is vLLM's shipped stack.
A third point (SGLang HiCache) would upgrade "works on two vLLM-family stacks" to "works
across serving engines", which is the difference between a good evaluation and an
unarguable one. Recommended: run LMCache; run HiCache only if it lands cleanly in a day;
never claim beyond what ran.

## 8. The one-line competitor summary (for the meeting) — rewritten 08-27

> **MTDS** already declines a hit when its *modelled* transfer time beats recompute — on vLLM, on
> A10s — so the decision is not ours; **what it is worth**, measured against a clairvoyant bound and a
> *real* transfer cost, still is. **IMPRESS** (FAST'25) and **Cache-Craft** (SIGMOD'25) both report
> that an SSD hit can lose to recompute; IMPRESS pays with dropped tokens, Cache-Craft hides the
> load in queue slack — neither option exists for us under congestion, losslessly. The field
> contradicts itself on prefetch timing — **PCR** fires when the queue is full, **PBKV** only when the
> system is idle — and we measured which way the hardware votes. **LMCache** is the tier we compose
> with, and its own paper says the stock vLLM offload path wastes bandwidth. **KVDrive** and the
> offloading line are decode-side sparsity, a different question with no recompute alternative.
> **PEEK** and **REFRAG** own the TTFT headlines; we never race them.

## 9. Papers named by this corpus that we do not have

From reference lists and survey sections during the 08-27 pass. Ranked by what they would change.

| paper | why | named by |
|---|---|---|
| **AttentionStore** | stores KV on local disk and **pre-loads into CPU memory from the scheduler's predictions of future requests** — after PCR, the closest prior work on *prefetch timing*, and IMPRESS says it is **not open-source** and had to be reimplemented | IMPRESS [5] |
| **LayerKV** | keeps the minimum layers on GPU such that `offload time ≤ prefill time`, plus an **SLO-aware admission scheduler** — a load-vs-compute inequality used for placement | 2603.20397 survey [24] |
| **InfiniGen** | predictive prefetching CPU→GPU using an approximate next-layer query vector; the canonical decode-side speculative prefetch | 2603.20397 survey [23] |
| **EPIC** / **KVShare** | named as SOTA position-independent reuse by ProphetKV and CacheSlide; we cite the line but have neither | ProphetKV, CacheSlide |
| **INF2** | computational-storage SSDs (FPGA near storage) computing attention next to the KV — the hardware endpoint of "don't move the bytes" | 2603.20397 survey [25] |
| **MemServe** | listed beside Mooncake/LMCache as production tiered KV serving | Kareto 2603.08739 |
| **ContextCache** | the PDC exemplar CacheSlide positions against | CacheSlide |
| **ReComp** | the "recompute everything" baseline IMPRESS compares to | IMPRESS [35] |

**Already flagged elsewhere and still missing:** KVSwap (2511.11907), DUAL-BLADE (2604.26557),
CacheFlow (2604.25080), Mooncake (2407.00079, we have repo + abstract only), HyMCache (2607.18141),
PEEK (2607.02525), SAE-Cache (2605.18825), Keepalive Economics (2607.19214) — several of these are
cited above as **[read]** from HTML/source rather than from a PDF in the folder.
