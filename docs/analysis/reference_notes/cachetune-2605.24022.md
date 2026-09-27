# CacheTune — Adaptive KV Cache Reuse for Fast Long-Context Serving (arXiv 2605.24022, 05/2026)

**File** `[10] 2605.24022v1.pdf` · Li, Liu, Cui, Nie, Wang, Wu — **Xi'an Jiaotong University** + HUST ·
cs.AR · `reference_papers/top10/cachetune-2605.24022.pdf` · **[read: full text 2026-08-27 (addendum below); re-read in full 2026-09-02, every quotation verified — one bracketed paraphrase corrected below]** — was listed as
`CacheTune [abstract/unread]` in RELATED_WORK §3; that listing was wrong about what it is.

| axis | answer |
|---|---|
| tiers | GPU + CPU memory + **SSD/HDD** external cache pools ("multi-tier caching environments") |
| lossless? | **no** — non-prefix (position-independent) reuse with partial recomputation to recover cross-chunk attention |
| decides fetch-vs-recompute? | **it sizes the recompute ratio to the storage tier** — the closest thing to our trade in the PIC line |
| hardware | **(i) 2× A100-40GB, PCIe Gen3×16, HDD-backed cache pool; (ii) 2× RTX 4090-24GB, SSD** — the closest hardware match to our 2× RTX 3090 box in the whole corpus |
| headline | **2.34×–2.36× TTFT even when caches are offloaded to I/O-bound SSD/HDD**, "through adaptive recomputation" |
| code | not stated |

## The overlap that matters

CacheTune's scheduler is *hardware-aware*: it picks the recomputation ratio from the medium the cache
lives on.

> *"HDD-based reuse benefits from a **larger recomputation ratio**, since direct reuse can make I/O
> the dominant cost."* … *"[SSD cache works with] low recomputation ratios, while HDD cache requires
> more."*

That is the compute/I/O trade being made **as a function of the tier**, published, on 4090-class
hardware. It is not our decision — theirs is a continuous *ratio* knob spent on quality-recovery
inside a load that always happens (CacheBlend line), not a per-request choice to decline the load —
but the sentence "we adapt how much we recompute to how slow the storage is" is now taken.

**How our claim survives:** their ratio is chosen per *medium* (a static hardware property, offline);
ours is chosen per *request under congestion* (a dynamic runtime property). And theirs is lossy: the
recompute is repairing cross-chunk attention, so the ratio has a quality floor. Ours has no quality
dimension at all. Say this explicitly — a reviewer who reads only the abstracts will think these are
the same idea.

**Also correct the RELATED_WORK §3 line:** CacheTune is not a "compression+eviction" paper to
"engage only if a reviewer raises them". It is a multi-tier, SSD/HDD-aware, TTFT-targeted system and
belongs in §1 or §4.

---

# ADDENDUM — full read, 2026-08-27 (all 14 pp)

## ⚠ 1. Their "SSD" is 535 MB/s and their "HDD" is 205 MB/s — measured with fio, in the paper

§5.1, hardware platforms:

> *"the A100 platform uses an **HDD-backed** cache pool, with fio sequential read/write yielding
> effective read and write bandwidths of approximately **205 MB/s and 201 MB/s**. The RTX 4090
> platform uses an **SSD-backed** cache pool, with fio measuring effective read and write bandwidths
> of approximately **535 MB/s and 445 MB/s**."*

Both platforms are **PCIe Gen3×16**. A 535 MB/s "SSD" is SATA-class — roughly **an order of magnitude
slower than a modern NVMe drive**. So CacheTune's headline ("2.34–2.36× TTFT even on I/O-bound
SSD/HDD, through adaptive recomputation") describes a regime where I/O is *far* more dominant than on
our box.

**Why this matters:** their central conclusion — *"HDD-based reuse benefits from a larger
recomputation ratio, since direct reuse can make I/O the dominant cost"* — is a statement about
205–535 MB/s media on Gen3. It does **not** transfer to an NVMe tier, and it is not evidence that the
recompute-vs-load trade behaves that way at realistic SSD bandwidth. **This substantially reduces
CacheTune as a threat and makes the hardware match superficial**: same GPUs (2× RTX 4090 ≈ our 2×
3090), very different storage. Always report their media bandwidth when citing them.

## ⚠ 2. Their cost model is better than MTDS's — and it already includes the term MTDS omits

Eq. 9, under a multi-stream pipeline where layer ℓ+1's transfer overlaps layer ℓ's recompute:

```
T⁽ℓ⁾(r) = max( r·N·t_c ,  (1−r)·N·t_i + t_o )
```

- `t_c` — per-token compute, `t_i` — per-token I/O, and **`t_o` — "the per-layer fixed pipeline
  overhead, encompassing kernel launches, CUDA-Event synchronization, allocator invocations, and
  other terms independent of r."**
- All three are *"measured by a one-time hardware-profiling step during deployment initialization."*
- The ratio is then found by **golden-section search** over a calibration set, warm-started from a
  **roofline prior** `r₀ = t_i/(t_c + t_i)`, clipped to semantic bounds `[r_min, r_max]` (Algorithm 1).

**`t_o` is precisely the setup/launch overhead MTDS explicitly admits its `V/B_w` model ignores.** So
part of the differentiator I claimed for us — "MTDS models nominal bandwidth, we measure the real
cost" — is **already occupied by CacheTune**, and by a profiled, searched model at that. Our
remaining distinctions must be stated more carefully:
- their profile is **one-time at deployment init**, ours is **online under contention** — `t_i` measured
  on an idle bus is not `t_i` under a full queue, and that is the whole content of our dose work;
- their model prices a **pipelined overlap** (`max` of two paths) for a load that always happens; it
  never evaluates *declining* the load;
- theirs sizes a **lossy quality knob**; ours is a binary lossless choice.

## 3. Results and what they concede
- **94.8%** of generation quality retained on average (≈5% loss) at **3.72×–4.86×** TTFT vs Full
  Recompute, across 5 datasets × 3 models (Mistral v0.3-7B, Llama 3-8B, Qwen 2.5-32B).
- For **CPU-memory** cache they pick the quality floor `r = r_min = 15%`; the larger ratios are for
  the slow disks. Confirms the ratio is medium-driven.
- Baselines: Full Recompute, Full KV Reuse, **vLLM Prefix Caching**, CacheBlend, CacheSlide, **EPIC**,
  **KVLink**. Note their concession: *"vLLM Prefix Caching preserves the accuracy of Full Recompute by
  **losslessly** reusing matched prefix KVs"* — their complaint about our regime is **coverage** (it
  cannot reuse non-prefix chunks), not latency. Useful: the lossless baseline is acknowledged as the
  accuracy reference, and the gap they attack is a different axis from ours.
- EPIC and KVLink were run **without offloading** ("their best-case TTFT") because they have no
  multi-tier storage — a fair-comparison choice worth imitating.
- Method: rFFT along the sequence dimension, low-pass filter keeping the lowest α fraction
  (α = 0.5, stable for α ∈ [0.3, 0.7]), L2-norm scores into a TopK selector. Also does **cross-layer
  asynchronous prefetching** and deferred positional-encoding recovery.
- Stack: Ubuntu 22.04.1, kernel 6.8.0, PyTorch 2.2.1, CUDA 12.4.

---

# SECOND FULL READ — 2026-09-02 (quote-verification pass; one paraphrase corrected, the separation sharpened)

All quotations verify except one bracketed paraphrase in the first section: the Fig. 4 caption reads
*"CPU-memory cache favors low recomputation ratios, while HDD cache requires more recomputation to
reduce I/O overhead"* — CPU memory, not "[SSD cache]". Corrected here; the substance (ratio rises
with slower media) is unchanged.

## 1. They say their cost model is workload-independent — by design

§4.3: *"The profiled quantities t_c, t_i, and t_o are determined by the model architecture and the
target hardware/storage path, rather than by the particular downstream workload. Therefore, a single
profiling-and-calibration pass at deployment time yields the r*."* And §5.3.2: the search *"took about
3–4 minutes for each hardware/storage configuration"* on *"the first 10 samples from the SAMSum
dataset"*, after which *"the resulting recomputation ratio can be reused for subsequent inference
requests."* **That is the cleanest separation sentence available: CacheTune's transfer cost is
load-blind by construction; ours exists because it is not.** Their own limitations concede the edge:
*"When the external storage bandwidth is extremely low or the asynchronous overlap window is
insufficient, the system may still be limited by I/O"*, and future work lists *"higher concurrency"* —
the tier experiments were not run under load.

## 2. The numbers behind the headline
- Calibrated ratios: **36.4 % (HDD) and 30.9 % (SSD)**; a fixed 15 % gives only **1.92× / 2.05×** on
  HDD / SSD vs the adaptive **2.36× / 2.34×** (§5.3.2). So the "adaptive" contribution on slow media is
  +0.3–0.4× of speedup, bought with 2× the recompute.
- Index generation: ~0.69 ms per 3K-token chunk, offline, reusable (§5.2).
- CPU-pool comparison (Table 2): CacheTune cuts mean TTFT by 25.3 % / 11.9 % / **74.4 %** vs
  CacheBlend / CacheSlide / vLLM Prefix Caching under the same offload — the 74 % is against lossless
  prefix caching's *coverage* problem, not its I/O.

## 3. Bibliography
Cites Cache-Craft, LMCache, Mooncake, CacheSlide (FAST'26), CacheClip, and **Ren et al. CHEOPS'25**
(the NVMe-offload I/O characterization) — now cited by four of our ten; it must enter the corpus.

## Re-read 2026-09-27 (sections 1–5.1; quotations grepped in the reading-order `pdftotext` output)

Reported as new by the 09-27 sweep; it was displaced from the ten on 09-02 and stays displaced. Two researchers disagreed on it (2.5 vs "a
CacheBlend-style quality rule"); the read settles it: non-prefix reuse, with the recompute ratio set once per hardware/storage configuration
— t_c, t_i, t_o "can all be measured by a one-time hardware-profiling step during deployment initialization"; the profiled quantities
depend on the hardware/storage path "rather than by the particular downstream workload"; "The crossover point at which the transfer time
equals the recomputation time yields the first-order analytical optimum" r0 = t_i/(t_c+t_i), refined by golden-section search. 2.0 of 4.
Our one-line answer: their transfer and recompute costs are constants profiled at deployment; ours are read per request from the running engine.
