# LPC: Learned Prefix Caching for Efficient LLM Inference (NeurIPS 2025)

Dongsheng Yang, Austin Li, Kai Li, Wyatt Lloyd — Princeton · `reference_papers/lpc-learned-prefix-caching-neurips25.pdf` (23 pp
incl. checklist and appendices) · **[read: full text 2026-09-03; quotes grepped]** · **code: github.com/yangdsh/LPC** · vLLM main
(March 2025), Qwen3-32B-FP8 on one H100, 40 GB for KV + prefix cache; LMSys-Chat, ShareGPT, Chatbot-Arena with **synthetic timestamps**

> ### "The first learned method to perform LLM prefix cache eviction": a supervised continuation predictor drives GPU prefix-cache
> eviction in vLLM. Trained offline, hit ratio measured in the engine, TTFT and throughput derived from an emulated microbenchmark.
> GPU only, no tier, no decision. It is the cleanest published example of C4's "optimise the proxy, infer the metric".

| axis | answer |
|---|---|
| predictor | multilingual-e5-small (118 M, frozen) embeds the last 5 user prompts (256-token halves from each end) + turn count → 3-layer MLP → continuation probability p; MCC 0.28–0.39; *"The predictor is trained offline on historical data"* on a held-out half of each dataset, one model per dataset, daily retraining (~10 min) |
| eviction | min-heap on p decayed as p·e^(−Δt·scale) / (p·e^(−Δt·scale) + 1 − p), scale = 1/mean turn interval (10⁻² s⁻¹); shared blocks keep the max over conversations; evict the root |
| where | **vLLM's GPU prefix cache**; predictor costs 1 GB of HBM — *"we deduct 1 GB from LPC's prefix cache size in all evaluations"* (a fairness practice worth copying) |
| results | hit ratio +13–38 % (LMSys), +14–98 % (ShareGPT), +15–30 % (Arena) over LRU; 18–47 % smaller cache for LRU's hit ratio; closes 22–66 % of the LRU→Oracle gap |
| TTFT / throughput | **derived, not measured under the policy**: a prefill-only microbenchmark maps hit ratio to throughput — *"A hit ratio boost from 35 percent to 42 percent … leads to an increase in throughput from 10.01 req/s to 11.11 req/s"*, +11 % *"in an emulated environment"*; a hit cuts TTFT 42–75 % in the same microbenchmark |
| stated limits | *"our evaluation relies on workloads augmented with synthetic timestamps"*; LRU is the only baseline; one model family. RL caches (LeCaR, CACHEUS) noted as not transferable: *"these algorithms cannot be directly applied to LLM prefix caches"* |
| ceiling | an **Oracle** with perfect continuation knowledge bounds the eviction lane on **hit ratio** (Fig. 9) |

## What it means for us
- **C4 ("capture is not TTFT")**: LPC optimises hit ratio, measures hit ratio in the engine, and then *infers* TTFT and throughput
  from a hit-ratio→throughput curve. It never measures TTFT under its own policy. That is exactly the proxy→metric step our two
  inversions show breaking under a saturated tier. Cite it as the canonical case; note it is GPU-only, where the proxy still holds.
- **C3 (train/serve gaps)**: offline-trained on a held-out trace partition, deployed in vLLM — and it names *one* of our six gaps
  itself (arrival timing: synthetic timestamps). Credit that. It names none of the others (device state, contention, thermal,
  measurement traps, engine scheduling) and measures none. With LCR (online in-engine) and Wild (profiled in-engine) catalogued
  and the KVP forward pass complete, C3's evidence is now a completed search plus three characterised neighbours: re-grade
  WEAK → SUPPORTED, GAP (gap = LPC's partial naming must be credited; nobody measures the gaps).
- **C2 (priced ceilings)**: an oracle-ceiling framing exists in the eviction lane, on hit ratio, on the GPU. Ours is on TTFT, on
  a tier, across five lanes. Cite as precedent for the framing, distinguish the metric and the substrate.
- **Hybrid arm**: the predictor is supervised (embedding + MLP), not RL; "learned advice on top of a recency rule with decay" is
  again the shape (see LCR's LARU).

**Verdict for the ten:** not admitted (GPU-only eviction, no tier, no decision; the TTFT claim is emulated). Recorded in
`_considered`. Required citation in C3 and C4.
