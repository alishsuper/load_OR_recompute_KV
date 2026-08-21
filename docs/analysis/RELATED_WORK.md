# Related Work — the full map

**Created 2026-08-20.** Every entry marked **[read]** was verified at source (paper or
repo) during this project; **[abstract]** = only the abstract checked; **[unread]** = do
not cite until read. This discipline exists because 2 of 9 tier claims were wrong on first
pass (PCR "DRAM-only", Tutti "needs GDS") — see CONTRIBUTION_OPTIONS §9.4.

Our system for reference: vLLM 0.26 stock OffloadingConnector, GPU 16 GiB → DRAM 65 GiB →
SSD 400 GiB, RAG workload, client-side idle-gated warming (no engine modification).

---

## 1. True three-tier peers (GPU / DRAM / SSD)

| work | what it is | relation to us | could our rules improve it? |
|---|---|---|---|
| **PCR** (2603.23049) **[read]** | prefix-tree cache + look-ahead LRU over the pending queue + **queue-based SSD→DRAM prefetch**; vLLM, RAG. ~15% avg TTFT, up to 2.47× | **nearest neighbour.** We reproduced its 1.87× and showed its eviction ≡ LRU (44 ms). It triggers prefetch on *queue depth* — the opposite of our measured optimum | **yes in principle** — its prefetch timing is the thing we measure to be backwards; no public code found, so the comparison stays analytical |
| **LMCache** (repo) **[read]** | production KV layer: CPU RAM + local disk + remote (Redis/Mooncake/S3/GDS); on vLLM. 3.7–6.8× vs vLLM *without KV reuse* | deployment SOTA; Tutti's own baseline | **PRIMARY TARGET — composition running next.** Our warming is client-side, needs zero LMCache changes; tier-mediation finding says its tier is exactly what warming needs |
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
| **KVDrive** (2605.18071), **DUAL-BLADE** (2604.26557), **CacheFlow** (2604.25080) **[unread]** | SSD-path engineering | cite-with-care only after reading |

## 3. GPU-only scheduling / eviction (adjacent, not peers)

| work | relation |
|---|---|
| **PEEK** (2607.02525) **[read]** | radix tree over pending queue, admits "cluster pioneers"; up to 7.9× TTFT on vLLM. **Single-tier, no prefetching, no idle-gating** (verified in full text). The TTFT-headline adjacent work we must position against, never race |
| **SAE-Cache** (2605.18825) **[read]** | online-learned semantic eviction, GPU-only; trails LRU 12–34% on single-turn workloads = in-the-wild instance of our compute-tax finding |
| **KVP** (2602.10238) **[read]** | per-head RL agents rank tokens for **lossy** deletion within one sequence; GPU-only; reward = future attention from offline traces. **Why RL works there and not here**: lossy ⇒ a real quality gradient exists; our lossless setting has only latency signal, whose ceiling we measured. Names multi-tier as its own future work |
| **EvicPress, ForesightKV, CacheTune** **[abstract/unread]** | compression+eviction line; engage only if a reviewer raises them |

## 4. RAG-axis caching

**RAGCache** (2404.12457) **[read]**: knowledge-tree cache over GPU+host RAM, PGDSF-family
eviction, 4× TTFT vs vLLM+Faiss — strongest classical prior on our workload axis.
**CacheBlend / PromptCache / TurboRAG / CacheGen** **[abstract]**: prefix/KV reuse
variants; cite as the reuse-generation background.

## 5. Agentic / client-side

**Keepalive Economics** (2607.19214) **[read]**: client-side prefix replay against provider
TTLs — closest *mechanism* to our warming, but no contention (elastic remote cache) and no
occupancy decision. **PBKV** (2605.06472), **KVFlow** **[abstract]**: workflow-step
prediction for agent caches.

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

## 8. The one-line competitor summary (for the meeting)

> Nearest neighbour **PCR** prefetches when the queue is full — we measure that to be
> backwards. Deployment SOTA **LMCache** is a tier our rule should compose with — being
> tested now. Headline-adjacent **PEEK** is single-tier and does not prefetch. Framing
> work **Meng et al.** proves transfers dominate but never asks whether to transfer.
> Everything else is either a different substrate (CXL, cluster, lossy) or unread.
