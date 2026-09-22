# LMCache — the paper (arXiv 2510.09665v2, Dec 2025)

**File** `02_LMCache.pdf` · Liu, Yao, Cheng, Jiang et al., **Tensormesh Inc. + University of Chicago** ·
`reference_papers/top10/lmcache-2510.09665.pdf` · **[read: full text 2026-08-27 (addendum below); re-read in full 2026-09-02, every quotation verified against the PDF — all verify]** — RELATED_WORK previously cited
only the **repo**; this is the paper, and it changes two things for us.

| axis | answer |
|---|---|
| tiers | GPU → CPU DRAM → storage → network (Redis / Mooncake / S3 / GDS via connectors). **Headline eval is DRAM-only: 500 GB of CPU memory, no SSD arm** |
| engines | vLLM **and SGLang**, via a modular connector that decouples LMCache from engine churn |
| lossless? | yes (compression is an optional control-API operation) |
| hardware | **8× H100** (GMI Cloud); Llama-3.1-8B through **Qwen3-Coder-480B**; LongBench + emulated multi-round QA + real traces from "company F/G" |
| baselines | basic vLLM (v0.10.2, GPU-only prefix cache); **vLLM v0.11.0's own CPU offloading**; two commercial endpoints |
| headline | 1.9–8.1× smaller TTFT at QPS=1; 2.3–14× higher query rate at equal TTFT; 4.4–6.6× smaller TTFT at high QPS on real traces; "up to 15×" in the abstract is **throughput**, not TTFT |
| code | https://github.com/LMCache/LMCache |

## Two things this changes for us

**1. LMCache publicly documents the weakness of our own substrate.** §8.2, on why it beats
vLLM's built-in offloading:

> *"basic vLLM CPU offloading ... employs **per-layer and per-16-token transmission and is unable
> to fully utilize the loading bandwidth**"*

That is the stock `OffloadingConnector` we build on. It is a citable, third-party statement that the
shipped path leaves transfer bandwidth on the table — which is the same stack our v4 root-caused two
fixes in. Strengthens the §7 argument that our baseline is not a strawman **and** gives us the
external source for why it is improvable. It also sets expectations honestly: part of any win we
measure over stock vLLM is transfer-efficiency headroom LMCache has already named.

**2. Their headline evaluation has no SSD tier.** 500 GB of CPU DRAM on an 8×H100 box means every
number in the paper is a GPU↔DRAM story. The SSD-tier question — where a hit can cost more than a
recompute — is *not* answered anywhere in this paper, on hardware where it would rarely bite anyway.
Our 16 GiB GPU / 65 GiB DRAM / 400 GiB SSD box is the regime their evaluation skips.

## Enterprise lessons they report (§9) — worth citing

- Fetching KV from a **remote** storage backend does benefit prefill delay (their deployment data).
  Note the asymmetry with our finding and do not overstate ours: their remote path is DRAM-backed
  and cluster-scale.
- **Context truncation — standard industry practice — cuts prefix cache hit ratio roughly in half.**
  A genuinely useful workload fact: real hit rates are lower than benchmark hit rates, which raises
  the value of getting the *admission* decision right and lowers the value of pure hit-rate chasing.

**Action:** update the LMCache row in RELATED_WORK §1 — it currently says "3.7–6.8× vs vLLM without
KV reuse" (repo figure). The paper's own numbers are 1.9–8.1× TTFT / 2.3–14× rate, and the
comparison to name is *vLLM's own CPU offloading*, not "vLLM without KV reuse".

---

# ADDENDUM — full read, 2026-08-27 (all 19 pp)

> ## ⚠⚠⚠ LMCache's own paper calls for our contribution, by name, as a thing their system does not do.

## 1. The sentence. §8.4, on loading from a remote backend

> *"We note, however, that loading KV cache from the remote backend introduces greater latency than
> loading from CPU memory, since the remote backend has a much lower bandwidth. As a result, **the
> loading delay may even surpass the prefill delay**, particularly when the input context is short or
> model is small, as prefilling is too fast in such cases — a scenario that we will demonstrate later
> in §8.7. **Thus, adaptive decisions between KV cache loading and prefilling need to be made** when
> KV cache resides in a remote storage server."*

**This is the deployment-SOTA system, in its own paper (Dec 2025), stating claim 1's phenomenon and
naming the adaptive load-vs-prefill decision as a needed capability it lacks.** It is a far better
"the field names this gap" citation than KVP's future-work line — it is on our exact axis, from the
system we compose with, and it is a *call for the mechanism*, not just an observation of the problem.
Supersedes the pessimistic note in `io-survey-oracle.md` about having no such citation.

## 2. And they measure the crossover. §8.7, Figure 15

Prefill measured on **B200** machines; loading delay swept over network bandwidth:

| bandwidth | when does loading beat prefill? |
|---|---|
| **32 Gbps** | **only above 256K tokens** of input context |
| 64 Gbps | at all context lengths |
| 128 Gbps | at all context lengths |

> *"These results suggest that **LMCACHE's KV cache loading should be adaptive**: under low bandwidth,
> loading should be enabled only when the context length surpasses **the crossover point where
> loading becomes faster than prefilling**."*

**A published crossover, in exactly our variable, with an explicit call for an adaptive rule and no
implementation of one.** Three consequences:

1. **Our claim-1 scoping now has a quantitative anchor.** The question "does an SSD hit pay?" becomes
   "where does our delivered SSD→GPU bandwidth sit relative to their 32/64 Gbps knees, given *our*
   prefill speed?" Report our numbers against this axis.
2. **The crossover moves with GPU speed, and that cuts against us — say so first.** Their prefill is on
   **B200**, where prefill is so fast that loading rarely wins. On 3090s prefill is much slower, which
   makes loading win *more* easily. Honest framing: our hardware is favourable to the *cache*, and we
   still find regimes where the hit does not pay. That is a stronger result than the reverse, and
   pre-empts "your GPUs are too slow, that's why loading loses".
3. **It is the second published crossover claim, with a different shape from MTDS's.** MTDS asserts a
   *convex* load curve in token count giving **two** crossings; LMCache measures **one** monotone
   crossing in context length parameterised by bandwidth. They cannot both be the general case.
   `analyze_load_linearity` can adjudicate.

## 3. The counter-evidence, stated fairly. §8.8 "Real-World Lessons"

Their headline lesson runs the *other* way and we must quote it, not bury it:

> *"**Loading from remote storage is faster than prefill.** … historically low throughput of remote
> object stores such as Amazon S3 … offered loading speeds as low as 100 MBps. Recently … with
> Amazon S3 Express, the throughput has increased from 100 MBps to nearly 1 GBps. Our users, such as
> **Company C**, have adopted LMCACHE to load KV caches from their own remote object store, achieving
> **22–32% lower TTFT compared to full prefill**."*

So: in production, at ~1 GBps, remote loading wins by 22–32%. Our claim must be scoped to say *where*
the hit fails to pay, not that it generally does. Note also the internal tension worth a footnote —
§8.7 says loading loses below 256K tokens at 32 Gbps (= 4 GB/s), while §8.8 reports wins at ~1 GBps
(= 8 Gbps). The reconciliation is prefill hardware: §8.7 is on B200, §8.8 on customer fleets.
**The crossover is a function of *both* transfer bandwidth and prefill throughput** — which is exactly
why a static rule fails and a measured, per-deployment one is needed.

## 4. The bandwidth gap in our substrate, quantified. Table 5

| method | achieved loading bandwidth from CPU memory |
|---|---|
| **LMCache** | **400 Gbps** |
| **vLLM's native CPU offloading** | **88 Gbps** |

A **4.5× gap**, measured, in their own ablation. Cause given in §5/§8.6: vLLM moves data **page by
page** (a page = 16 tokens × 1 layer, 20–63 KB for Llama/Qwen/GPT-OSS), and *"each transfer operation
triggers a CUDA memory copy, which involves preparing metadata beforehand and sending a completion
signal afterward"*; LMCache batches into **256-token chunks** via a streaming GPU buffer. **This is
the concrete number behind our "the shipped path is improvable" argument** — cite Table 5, not the
prose. It also independently confirms CacheTune's `t_o` (per-layer fixed pipeline overhead: kernel
launches, event sync, allocator) as a real and large term.

## 5. Other facts worth holding
- **Context truncation, precise numbers:** prefix cache hit ratio drops **~85% → 45%** on Company F's
  real traces under sliding-window truncation (the abstract's "by half"). They advise against
  dynamically adding/removing context tokens.
- **Production hit rates are higher than expected:** ~**50%** for Company G; *"Previously, people
  thought KV caches could only be reused for fixed system prompts"* — modern apps show "dynamically
  reusable contexts".
- **Reuse per token is rising:** >19% of users reuse stored tokens more than 1.5×; the share of KV
  cache exceeding GPU memory grew over five tracked weeks.
- **SGLang results exist** (§8.7 end): Qwen3-32B on 2× H100 TP=2 — LMCache ≈ SGLang's *native* CPU
  offloading in performance, but SGLang native *"lacks a distributed storage backend capable of
  efficiently offloading data across a hierarchical set of storage devices, such as local disks."*
  Relevant to the HiCache target in §7.
- **Delayed decode-KV storing**: batches writes until a chunk's worth of tokens accrue — the write-side
  analogue of admission control.
- Breadth: 8 storage backends (NFS, WEKA, GPU-Direct Storage, Mooncake Store, NIXL, S3, InfiniStore,
  Valkey), 4 processor families (NVIDIA, AMD, Ascend, TPU), 2 engines.
- Async compute/IO overlap reduces end-to-end delay by **1.46×**; PD disaggregation beats vLLM native
  by 1.53–1.84× mean TTFT.

---

# SECOND FULL READ — 2026-09-02 (quote-verification pass + four facts the addendum missed)

All quotations above verify. Four things the earlier passes did not record:

## 1. The paper evaluates LMCache v0.3.6 — and the remote link in §8.4 is 15 Gbps

§8.1: *"We compare LMCACHE v0.3.6 with several baselines"*. Our R5/R6 ran on 0.5.3 and the current
stable is 0.5.4, so the paper's numbers are two minor versions behind ours — say so when comparing.
§8.4: the centralized storage server *"is connected to the GPU instance with a bandwidth of 15 Gbps"*.
**That is 1.9 GB/s — between our Crucial (1.2 GB/s) and our healthy Kingston (3.3 GB/s).** The
setting in which LMCache itself says *"adaptive decisions between KV cache loading and prefilling need
to be made"* is, in bandwidth, our SSD tier. Their §8.7 sweep then puts the 32 Gbps crossover at
256K tokens on B200; at 15 Gbps and on 3090-class prefill the crossover moves, which is exactly the
point of measuring it per deployment.

## 2. The connector API already contains a "not now" — but not a "never"

Table 2 / §6: `get_num_new_matched_tokens` *"Returns None if the LMCACHE decides to let vLLM process
other requests first and put this request back to waiting queue"* — *"overlapping this request's I/O
with other requests' computation."* So the shipped API has a **defer** lever (re-queue while loading)
but no **decline** lever (recompute instead of loading). Our gate is the missing branch on the same
interface. Relevant to the vLLM request-lifecycle walkthrough (meeting point 3): this is where the
decision sits in the engine.

## 3. LMCache prefetches queued requests' KV during their queue wait

§5.2 *Asynchronous compute & prefetch*: *"LMCACHE exploits this idle interval to prefetch the queued
queries' KV cache from slower storage tiers into faster ones"* — a queue-wait-triggered prefetch, the
same family as PCR's queue-depth trigger. Co-cite on the prefetch-timing axis (C7): the incumbent
prefetches *on arrival into the queue*; PBKV gates on idle capacity; we measured which side is right
under tier saturation.

## 4. Cake is in LMCache's own bibliography

References: *Jin, Liu, Zhang, Mao. Compute or load KV cache? why not both? ICML 2025.* The paper our
corpus missed for a year was cited by the incumbent we compose with. Backward-citation passes over
the incumbents' reference lists are the cheapest prior-art instrument we have, and we had not run one.
Strata is cited too (Xie et al. 2025, for the 1–2 MB PCIe efficiency point).

---

## Re-read 2026-09-23 against the three questions (GPU price / decision cost / per-level)

Targeted pass over §4, §5.2, §6, §7, §8.4, §8.7. Every quote below grepped in
`txt10/lmcache-2510.09665.flow.txt`; line numbers are that file's.

**Q1 — does a GPU-side quantity enter the decision arithmetic? → `no`.**
There is no load-vs-prefill rule at all, and no GPU-side term anywhere in a threshold. The paper
*asks for* the rule twice and builds neither:
- §8.4 (L1434, L1509–1512): *"the loading delay may even surpass the / prefill delay, particularly
  when the input context is short or model is small, as prefilling is too fast in such cases—a
  scenario that we will demonstrate later in 8.7. Thus, adaptive / decisions between KV cache
  loading and prefilling need to be made / when KV cache resides in a remote storage server."*
- §8.7 / Fig. 15 (L1749–1752): *"results suggest that LMCACHE's KV cache loading should / be
  adaptive: under low bandwidth, loading should be enabled / only when the context length surpasses
  the crossover point / where loading becomes faster than prefilling."* — the proposed variable is
  **context length alone**, parameterised offline by link bandwidth. No queue, batch, occupancy or
  prefill-rate term. `min_retrieve_tokens` is never named in the paper.
- The two places GPU state *is* read are not prices. §5.2 (L765–768): *"the arriving query has to
  wait in queue. LMCACHE exploits / this idle interval to prefetch the queued queries' KV cache /
  from slower storage tiers into faster ones"* — the queue wait is an **opportunity window**, not a
  cost term. §6 Table 2 (L824–827): `get_num_new_matched_tokens` *"Returns None if the LMCACHE
  decides to let vLLM / process other requests first and put this request back to waiting / queue"*
  — a **defer** lever with no stated rule behind it, and still no decline branch. Routing (§7,
  L1001–1003) targets *"the instance with the highest expected cache hit rate"*; "load balancing"
  appears only as a trigger for `move` (L1039), never in arithmetic.

**Q2 — cost of deciding? → `ASSERTED AWAY`** (and never numbered anywhere in the paper).
§6 design objectives, L929: *"Minimum API-level overhead: it does not introduce overheads (e.g.,
inter-process communication) at API level."* That is the only claim about the cost of its own
control path. The cache controller keeps *"a token pool that records all tokens currently stored in
the KV cache backend"* (§4 Lookup, L588–589) and the controller serves `lookup(tokens)` from an
*"in-memory global KV cache state"* (L1033–1035), but **no lookup, hash, token-pool or controller
latency is reported**. Greps over both extractions for `negligib|microsecond|µs|amortiz|ms` return
nothing on this axis; every use of "overhead" (27 hits) is about data movement or CUDA launches.
For a shipped production system this is a real gap and we can say so.

**Q3 — hit spanning levels? → `one hop`.**
A hit is located in one place and taken from there. Controller lookup returns
`list[inst_id, device, hit_tokens]` (Table 3, L1009) and the P2P example picks a single source:
*"The instance can then choose to, for example, load KV cache from a peer with maximum hit_chunks"*
(L1050). Prefetch moves whole objects **ahead of time** between tiers, with the destination set by
config, not by a per-hit rule: *"LMCACHE allows users / to configure the target tier for prefetching
based on their own / needs in latency SLO and resource constraints"* (L771–773). Layer-wise
pipelining (§5.2) splits a load across layers **in time within one hop**; nothing decides a
stopping point or a per-level split.

**What this changes for us.** Nothing is retired; the composition target is confirmed empty on all
three axes, and §8.4/§8.7 remain the strongest "the incumbent names the gap" citation — but note
precisely what it asks for: a **context-length** threshold calibrated against **link bandwidth**,
i.e. their own ask is the offline, one-resource version of our rule. Our separation is (a) measured
in-run and (b) both resources, not "they have no rule at all about loading vs prefilling".

**At risk from this pass.** Nothing new. Keep the standing correction: LMCache ships a static
decline knob (`min_retrieve_tokens`) in code even though the paper never names it — never write
"ships no rule", only "no *adaptive* rule".

**Rank.** Still 6. No movement: closer in ambition (it asks for our decision by name) but further in
substance (it builds none of it, and has no SSD arm and no decision-cost accounting).
