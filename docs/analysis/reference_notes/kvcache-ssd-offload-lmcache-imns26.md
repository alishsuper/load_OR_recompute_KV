# Characterizing Predictability–Latency Trade-offs of KV-Cache SSD Offloading in LMCache

**File** `Characterizing_PredictabilityLatency_Trade-offs_of_KV-Cache_SSD_Offloading_in_LMCache_for_LLM_Serving_Systems.pdf`
· He, Shi, Dai, Chen, Fu, Tsu, Feng, **Song Fu** · Univ. of North Texas + Initio Corp ·
**IEEE IMNS 2026**, DOI 10.1109/IMNS67862.2026.11655252 · 6 pp ·
**[read: full text 2026-09-02]**

> ### The first block-level characterization of the exact system we compose with. An ALLY, not a competitor — and it lands one methodological correction on us and one on itself.

| axis | answer |
|---|---|
| what it is | Observational characterization of LMCache's **storage path**. Explicitly: *"We do not propose a new serving engine or a new KV policy."* |
| snapshots | **LMCache 0.3.0** (vLLM 0.9.0, buffered I/O + page cache, Samsung 980, Sept 2025) vs **LMCache 0.3.16.dev11** (vLLM 0.11.0, prefix-aware dedup + `O_DIRECT`, RTX 5090, **Crucial P310**, Mar–Apr 2026) |
| workload | 4 sets × 100 stateless requests; same/diff context × same/diff prompt; **~94–450 tokens** (very short) |
| headline | Not "newer is better" but **predictability vs average-case latency**: buffered I/O hides cost opportunistically, `O_DIRECT` exposes it deterministically |

## Why it helps us

**It states our effect, independently, at the block layer:**

> *"in short-context, partial-chunk regimes, **loading the reused KV object can cost more than recomputing the tail it is meant to save**"*

and refines the field's assumption:

> *"Work on context reuse and fusion implicitly assumes that loading a cached object is worthwhile once it exists. Our Set A result refines that assumption … **If the remaining unmatched suffix is tiny, retrieving a whole partial chunk may be worse than recomputation.**"*

Set A (100 identical ~94-token requests) is the cleanest instance: `O_DIRECT` warm TTFT **27 ms → 93 ms**, because each of 99 warm requests re-reads the same ~11.75 MB partial chunk. IEEE-published, independent group, different hardware.

**Their fix is LAYOUT, ours is POLICY.** Their two design directions are *finer-grained persistence for partial tails* and *chunk-aware dedup and layout* — make the load cheaper. Ours is to **decide at runtime whether to load at all**. The policy side is left unclaimed, explicitly.

## What it corrects in US

**The page-cache confound probably does NOT apply to our R5.** They compare **0.3.0 vs 0.3.16**; `O_DIRECT` is in by 0.3.16 (early 2026). We measured on **0.5.3**, far past both, so our runs are on the `O_DIRECT` side and the "reads vanish into the page cache" hazard is unlikely to be ours. **Still verify** which backend our LMCache config selected before relying on this.

## What to be careful of

- Their snapshots change **version, I/O mode and SSD together** — they say so, and disclaim causality. Do not cite any single number as an `O_DIRECT` effect.
- Contexts are ~94–450 tokens; ours are far longer. Their "partial chunk dominates" regime is not automatically ours.
- It is a **characterization** paper, so it partly occupies the measurement framing the advisor already rejected as standalone. Our separation is the rule and the priced ceiling.

## Lead it gave us

Its ref [36] is **Cake** (arXiv 2410.03065) — *"Compute or load KV cache? Why not both?"* — which had **zero mentions** in our corpus. See `cake-2410.03065.md`.
