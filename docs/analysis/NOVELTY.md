> **v4 note (2026-08-21):** claim numbers cited below are pre-v4 and superseded; Idea
> A's premise (claim 1) is under re-test — if fetching WINS on the healthy tier, the
> arbitration idea becomes MORE interesting, not less (a real crossover to sit on).

# Novelty: what could we build that improves multi-tier KV caching?

**Created 2026-08-19.** Brainstorm grounded in what we have already measured.
Companion to `docs/analysis/CONTRIBUTION_OPTIONS.md` (current claims) and
`docs/analysis/RL_DIRECTIONS.md` (why RL closed).

---

## 0. First, a framing correction

**"Beat SOTA" is probably the wrong target; "improve SOTA" is the reachable one.**

LMCache reports 3.7–6.8× TTFT and Tutti −78.3% — but against weak baselines (vLLM with
*no* KV reuse; GDS-enabled LMCache respectively). Those are whole-system engineering wins.
A research prototype on 2×RTX 3090 will not out-engineer them, and losing that race would
discredit findings that do not depend on it.

Every idea below is therefore scored on **"does it make an existing multi-tier system
better?"** — because that is both achievable and, for a mechanism paper, the stronger claim.

**What we uniquely know** (the raw material for any novel idea):

| # | measured fact | why it matters |
|---|---|---|
| 1 | Recompute beats fetching at MHA byte rates on an **unwarmed** tier (**+1,985 ms, t=8.5** clean engine, `loads=0` verified) | the field assumes fetch always wins |
| 2 | A present-state occupancy bit beats arrival foreknowledge | the field triggers prefetch on *demand*, not *idleness* |
| 3 | Warming benefit is fill-concentrated — **65/35** on the clean engine (the earlier 89–97% was a defect artifact) | the field reports steady state only |
| 4 | **80.4%** of tier writes are never read | nobody measures KV write amplification |
| 5 | A 26.9 pp hit-rate gap is worth ~0.19 s; SSD hits are *negative* time | hit rate does not predict latency |
| 6 | Recompute wins on **total energy** (race-to-idle: 2× power, <½ the time) | contradicts the assumption that offloading saves energy |

---

## 1. Candidate ideas, ranked

### Idea A — κ-aware fetch/recompute arbitration  *(strongest system idea, but derivative)*

**The idea.** Decide *per request, at admission*, whether to fetch cached KV or recompute
it, by comparing the two costs directly:

```
fetch_cost   ≈ cached_tokens × bytes_per_token / effective_bandwidth
recompute_cost ≈ new_tokens_after_first_miss / prefill_throughput
    fetch  iff  fetch_cost < recompute_cost
```

**Why it is novel — stated precisely after reading Meng et al. §7 (2026-08-20).**
An earlier draft of this document claimed "nobody builds a policy from kappa". **That was
too strong.** Meng et al. *do* propose kappa-based policies. What they propose, and what
they do not:

| their §7 proposal | what it decides | implemented? |
|---|---|---|
| 7.1 NVLink C2C / unified memory | buy better hardware | no |
| 7.2 MLA, INT8/FP4 quantisation | shrink the KV footprint | **no** — "our evaluation encountered MLA implementation challenges, keeping us from demonstrating these benefits empirically" |
| 7.3 workload-aware disaggregation | **route high-kappa requests to better hardware** (e.g. Grace Hopper) | no |
| 7.4 utilisation-aware scheduling | reorder requests for token-budget utilisation | no |

**Their answer to a high-kappa request is "send it to a machine with a faster
interconnect."** Nobody proposes deciding **fetch-versus-recompute on the machine you
already have** — which is the only remedy available to someone on commodity hardware.

And their whole §7 is **design implications, not implemented solutions**: no empirical
validation, no deployed system. So the contribution on offer is *"we implement and evaluate
a policy derived from their metric, in a direction they did not propose"* — narrower than
"nobody uses kappa", and still real.

**Why it could improve SOTA rather than merely differ.** Systems that always fetch lose on
every request below the crossover; a system that always recomputes (our R1) loses on every
request above it. An arbitrator captures the max of the two envelopes. On a workload with a
spread of prefix lengths it should beat *both* fixed strategies.

**Evidence for:** our R1 result is the "always recompute" endpoint (+1,618 ms). The inputs
are all available at admission — prompt length, matched prefix length, measured bandwidth,
measured prefill throughput.

**Evidence against:** our one attempt at per-request arbitration found **no learnable
signal** (feature R² ≈ 0, 11% sign consistency). But that test used *outcome* features on
confounded data — it never used κ, which is the physically-motivated quantity.

**Chance it beats both fixed strategies: 45%.** **Effort: ~1 day + 2 arms.**

### Idea B — Recompute-cost-aware store admission

**The idea.** Store a block to the tier only when it would be *expensive to recompute*.
Current admission (ours, and the flash-cache literature's) is frequency-based: `touch>=N`.
That is a *reuse* criterion. The right criterion in KV caching is **reuse × recompute cost**,
because a block that is cheap to regenerate is worthless in a tier.

**Why it is novel.** Flashield/CacheSack/Baleen admit by predicted reuse — correct for
key-value caches where a miss *must* be fetched. In KV caching a miss can be recomputed, so
the value of a cached block is `P(reuse) × (fetch_saving − recompute_cost)`, which can be
**negative**. No published admission policy has a negative branch.

**Evidence for:** 80.4% of our writes are never read, and `touch>=3` already recovers 85.4%
of a 92.2% oracle *without* any cost term. Adding the cost term is the obvious next step and
targets the residual.

**Evidence against:** `touch>=3` already captures most of the prize, so the headroom above it
is small (6.8 pp of writes).

**Chance: 30%** for TTFT; **higher for endurance**, where 7.14 TB/run is the pain.
**Effort: ~half a day + 2 arms.**

### Idea C — Occupancy-gated tier work (generalise claim 2 beyond warming)

**The idea.** Apply the occupancy gate to **all** background tier operations — writes,
evictions, compaction, prefetch — not just speculative warming. Any tier work that is not on
a live request's critical path defers to an idle window.

**Why it is novel.** HyMCache hard-codes one instance of this at the device layer (write
buffer flushes "when read pressure is low"). Nobody has it as a *scheduling discipline*
across all tier operations, and nobody has measured what it is worth.

**Evidence for:** claim 2's measurement, and its mechanism (background work contends with
serving for the same resource) applies to every background operation, not only warming.

**Evidence against:** writes are asynchronous and may already be cheap; the win may be
confined to compute-bearing operations like warming.

**Chance: 35%.** **Effort: ~1 day (touches the tier manager) + 2 arms.**

### Idea D — Fill-phase-aware strategy switching  ⚠ **MOTIVATION LARGELY REMOVED 2026-08-20**

> **Clean-engine re-measurement puts steady-state warming benefit at +2,904 ms (t=13.6),
> not the ~0 we had measured. The 89/11 fill split is really 65/35. This idea assumed
> warming is worthless once the cache fills; it is not.** What remains is a much weaker
> version: warming is ~1.9x more valuable while filling, so a system might warm *harder*
> during fill rather than switching off after. Chance drops from 25% to ~10%.


**The idea.** Detect whether the cache is filling or saturated, and switch strategy: warm
aggressively while filling, stop when saturated (where it is worth ~0 and still costs GPU).

**Why it is novel.** Claim 3 is ours and unpublished; nobody reports the decomposition, so
nobody exploits it. Practically it matters at every deploy, restart, autoscale event and
traffic shift.

**Evidence for:** 89–97% of benefit is in the fill phase; the steady-state benefit is
statistically zero on the held-out schedule (t=0.9), so warming there is pure cost.

**Evidence against:** detecting the transition online is unproven; and the saving is the
*avoided cost* of useless warming, which we have not priced.

**Chance: 25%.** **Effort: ~1 day + 2 arms.**

### Idea E — Busy-trigger vs idle-trigger head-to-head  *(evidence for claim 2, cheapest item here)*

**The idea.** Not a new system — a *measurement* that turns claim 2's contradiction with
PCR from inference into evidence. Add a **busy-triggered** warm policy (fire when in-flight
≥ 2), the mirror of `trough`, and run them against each other on identical hardware,
workload and budget.

**Why it matters.** PCR — same tiers, same engine, same workload class — prefetches **more
when the queue is fuller**. We measure that firing under load is where the cost is. Today
that contradiction is inferred from PCR's text; this makes it measured.

**Chance the result is publishable: 70%** (either direction is informative).
**Effort: ~1 hour of code + 1 arm (~4 h) — by far the best value here.**
**Caveat:** it is *our reading* of PCR's trigger. Label it "PCR-style triggering", describe
the rule exactly, never claim it is PCR.

---

## 2. Ranking

**Re-ranked 2026-08-20 on the right axis.** The first version ranked by *novelty per hour*,
which is the wrong metric when a measurement paper has been ruled out. The question is
**"is this a contribution or is it evidence?"** — a measurement that strengthens an existing
claim does not change the paper's category.

| idea | contribution or evidence? | whose framing? | effort | chance |
|---|---|---|---|---|
| **D — fill-phase switching** | **contribution** — a system behaviour nobody can build | **ours** (claim 3) | 1 day + 2 arms | 25% |
| **A — κ-aware arbitration** | **contribution** — improves an existing system | Meng et al.'s (κ_crit) | 1 day + 2 arms | 45% |
| E — busy vs idle trigger | **evidence** for claim 2, not a new claim | ours | **1 h + 1 arm** | 70% |
| C — occupancy-gated tier work | contribution | partly HyMCache's | 1 day + 2 arms | 35% |
| B — cost-aware store admission | contribution (endurance) | flash-caching's | ½ day + 2 arms | 30% |

**What E actually is.** It builds nothing and improves nothing — it measures the alternative
to `trough` directly instead of inferring it from PCR's text. That makes claim 2 much harder
to attack, and *trigger-on-demand is the field's general pattern* (PCR by queue look-ahead,
HyMCache on request arrival), so the critique is broader than one system. But it is a
**negative result about someone else's design**, not something of ours that works better.
Run it because it costs an hour, not because it carries the paper.

**Why D was under-rated.** It is the only idea that is *both* built on a finding entirely
ours *and* produces a working system behaviour. Nobody can build it because nobody has
reported the transient it exploits. Its weakness is that the payoff is the **avoided cost**
of useless warming, which we have never priced — so it could be small.

**Recommended: A and D are the candidate contributions. E is a cheap hardening of claim 2.**

**A caution learned twice this week.** Idea A's novelty was overstated in the first draft
because it rested on an abstract and a summarised fetch rather than a full read — the same
error that had PCR classified as two-tier. **No novelty claim here goes into the paper until
the relevant section has been read at source.** Two of nine peer claims were wrong on first
pass (§9.4 of `docs/analysis/CONTRIBUTION_OPTIONS.md`).

## 3. What none of these fix

None makes us faster than LMCache or Tutti in absolute terms, and none should be sold that
way. They make a multi-tier system **cheaper, better-scheduled, or better-targeted** — and
each is testable on top of someone else's system, which is the honest and stronger framing.

---

## 4. The LP framing (labmate proposal, 2026-08-20) — where it dies and where it lives

**The proposal:** treat multi-tier KV management as a linear program — minimize a cost
objective (TTFT, resource spend) subject to capacity/bandwidth constraints — and compare
LP against RL as a research study.

**Where it dies, with a measured bound.** An LP schedules against a *demand forecast*, so
its ceiling is the perfect-forecast case — which is exactly our clairvoyant arms.
Measured on the clean engine: occupancy + the true future schedule is **1,753 ms worse**
than the one-bit occupancy rule (t=−10.3). Any forecast-driven optimizer — LP, MPC, or RL
— is dominated by an oracle that already lost. The other lanes an LP would optimize are
priced at 0.02 s (eviction), ±0.06 s (selection), and a constant (placement). A head-to-
head "LP vs RL" study on this substrate therefore has a known ending: **both lose to
`if idle: warm`**, and it would prove our negative result twice at GPU-week prices.

**Where it lives.** Constrained cost-model optimization — LP-style thinking, if not a
literal solver — fits the two lanes where trade-offs are real and no one-line rule is
provably at the ceiling:

- **Store admission / write endurance (= Idea B).** Already an LP in disguise: *minimize
  bytes written s.t. TTFT ≤ baseline + ε*. `touch>=3` captures 85.4% of the 92.2% oracle;
  the residual (6.8 pp writes, +17.8% hits) is the one place a cost-model optimizer might
  still collect. Respectable ancestry: Google's **CacheSack** does flash admission as a
  knapsack optimization.
- **κ-aware fetch/recompute arbitration (= Idea A).** A per-request cost comparison — a
  degenerate LP with measured coefficients (bytes/bandwidth vs tokens/throughput).

**The one-line reply to the labmate:** *LP over arrival forecasts is upper-bounded by
clairvoyance, which we measured to lose; LP as constrained optimization on the
write/admission side is live, and it is Ideas A/B here.*


---

## Novelty risk register for the final claims (added 2026-08-24, after the crossover result)

"Are we 100% sure it's novel?" — no one can be; novelty is a negative claim over all
literature. This section records what was checked, what adjacent prior art exists, and the
exact wording our claims must use to stay honest.

### The tradeoff itself is KNOWN — never claim it as ours
- **vLLM preemption** chooses recompute-vs-swap for preempted sequences (two-way, not per-tier).
- **HCache (EuroSys'25)** stores hidden states and recomputes KV from them — a design *built
  on* the transfer-vs-compute tradeoff.
- **CacheGen (SIGCOMM'24 line)** compares loading compressed KV vs recomputing over networks.
- **CacheTune (arXiv 2605.24022)** tunes a recomputation *ratio* hardware-awarely — but for
  quality recovery of position-shifted chunk reuse (CacheBlend line), not tier serving.
- Engineering posts (backend.ai 2026-04, StorageReview, Mooncake SSD blog) discuss the
  load-vs-recompute crossover qualitatively by context length and storage speed.

### What remains ours (the deltas, stated narrowly)
1. **The live, measured byte-rate crossover by model architecture** inside one shipped
   three-tier stack: identical block geometry and request sequence on both sides; SSD
   bypass −35% TTFT on MHA (8.4 MB blocks, t=21) vs +31% on GQA (0.92 MB, t=−48). No paper
   or system read/found measures the crossover, and none makes the per-tier
   fetch-vs-recompute decision at hit-serving time.
2. **Policy value is downstream of the fetch asymmetry**: warming flips sign at the same
   crossover (−863 ms MHA / +56 ms GQA); an accidental partial bypass (forced misses) wins
   at fixed load; eviction ceilings are small. Competing works propose policies without
   pricing the fetch itself.
3. **RL/KVP closure by pre-registered measurement** on both models (749 ms / ≤270 ms
   ceilings; recipe nets +45/+20 ms vs +100 ms bar). KVP names the setting as future work.

### Checked at source (full read): PCR, LMCache, PEEK, Tutti, HyMCache, Meng 2601.19910,
KVP, SAE-Cache, RAGCache, Flashield/CacheLib/CacheSack/Baleen.

### MUST READ before the meeting (writing week, ~3 h)
| paper | why it could bite |
|---|---|
| **KVDrive** (arXiv 2605.18071, SIGMOD/PACMMOD) | newest holistic 3-tier system; abstract = placement/pipeline/coordination, no recompute decision or crossover — verify in body |
| **HCache** (EuroSys'25) | the hybrid state-restoration design; position our rule against it |
| **CacheTune** (arXiv 2605.24022) | "hardware-aware adaptive recomputation-ratio" — closest phrase to ours; different problem — verify |
| **CacheGen / CacheBlend** | transfer-vs-recompute over networks / partial recompute for quality |
| **Mooncake** (SSD offloading) | production system; check whether any fetch/recompute gate exists |
| Springer 2025 "Multi-tier dynamic storage of KV cache" | unknown; skim |

Sources: [KVDrive](https://arxiv.org/abs/2605.18071) · [CacheTune](https://arxiv.org/abs/2605.24022) · [HCache](https://chenyoumin1993.github.io/papers/eurosys25-hcache.pdf) · [backend.ai on operating conditions](https://www.backend.ai/blog/2026-04-how-to-save-gpu-memory-in-llm-serving-kv-cache-offloading) · [Mooncake SSD offloading](https://kvcache.ai/blog/scaling-kv-cache-beyond-memory/) · [Tutti](https://arxiv.org/pdf/2605.03375) · [PCR](https://arxiv.org/pdf/2603.23049)

### Second sweep (2026-08-24, after the per-tier accounting result)

Searched for prior reports of *offloading making TTFT worse* and of the p50/tail decomposition.

**Known and acknowledged (never claim as ours):**
- vLLM's own offloading-connector blog states the design assumption: transfers are async so
  offloading has "minimal effect on TTFT for cache misses".
- [LLM Inference Handbook](https://bentoml.com/llm/inference-optimization/kv-cache-offloading):
  "if the storage tier is too slow, the overhead of transferring KV data back to the GPU may
  negate the benefits" — the caveat, stated conditionally, never measured.
- Fetch contention degrading tails is acknowledged: [llm-d P2P](https://llm-d.ai/blog/p2p-kv-cache-sharing-llm-d)
  ("document owners become queueing hotspots"); [CacheFlow](https://arxiv.org/html/2604.25080v1)
  adds batch-aware scheduling to mitigate cross-request contention.

**Not found in any source (our contribution, stated this way):**
1. A correctly-functioning tier measured as making end-to-end TTFT **worse** (ours: mean
   11.09 → 6.67 s, +39.9%, t=22.2, Llama).
2. The **decomposition**: tier hits buy median and sell tail — SSD p50 −1.77 s / p95 +33.9 s;
   DRAM p50 −0.37 s / p95 +1.2 s. The externality framing (the hit pays its own request and
   charges everyone else).
3. The **architecture crossover**: same hardware, same workload, one knob, opposite signs
   (MHA −35% / GQA +31%).

**Cannot prove a negative.** Two web sweeps + ten papers read at source is evidence, not
proof. **Writing-week task: search the vLLM and LMCache GitHub issue trackers for
"offloading hurts TTFT" reports** — grey literature is where this finding would surface
first. If it exists, cite it; our delta becomes the quantified cross-architecture version.

### Third sweep (2026-08-24 17:15) — the METHOD's neighbourhood, after gated_v4 landed

Searched specifically for load/congestion-aware fetch-vs-recompute in LLM serving. **This
neighbourhood is more populated than the finding's**, and three papers must be read at
source BEFORE the method is described as novel:

| paper | why it is close | status |
|---|---|---|
| **CacheTune** (arXiv 2605.24022) | "hardware-aware adaptive **recomputation-ratio** search that balances computation and data movement across heterogeneous storage tiers" — the nearest phrase to ours in the literature. Believed different (its recompute selection is *semantic*, for quality recovery in the CacheBlend chunk-reuse line, and the ratio appears calibrated offline rather than driven by a runtime congestion signal) — **but this is inference from the abstract, not a read** | **MUST READ — blocking** |
| **eLLM** (CDS Macau) | "adaptively storing partial tokens with KV caches while dynamically recomputing non-cached tokens" — partial-cache + recompute, memory-driven rather than congestion-driven | MUST READ |
| **KVServe** (arXiv 2605.13734) | "Service-Aware Online Controller combining an analytical latency model with a lightweight bandit" — online adaptation against a latency model, for compression profiles in disaggregated serving | MUST READ |
| Service-Induced Congestion (2606.15555) | congestion in LLM serving, but GPU-memory/eviction dynamics — theoretical, no tier fetch decision | read (abstract); not a conflict |
| llm-d P2P; CacheFlow | load-aware *placement*; batch-aware scheduling to mitigate contention | known, cite |

**Also acknowledge the general precedent**: throttling prefetch/IO under congestion is
decades old in storage and networking (readahead throttling, adaptive prefetch in buffer
pools, congestion control). We never claim the *idea* of backing off under load.

**Therefore the defensible framing of the method is NOT "we invented congestion-aware
fetching."** It is: the byte-rate rule tells you *which side of the fetch/recompute line a
tier sits on*, and the gate is its minimal runtime instantiation — decided per hit, at
hit-serving time, on one local signal (in-flight transfer bytes), losslessly, with the
measured result that it beats **both** static extremes (+667 ms over the best static,
t=9.5) and even beats always-fetch on p50 (4.66 s vs 6.33 s) because the externality was
taxing the hits themselves. The contribution is rule + measurement + the both-extremes
result; the gate alone is the cheap part.

### CacheTune READ AT SOURCE (2026-08-24 17:25) — verdict: NO CONFLICT, but nearest neighbour

Fetched arXiv:2605.24022 (html v1) and checked the six questions that decide overlap:

| question | CacheTune | us |
|---|---|---|
| what triggers the recompute decision | **offline**: "a single profiling-and-calibration pass at deployment time yields the r*"; golden-section search over profiled tc/ti/to, then applied consistently during serving | **runtime**, per hit, on in-flight transfer bytes |
| tiers | **multi-tier** — GPU + DRAM + HDD (A100 box) / SSD (4090 box) | GPU + DRAM + SSD |
| lossless? | **lossy** — "maintains 94.8% of the generation quality" | **lossless**, bit-identical output |
| ever declines a present lower-tier hit due to load? | **no** — "does not indicate that the system dynamically decides at cache-hit time whether to fetch versus recompute based on instantaneous system congestion" | yes, that is the mechanism |
| headline | 3.72–4.86× TTFT; baselines incl. **Full Recompute** and **Full KV Reuse** (our two static extremes), CacheBlend, EPIC, CacheSlide, KVLink, vLLM prefix caching | +667 ms over the best static config (t=9.5) |
| bytes/token or MHA-vs-GQA as a factor | **not addressed** | the central finding |

**Verdict.** No conflict with either claim. The mechanism differs on the axis that matters
(offline calibrated ratio vs runtime congestion signal), it is lossy where we are lossless,
and it never studies the architecture crossover. **But it is the nearest neighbour and must
be cited prominently**, because it also balances compute against data movement across tiers
using a hardware-profiled model — conceptually adjacent to our byte-rate rule. Two things
to say explicitly in related work: (a) CacheTune picks a *fixed fraction* of tokens to
recompute, chosen offline for quality; we make a *per-hit* decision at serving time, chosen
by congestion, for latency; (b) it already uses "Full Recompute" and "Full KV Reuse" as
baselines — the same two extremes we beat — which is useful precedent for our comparison
design and means we should report against those names.

### SCOPING RULE (2026-08-24, user directive): compare ONLY against multi-tier KV caches

The paper's comparison set is systems that place KV **across a memory hierarchy**:

**In scope (comparators):** vLLM OffloadingConnector (our substrate), LMCache, PCR,
Tutti, KVDrive, CacheTune (lossy, cite as nearest), HCache, Mooncake SSD offloading.

**Out of scope (related work only, never a baseline — single-tier or different problem):**
KVP (GPU-only lossy token eviction), H2O / SnapKV / StreamingLLM (GPU-only compression),
KIVI / KVQuant (GPU quantisation), PEEK, SAE-Cache. These change *what is kept in GPU*,
not *where KV lives across tiers*, so "miss" does not denote the same event and there is no
shared axis. Same argument already used for KVP in `KVP_ASSESSMENT.md` §1.

---

## Must-read list CLOSED (2026-08-26) + issue-tracker sweep

Run against the CURRENT claim set (the byte-rate framing was withdrawn 08-25 when the
padding sweep falsified it). Discriminating questions asked of every source: (a) does it
decide AT HIT TIME, from runtime load, not to fetch a resident block and recompute instead?
(b) does it report a working tier making end-to-end TTFT WORSE? (c) does it decompose into
median vs tail, or discuss fetches delaying OTHER requests? (d) lossless? (e) multi-tier?

**SCOPING CORRECTION (08-26, after checking rather than assuming).** I initially listed
HCache as multi-tier prior art. It is not. Verified at source: *"our storage manager utilizes
SSDs as the back-end storage devices... In environments lacking SSDs, host DRAM can be used
as an alternative"* — SSD **or** DRAM, not both — and it explicitly names hierarchical
storage as someone else's problem: *"Previous research has suggested using a hierarchical
storage backend that combines host DRAM and SSDs [19]... Contextual state caching is
orthogonal to our work."* It also stores **hidden states, not KV** (half the size, KV
recomputed from them by GEMM), so it is not a KV cache tier at all. Under our scoping rule
it is **related work, not a comparator** — while remaining the most relevant external
measurement of fetch-vs-recompute.

| source | multi-tier (GPU+DRAM+disk)? | hit-time load-based recompute? | reports tier making TTFT worse? | median/tail or contention? | verdict |
|---|---|---|---|---|
| **HCache** (EuroSys'25, full text) | **NO — GPU + ONE host tier (SSD *or* DRAM); stores hidden states, not KV** | no — fixed by design | **measures fetch-vs-recompute directly** (see below) | no; per-request, in isolation | related work, not a comparator; **most relevant external measurement** |
| **KVDrive** (2605.18071, full text) | **yes** — "GPU memory, host DRAM, and SSD" | no | no — "matches the full-attention baseline" | no tail analysis, no contention | **in scope**; no conflict |
| **CacheTune** (2605.24022, full text) | **yes** — GPU+DRAM+HDD (A100) / SSD (4090) | no — offline calibrated ratio | no | no | **in scope**; nearest neighbour on mechanism |
| **KVServe** (2605.13734) | **no** — disaggregated over network | n/a | no | no | out of scope |
| **eLLM** (2506.15155, full text) | **NO — GPU + CPU DRAM only**, "CPU memory as an extensible buffer"; no disk tier | no — assumes CPU-resident blocks are always fetched back | no (TTFT improves; it notes a TPOT cost only) | no percentile breakdown, no intra-batch interference | out of scope (two-level); no conflict |
| **Mooncake** SSD offloading | **UNVERIFIED** — SSD tier confirmed, DRAM tier not checked | no | **no** — "SSD offloading significantly reduces TTFT" | no | no conflict |
| vLLM issue **#22605** | yes — the OffloadingConnector stack | **no** | yes, ~10% throughput overhead, blamed on CPU/worker contention | **no tail-vs-median** | ecosystem knows the cost; nobody gates on it |
| LMCache issue **#1938** | yes — CPU + disk config | no | title claims TTFT 2× slower vs plain vLLM, but **no benchmark data in the body**, unanswered | none | anecdote, not evidence |
| LMCache issue **#2535** | yes | n/a | NVMe offload regression (blocks not offloaded at all) | none | functional bug, unrelated |

### HCACHE — not a comparator, but the most relevant external measurement

HCache measures fetch-vs-recompute head-on, on Llama-2-7B among others (A100-40G,
PM9A3 enterprise SSDs):

> "the TTFT for recomputation is 20.0-26.0x slower than the ideal, while KV offloading is
> 6.5-13.0x slower."

**On their hardware offloading BEATS recomputation by 2-3x — the opposite sign to our Llama
result, on the same model.** Note the scope difference: this is GPU + ONE host tier, storing
hidden states rather than KV, so it is not a multi-tier KV cache and does not belong in a
results table with us. It is still the strongest external support we have, because of HOW
they measured: per-request restoration overhead against an ideal, in
isolation. **Our p50 agrees with them exactly** (the tier buys 1.77 s of median). We differ
at the SYSTEM level under concurrency, where the transfer delays other requests and the sign
flips. HCache measured the payment; we measured the payment AND the charge.

It also settles a question our own failed tests raised: two independent measurements on
Llama-2-7B reaching opposite conclusions is direct evidence the sign is **deployment- and
load-dependent, not model-dependent** — consistent with bytes (13%) and TP (4%) both failing
to explain the gap.

### Net position after closing the list

Nobody found who: (1) reports a correctly-functioning tier degrading end-to-end TTFT ~40%;
(2) decomposes tier benefit into median-gain vs tail-loss (an externality across requests);
(3) decides per hit at serving time on runtime congestion, losslessly; (4) shows policy value
is downstream of that asymmetry. The tradeoff itself, the folklore caveats, and the
contention concern are all prior art and must be cited — HCache, CacheTune, vLLM's own docs
and issue #22605, llm-d, CacheFlow.

**Scope of the comparator set after this pass:** genuinely multi-tier and in scope — vLLM
OffloadingConnector (our substrate), LMCache, KVDrive, CacheTune, PCR, Tutti. Related work
only — HCache (two-level, hidden states), KVServe (disaggregated), eLLM (GPU+CPU only),
Mooncake (tiering unconfirmed), plus the single-tier GPU line (KVP, H2O/SnapKV/StreamingLLM, KIVI/KVQuant,
PEEK, SAE-Cache).

**Residual risk, stated:** searches plus six full reads are evidence, not proof. The
strongest remaining unknown is unindexed grey literature (internal benchmarks at serving
companies). If a prior report surfaces, our delta narrows to the quantified,
decomposed, cross-deployment version — which still stands.

### CACHETUNE vs US — the closest system, read at source, difference by difference

CacheTune is the only in-scope multi-tier system that also trades compute against data
movement, so the paper must draw this distinction explicitly.

| axis | CacheTune | ours |
|---|---|---|
| **what is decided** | a *ratio*: what FRACTION of tokens to recompute | a *binary, per-hit* choice: serve this block or recompute it |
| **when** | **once, at deployment.** "a single profiling-and-calibration pass at deployment time yields the r*"; `r* = argmin f(r)` by golden-section search over a calibration set | **at hit time, every hit**, from live state |
| **on what signal** | offline **frequency-domain (FFT)** analysis picking "the KV pairs most critical to global semantic recovery" + hardware profiling (`r0 = ti/(tc+ti)`) | **in-flight transfer bytes** — a runtime congestion measurement, no offline profiling |
| **reacts to load?** | **no.** "No per-request adaptation to queue depth, load, or contention is reported" | that is the entire mechanism |
| **lossless?** | **no** — "retaining on average 94.8% of the generation quality" | **yes**, bit-identical; changes WHEN a hit is served, never WHAT |
| **goal of recomputing** | recover *quality* lost by chunk reuse (CacheBlend line) | avoid *latency* imposed on other requests |
| **tail / interference** | **not reported** — mean TTFT and throughput only | the central finding: p50 −1.77 s vs p95 +33.9 s |
| **tier ever harmful?** | never reported | measured at ~40% worse mean TTFT |
| **tiers** | GPU + CPU + SSD (~535 MB/s) / HDD (~205 MB/s) | GPU + DRAM + SSD |
| **headline** | 3.72–4.86x TTFT vs **full recompute** | +667 ms vs the **best static config**; +557 ms inside LMCache |

Two things to take from it rather than only distinguish against. Its baselines are named
**"Full Recompute"** and **"Full KV Reuse"** — precisely our two static extremes — so we
should adopt that naming for immediate legibility. And its analytical prior
`r0 = ti/(tc+ti)` (transfer time over transfer-plus-compute) is the byte-rate intuition we
tried and falsified; worth noting that a deployment-time constant of exactly this form does
not predict our measurements, which is independent support for deciding at runtime.

**The one-sentence separation:** CacheTune picks *how much* to recompute, offline, for
quality; we pick *whether* to fetch, per hit, at runtime, for latency — and we are lossless.

### Publication status and code availability of the in-scope comparators (checked 08-26)

| system | venue | code | what that means for us |
|---|---|---|---|
| **CacheTune** (2605.24022) | **unpublished arXiv preprint** — Comments read only "14 pages, Machine Learning"; no journal-ref; v1 only, 20 May 2026 | **none** — no repo, no project page | Counts as **prior art for novelty** (public and dated) but cannot be an **empirical baseline**: nothing to run |
| **KVDrive** (2605.18071) | **unpublished arXiv preprint** — no acceptance note, no journal-ref, no DOI; v1 only, 18 May 2026 | **none listed** | same: cite, cannot reproduce |
| **HCache** | **EuroSys '25**, peer-reviewed, DOI 10.1145/3689031.3696072 | not located | out of scope anyway (two-level, hidden states) |
| **LMCache** | shipped open-source system, v0.5.3 | **yes — and we ran it** | the only comparator we can and did measure against |
| **PCR**, **Tutti** | preprints | none located | cite only |

**Consequence for how we write related work.** The two nearest in-scope systems are both
unpublished preprints from May 2026 with no released code. That does NOT weaken their status
as prior art — a dated public preprint establishes precedence and we cite both. But it does
mean the only SOTA system we can *empirically* engage is LMCache, which is exactly what we
did (their disk tier costs +190 ms on MHA; our gate inside their `LocalDiskBackend` recovers
+557 ms). We should say plainly that head-to-head comparison against CacheTune and KVDrive
is not possible for lack of artifacts, rather than implying we chose not to.

Note also the asymmetry in claim type: CacheTune and KVDrive both report only improvements
against their own baselines. Neither reports a configuration in which their tiering made
end-to-end TTFT worse — which is the observation our paper is built on — and neither reports
tail latency or cross-request interference at all.
