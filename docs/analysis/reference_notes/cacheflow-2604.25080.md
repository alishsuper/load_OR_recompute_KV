# CacheFlow: Efficient LLM Serving with 3D-Parallel KV Cache Restoration (arXiv 2604.25080, Apr 2026)

Sean Nian, Jiahao Fang, Qilong Feng, Zhiyu Wu, **Fan Lai** — UIUC + NUS · `reference_papers/top10/cacheflow-2604.25080.pdf` (11 pp,
preprint, no code stated) · **[read: full text 2026-09-02; quotes grepped]** · **built on vLLM + LMCache (v0.3.1 baseline)**;
L40S / A100 / H100; I/O link emulated at 10 / 40 / 80 Gbps (10 Gbps = *"typical disk or inter-node transfer in Amazon Cloud"*, the
default); Qwen3-8B, Llama-3.1-8B, Qwen3-30B-A3B; LMSys-Chat, WildChat, SWE-Bench

> ### Cake's successor, and the first of that line to name batch-level I/O contention as the problem. It does not decide fetch
> vs recompute — it does both at once per request and allocates the I/O channel across requests by marginal recompute saved.
> Its analytical optimum beats the min(fetch, recompute) oracle we price. ADMITTED to the ten (rank 2) on 2026-09-02.

| axis | answer |
|---|---|
| framing | prior work *"treat[s] restoration as a per-request tradeoff between recomputation and I/O transfer"* and *"critically ignore[s] resource contention under batched serving"*; batch contention renders *"per-request optimization insufficient"* |
| mechanism | **two-pointer restoration** on three axes: tokens (recompute chunks from the front, load chunks from the back, meet in the middle — Cake's idea, 512-token chunks), layers (recompute lower layers, load upper), pipeline stages (each GPU restores its own shard from cached boundary activations). Token- vs layer-wise chosen by an **offline-profiled length threshold L_Δ**, *"largely content-agnostic, depending primarily on hardware characteristics"* |
| batch scheduler | I/O bandwidth goes to the requests with the largest remaining recompute cost (longest prefix): *"prioritizes requests with the largest remaining recomputation cost"*; compute pointers advance for all; re-prioritised per chunk |
| the bound | split ℓ where ℓ/L·T_comp = (L−ℓ)/L·T_io → T* = T_comp·T_io/(T_comp+T_io), *"the harmonic mean of computation and I/O costs"*, so **T* ≤ min(T_comp, T_io)**; S pipeline stages divide it by S. Analytical, assumes known linear T_io and perfect overlap; **never measured against an oracle** |
| results | TTFT −10–62 % (1.1–1.7× vs the best of vLLM / SGLang HiCache / LMCache / Cake); 1.6–2.6× vs vLLM across batch 2/4/8; utilisation: *"LMCache saturates I/O bandwidth but achieves only 10 % GPU utilization"*, vLLM 91 % GPU / idle I/O, CacheFlow 88 % GPU / 78 % I/O |
| tiers | GPU + one external I/O link of fixed emulated bandwidth. **No SSD, no write stream, no thermal, no page cache**; no admission; nothing is ever declined |
| decision | none over *whether* — the split self-adjusts (slow link → more recompute), the scheduler allocates the link, it never withholds it |

## What it changes for us
- **C2 — our oracle is a choice-oracle, not a restoration floor.** R6 prices the ceiling as best-constant minus min(keep, bypass).
  CacheFlow's two-pointer beats min() by construction (harmonic mean). So the ceiling we price is the value of *choosing*; a
  parallel restore lowers the floor further. Say it in the paper and price it if possible: "the two-pointer floor is
  T_comp·T_io/(T_comp+T_io) per request under a known link; ours is the choice under a measured, contended device".
- **C2 — "nobody bounds the decision" narrows.** CacheFlow states an analytical optimum for the *split* (eq. 1–2) under a
  known-bandwidth model. It does not measure the gap to that optimum, does not price its scheduler against an oracle, and has
  no notion of a device whose delivered bandwidth is a function of the load the policy itself creates. The honest sentence is
  now "nobody *measures* the decision's ceiling in-run against an oracle on a real tier"; RELATED_WORK §0 carries the narrowing.
- **C7 — allocate vs withhold.** CacheFlow keeps the I/O link 78 % busy and hands it to the longest prefix. On the Crucial that
  is the regime the gate exists for: a saturated, hot drive with a competing store stream, where the right move is often *not*
  to use the tier. They allocate the channel; the gate decides whether to use it at all. Different axis, and we can say why
  theirs is the wrong axis on a thermally limited SSD (T21/T33 evidence).
- **LMCache focus**: the closest published work to our LMCache gap — an adaptive compute/load split on top of LMCache, in the
  literature, not shipped. It composes with a gate: gate first (should the tier be touched?), two-pointer second (how to split
  what is fetched). Memory `lmcache-novelty-check-0902` updated.
- **C3**: L_Δ is profiled offline and deployed as a threshold — the clean case of a profiled policy, no simulator claimed.

**Verdict for the ten:** ADMITTED at rank 2 (after Cake), displacing CacheTune, because it (1) sits on our stack, (2) names batch
contention, (3) states a bound. It fails criteria "real SSD tier" and "makes the decision" — the two we hold.
