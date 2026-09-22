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

## Re-read 2026-09-23 against the three questions (GPU price / decision cost / per-level)

Targeted pass over §II (related threads), §III (methodology), §IV.A–B, §V.A–B and §VI.B–C.
Line numbers are in `kvcache-ssd-offload-lmcache-imns26.flow.txt`.

**Q1 — GPU-side quantity in the decision arithmetic? `no`.** There is no decision arithmetic to put
one in: *"We do not propose a new serving engine or a new KV policy"* (l.116–117). The one rule they
offer is an **operator-time, configuration-time** choice between two I/O paths: *"The measurements
suggest a simple decision rule based on two workload properties: **repetition structure and memory
slack**"* (l.503–505) — and "memory slack" is **host RAM / page-cache residency**, not GPU state
(*"stable warm latency independent of **host** memory pressure"*, l.511–513). The measurements are
explicitly load-free: *"This is worse on average in our **single-user** short-context setting"*
(l.462). Nothing reads a queue, a batch or a prefill rate. **This is the cleanest "no" of the three.**

**Q2 — cost of deciding? `ABSENT` for any policy of their own** (they have none), **but they do
measure filesystem metadata I/O**, which is the nearest datum and worth citing when we price our own
directory lookup: *"The few residual reads in the old traces are **metadata reads** (e.g., ext4
inode/journal activity), not LMCache data fetches. Across Set A–D, these metadata reads remain tiny
compared with writes: the archived traces contain only **14–44 such events per scenario**, while write
counts range from 13,199 to 30,994 … the ratio of metadata reads to data writes stays close to
**1:900–1:1000**"* (l.289–298). That is a block-level bound on directory/index traffic on the exact
stack we run — it is *not* a measurement of a decision's latency, and we should not present it as one.
No "negligible", no "amortized", no microsecond figure appears anywhere in the paper.

**Q3 — per-level or one hop? `per-level` in the ANALYSIS, no stopping mechanism.** ⚠ **This is the
finding that moves against us.** They locate the problem exactly at the level boundary, and name it:
whether loading wins *"depends on object granularity and **the boundary between GPU-resident and
storage-resident reuse**"* (l.476–478). The mechanism is a two-level granularity mismatch, measured:
*"vLLM's GPU prefix cache works at **16-token blocks**, while LMCache persists **256-token chunk
files** … the first 80 tokens fit into five full GPU prefix blocks, but the remaining 14-token tail
does not … a warm Set A request must read the full ~12 MB chunk file from SSD even though **only the
tail remains logically useful after GPU prefix matching**. Relative to the unmatched 14-token tail,
this is about a **6.7× read amplification**"* (l.345–354). So a single hit demonstrably lives partly in
GPU and partly on SSD, and they price the split. **What they do NOT do is decide where to stop** —
their remedy is layout (*"finer-grained persistence for partial tails"*, l.482–485), and the runtime
decision is left explicitly unclaimed (l.496–501). Our per-request stopping rule survives; the
*observation* that the hit spans levels and that the GPU-resident boundary decides the outcome is
**already published, on our exact stack (vLLM + LMCache + local NVMe)**.
