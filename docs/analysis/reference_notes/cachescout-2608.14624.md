# CacheScout: Learning Agent Execution for KV-Cache Management in Agentic Serving (arXiv 2608.14624, Jul 2026)

Rui Zhang, Chaeeun Kim, Shaoting Feng, Kuntai Du, Yuhan Liu, Yi Zhong, Cheng-Wei Ching, Junchen Jiang, Liting Hu — UC Santa
Cruz, U. Washington, **U. Chicago (the LMCache group)** · `reference_papers/cachescout-2608.14624.pdf` (14 pp) ·
**[read: full text 2026-09-02; quotes grepped]** · vLLM v0.11 (V1), ~2,300 LOC runtime + 800-line patch; "will be open-sourced"

> ### A GPU-tier eviction + idle-time prefetch runtime for multi-agent serving, driven by an online Markov model of which agent
> runs next. No SSD decision. It matters to us for two sentences it proves on its own hardware: ungated prefetch hurts, and a
> learned eviction score should carry the reconstruction cost.

| axis | answer |
|---|---|
| problem | recurring agent "anchors" (system prompt + tools + few-shot) are 53–62 % of prompt tokens and are reused 49–173× each, yet LRU evicts them while other agents run |
| learner | **online first-order Markov chain** over agent dispatches; the agent is fingerprinted from the request's own prefix-block hashes, no framework cooperation; 76–86 % top-1 next-agent accuracy within 50 dispatches; state < 25 KB; hot path < 8 µs P99 |
| eviction | survival score = (p̃_surv + δ)·e^(−λ·age)·\|b\| — reuse probability × recency × **reconstruction cost**, *"additionally preferring blocks whose contents are already resident in the CPU tier"*; degrades toward LRU when execution is unpredictable |
| prefetch | a **warmup request** (the predicted agent's anchor, max_tokens=1) issued *"during idle periods between requests"*, through the normal prefill path; reloads from the external CPU/disk pool when present, else recomputes; **gated** on the predictability metric R ≥ R_min plus a rate limit |
| tiers | GPU cache; *"reuses vLLM's existing LMCache and CPU offloading infrastructure without modification"* (Fig. 6 shows CPU + disk pools). No fetch-vs-recompute decision, no admission, no SSD measurement |
| results | Llama-3.1-8B on 8× RTX PRO 6000: hit rate +10–18 pp (to 81–85 %), mean TTFT −18–45 %, per-turn −29–38 %, peak throughput +19–57 %; Qwen3-235B-A22B on 4× H200: TTFT −33–54 % on SWE-bench. **Ablation: eviction gives 18–22 pp of the hit rate; prefetch alone adds ≤ 1 pp**; combined, prefetch adds −28 % per-turn on GAIA |
| the gate result | *"disabling the gate increases per-turn latency by up to 22 % at small cache sizes because unnecessary background warmup competes with foreground inference for GPU resources"* (Fig. 14b) |
| baselines | vanilla vLLM; Continuum (TTL pinning); names PBKV [51] as "offline per-workload neural predictor, reuse only within one workflow execution" |

## What it means for us
- **C7 (the inversion; prefetch timing)**: a fourth idle-window prefetcher (PBKV, MORI, LLM-Prefetch, CacheScout), and the
  first to *ablate its own gate*: ungated prefetch costs up to 22 % latency under memory pressure. Their resource is GPU compute
  and HBM, ours is the SSD; the shape of the result is the same — prefetch that ignores contention loses. Cite beside the gate arm.
- **Part B / admission (C2's store lane)**: their eviction score multiplies reuse probability by the **recompute cost paid if
  the reuse misses** and prefers blocks already resident below — the cost asymmetry inside an eviction score, on the GPU tier.
  Our store-admission result is the same asymmetry one tier down; name them as the GPU-tier precedent.
- **C6 (lever survey) / the hot-path budget**: *"spending milliseconds to make a better cache decision would easily cost more
  than the prefill computation it saves"* — their reason for a counter, not a model. Same conclusion as LCR (GBDT on CPU) and
  as our optimizer finding; three independent groups now say the learner must be sub-millisecond and off the critical path.
- **C3**: in-engine online learning again (a counter this time, not a model); no gap named. Cite with LCR.
- **LMCache focus**: this is the LMCache group's own agentic-axis work on vLLM v0.11. It composes with LMCache and does not
  touch the SSD tier — our adaptive-loading gap stays open (see memory `lmcache-novelty-check-0902`).

**Verdict for the ten:** not admitted (GPU-tier eviction and prefetch; no SSD, no fetch-or-recompute decision). Recorded in
`_considered`. Strong co-citation on C7 and Part B.
