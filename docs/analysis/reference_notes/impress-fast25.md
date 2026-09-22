# IMPRESS — Importance-Informed Multi-Tier Prefix KV Storage (FAST'25)

**File** `fast25-chen-weijian-impress.pdf` · Chen, He et al., Zhejiang Univ + Huawei Cloud ·
USENIX FAST'25 · `reference_papers/top10/impress-fast25.pdf` · **[read: full text 2026-08-27 (addendum below); re-read in full 2026-09-02, every quotation verified against the PDF — all verify]**

| axis | answer |
|---|---|
| tiers | **GPU + CPU memory + disk (SSD)** — a true three-tier prefix KV store |
| lossless? | **no** — loads only "important" tokens' KVs, discards the rest (H2O-style importance) |
| decides fetch-vs-recompute? | **no** — always loads, but loads *less*. Recompute (ReComp) is a *baseline*, never a runtime choice |
| prefetch signal | none of ours; caches are **pre-warmed** before TTFT measurement |
| hardware | 2× AMD EPYC 7763, 128 GB DRAM, **1× A100 80 GB**, PCIe 4.0 ×16; OPT-6.7B/13B/30B; prefixes 4.8k–5.7k tokens; 10 GB GPU + 32 GB CPU cache vs 55–65 GB of prefix KV |
| headline | 1.2×–2.8× TTFT over AttentionStore-like baselines; <1% accuracy drop |
| code | not stated (AttentionStore reimplemented by them because AS is not open-source) |

## Why this one matters most (threat assessment)

**IMPRESS independently establishes the qualitative half of our claim 1, at a top storage venue.**
Direct quotes:

- Abstract: *"When prefix KVs need to be stored on disks due to insufficient CPU memory, **reusing
  them does not always reduce TTFT**, as disk I/O latency is high."*
- §2.2: *"loading prefix KVs from GPU or CPU results in shorter TTFT compared to recomputation,
  **but loading from SSD leads to longer TTFT**. ... I/O latency from SSD to GPU ... **accounts for
  51%–98% of the total TTFT**."*
- §6.2: *"Other systems have longer I/O times, **sometimes exceeding ReComp's TTFT**."*

So "an SSD hit can lose to recompute" is **published prior art (FAST'25)** and must be cited as
such. We can no longer present the *existence* of the effect as new.

## What is still ours after IMPRESS

1. **Lossless.** IMPRESS buys its win by dropping tokens (importance-informed, ~25–50% retention,
   <1% accuracy). Our setting is bit-identical KV; no quality knob exists to spend.
2. **A decision, not a diet.** IMPRESS always loads — it only shrinks the payload. It never asks
   *per request* "is this hit worth taking at all?" and never declines one.
3. **Congestion as the signal.** Its measurements are on a **pre-warmed** cache with no queueing
   story; the idle-gate / queue-depth axis (the thing we measure PCR to have backwards) is absent.
4. **The quantified ceiling.** It reports the effect on one A100 with OPT models; it does not
   sweep the crossover or bound how much a perfect policy could recover (our Belady/clairvoyant arm).

**Action:** cite in §1 (true three-tier peers) and as the co-citation for claim 1. Rewrite any
sentence of ours that reads "no one has observed that an SSD hit can be worse than recompute" —
IMPRESS did. Our sentence becomes "IMPRESS observes it and pays for it with lossy retention; we
measure the lossless ceiling and act on it per request."

## Leads it gives us (papers we do NOT have)
- **AttentionStore** (ref [5]) — expands KV storage to local disks and **pre-loads them into CPU
  memory based on the scheduler's predictions for future requests**. That is the closest prior
  *prefetch-timing* work to ours after PCR. **Not in reference_papers — get it.**
- **ReComp** (ref [35]) — the "recompute everything" baseline they cite.

---

# ADDENDUM — full read, 2026-08-27 (all 16 pp)

## ⚠ 1. The p99 number we did not have — published, and it is the tail shape of our claim 2

§6.2, RTE / OPT-30B, **p99 tail TTFT**:

| system | p99 TTFT |
|---|---|
| **ReComp** (never reuse) | **3.9 s** |
| **AS-like** (AttentionStore-style: reuse from disk) | **9.3 s** |
| AS+H2O+LRU | 6.6 s |
| AS+H2O+LFU | 5.9 s |
| IMPRESS | 2.95 s |

**Disk-tier reuse makes the tail 2.4× worse than not reusing at all** (9.3 s vs 3.9 s), in a
peer-reviewed FAST paper. Our own claim-2 externality is the same shape — a hit buys p50 (−1.77 s)
and sells p95 (+33.9 s). **This is the strongest external corroboration in the corpus for the
p50/p95 decomposition**, and it is a *tail* result, which is where reviewers push hardest. Cite it
directly beside our numbers.

## 2. IMPRESS states the failure-under-load condition itself

On AttentionStore's disk tier: *"it doesn't fundamentally reduce the load time, as the latency from
disk cannot be fully hidden by computation in some cases … Thus, this approach **may fail under heavy
request loads or in preemptive scheduling scenarios**, due to the bottleneck of disk I/O."*

That is IMPRESS naming **congestion** as the regime where tier reuse breaks — the exact regime our
rule fires in. Use it to answer the Cache-Craft pipelining objection: FAST'25 already says overlap
stops working under load.

## 3. The lossy boundary is sharper than the earlier note implied — it changes the model's input

Unimportant prefix tokens are not recomputed, they are **discarded from the context**:

> *"The KVs of unimportant tokens in R are **not reused and do not participate in further
> inference**." … "Rimportant plus NR becomes the **de facto prefix used in the LLM inference,
> replacing** the set of {t^p} in S."*

So IMPRESS does not merely compress a cache — **it changes what the model reads**. Its importance
metric is **H2O's** (column sums of the attention-weight matrix). That makes the separation from us
clean and quotable: we return bit-identical KV for the same context; they serve a different context
and measure that the answer usually survives (<0.2% accuracy drop).

## 4. Robustness results worth knowing before we cite the headline

- **Not OPT-specific:** 1.7×–2.7× on **Llama2-7B and Llama2-13B** (PIQA, COPA).
- **Chunk-size insensitive:** 2.2×–2.4× over AS+H2O+LFU across chunk sizes 16→256.
- **Scales with corpus:** 1.2×–2.0× as OpenBookQA prefix data grows **65 GB → 400 GB**.
- **Contribution split varies wildly** by model/dataset — ITF/reorder/cache-management were
  60/30/10 on OPT-30B+RTE but 36/8/56 on OPT-13B+COPA. Worth noting if we ever attribute their win.
- **Overheads are small and honest:** probe-head identification ≈6% of system overhead; reordering
  <1 min and off the critical path; +0.5% chunk metadata and +1.2% storage for redundant probe-head keys.

## 5. Two more things to use

- **Continuous-batching coupling, stated by them:** *"shortening TTFT also reduces decoding latency
  for other requests, as modern systems use continuous batching."* Useful support for why a
  per-request fetch decision has queue-wide effects — the premise our congestion signal rests on.
- **Their related work confirms the gap we occupy:** prior cross-request prefix reuse works *"load
  entire prefix KVs, causing high I/O latency when KVs are on disk."* Nobody in their citation set
  declines the load; IMPRESS's answer is to shrink it.

---

# SECOND FULL READ — 2026-09-02 (quote-verification pass + what the addendum missed)

All quotations above verify against the PDF text. Three facts the earlier passes did not record, all
of which sharpen the separation:

## 1. It is built on FlexGen, not a serving engine — and the caches are pre-warmed

§5: *"We chose to implement IMPRESS on top of FlexGen [32] because its white-box model implementation
facilitates the development of our I/O-efficient KV identification method."* §6.2: *"We pre-warm both
CPU and GPU caches for all systems, except ReComp … before evaluating TTFT."* There is no arrival
process, no continuous batching in the measurement, no queue. **Every IMPRESS number is single-stream
I/O latency.** So "an SSD hit loses to recompute" is established by them *before* any congestion
exists — and what congestion adds, which is the thing our gate reads, is not in their paper at all.
That is a cleaner separation than "they have no queueing story": they measured the floor of the
effect; we measure its load-dependence and act on it per request.

## 2. The SSD is fast, and the hit still loses

§6.1: *"one 2TB Intel SSD whose measured read throughput is around 5GB/s"* — a datacenter-class
drive, 4× our Crucial's healthy rate. The effect is not a slow-drive artefact. Co-cite exactly this
way: even at 5 GB/s, single-stream, the SSD hit loses to recompute on one A100.

## 3. The baseline behind the 9.3 s p99 is AttentionStore with its prefetch disabled

§6.1: *"we disable its scheduler-aware optimizations to make it more suitable for general scenarios,
such as preemptive scheduling environments."* When we cite the 2.4× tail penalty (9.3 s vs 3.9 s),
say "AttentionStore-style reuse without scheduler-aware prefetch"; a reviewer who knows the paper
will otherwise point out the handicap. The reuse pattern is also synthetic: few-shot prompts as
prefixes with *"reuse frequency following a normal distribution"*, not a trace.

Smaller: read amplification 2.2× at 46 % important-per-chunk (§3.2); score-based caching lifts the
GPU hit ratio 68 % → 80 % (§6.3); the similarity threshold uses α = 0.6 (§4.3); retention 25 % (50 %
on COPA) in the headline runs (§6.2). Code: not released; FlexGen fork.

## Re-read 2026-09-23 against the three questions (GPU price / decision cost / per-level)

Targeted pass over §4.1 dataflow, §4.3 threshold derivation, §4.4.2 cache management and §6.4
"Overhead Analysis". Line numbers are in `impress-fast25.flow.txt`.

**Q3 first, because it is the one that moves against us — `per-level`.**
A single matched prefix genuinely spans three tiers in IMPRESS, and the fetch is satisfied piecewise
from whichever tier holds each chunk. The dataflow says it outright: the longest-common-prefix result
`R` is the run *"whose KVs are stored in **GPU memory, CPU memory, or disk**"* (l.706), and then *"If
KVs in `R_important` are not in GPU memory, they are loaded from disk **or** CPU memory"* (l.714–715).
§4.4.2 walks the levels explicitly per chunk: *"If the chunk is already in the GPU cache … If the chunk
is in the CPU cache, after transferring the vectors to the GPU … Should the chunk reside on disk,
IMPRESS loads it into CPU cache, transfers the necessary vectors to the GPU … This new score is then
assessed against the lowest scores in both caches to decide whether the chunk should be **promoted to
the GPU cache, remain in the CPU cache, or stay on disk**"* (l.1355–1369). **Caveat that keeps our
separation alive:** the *stopping point* IMPRESS chooses is in **token-importance space** ("only the
essential KVs to be loaded", l.633–634), not in level space. Which level a chunk is fetched from is a
consequence of a *placement* policy, never a per-request cost comparison across levels. So "per-level
data layout with a per-chunk level walk, but no per-level cost arithmetic" is the accurate sentence —
**"one binary hop" is wrong for IMPRESS and must not be written.**

**Q1 — GPU-side quantity in the decision arithmetic? `no`.**
Two decision rules, neither reads the GPU. (a) The similarity threshold is a closed-form statistical
expectation with a hand-tuned slack: `E(Jaccard) = (k/n)/(2−(k/n))`, *"We set the threshold `t = j^α`,
where we **empirically choose α = 0.6** in our experiments"* (l.1168–1171) — MANUAL CONSTANT over an
analytic expectation. (b) The admission score is *"a score to each chunk based on its **access
frequency and the proportion of important keys or values** it holds"* (l.1324–1326), i.e. cache-side
only; the worked example uses request frequency (a workload property), not GPU state. Queue depth,
batch occupancy and prefill rate appear nowhere in either. Continuous batching is invoked only as
motivation (l.399–402) and "heavy request loads" only as a criticism of AttentionStore (l.429).

**Q2 — cost of deciding? `MEASURED` (as a fraction, not an absolute).**
§"Overhead Analysis": *"The similarity-guided important token identification technique in IMPRESS
loads keys from the probe heads to determine the important token index set. While this adds some I/O
and computation overhead, **it averages only 6% of our system's overhead** due to the limited number of
probe heads, resulting in minimal loading and computation"* (l.1796–1800). Index *construction* is
measured and pushed off-path: *"KV reordering asynchronously sorts tokens by importance and repacks
them onto disk, with a **total experimental execution time of less than one minute**. This process is
non-intrusive to TTFT as it operates outside the critical path"* (l.1801–1803). Space cost measured
too: *"less than 0.5% of the chunk's memory"* (l.1806–1807) and probe-head key replication at
*"1.2% of the total storage of all prefix KVs"* (l.1810–1811). **Weakness to exploit:** "6% of our
system's overhead" has an undefined denominator and no absolute time, and the reordering minute is a
whole-corpus batch figure, not a per-request one — so they measure *that it is small*, not *what it
costs a request*. Still: they did put a number on it and we must not say they ignored it.
