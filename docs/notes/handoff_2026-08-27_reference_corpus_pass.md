# Handoff — 2026-08-27 · full-text pass over `reference_papers/`

**Written for another session, one that is running experiments.** No GPU work was done here; this is
a literature pass. Nothing you have running is invalidated. But one finding materially *strengthens*
our position, one new prior-art hit lands near claim 2/3, one new objection lands on claim 1, and
**three things written earlier in this pass were wrong and are corrected below.**

**Read order if short on time:** §1 (the LMCache finding), §3 (queue changes), §2.2 (the retraction).

**Scope of the read.** 62 unique PDFs in the corpus. **21 read end-to-end**: the 13 that bear on our
claims, the 8 GPU-eviction papers, and 4 whose text extraction had failed (fixed with
`pdftotext -layout` — a tooling problem, not missing content). The rest are background/infra,
classified and written off in `reference_notes/background-infra.md`.

**Sources of truth unchanged:** `docs/notes/experiment_ledger.md` (results),
`docs/analysis/NOVELTY.md` (novelty + risk register), `docs/analysis/RELATED_WORK.md` (competitor map;
new §0 and §9). **Per-paper evidence: `docs/analysis/reference_notes/` — 18 notes, each marked with
exactly which sections were read.** `INVENTORY.md` there maps all 62 files.

---

## 0. What is NOT new — do not count it twice

`NOVELTY.md` already contained, before this pass:

- **IMPRESS** (FAST'25) read at source, retraction wording written. **Found by the user, not by a sweep.**
- **MTDS** (Springer, peer-reviewed) read at source 08-26 22:55 — *"it narrows us. Concede it first."*
- **CacheTune** read at source 08-24 — *"NO CONFLICT, but nearest neighbour."*

`RELATED_WORK.md` §0 restates these because that file is what people read first. They are **not new
findings.** Genuinely new from this pass: **PBKV**, **Cache-Craft**, the **LMCache §8.4/§8.7** finding,
**SpliceLeak**, **FusionRAG**, and full reads of KVDrive/CacheTune that close NOVELTY's MUST-READ list.

---

## 1. THE BEST FINDING — LMCache asks for our contribution by name

`02_LMCache.pdf` = arXiv 2510.09665, Dec 2025. Note: `lmcache-paper-2510.09665.md`.

**§8.4**, on loading from a remote backend:

> *"the **loading delay may even surpass the prefill delay**, particularly when the input context is
> short or model is small, as prefilling is too fast in such cases — a scenario that we will
> demonstrate later in §8.7. **Thus, adaptive decisions between KV cache loading and prefilling need
> to be made** when KV cache resides in a remote storage server."*

**§8.7** (Fig. 15) **measures the crossover**, prefill timed on **B200**:

| network bandwidth | when loading beats prefill |
|---|---|
| **32 Gbps** | **only above 256K tokens** |
| 64 / 128 Gbps | at all context lengths |

> *"LMCACHE's KV cache loading **should be adaptive**: under low bandwidth, loading should be enabled
> only when the context length surpasses the crossover point where loading becomes faster than
> prefilling."*

**The incumbent names the mechanism, measures the crossover, and implements no rule.** This supersedes
KVP's future-work line as our "the field names this gap" citation — same axis, from the system we
compose with.

**Two disciplines it imposes — state both, unprompted:**
- **Their §8.8 runs the other way.** Company C gets **22-32% lower TTFT** loading from a ~1 GBps object
  store. Scope our claim to *where* the hit fails to pay, never as a general rule.
- **Their prefill is on B200**, where prefill is fast and loading rarely wins. Our 3090s have *slow*
  prefill, which favours the **cache**. The honest framing is the stronger one:
  *our hardware is favourable to loading, and we still find regimes where the hit does not pay.*

**Also from §8.6/Table 5 — the number behind "the shipped path is improvable":**

| method | achieved load bandwidth from CPU memory |
|---|---|
| LMCache | **400 Gbps** |
| vLLM native CPU offloading | **88 Gbps** |

A measured **4.5x gap**, caused by page-by-page transfer (16 tokens x 1 layer, 20-63 KB) versus
256-token chunks. **Cite the table, not the prose.** It also disciplines us: part of any win over
stock vLLM is transfer-efficiency headroom LMCache already named — do not sell it as policy value.

---

## 2. Prior art and objections

### 2.1 PBKV — new hit on idle-gating, but its own ablation de-escalates it

`Efficient Serving for Dynamic Agent Workflows.pdf` = arXiv 2605.06472. Zero prior mentions anywhere
in the project. Note: `pbkv-2605.06472.md`.

It reaches our idle-gating design from our exact asymmetry: *"a prefetch always pays its cost while
the benefit materializes only when the prediction is correct... PBKV therefore restricts prefetching to
otherwise-idle GPU space and PCIe bandwidth."* Gated to pure-decode batches (>90% of batches), dosed
as `S_bw = Bandwidth x StepDuration` — the same shape as `pcie_dose.py`.

**It does NOT conflict with claim 3 as currently worded.** NOVELTY already constrains claim 3 to
gating *the fetch of a tier hit on the transfer path*. PBKV gates a *speculative fill*, GPU-to-DRAM only,
engine-side. **Keep that wording constraint — it is now load-bearing.**

**Their own ablation (HoVer, Qwen3-32B):** LRU 189.66 s -> lifecycle eviction 146.67 -> hierarchical
eviction 108.86 -> **+ prefetching 102.60**. Conservative prefetching is **~7% of the win** (6.3 s of
87 s); they call it a *"bounded but stable benefit."* **The mechanism pays little when the far tier is
DRAM** — exactly what our tier argument predicts. Revised position: *PBKV is prior art for the
mechanism, evidence for our premise, and its own numbers say it only pays when the tier is slow.*

Two bonuses: **PBKV is built on SGLang + HiCache** with a stated baseline config (`HICACHE_RATIO=1`,
LRU) — if the HiCache arm in RELATED_WORK §7 ever runs, that is the comparison point, published. And
it cites **KVFlow** as *the* Belady-adapted-to-KV-cache paper; we use Belady as our ceiling. Different
use (they implement it assuming a static DAG; we use it as an unimplementable bound) but know it exists.

### 2.2 Cache-Craft — new objection, and the obvious rebuttal is WRONG

`[4] 3725273.pdf` = SIGMOD 2025, Adobe Research. Note: `cache-craft-sigmod25.md`.

Three-tier GPU/CPU/SSD chunk cache for production RAG. It states our problem and then **hides** the
load rather than deciding: layer-wise preloading with depth from `1 - T_prefill/T_load`, driving SSD
overhead **0.32 s -> 0.12 s**, and it claims to beat recompute *"in the fastest scenario, i.e., when
the system is idle."*

> ### RETRACTED: "their masking is funded by queue slack, which vanishes under load."
> **Do not use this argument.** Cache-Craft explicitly anticipates it: *"**For higher loads, the queue
> time can completely mask the loading time, even from the SSD.**"* Queue wait grows with load, so
> there is *more* wall-clock time to hide a transfer in. Their reasoning holds on its own terms.

**The arguments that actually survive, in order of strength:**

1. **Their hot set fits in GPU memory.** Their own data: 85% of Sys-X requests hit **13.5% of chunks**;
   the stable working set is **119 GB** inside a **135 GB** free GPU budget on 4x A100-80GB. Their SSD
   numbers describe a cold tail. Our regime (16 GiB GPU, working set >> GPU) is where the tier decision
   binds, and by their own data it does not bind for them. **Lead with this.**
2. **Bandwidth, not time.** Their argument prices wall-clock and ignores contention — concurrent
   preloads share one SSD-to-GPU path, and the hidden traffic still competes with executing prefills
   (our claim-2 externality). **FusionRAG (SIGMOD'26) makes the point for us:** *"when T_load >>
   T_prefill, layer-wise and request-level overlap converge in behavior."* Once bandwidth-bound,
   pipelining granularity stops mattering.
3. **They are lossy.** Headline quoted at 30% recompute and **~90% of base ROUGE F1** — ~10% quality loss.
4. **They decline loads too, but badly.** *"otherwise, it defaults to prefill from scratch"* — a
   **deadline miss**, not a choice. They never decline to *start* the transfer, so a miss pays the
   bytes **and** the recompute. Best argument for deciding before spending bandwidth.

**Also correct the scope wording elsewhere:** MTDS's related work notes *"vLLM employs a layerwise
mechanism that overlaps computation with KV cache transfer."* Stock vLLM **does** overlap. Our scope
argument is about **transfer granularity and achieved bandwidth** (LMCache Table 5), not the absence
of overlap.

### 2.3 Two further corrections

- **SpliceLeak's +104 ms is NOT a load-vs-recompute gap.** It is the intercept of a **chunk-boundary
  alignment** penalty (their "Step-Wave Effect": fixed chunk-routing cost + unaligned-tail prefill
  cost, from forced recomputation of unaligned residual tokens at a fusion boundary). **Do not cite it
  for the crossover.** It does support that recompute-related timing structure on production
  vLLM+LMCache is large, deterministic and recoverable through continuous-batching noise (<=63
  requests/token). Fair limitation for our paper: a per-request load/recompute switch widens that
  channel; their SpliceDefense (Constant-Time Boundary Fusion) is the mitigation shape.
- **CacheTune is deflated by its own hardware table.** Its "SSD" is **535 MB/s** and its "HDD"
  **205 MB/s**, both on **PCIe Gen3** — SATA-class, ~10x slower than NVMe. Same GPUs as us (2x RTX
  4090), very different storage. Always report its media bandwidth when citing it. Note also its cost
  model `T(r) = max(r*N*t_c, (1-r)*N*t_i + t_o)` **already includes `t_o`** — the per-layer fixed
  overhead (kernel launches, event sync, allocator) that MTDS omits. So "MTDS models nominal
  bandwidth, we measure the real cost" is partly occupied; our surviving distinction is that their
  profile is **one-time at deployment init** while ours is **online under contention**.

---

## 3. QUEUE — one add, one promote, one check. Nothing to cancel.

| action | what | cost | why now |
|---|---|---|---|
| **ADD** | **MTDS-rule arm.** Their cold-start rule is `Policy #3 (no load) when T_saved <= V/B_w` — nominal PCIe bandwidth, no setup or chunking overhead by their own admission. ~10 lines against the existing harness | ~1 arm | Table row: *MTDS-rule vs our rule vs Belady bound*. It should mis-classify exactly in the regime `analyze_load_linearity` quantifies — converting MTDS from threat to supporting result |
| **PROMOTE** | **Idea E — busy-trigger vs idle-trigger** (NOVELTY §1; 1 h + 1 arm) | 1 h | PCR prefetches on **queue depth**; PBKV prefetches **only when idle**, and argues why. No longer "we contradict PCR" — now "the literature contradicts itself and we measured which side the hardware is on" |
| **CHECK** | **The load-shape question** (§4) — may already be answerable from `analyze_load_linearity` output | free if it exists | Adjudicates two incompatible published crossover geometries |

**Unchanged:** lane 4 (adaptive gate threshold) and the HotpotQA multi-document workload stay where
they are. Two notes on those:
- **Before designing lane 4, read MTDS's eviction section.** Two-level adaptive thresholds with
  capacity bands `V0/V1/V2`, utilization cutoffs `U1 = 0.01`, `U2 = 0.1`, and a sliding-window LRU
  blending historical utilization with forward prefix-match frequency via weight `xi` (their Eq. 11),
  plus tuning heuristics (`U2 >> U1`; `xi` scaled to window size). That is prior art for the arm.
- **HotpotQA has a published baseline now.** CacheSlide (FAST'26, **open source**) evaluates
  Mistral-7B and MPT-30B with **Reflexion on HotpotQA** at batch 8: +49.6% throughput over CacheBlend,
  +45.2% over EPIC, and **-58.6 to -77.4% throughput standard deviation**. Also an **EACL SRW thesis
  proposal** is staking out multi-document RAG KV reuse as a PhD topic — not a competitor, a timing signal.

---

## 4. Where the corpus meets a measurement you are already taking

**MTDS's decision rests on an empirical claim about the SHAPE of load time**, and
`tools/analyze_load_linearity.py` measures exactly that.

> *"as the number of reusable tokens increases, the KV cache **loading time exhibits a non-linear
> slow-then-fast growth trend**, while the KV cache **recomputation time grows linearly**."*

A convex load curve crosses a linear recompute line **twice**, so their policy has **three regions**:
decline for small hits (`0 -> NoT1`), load in the middle (`NoT1 -> NoT3`), **decline again for very
large hits** (`> NoT3`). Their ablation reports the non-monotonicity as observed: *"When alpha becomes
very high, the module again adapts by selecting recomputation."*

**Two published crossover geometries now disagree:** MTDS asserts **convex -> two crossings**; LMCache
measures **one monotone crossing** in context length parameterised by bandwidth. They cannot both be
the general case.

- **If our load time is linear in bytes**, MTDS's region 3 does not exist on our hardware, their
  three-region policy collapses, and their decline-for-large-hits is an artifact of their platform
  (4x A10 sharing one PCIe root, 5 GB KV buffer). **That is a publishable correction to a
  peer-reviewed system.**
- **If it is superlinear**, we have independently reproduced a published curve — and then note the
  internal tension: **their Eq. 9 cold-start model is linear by construction, so it cannot express
  their own steady-state policy.**

Either way, report the **shape**, not just the fit.

---

## 5. Risk register — deltas only

**New.** *Pipelining, not deciding, is the systems community's answer to claim 1* — Cache-Craft
(SIGMOD'25), FusionRAG (SIGMOD'26), LayerKV. Mitigation is §2.2, and part of it is an experiment.

**New.** *IMPRESS and Cache-Craft contradict each other about load.* IMPRESS reports disk reuse at
**p99 9.3 s vs ReComp 3.9 s** and says it *"may fail under heavy request loads ... due to the bottleneck
of disk I/O"*; Cache-Craft says higher load masks better. Settling this on our box is a genuine
contribution, and IMPRESS's p99 numbers are the published tail-shape of our claim-2 externality
(a hit buys p50, sells p95) — **cite them beside ours.**

**Reduced — hardware defensibility.** The recent three-tier literature runs on **A10 24 GB** (MTDS),
**L20 48 GB** (KVDrive, FusionRAG), **RTX 4090 24 GB** (KVDrive; CacheTune's SSD platform is 2x 4090).
Stop apologising for 2x RTX 3090.

**Reduced — "does anyone want this?"** See §1. LMCache asks for it.

**Unchanged but now sourced.** LMCache's headline eval is **500 GB DRAM on 8x H100, no SSD arm** —
the tier regime we work in is one their paper does not evaluate. Say that plainly rather than implying
they tried and failed.

---

## 6. Closed action items

- NOVELTY's "MUST READ before the meeting": **KVDrive done** (decode-side, throughput not TTFT, Top-K
  sparse attention, no recompute decision — *cleared*); **CacheTune done** (08-24); **Springer
  multi-tier = MTDS done** (08-26). **Still open from that list: HCache (EuroSys'25) and Mooncake full text.**
- `reference_papers/` deduplicated 70 -> 62 (253 MB -> 190 MB), gitignored. 6 byte-identical +
  2 text-identical copies removed; arXiv-vs-published pairs (CacheBlend, MTDS) deliberately kept.

## 7. Eleven papers named by this corpus that we do not hold

Full list with sources in `RELATED_WORK.md` §9. The three that could move a claim:

- **AttentionStore** — disk-resident KV **pre-loaded from the scheduler's predictions of future
  requests**. After PCR, the closest prior work on *prefetch timing*, which is claim 2/3's axis.
  IMPRESS had to reimplement it because it is not open-source.
- **LayerKV** — keeps the minimum layers on GPU such that `offload time <= prefill time`, plus an
  SLO-aware admission scheduler.
- **KVFlow** — the Belady-adapted-to-KV-cache paper (via PBKV). We use Belady as our ceiling method;
  know this exists before a reviewer raises it.

Then: InfiniGen, EPIC, KVShare, INF2, MemServe, ContextCache, ReComp, Continuum.
