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

## Re-read 2026-09-23 against the three questions (GPU price / decision cost / per-level)

**Q1 — does a GPU-side quantity enter the decision? NO. It names batch contention as the gap in prior work
and then prices it with a per-request length.**
- The abstract makes contention the paper's reason to exist: prior designs *"critically ignore resource
  contention under batched serving."*
- But the scheduler's key is the request's own remaining recompute length, not any state of the GPU (§3.3):
  *"For I/O scheduling, CacheFlow prioritizes requests with the largest remaining recomputation cost (i.e.,
  longest length to restore). Specifically, we maintain requests in descending order of their length to
  restore the KV cache, and prioritize transferring the KV cache of requests with the longest remaining
  lengths."*
- Algorithm 1 confirms it: `Rio ← Requests with largest remaining work per I/O channel (source)`, then
  `for each r ∈ R: recompute KV at p_r^comp`. Every request in the batch recomputes in parallel every step —
  the GPU is modelled as able to absorb the whole batch, so there is no occupancy, no queue depth, no backlog.
  Batch *composition* enters (R is the batch); batch *pressure* does not.
- What adaptivity there is, is re-ranking on progress, not on measurement: *"After each chunk is processed
  (either recomputed or loaded), the system updates the remaining cost of each request and adjusts scheduling
  priorities. This enables dynamic adaptation to evolving resource availability and request progress"* — the
  "evolving resource availability" is inferred from how far the pointers got, never sampled.
- The one calibrated number is offline (§3.1): *"we therefore can perform lightweight offline profiling across
  sequence lengths for both strategies and select the crossover point as L∆ = min{ N | Ttoken ( N ) ≤ Tlayer
  ( N )}, which is then used to guide runtime decisions."* — fitted offline, and it selects the *axis*, not
  whether to fetch.
- Verdict: **no**.

**Q2 — cost of deciding: ABSENT. Cleanest absence of the ten.**
- Zero discussion. A global per-step scheduler that sorts every request in the batch by remaining length and
  re-sorts after every chunk is pure per-request control-path work, and the paper never bounds, measures or
  mentions its cost.
- The only "overhead" in the paper is inside recompute, not in the policy (§3.1): *"Tcomp (n) grows
  superlinearly (quadratically in dominant terms), while also exhibiting fixed overheads, such as kernel
  launches and memory movement (e.g., loading weight matrices from HBM to on-chip SRAM)."*
- Verdict: **absent**.

**Q3 — hit spanning levels: ONE HOP, with two stopping points inside the request.**
- One external link, no hierarchy: *"To systematically study the impact of I/O constraints, we evaluate
  different practical bandwidth conditions of 80 Gbps, 40 Gbps, and 10 Gbps"*, *"By default, we use 10 Gbps"*.
  GPU / DRAM / SSD levels never appear; there is nothing for a hit to span.
- But it decides a stopping point on **two axes**, and on the layer axis it says so in as many words (§3.1):
  *"When the forward pass pointer reaches a point where all higher layers have already been restored via
  loading, the process identifies a cutover layer ℓ and terminates loading."*
- Which axis is chosen is the offline threshold, per Algorithm 1 line 2: `s_r ← (token-wise if Nc_r ≥ L∆ else
  layer-wise)`.
- Verdict: **one hop**.

**What this changes for us.** Nothing weakens, and one thing hardens: CacheFlow is the strongest case that
*naming* batch contention and *pricing* it are different acts. It builds its whole framing on contention and
its scheduler still contains no term that reads the GPU. That is the sentence to use when the professors ask
why "measured in-run" is a contribution rather than an implementation detail. Also: their cutover layer is a
"where to stop" that composes below our gate, not against it — same relationship as the two-pointer split.
