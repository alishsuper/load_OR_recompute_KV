# Mooncake — "Mooncake: A KVCache-centric Disaggregated Architecture for LLM Serving" (arXiv 2407.00079v4, 3 Sep 2025)

Ruoyu Qin, Zheming Li, Weiran He (Moonshot AI) · Mingxing Zhang, Yongwei Wu, Weimin Zheng (Tsinghua) · Xinran Xu (Moonshot AI) ·
`reference_papers/top10/mooncake-2407.00079.pdf` (23 pp) · trace open-sourced at `github.com/kvcache-ai/Mooncake` ·
**[read: full text 2026-09-22; every quotation below grepped in the extracted PDF text, fragment by fragment where the
extraction interleaves Figure 8 — see §(g)]** · read to settle the 2026-09-02 displacement reason and the admission question.

> ### VERDICT UP FRONT: **do not admit.** Mooncake is the earliest per-request compare of a transfer time against a
> recompute time with a queue term — we must never claim that structure. But the tier it prices is **remote DRAM over
> RDMA**, not a drive; the word "SSD" occurs **four times in 23 pages and never once in the evaluation**; the decline
> branch is a **prefix-length ratio against a constant "currently adjusted manually"** that reads no load at all; and
> nothing is bounded. Under the registry's own `_rule` it scores **1.5 of 4** and displaces nobody.

## ⚠ Two corrections to the register

1. **The 09-02 displacement reason is half wrong.** It reads *"multi-node cluster KV pool — not runnable on one 2×3090
   box and no fetch decision."* The **"no fetch decision" clause is false**: §6.2 states an explicit *"we prefer to
   compute"* rule and a transfer-vs-additional-prefill time comparison. The **first clause is right and understated**:
   it is not merely multi-node, the evaluated pool is **DRAM only**. And the composability clause is now soft — LMCache
   0.5.4 ships `mooncakestore://` (see §(d)3) — but what composes is the **store**, not Conductor.
2. **This PDF is not the FAST'25 paper.** It self-identifies as *"Preprint Tech Report by Moonshot AI and MadSys @
   Tsinghua"*; `pdfinfo` title is *"Mooncake: A KVCache-centric Disaggregated Architecture for LLM Serving"*; grep for
   `USENIX` returns one hit and it is reference [12] (Orca, OSDI'22). FAST'25 published a **separate, differently-titled**
   Mooncake paper by the same group — **read 2026-10-19** (`reference_papers/fast25-qin.pdf`, shared by Prof. Du; note
   `mooncake-fast25-qin.md`): the same Algorithm 1, the same DRAM-over-RDMA tier, SSD never evaluated. Cite FAST'25, not
   this preprint. `peer_reviewed` for *this* artifact is **false**; for the FAST'25 one, true.

## (a) What it is

| axis | answer |
|---|---|
| system | the production serving platform for **Kimi** (Moonshot AI). Disaggregated **prefill cluster / decoding cluster**, plus a global scheduler called **Conductor** that picks a (prefill, decoding) instance pair per request |
| the pool, as framed | *"leverages the underutilized CPU, DRAM, and SSD resources of the GPU cluster"* (abstract); §3 *"groups the CPU, DRAM, SSD, and RDMA resources of the GPU cluster to implement a disaggregated KVCache"*. Figure 1's node boxes are labelled `CPU/DRAM/SSD`. **These four mentions are the entire SSD content of the paper** |
| the pool, as built | Figure 3's caption is *"The KVCache pool in CPU memory."* §3: *"In CPU memory, KVCache is stored as paged blocks"*, LRU/LFU eviction, moved by *"a separate (GPUDirect) RDMA-based component called Messenger"*. §5.2: *"the scheduling of prefill nodes only considers the KVCache distribution and the available DRAM size"* |
| mechanisms | chunked pipeline parallelism (CPP) for long-context prefill; **layer-wise prefill** (async load/store overlapped with the per-layer compute); hash-chained prefix blocks (block size 512); heuristic **hot-spot migration** (replicate hot blocks) |
| hardware | *"8 NVIDIA-A800-SXM4-80GB GPUs, each with 80GB HBM, connected by NVLINK; equipped with RDMA network cards that support up to 800 Gbps of interconnect bandwidth between nodes."* **No storage device is named anywhere in the testbed.** The only bandwidth figure in the whole paper is that 800 Gbps NIC (`grep "GB/s"` → 0 hits; `grep "Gbps"` → 1 hit) |
| the model | **a dummy model.** *"all the ex-/perimental results reported in this paper are based on replayed traces of real workloads, but using a dummy model that follows the same architec-/ture as LLaMA2-70B"* — right shapes and timings, no real weights and no real text |
| traces | 23,608 entries over 1 hour; *"The trace includes only the timing of request arrivals, the number of input tokens, and the number of output tokens, the remaped block hash, without any real user content."* Avg input **7,590** tokens, avg output **182**. Block hit CDF: *"over 50% of cache blocks remaining unused while certain blocks are accessed tens of thousands of times"* |
| workloads evaluated | ArXiv Summarization (8,088 in, ~0 % cache), L-Eval (19,019 in, >80 % cache), **simulated** 16k/32k/64k/128k at 50 % cache ratio (Poisson), and real replay (7,955 in, ~50 %, timestamp-based) |
| baseline | *"We employ vLLM, one of the state-of-the-art open-source LLM serving systems, as our experimental baseline."* — **vLLM is what Mooncake is measured against, not what it is built on** |
| headline | 20 %/40 % throughput on the public sets; *"enhancements ranging from 50% to 525%"* on simulated data; *"Mooncake can process approximately 75% more requests while adhering to the SLOs"* on real replay |
| ceiling / bound | **none.** No oracle, no optimality claim, no analytical bound anywhere |
| reuse honesty (useful to us) | *"Theo-/retically, up to only 50% of the KVCache can be reused in our current workloads, even if we assume both the capacity of storage and the TTFT SLO are infinite"*; Table 1 puts LRU at 0.30–0.51 hit rate for 1k–∞ blocks |

**What is real / what is emulated.** Real: an 8P+8D (and 10P+10D, and 4-node) A800 cluster with real RDMA, replaying real
arrival timestamps. Emulated or absent: the **model** (dummy), the **prompt text** (lengths + remapped hashes only), and
**any storage device at all**. The Figure 8 scheduling experiment — the *only* place §6.2's rule is exercised — was run
*"using idle machines overnight, and replayed 23,000 real-world requests for the experiment"*, i.e. **not under the
production load whose congestion motivates the rule**.

## (b) The decisions it makes, quoted

### Algorithm 1, "KVCache-centric Scheduling Algorithm" (p. 10)

```
 5: for instance ∈ P do
 6:     prefix_len ← instance.prefix_len
 7:     Tqueue ← EstimatePrefillQueueTime(instance)
 8:     if best_prefix_len / prefix_len < kvcache_balancing_threshold then   ▷ Cache-aware prefill scheduling
 9:          Tprefill ← EstimatePrefillExecutionTime(len(R.prompt_tokens), prefix_len)
10:          if TTFT > Tqueue + Tprefill then
11:               TTFT ← Tqueue + Tprefill
12:               p ← instance
14:      else                                    ▷ Cache-aware and -balancing prefill scheduling
15:          transfer_len ← best_prefix_len − prefix_len
16:          Ttransfer ← EstimateKVCacheTransferTime(instance, best_matched_instance, transfer_len)
17:          Tprefill ← EstimatePrefillExecutionTime(len(R.prompt_tokens), best_prefix_len)
18:          if TTFT > Ttransfer + Tqueue + Tprefill then
19:               TTFT ← Ttransfer + Tqueue + Tprefill
20:               p ← instance
25: if TTFT > TTFT_SLO or TBT > TBT_SLO then reject R; return
28: if best_prefix_len / p.prefix_len > kvcache_balancing_threshold then
29:      TransferKVCache(best_matched_instance, p)                          ▷ KVCache hot-spot migration
```

**THE STRUCTURAL POINT WE MUST CONCEDE.** `TTFT ← Ttransfer + Tqueue + Tprefill`, minimised over candidates, is
Mooncake's, published 2024-07. **"Compute the times under load and take the minimum" is not a novelty we can claim**
(our own wording, not the paper's — Mooncake states the sum, never that slogan).

**THE TECHNICAL POINT THAT SAVES US, and it is sharper than the 09-22 sweep had it.** Look at line 8. The `if/else` is
decided by a **ratio of prefix lengths against a constant** — `best_prefix_len / prefix_len` vs
`kvcache_balancing_threshold`. That ratio, not a time, picks **which formula is used for that instance**. Consequently:

> **Mooncake never prices both options for the same instance.** For a given candidate, either `Ttransfer` is in the sum
> or it is not, and the length ratio decides which — the load-vs-recompute comparison our rule makes is never performed.
> The `Tqueue` term then chooses **the instance**; the length ratio chooses **transfer vs. compute**. Two decisions in
> one loop, and only the first one reads load.

Two further details of the rule, from the algorithm rather than the prose: what is declined is only the **marginal**
remote transfer of `transfer_len = best_prefix_len − prefix_len` tokens (the local prefix is used either way — this is
MTDS's *Partial Load*, not a declined hit), and the ratio is undefined when an instance holds nothing (`prefix_len = 0`),
which is a heuristic's signature, not a cost model's.

### §6.2, the prose rule (p. 11 — extraction-hazard quotes, see §(g))

> *"requests may not always be directed to the prefill instance with the longest prefix cache length due to high instance
> load. In such cases, the conductor forwards the cache’s location and the request to an alternative instance **if the
> estimated additional prefill time is shorter than the transfer time**."*

> *"More importantly, **we prefer to compute the in|put tokens if the best remote prefix match length is no larger than
> the current local reusable prefix multiplied by a threshold**"*

### Where every quantity comes from — the column that decides the admission

| quantity | provenance, in the paper's words |
|---|---|
| `Tprefill` | **offline fit.** *"to predict the computation time of the prefill stage for a request, we employ a predictive model derived from offline test data. This model estimates the prefill duration based on the request’s length and prefix cache hit length."* … *"the error bound of this prediction is small as long as enough offline data is available"* |
| `Tqueue` | **a sum of those same offline estimates.** *"The queuing time for a request is calculated by aggregating the prefill times of all queued requests."* Not a measured wait — a modelled backlog |
| `Ttransfer` | **never specified.** The paper names the difficulty and stops: *"More difficulty lies in predicting the transfer time because it is determined not only by the size of the transferred data but also by the current network status, especially whether the sending node is under congestion."* No estimator, no measurement procedure, no number. Their *answer* to congestion is **replication**, not a load-aware decline: *"This also necessitates the replication of hot KVCache blocks"* |
| `kvcache_balancing_threshold` | **a manual constant.** Footnote 1: *"This threshold is currently adjusted manually, but can be adaptively adjusted by an algorithm in the future."* |
| the decision's own cost | **asserted away**, see §(f) |

### The other decision: request-level admission (§7)

Orthogonal to ours and worth keeping straight. Conductor rejects whole **requests** under overload —
*"If the SLO is not achievable, Conductor directly returns the HTTP 429 Too Many Requests response status code"* —
with Early Rejection and Early-Rejection-Based-on-Prediction. Table 3: 4,183 → 3,771 → 3,589 rejected requests at 2×
replay. **This is dropping work, not declining a cache hit.** We never drop a request; conflating the two would be a
category error in either direction.

## (c) Is there a real SSD tier? — No.

`grep -i ssd` over the extracted text returns **four hits, all architectural framing**: the abstract sentence, the §3
overview sentence, and two `CPU/DRAM/SSD` labels inside the Figure 1 diagram. There is **no fifth**. Specifically:

- **The testbed has no drive.** *"8 NVIDIA-A800-SXM4-80GB GPUs … equipped with RDMA network cards that support up to
  800 Gbps of interconnect bandwidth between nodes. Each node deploys either a prefill instance or a decoding instance."*
- **The pool is DRAM.** Figure 3's caption: *"The KVCache pool in CPU memory."*
- **Scheduling looks only at DRAM.** *"the scheduling of prefill nodes only considers the KVCache distribution and the
  available DRAM size."*
- **`swap` never names a destination device.** The one place tiering is implied — *"The hottest blocks should be
  replicated to multiple nodes to avoid fetching congestion, while the coldest ones should be swapped out to reduce
  reserving costs"* (§1) — says "swapped out" with no target, no cost, and no measurement.
- **No storage bandwidth exists in the paper.** `GB/s` → 0 hits; `Gbps` → 1 hit (the NIC); `filesystem`, `NVMe`,
  `page cache`, `O_DIRECT`, `io_uring` → 0 hits each; `lower-tier` → 1 hit, and it is the motivating sentence, not a
  measurement.

So the cost Mooncake prices is a **remote-DRAM→local transfer over 800 Gbps RDMA**, four to five orders of magnitude
cheaper per byte than the hop our rule gates. Its `Ttransfer` and our `Tssd` are not the same term.

## (d) Score against the registry's four criteria

| # | criterion | score | one line |
|---|---|---|---|
| 1 | makes the fetch-vs-recompute decision | **½** | Yes in words — *"we prefer to compute the in\|put tokens"* — but the gate is a **prefix-length ratio against a manual constant**, it declines only the **marginal** remote transfer (the local prefix is used regardless), and the algorithm **never prices both options for the same instance** |
| 2 | real SSD tier | **0** | "SSD" appears 4× in 23 pp, all in framing; the evaluated pool is *"The KVCache pool in CPU memory"* over RDMA; the testbed names no drive and the paper contains no storage bandwidth number at all |
| 3 | composes with LMCache / vLLM | **½** | LMCache 0.5.4 **does** ship `mooncakestore://` (`storage_backend/connector/mooncakestore_connector.py`, `mooncakestore_adapter.py`, `distributed/l2_adapters/mooncake_store_l2_adapter.py`, and `MooncakeLookupClient` — the **only** external lookup-client scheme). But that composes with **Mooncake Store**, a distributed RDMA store needing `metadata_server` + `master_server_address`; the `mooncake` package is not even installed in `.venv_lmcache`. **Conductor and Algorithm 1 are not the open part**, and in the paper vLLM is the *baseline*, not the substrate |
| 4 | bounds the decision | **0** | No bound, no oracle, no ceiling. The rule is never ablated: Figure 8 compares four **whole schedulers**, and §8's end-to-end results never isolate §6.2 at all |

**Total: 1.5 / 4** on the generous reading (1 / 4 on the strict one, which is what the 09-22 sweep recorded). Every
current top-10 entry scores at least 2.

## (e) `delta` — for the table, if it is ever admitted

> Mooncake published the **structure** of our model first: Algorithm 1's `TTFT ← Ttransfer + Tqueue + Tprefill`,
> minimised over candidates (July 2024) — we must never claim "compute the times under load and take the minimum" as
> novel. What it does not do is decide on load: the `Tqueue` term chooses the **instance**, while the compute-or-fetch
> branch is a **prefix-length ratio against a constant** *"currently adjusted manually"* (fn. 1), so the two options are
> **never priced for the same instance**, and what is declined is the marginal remote transfer, not a hit. Every term is
> offline or asserted — `Tprefill` from *"a predictive model derived from offline test data"*, `Tqueue` a sum of those
> same estimates, `Ttransfer` never specified beyond naming congestion as *"More difficult"*, and the decision's own cost
> waved away as *"negligible"* with no number. **There is no SSD**: the word occurs four times in 23 pages and never in
> the evaluation, the pool is *"The KVCache pool in CPU memory"* over 800 Gbps RDMA, the testbed names no drive, and the
> paper contains no storage-bandwidth figure at all — the priced hop is remote DRAM between prefill instances, on a dummy
> LLaMA2-70B, and it is never bounded or ablated (Fig. 8 compares whole schedulers on *"idle machines overnight"*).
> LMCache 0.5.4 composes with Mooncake **Store** (`mooncakestore://`), not with Conductor — the decision is precisely the
> part that is not open.

## (f) The cost of deciding, and adaptivity as future work

**Cost of deciding — asserted, never measured.** The paper's entire treatment is one clause:

> *"In practical implementations, TTFTs are computed in parallel, rendering the processing time negligible compared to
> the inference time."*

There is **no number anywhere** for Conductor's decision latency, and `negligible` occurs exactly once in the paper (that
sentence). Algorithm 1 is `O(|P|)` per request — a `PrefixHash` over the whole prompt plus a per-instance prefix match
across the full prefill pool — for a global scheduler on the critical path of every request. This is the cleanest prior-art
citation we have for **"the incumbents assert the decision time away"**, which is exactly what the professors asked us to
measure as a fifth term on 09-21. Pair it with py-kvcache's silence on the same question.

The paper does price one *consequence* of deciding late: *"This double-checking may lead to the rejection of the request,
in which case the corresponding prefill costs are wasted"* (§3, step 4), quantified only as rejected-request counts
(Table 3), never as time.

**Adaptivity as future work — four separate admissions.**

1. **Footnote 1, p. 11 (the one that matters):** *"This threshold is currently adjusted manually, but can be adaptively
   adjusted by an algorithm in the future."* — the third incumbent naming our rule as unbuilt, after LMCache §8.4/§8.7
   and Cake §5.4, and now the fourth is py-kvcache §8.3/§10.2.
2. **§6.2 rejects the learned version on feasibility grounds:** *"A straw-man solution … using a prediction model to
   forecast their future usages … However … it is impossible to accurately predict future usage. Thus, we propose a
   heuristic-based automated hot-spot migration scheme."* **Read this before any RL sentence** — a production system
   looked at the learned policy and declined it as infeasible at their scale. It supports the advisor's "proof RL can't
   work" line and cuts against any learned-admission framing.
3. **§7.4:** *"The exploration of request-level prediction is left for future work."*
4. **§10:** *"In terms of scheduling, we are developing an advanced policy that accounts for varying request priorities
   and scenarios with different TTFT/TBT SLOs"* and *"including replication, migration, and specialized eviction policies
   for partial hits and expiration scenarios"*.

## (g) Quotes needing re-verification against the RENDERED page

⚠ The §6.2 prose wraps around **Figure 8**, so `pdftotext` interleaves the figure's bar values (`250`, `200`, `150`,
`100`, `92.07`, `60.41`, `50`, `SLO`, `14.36`, `0`, `6.26`) and axis labels into the sentences, and **neither §6.2
sentence greps as one contiguous string in either extraction.** Raw runs actually matched (`grep -F`, counts of 1 in both
`pdftotext` and `pdftotext -layout` output):

| # | fragment matched verbatim | status |
|---|---|---|
| 1 | `the conductor forwards the cache` + `and the request to an alternative instance if the` + `estimated additional prefill time is shorter than the` + `transfer time. This instance proactively retrieves` + `the KVCache from the holder and stores it locally.` | split by the bar values `250`, `200` **and by the axis label `TTFT (s)`**; the sentence also carries a hyphen split at **`longest pre- fix cache length`** |
| 2 | `More importantly, we prefer to compute the in` + `put tokens if the best remote prefix match length` + `is no larger than the current local reusable prefix` + `multiplied by a threshold` | split by `100`, `92.07`, `60.41`, `50`; the hyphen in "in-put" is eaten and the trailing `1` is the footnote marker |

**Full raw runs, for the record** (flowed `pdftotext -layout` output, 2026-09-22):

```
requests may not always be directed to the prefill instance with the longest pre- fix cache length
due to high instance load. In such cases, the conductor forwards the cache’s location 250 and the
request to an alternative instance if the estimated additional prefill time is shorter than the 200
transfer time. This instance proactively retrieves TTFT (s) the KVCache from the holder and stores
it locally. 150 More importantly, we prefer to compute the in 100 92.07 put tokens if the best remote
prefix match length 60.41 is no larger than the current local reusable prefix 50 multiplied by a
threshold1
```

**MUST be re-read against the rendered page before any use on a slide or in the paper:**

1. Both §6.2 sentences above (fragment-verified only).
2. **The Figure 8 bar→label mapping.** The extraction gives labels in left-to-right order
   `KVCache-centric cache-aware load-balancing random` and values in top-to-bottom order
   `92.07, 60.41, 14.36, 6.26`. The natural reading — KVCache-centric **6.26 s**, cache-aware **14.36 s**,
   load-balancing **60.41 s**, random **92.07 s** average TTFT — **is an inference from geometry, not a matched string.**
   Never quote a Mooncake TTFT number without opening page 11.
3. Quotes spanning a page break, where the extraction carries a form feed and a page number:
   `...harnesses underutilized` **`4`** `resources to provide ample cache capacity...` and
   `Finally, Conductor assigns the request to the instance` **`10`** `with the shortest TTFT...`.
4. Hyphen-split quotes, which read contiguously on the page but not in the extraction:
   `all the ex-|perimental results ... the same architec-|ture as LLaMA2-70B`;
   `Theo-|retically, up to only 50% of the KVCache can be reused`;
   and **the testbed sentence**, where the line break falls inside the model name —
   `8 NVIDIA-A800-|SXM4-80GB GPUs, each with 80GB HBM, connected by NVLINK`.

Everything else quoted in this note greps contiguously in the flowed extraction (line-joined `pdftotext -layout` output)
and was checked on 2026-09-22.

## Verdict for the ten

**REJECT — do not admit; keep the PDF on the shelf and fix the register entries.** Under `_rule` Mooncake scores
**1.5 / 4**, and the two criteria it fails are the two that define our contribution: there is **no drive** (criterion 2)
and **nothing is bounded** (criterion 4). Admitting it would have to displace **CachedAttention (10)** — which has a real
10 TB SSD tier, a real scheduler-aware fetch mechanism on our hop, and is cited by 6 of the other 9 — and trading a
real-SSD, our-hop paper for a no-SSD, not-our-hop one is strictly backwards under the stated rule. If the user overrules
this, the only defensible slot is **10**, and the `read` field must then read
`"full text 2026-09-22 (23 pp); every quotation grepped, §6.2 fragment-verified around Figure 8"`.

**Register edits this read earns (not made here — `data/*.json` is out of scope for this task):**

- `_displaced` → Mooncake: **drop the "no fetch decision" clause**, it is false. Replace with: *"an explicit
  'prefer to compute' rule (§6.2) gated by a prefix-length ratio against a manually tuned constant; the load term enters
  instance selection, not the compute-vs-transfer branch; the priced hop is remote DRAM over RDMA — the evaluation
  contains no storage device at all."*
- `_considered` → Mooncake Conductor: the 09-20 verdict is accurate but should gain **"no SSD in the evaluation
  (4 mentions, all framing)"** and **"never prices both options for the same instance"**, which is the whole of our
  answer to *"isn't this just Mooncake?"*.
- `RELATED_WORK.md` line 182 (`[abstract+repo]`) → `[read full 2026-09-22]`, and its tier cell
  *"disaggregated KVCache pool over cluster CPU/DRAM/SSD"* should say **the SSD is named but never evaluated**.

## What this read changes for our claims

1. **Kill any "first to consider GPU load" sentence** — already known from the 09-22 sweep, now confirmed from the full
   text. The surviving form is about **where the numbers come from**, not about the argmin.
2. **The new, sharper counter to "isn't this just Mooncake?"**: for a given instance Mooncake computes **one** of
   `Tqueue + Tprefill` or `Ttransfer + Tqueue + Tprefill`, and a **length ratio** decides which. It therefore never
   compares a load time against a recompute time for the same hit. That is a statement about Algorithm 1's control flow,
   defensible line by line.
3. **The strongest sentence in the paper against us**, and it must be handled explicitly rather than hoped past:
   *"More difficulty lies in predicting the transfer time because it is determined not only by the size of the
   transferred data but also by the current network status, especially whether the sending node is under congestion."*
   A hostile reviewer can read this as "Mooncake already prices the transfer under congestion." **Our answer:** it names
   the requirement and never meets it — no estimator, no measurement method, no number, and the mechanism it actually
   ships for congestion is **replication of hot blocks**, not a load-conditioned decline. Do not paraphrase this
   sentence away; quote it and answer it.
4. **"Fetching can hurt TTFT" is not ours to discover.** §1, July 2024: *"waiting for KVCache stored on lower-tier
   storage may violate the TTFT SLO"* and *"high demand on the KVCache server can lead to network congestion, prolonging
   the waiting time."* The claim is the **quantified ceiling on a real saturated drive**, never the observation.
5. **A genuine asset, orthogonal to the ranking:** the open-sourced trace (23,608 requests, timestamps, input/output
   lengths, remapped block hashes, block size 512, avg input **7,590** tokens) sits squarely in **our 3–7k regime** and
   carries real prefix-reuse structure with a 30–51 % LRU hit rate. It is replayable against our harness with no model
   and no GPU. Worth a queue item independently of whether Mooncake is ever in the ten.
6. **Ammunition for the RL-can't-work line** (advisor goal): a production MaaS provider considered the predictive policy
   and rejected it — *"it is impossible to accurately predict future usage"* — choosing a heuristic instead.
