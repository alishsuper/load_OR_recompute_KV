# Related Work — the full map

**Created 2026-08-20. Revised 2026-08-27** after a full-text pass over the 62-PDF
`reference_papers/` corpus (gitignored; see `reference_notes/INVENTORY.md` and the per-paper
notes beside it). Every entry marked **[read]** was verified at source (paper or repo) during
this project; **[abstract]** = only the abstract checked; **[unread]** = do not cite until read.
This discipline exists because 2 of 9 tier claims were wrong on first pass (PCR "DRAM-only",
Tutti "needs GDS") — see CONTRIBUTION_OPTIONS §9.4. **See §0 before writing any novelty sentence.**

**Revised 2026-12-30:** the newest block of §0 is "THE 12-30 SWEEP". Two works (Cascade version 2, WicketKV) now make both of our
decisions, and the sentence that says what is ours is narrower. Read that block before any older one.

Our system for reference: vLLM 0.26 stock OffloadingConnector, GPU 16 GiB → DRAM 65 GiB →
SSD 400 GiB, RAG workload, client-side idle-gated warming (no engine modification).

---

## 0. Claims this corpus retired (read first)

**Attribution, so nobody double-counts.** Two of the three rows below were **already** established
in `NOVELTY.md` before this pass: **IMPRESS** was found by the user and read at source (its
retraction wording is in NOVELTY §"Consequences — these wordings must change everywhere"), and
**MTDS** was read at source on 2026-08-26 22:55 ("it narrows us. Concede it first."). They are
restated here because this is the map people read first — **not** as new findings. The genuinely new
retirement from the 08-27 pass is **row 3 (PBKV)**, which had zero mentions in any project doc, plus
the **Cache-Craft** objection in §4 and the KVDrive/CacheTune full reads that close NOVELTY's
MUST-READ list.

| we used to say | what the corpus says | what remains ours |
|---|---|---|
| "**No one decides whether a hit is worth taking.**" *(already conceded in NOVELTY 08-26)* | **MTDS** (China Telecom, *Complex & Intelligent Systems* 12:104, Jan 2026) does exactly this — a Selective KV Cache Loader that classifies every request into Full Load / Partial Load / **No Load**, where No Load fires when "the transfer time for the match exceeds the recomputation time". Lossless, on vLLM, GPU+DRAM+SSD, A10-class GPUs | The **signal**: MTDS compares *this request's* load vs recompute in isolation, using a nominal-bandwidth model (`V/B_w`) it explicitly admits ignores setup overhead and chunking. Ours acts on **queue congestion**, on a **measured** transfer cost. And nobody bounds the decision against a **clairvoyant optimum** |
| "**An SSD hit being worse than recompute is a new observation.**" *(already retracted in NOVELTY)* | **IMPRESS** (FAST'25) states it in its abstract — "reusing them does not always reduce TTFT" — measures SSD→GPU I/O at **51–98% of TTFT**, and reports baselines whose I/O time "sometimes exceed[s] ReComp's TTFT". **MTDS** and **Cache-Craft** (SIGMOD'25) both state it too | The effect is now **co-citable, not novel**. What is ours is the **lossless** treatment (IMPRESS pays in dropped tokens) and the **quantified ceiling** |
| "**Idle-gating the warming is our insight.**" **← new on 08-27** | **PBKV** (2605.06472) argues it from our exact asymmetry — "a prefetch always pays its cost while the benefit materializes only when the prediction is correct" — and restricts prefetching to "otherwise-idle GPU space and PCIe bandwidth", gated to pure-decode batches, dosed as `Bandwidth × StepDuration` | PBKV is GPU↔DRAM only, engine-side, and never faces the tier asymmetry. It is **independent validation of our mechanism** and a powerful ally against PCR's queue-depth trigger — worth more to us as a citation than it cost us as a claim |
| "**Idle-gated warming pays.**" **← retracted 09-06** | **T43 (Crucial, Llama-2, n=4800)**: idle-gated warming is INERT (-84 +/- 69 ms vs none), the queue trigger inert (-30 +/- 69), the clairvoyant HARMFUL (-234 +/- 72, t -3.2); the Kingston inversion (1,089 +/- 181) was a v3-lookup-engine artefact (08-22 ledger: trough_v4 hurt 863 ms, clairv2_v4 zero). C7 WITHDRAWN; prefetch timing is cited as a lane priced at 0 on a healthy tier, never as a contribution. |

**Also retired:** the sentence "our substrate is vLLM's shipped stack, therefore not a strawman" needs
LMCache's own words attached — their paper says vLLM's built-in CPU offloading uses "per-layer and
per-16-token transmission and is unable to fully utilize the loading bandwidth". That helps us (it is
third-party evidence the shipped path is improvable) and disciplines us (part of any win is
transfer-efficiency headroom someone else already named).

### ⚠ The best citation in the corpus, found on the 08-27 full read: LMCache asks for our rule

LMCache's own paper (2510.09665, §8.4) — the deployment SOTA, the system we compose with:

> *"the **loading delay may even surpass the prefill delay**, particularly when the input context is
> short or model is small … **Thus, adaptive decisions between KV cache loading and prefilling need
> to be made** when KV cache resides in a remote storage server."*

And §8.7 **measures the crossover**: at 32 Gbps, loading beats prefill *only above 256K tokens*; at
64/128 Gbps it always wins — *"LMCACHE's KV cache loading **should be adaptive**"*. They name the
mechanism, measure the crossover, and implement no rule that looks at the tier. (**Corrected 09-20:** they DO ship one way to decline a
hit — `min_retrieve_tokens`, a static token count, default off, since v0.3.14, in our installed 0.5.4 — so never write "ships no rule";
write "ships no *adaptive* rule". See the 09-20 block below.) **This supersedes KVP's future-work
line as our "the field names this gap" citation** — it is on our exact axis, from the incumbent.

Two disciplines it imposes: (a) their §8.8 lesson runs the *other* way — Company C gets **22–32%
lower TTFT** loading from a ~1 GBps object store — so scope our claim to *where* the hit fails to pay;
(b) their prefill is measured on **B200**, where prefill is fast. On 3090s prefill is slow, which
favours the *cache*. Say that first: our hardware is favourable to loading and we still find regimes
where it loses.

**The defensible one-sentence contribution after this pass:**

> The fetch-or-recompute decision exists in the literature as a nominal-bandwidth heuristic (MTDS) and
> as a lossy token diet (IMPRESS); the idle-gated prefetch exists as an agent-workflow heuristic
> (PBKV). **We measure what these decisions are actually worth — against a clairvoyant bound, on a
> measured rather than modelled transfer cost, on the tier where the asymmetry is largest — and we
> show that the field's two answers to prefetch timing (PCR: when busy; PBKV: when idle) disagree,
> and which one the hardware supports.**

---

### ⚠⚠ THE TWO CLOSEST WORKS — read both before writing any contribution sentence (added 2026-09-02)

They are closest for **opposite** reasons, and they do not overlap. Cake is nearest by **substrate and
question**; MTDS is nearest by **mechanism**. Our position sits between them.

| | **Cake** — *Compute or Load KV Cache? Why Not Both?* | **MTDS** — Selective KV Cache Loader |
|---|---|---|
| cite | Jin, Liu, Zhang, Mao (Michigan) · **ICML 2025**, PMLR v267 · arXiv 2410.03065 | China Telecom · *Complex & Intelligent Systems* 12:104, Jan 2026 |
| substrate | **extends LMCache + vLLM, ~1,000 LOC** — the same composition point we use | vLLM, GPU+DRAM+SSD, 4× A10 |
| tiers | GPU ~2 TB/s → CPU ~25 GB/s → **disk 0.5–4 GB/s, ~26 TB** | GPU + DRAM + SSD in the box — but **the loader prices only the DRAM→GPU PCIe hop**; the SSD is the eviction sink and never enters Eq. 9 (full re-read 09-02) |
| the decision | **never decides.** Bidirectional scheduling: compute forward from the first chunk, load backward from the last, meet in the middle | **decides.** Full Load / Partial Load / **No Load**, where No Load fires when transfer time exceeds recompute time. Lossless |
| signal | none — it is a scheduler | **nominal PCIe-bandwidth model** (`T_saved ≤ V/B_w`, `B_w` = PCIe), which they admit ignores setup and chunking overhead. Declines a **DRAM** hit under PCIe contention, never an SSD hit under saturation |
| result | 2.6× TTFT vs compute-only and I/O-only | TTFT −25–31%; beats vLLM, Mooncake **and** LMCache — attributed by the authors to *hit rate*; the loader's own value is never isolated |
| ceiling | **none** — says "optimal" seven times and proves nothing: no bound, no oracle, the merge point is emergent. (The "does not formulate a theoretical optimality bound" sentence quoted here before 09-02 is **not in the paper** — a summariser wrote it; corrected on the full read) | none |
| code | **not published** (checked PMLR + OpenReview, 09-02) | not published |
| eval regime | **the disk does not exist**: a delay simulator pauses each chunk transfer for size/bandwidth (§5.1), 7–100 Gbps; **every KV precomputed** (100 % hits, no writes); GPU share emulated by token budget; 4K–16K contexts on 2×A100 / H100 | 4× A10 24 GB, 64 GB DRAM, 2 TB SSD |

**Cake's own limitations section names our rule as future work** — the second incumbent to do so after
LMCache §8.4/§8.7:

> *"There is a single scenario where Cake underperforms compared to compute-only methods … **when the
> sequence is short**."*
> *"For future work … **If one resource significantly outperforms the other, Cake could adaptively fall
> back to a single-resource mode**, utilizing only the more efficient resource to minimize overhead."*

**And Cake's own tables lose on both sides** (full read 09-02): Table 4, 2×A100 at 7 Gbps / 100 % —
**0.99×** vs compute-only at 4k and parity across the row; Table 5, GQA models at 16k — **0.98×** (Llama-3.1-8B)
and **0.80–0.99×** (Llama-3.1-70B) vs I/O-only. §5.4 prescribes the fallback a second time. Its gain over
the *better* single resource is ≤2× by construction and runs 0.80–2.0× in its grid: **choose first (ours),
split only when balanced (Cake)** — complementary, not competing.

**What remains ours against both:**
1. **The signal.** Cake does not decide; MTDS decides on a nominal model. We decide on **measured
   congestion**.
2. **The ceiling.** Neither bounds the decision. C2's priced lanes — and lane 4 in particular — are
   unclaimed by either.
3. **A real saturated device.** Cake never touches a device (simulated delay, 100 % precomputed hits, no
   writes); MTDS has a 2 TB SSD in the box but its decision never looks at it — the loader prices the PCIe
   hop, and the SSD is only where evictions go. We saturate a real consumer NVMe at a 400 GB working footprint, where the wait is
   CPU-bound and the tail explodes (p99 5.9 → 61–78 s), and we destroyed a drive establishing it.

**Discipline this imposes:** never write "no one decides whether a hit is worth taking" (MTDS does — a DRAM hit, on PCIe; say "no one declines a tier hit on a rate measured IN-RUN" instead — corrected 09-20: py-kvcache (2609.11744) declines an SSD hit on a break-even calibrated offline on the device) and
never write "no one has considered compute-versus-load" (Cake's title is exactly that). The defensible
sentence is about the **signal** and the **bound**, not the existence of the question.
See `reference_notes/cake-2410.03065.md` and `reference_notes/mtds-s40747-2026.md`.

**NARROWED 2026-09-02 (C2, by CacheFlow 2604.25080 — read in full):** "nobody bounds the fetch-vs-recompute decision" is too strong. CacheFlow, on vLLM + LMCache, derives the optimal per-request compute/load *split* analytically (T* = T_comp·T_io/(T_comp+T_io) ≤ min(T_comp, T_io)) and allocates the I/O channel across a batch by marginal recompute saved. What it still does not do: measure the gap to its optimum, price its scheduler against an oracle, model a device whose delivered bandwidth depends on the policy's own load, or ever *withhold* the tier. The sentence we may keep: **nobody measures the decision's ceiling in-run against an oracle on a real SSD tier.** And our R6 oracle min(keep, bypass) is a *choice* oracle — a two-pointer restore beats min() by construction, so our ceiling is the value of choosing, not a restoration floor. See `reference_notes/cacheflow-2604.25080.md`.

### ⚠⚠⚠ THE 09-20 SWEEP (T100) — three sentences of ours that were no longer true, and the closest work so far

Full record: `reference_notes/sweep_2026-09-20.md` (every claim below re-checked at source on 09-20) and
`reference_notes/py-kvcache-2609.11744.md` (full read).

| we used to say | what is true | what remains ours |
|---|---|---|
| "LMCache names the mechanism and **ships no rule** / never declines a hit" | LMCache ships **`min_retrieve_tokens`** (PR #2484, v0.3.14, 2026-02-17; in our installed 0.5.4, `vllm_v1_adapter.py:1458`): below a static token count the retrieve is skipped and the engine recomputes. Default 0 = off. v0.5.5 (09-12) adds nothing adaptive; an open PR (#5255, 09-19) adds a fixed load DEADLINE with recompute fallback (reactive, MP mode) | "LMCache ships one decline knob — a static token count, default off — and no rule that looks at the tier." The professors' token-size condition is that knob. T82 is what it does here: 0 of 575 declined |
| "**no one declines an SSD hit on a measured device signal**" | **py-kvcache** (arXiv 2609.11744, 09-10; vLLM, real NVMe, public code) declines an SSD hit when an OFFLINE-calibrated break-even length says recompute is faster (*"Nothing is measured or fitted while serving"*); its code's planner prices a MODELLED storage queue and the GPU backlog | "nobody declines on a rate **measured in-run**, under saturation, with a same-session control and an oracle ceiling, inside LMCache." Their §8 concedes it: *"A static threshold based only on prefix length and device bandwidth cannot distinguish a demand read from a preload that may be hidden by queueing."* |
| "**nobody uses the GPU's state to stop or shorten a storage read**" — never written, and now it cannot be | **SGLang HiCache ships it**: `--hicache-storage-prefetch-policy=best_effort` makes `can_terminate_prefetch()` return True (`hiradix_cache.py:1613`), and the scheduler polls it inside the **prefill-batch-formation loop** (`scheduler.py:3967`) — so when the GPU is ready to run the request, the in-flight L3 read is aborted, what arrived is inserted and the remainder is prefilled (`_handle_prefetch_result`). Verified at source 2026-09-22 (T121). **Strata** §4.2.1 describes the same abandon-on-dispatch, and **py-kvcache**'s repo compares a load time against a recompute time per hit with a `gpu_wait` term. | HiCache **races**, it does not price: it never measures the drive, never estimates the recompute, and compares nothing — the GPU's readiness is the whole signal. py-kvcache prices both sides but from an offline per-node calibration, and its `gpu_wait` is re-zeroed at every `plan()` call. Ours is the comparison with BOTH sides measured in-run by the serving engine. Say "no one prices the two against each other from the running engine's own state", never "no one uses GPU state". |
| "second-sighting admission is classical (flash caches)" — true but incomplete | it is **shipped for KV**: NVIDIA Dynamo KVBM offloads CPU→disk only at frequency ≥ 2, **default on since 2025-10-10**, *"to extend SSD lifespan"* (PR #3532); SGLang HiCache `write_through_selective` (hit count ≥ 2); LMCache PR #2777 wrote it for `LocalDiskBackend` (approved, closed unmerged 09-15); py-kvcache withholds stores below its break-even | the mechanism is a baseline. Ours is the **measurement**: the causal effect of storing (+6.6 ± 1.0 pp), the write volume, parity on LMCache, and the gate on the measured sign (T102) |

Four incumbents now name the adaptive version as future work: LMCache §8.4/§8.7, Cake §5.4, Mooncake §6.2 (*"This threshold is currently
adjusted manually, but can be adaptively adjusted by an algorithm in the future"*), py-kvcache §10 (*"A dynamic serving engine could
continuously estimate prefill time, tier bandwidth, queue delay, and promotion success, then update store, load, and defer decisions as the
workload changes"*). For C6: nobody prices a policy's externality per decision, but it has been SEEN — Bidaw (FAST'26) schedules around
*"a severe request blocking problem"*, 2609.16215 simulates an oracle prefetcher losing *"on a contended link"*, 2606.17081 names cache
externalities; ParetoBandit (2604.00136) is the method neighbour (a budget-paced contextual bandit, for model routing). Say "nobody prices
it", never "nobody has seen it". And before ANY run on LMCache 0.5.5: PRs #4656 and #4660 rewrote `submit_put_task`, the function our
admission hook wraps — re-run the hook's real-class contract test first.

### ⚠ THE 09-27 SWEEP — three researchers (new papers since 08-01, shipped systems, forward citations); no row changes

Run 2026-09-27 on the user's request ("check one more time existing works and make sure our top-10 list is up to date"), under the
admission rule written the same day into `data/related_top10.json` `_rule` (a full read before any work enters the ten). Verdict:
**nothing found makes an adaptive fetch-vs-recompute decision from load measured in the run, and nothing prices the decision per request;
the ten stand.** A process lesson is recorded first because it nearly cost a row.

**Two re-reads, not discoveries.** The sweep reported Bounded-State Restoration (2608.17826) and CacheTune (2605.24022) as new; both were
already read in full on 09-02 — BSR NOT ADMITTED ("capacity protocol, single request, no decision"; `_considered`), CacheTune DISPLACED from
the ten (`_displaced`). The researchers' "already known" list had been written from memory instead of from `reference_notes/`, `_considered`
and `_displaced`; an admission of BSR in place of AttentionStore was approved on that briefing and reverted before the commit when the copy
showed the notes as *modified*. Re-reads on 09-27 confirm both verdicts (a 09-27 line is appended to each note). What the BSR re-read adds
for us: its probe-only lookup ("H(S) is a decision contract"; "the runtime first discovers the complete reusable prefix without staging the
whole hit") is the decide-before-materialize shape our scheduler-side rule assumes at LMCache's `min_retrieve_tokens` line — cite it for the
professors' Q5 (where the decision sits), not as a competitor on the decision.

**Genuinely new to the corpus, none admitted:**
* PrefixPlace (arXiv 2608.01655, Aug 2026, Wang & Buyya, Melbourne): an epoch-level placement plan across GPU workers with a measured
  per-hardware, per-depth "fetch/recompute crossover" ("Remote reuse is beneficial to requester m exactly when w_m(b) > f_m(b)"); no
  CPU/SSD tier, vLLM-APC only as a baseline; 2.0 of 4 = level with IMNS. Body read by the researcher; full read owed if a slot opens.
* PolarKV (PVLDB 19(12), Aug 2026, Alibaba Cloud + Zhejiang; `reference_notes/polarkv-pvldb19.md`, fetched by hand from vldb.org and read in
  full the same day): a commercial cloud KV pool (disaggregated DRAM over RDMA + ESSD block storage in co-located shard pairs) for vLLM and
  SGLang that ALWAYS loads a hit — "Correctness is preserved by falling back to local recomputation on cache misses or failures"; 1.5 of 4,
  not admitted. Quotable for us: a 20K-token load at ~0.5 s vs ~3 s recompute on H20 at 12 GB/s; a TTFT-vs-bandwidth curve with a knee at
  12 GB/s (our SSD term from the provisioning side); a production coding-agent trace (192–160K tokens, mean 71K; hit rate 30% → 85%).
* BatchLLM (arXiv 2412.03594v3, Microsoft; `reference_notes/batchllm-2412.03594.md`; shared by the professors 09-27 as "related ... but
  different aspects"): GPU-only offline batching that finds shared prefixes over the whole batch and ORDERS requests so the KV is computed
  once and stays resident; no tier, no fetch-vs-recompute, no swaps or recomputations by its own account. Upstream of our decision and
  composable with it: it raises hits, we decide what to do with a hit that is off the GPU. 1.0 of 4, not admitted. Second time (after
  FairCache) the professors matched us to a request-ORDERING paper: slide 1 must anchor "the KV sits off the GPU; bring it or redo it".
* "To Keep or Not to Keep: Learning KV Cache Retention in Disaggregated LLM Serving" (SYSTOR 2026): UNREAD — text embargoed. Recorded as open.
* Already in the corpus and unchanged by the sweep: Talaria (2607.17181, triaged off 09-02: SGLang gateway pricing restore vs re-prefill
  from a measured H2D cost and a profiled recompute cost, no SSD), HyMCache (2607.18141, read; a 10-second timeout fallback, unpriced).
* Screened and dropped (one sentence each in the sweep reports, scratchpad `sweep0927/`): Adaptive KV Retention for agents (2608.30830,
  host-reload vs re-prefill priced at suspension time, no SSD); LM-CXD (2609.26828, LMCache backend on an emulated CXL-SSD that measures
  its per-retrieve bookkeeping at 15.4 ms); Unified AI Gateway (2609.06940, min of transfer vs re-prefill with a BUDGETED lookup constant,
  analytical only); VAMP (2609.13537, re-prefill priced with a static 15 us/token coefficient inside vLLM); "An Internet for the KV Cache"
  (2608.01526, the LMCache group's position paper: store-vs-recompute from OFFLINE parameters); "When Fancy Eviction Fails" (2609.28870);
  "Where Should the KV Cache Live?" (2609.16215, simulation; SSD fetch only matches recompute); Tutti (2605.03375, displaced 09-02, places its
  reads into slack windows, never declines a hit).

**Shipped systems (every quote read from release notes, PRs or source; details in the sweep report):**
* LMCache 0.5.5 (09-12) and 0.5.6rc1 (09-26): `min_retrieve_tokens` unchanged -- a static integer, default 0, at the hit-comparison line
  of `vllm_v1_adapter.py`; the sync retrieve path is still `batched_get_blocking`. Our description of the shipped knob is exact through 0.5.6rc1.
* LMCache measured its own decision cost and moved it off the scheduler thread: PR #4935 ("13-30 ms observed" per new request), #5053,
  #5024 (`vllm:lmcache_mp_lookup_duration_seconds`). No rule reads the number. Corroborates pricing the decision rather than asserting it.
* LMCache PR #5255 (open, 09-19): a wall-clock deadline on an L2 load with recompute of what did not arrive -- **a deadline, not a price**;
  multiprocess mode only. If it merges, LMCache ships a runtime recompute fallback and our sentence must say so.
* LMCache PR #4847 (0.5.6rc1): a store policy that watches the GPU block pool's free queue -- the GPU's state read on the WRITE path.
* vLLM `EMABackpressureDetector` (since v0.22): an in-run EMA of tier latency against watermarks that drops STORES under pressure --
  measured and adaptive, never on the load side. vLLM's tiered offloading blog (09-10): "the first tier that holds the chunk serves it".
* llm-d `minCachedTokenDelta` (blog 08-15): a pull-vs-recompute crossover calibrated OFFLINE, static per deployment, decided at the router;
  the only in-run quantity (waiting queue) picks which peer, not whether to pull.
* SGLang HiCache through v0.5.20: static 256-token threshold + linear timeout; default policy now "timeout"; `declined_device_covered`
  skips the storage read when the GPU tree already covers the span (binary). "GPU already holds" is thus read by two shipped mechanisms
  besides ours (HiCache, LMCache #4847), neither converted to a cost.
* Dynamo KVBM, TensorRT-LLM, Mooncake store, AIBrix, Huawei UCM: tier-order rules, static count/ratio gates, store-side thresholds; nothing
  on the load side.

**An operational finding, not prior art:** Frank Li's reports (2609.15021, 2609.15030) run LMCache 0.5.4 and isolate a stream-ordering
fault in the raw-pointer `lmcache_memcpy_async` PyTorch fallback (taken only when the compiled `lmcache.cuda_ops` extension is absent,
through the lazy host allocator). Checked 09-27 against our install: `lmcache.cuda_ops` is present and imports, our engines log
`enable_lazy_memory_allocator: False`, and 0.5.4's code disables that allocator anyway. Not exposed. Our client never checks output
equivalence -- a gap to close after the meeting.

Sentences this sweep sharpens for 09-30: "LMCache documents its own lookup at 13-30 ms per request"; "a deadline, not a price" (#5255);
"two shipped mechanisms read what the GPU holds, both binary". Sentences it leaves intact: "no ADAPTIVE rule ships"; "measured IN-RUN";
"the decision cost counted, not asserted". Coverage gap: IMPRESS's citers were not enumerable (rate limits); the SYSTOR and PVLDB papers are unread.

### ⚠⚠ THE 10-27 SWEEP — four researchers; a fifth criterion; two works admitted, two evicted; four sentences of ours to retire

The user asked whether the ten were still current ("hope it's still up to date"; then "yeah please" to a sweep and a fifth
criterion, "yes" to the re-rank). Four researchers: new papers since 09-15, forward citations of the ten, shipped systems,
preload-during-the-wait prior art; every admission read in full by me with every quotation grepped. The criteria gained **(5) uses
the wait before admission and decides when that pays** -- our contribution grew a second part on 10-17. `data/related_top10.json`
now records a `score` (of 5) per row.

**Admitted:** **TempoKV** (Samsung, arXiv 2609.35065, rank 2, 3.5 of 5; `reference_notes/tempokv-2609.35065.md`) -- compares the time
until a queued request's KV is read with the storage's time to stage it (from "the observed effective staging rate") and starts
staging when the first falls to the second; to save fast-tier capacity, always loading, never recomputing, no outcome check. **"To
Restore or To Recompute, That Is the Question"** (Stony Brook / IBM, HotStorage'26, rank 6, 2.0 of 5;
`reference_notes/restore-or-recompute-hotstorage26.md`) -- our part-1 question with a restore/recompute split from given
throughputs, in simulation only; a real-system build is its future work. **Evicted:** IMPRESS and CachedAttention (1.5 of 5 each;
both stay cited). **Re-ranked:** MTDS 5 -> 3, HiCache 3 -> 4, LMCache 7 -> 5, CacheFlow 4 -> 7, Cake 2 -> 10 (it parallelises,
never declines, and its disk is simulated). The survey figures keep the old numbering until redrawn (`_figures_pending`).

**Four sentences of ours to retire or narrow:**

1. ~~"LMCache leaves the wait unused"~~ -> "LMCache **by default** leaves it unused; its multi-process connector has an opt-in
   `lmcache.mp.eager_prefetch` (PR #4116, 08-15; in our 0.5.4) that starts every hit's lookup and disk-to-CPU prefetch at enqueue,
   with no check that it finishes." Verified in the installed code. (**12-30:** since v0.5.7 a prefetch is admitted by CPU memory;
   see the 12-30 block.)
2. ~~"LMCache has no place for the decision"~~ -> "LMCache merged an EMPTY per-request load-vs-recompute policy slot on 10-14 (PR
   #5536, release candidate v0.5.7rc only): its built-in policy serves every lookup, runs before the prefetch without the hit length,
   and is 'pure (no I/O)'; its design doc gives our motivation." Not in the LMCache paper (last revised 2025-12-05).
3. ~~"No system times a preload against the wait"~~ -> TempoKV does. Say: "none decides WHETHER the read pays against recomputing;
   TempoKV times WHEN to stage, to save memory, and always loads." (**Narrowed 12-30:** Cascade version 2 and WicketKV compare a
   load with a recompute per request; see the 12-30 block.)
4. ~~"No paper proposes an adaptive restore-or-recompute policy"~~ -> HotStorage'26 proposes one and simulates it. Say: "proposed
   and simulated (HotStorage'26); we measure it inside a running engine."

**The survivor sentence:** one rule inside the serving engine, every input measured while serving (the drive's rate from the loads
that just finished and a probe, the GPU's per-token price on its batch), deciding per hit whether to load nothing, the CPU part or
all, and whether a preload fits the measured wait, with a gate on the measured share of preloads that finished.
(**Replaced 12-30** by the survivor sentence of the 12-30 block: not every input is measured, and two parts of it are not ours alone.)

**Also new, citable, not admitted:** "When the KV Cache Is Slower Than the GPU" (arXiv 2610.21500: a remote hit 0.88 s against 0.31 s
to recompute, a fixed per-hit cost ~0.33 s -- beside T195), Range (2610.21241: restore time by object count), KVStream (2610.31827:
"any static split misses it"), CrossKV (a thesis: a crossover from an offline fit), Cascade, LM-CXD, SARIA, Coda; shipped: Mooncake
Store #4272 (promotion within the queueing window, no gate), SGLang RFC #45128 (open), Mooncake TENT's deadline drop (network only).
All in `_considered`. (**Corrected 12-30:** Cascade has a version 2 that changes its verdict, and the SGLang RFC was closed after a
prefetch mode shipped; see the 12-30 block.)

### ⚠⚠ THE 12-30 SWEEP — two works now make both of our decisions; the claim is narrower

A search on 2026-12-30 of what appeared since the 10-27 sweep: new arXiv papers, forward citations of the works in this map, the
releases and pull requests of LMCache (v0.5.6 to v0.6.0), vLLM (v0.28 to v0.36) and SGLang (to v1.0.1), and the programs of SoCC '26
and FAST '27. I read the two closest papers at the source (design and evaluation); every quotation in this block was found in the
paper's text or in the release or pull-request text. **Words:** this block says "prefetch" for what this repository's older notes call "preload", and it
names our two decisions by what they do (the prefetch during the wait; load or recompute), not by number.

**The two closest works are now Cascade (version 2) and WicketKV.** Both prefetch during the wait, and both compare a load with a
recompute for each request. Read both before writing any contribution sentence.

| | **Cascade, version 2** (arXiv 2608.06557 v2, 23 Nov 2026; UBC and Microsoft) **[read 12-30]** | **WicketKV** (arXiv 2612.39579 v2, 27 Dec 2026; USTC) **[read 12-30]** | ours |
|---|---|---|---|
| the prefetch | at enqueue it "starts restoring its cached prefix at once", as many bytes as fit the request's latency budget | SGLang's own prefetch; on one GPU the prefetches of waiting requests are ordered by deadline | starts only if it pays against recomputing, ends within the estimated wait and makes no other prefetch late; a memory limit applies while it runs |
| load or recompute | at admission, for the bytes not yet restored: "fetch or recompute, whichever is faster" | stops an SSD read that is already running and recomputes the rest, "only if waiting puts the deadline at risk and recomputation appears faster" | at admission, before a read starts: load nothing, the CPU part, or everything |
| the load's side | a model: a fixed overhead per transfer and a bandwidth "that earlier transfers have not already claimed" | the read "uses measured service time" | measured while serving: the speed of our SSD reads in the last 20 s, their extra wait, the SSD's busy flag; the copy from CPU memory uses a fixed speed |
| the recompute's side | "A predictor trained offline on execution profiles"; its inputs include "the number of running decodes" | "Using calibrated idle GPU recomputation cost", with a penalty for the requests that are running | measured while serving: the GPU's time per token, from the requests that just finished their prefill |
| a TTFT target | needed for every request: the prefetch is sized by it | needed for every request class: a read is stopped only when the target is at risk | not needed: the faster way is taken for every request |
| evaluation | built on vLLM and LMCache; the trace results are from a simulator ("we extend the Vidur simulator") | a real server (SGLang), a SATA SSD, mixed TTFT targets | a real server (vLLM and LMCache), with another job on the SSD and on the CPU |

Two differences matter where another job uses the SSD or the CPU. (1) Cascade's speeds come from a model, so a job outside the server
that slows the SSD is not seen by it; WicketKV sees such a job, because it measures the read, but its recompute time is a constant
calibrated on an idle GPU. (2) With both, a request whose TTFT target is safe keeps loading, even if recomputing would be faster.
WicketKV also names a weakness that our rule shares: "Changes in write traffic can therefore invalidate a read-time estimate made at
prefetch launch." **We have no run against either system.**

**Corrections to earlier blocks of this map:**

1. **Cascade.** The 10-27 block lists it as citable and not close, and `data/related_top10.json` holds the verdict on version 1 (it
   restores what fits the budget after the request leaves the queue; a simulation). Version 2 starts the restore at enqueue, chooses
   fetch or recompute at admission, and is built on vLLM and LMCache. Its trace results are still simulated.
2. **SGLang.** RFC #45128 was "open" on 10-27; it was closed on 2026-12-28 as inactive. A prefetch before admission did ship in v1.0.0
   for the external linker (PR #45600, merged 2026-11-06): `--linker-load-mode {layer_wise,prefetch}`, off by default, with no test;
   a recompute happens only after a failed read.
3. **LMCache.** The 10-27 block says its opt-in prefetch at enqueue runs "with no check that it finishes". Since v0.5.7 (PR #5889,
   merged 2026-10-21) a prefetch is admitted by CPU memory: it "Replaces the fixed limit of 8 concurrent L2 prefetch requests with
   admission based on L1 memory" (`--l2-prefetch-inflight-watermark`, default 0.5). There is still no time or cost test. The load-policy
   slot (PR #5536) is released, and in v0.6.0 its only built-in policy still "Serves every lookup unless the request sets
   ``lmcache.skip_load``". Two pull requests that would add a choice are open, not merged: #5255 (a prefetch deadline with a recompute
   fallback) and #7419 (experimental: a restore must beat the recompute on timings recorded beforehand).
4. **vLLM.** Since v0.31 a request can carry `max_load_tokens`; the value 0 "disables external KV loading, so missing tokens are
   recomputed". The client sets it and nothing is measured. No release through v0.36 ships a prefetch during the wait, or a rule
   for load or recompute beyond this switch.

**Sentences of ours to retire or narrow:**

1. ~~"none decides WHETHER the read pays against recomputing"~~ (10-27, point 3) -> true only of the systems that always load
   (CachedAttention, TempoKV, TENURE, TripleKV, SGLang). Cascade version 2 and WicketKV compare a load with a recompute per request.
2. ~~"every input measured while serving"~~ (the 10-27 survivor sentence) -> not true of our own rule: the copy from CPU memory to
   the GPU is priced at a fixed speed. Say "the SSD's speed and the GPU's time per token are measured while serving".
3. ~~a prefetch that fits the measured wait, as a difference~~ -> TripleKV times its prefetch to a queueing delay "read live from
   vLLM's counters", TempoKV to "the observed effective staging rate", Cascade to the latency budget. What none of them has is the
   test whether the prefetch pays against recomputing.
4. ~~the three-way choice (nothing, the CPU part, everything), as a difference~~ -> MTDS has full, partial and no load, and Cascade
   restores a part of the prefix at enqueue and decides the rest at admission. ~~The memory limit for prefetches, as a difference~~ -> LMCache ships one (point 3 above).

**The survivor sentence (replaces the one of 10-27):** one rule-based method inside a running server makes both decisions for each
request. What no work in this map has together: the SSD's speed and the GPU's time per token are both measured while the server runs,
no TTFT target is needed, and a prefetch starts only if it pays against recomputing. We claim no lower TTFT than any of these systems;
our evaluation compares against never load, always load and an offline estimate in the style of Mooncake.

**Also new, to cite, not close** (quotations checked in the text; I read TENURE and TripleKV at the passages quoted; the others were
read by the search's readers and not yet in full by me):

* **TENURE** (SoCC '26): a prefetch for the head of the queue only, "Tenure prefetches only the head-of-queue request"; it always
  loads: "A prefix hit is loaded, not recomputed".
* **TripleKV** (arXiv 2611.25112): times the SSD prefetch for an agent's next request to end at admission, from a predicted end of the
  tool call and the queueing delay; it always loads.
* **Tutti's public code** (`load_policy.py` at commit 12210b0; the paper is in §2): per request, a synchronous or an asynchronous load, from "EWMAs of
  measured read time per chunk, compute time per token". These are the same two quantities our rule measures, used to choose HOW to
  load, never whether; and "Async is the default."
* **BraidKV** (arXiv 2612.16196): in which tier an agent's KV waits for its next turn, from a predicted tool-call time and a load-time
  model whose parameters "are profiled offline and continuously updated at runtime to account for potential bandwidth contention".
  It always loads.
* **Premix** (arXiv 2612.17776; GPU and host memory only): "It also stages the objects that queued requests will soon need, loading
  them from host memory in the service order of the queue while earlier batches run."
* **"Building Agentic Inference Platforms: The Case for Storage"** (arXiv 2612.29155): a provisioning model, no rule at run time. It
  says in words that the break-even moves with how busy the GPU is: "Below some level, retrieving cached state takes longer than
  recomputing it", and "The floor therefore falls as a fleet gets busier".

**Not read, do not cite yet** (title and authors only on 12-30): CascadeKV and KVFilter (FAST '27, February 2027) and MosaicKV
(SoCC '26; not the arXiv 2607.00760 paper of the same name). **Venue:** Strata is listed in the OSDI '26 program.

**Where this stands elsewhere.** The paper write-up carries the same table and claim (`slides/writeup/03_related_work.md`, outside
git like the rest of `slides/`). NOT changed by this block: `data/related_top10.json` and the survey figures (both works would enter
the ten; the re-rank is not done), and there is no note in `reference_notes/` and no PDF in `reference_papers/` for the two works yet.

### ⚠ The paper the professors matched us to (Mon 09-14): FairCache (TPDS 2026) — and the token-length rule they proposed instead

**FairCache** (Bai et al., IEEE TPDS 2026, DOI 10.1109/TPDS.2026.3729988; code public, on vLLM 0.6.2 + LMCache;
`reference_notes/faircache-tpds2026.md`, full read 09-14, quotes grepped). Pitched as "smart scheduling under heavy
load", our fetch rule was matched to it. **It is not the same decision.** FairCache decides *which tenant's request
runs next* (start-time fair queuing over a Combined Price Index `α(T_P − T_C) + β T_D + γ T_C`) and *which block is
evicted*; on a hit it always loads — *"the serving system retrieves the hit KV cache from the off-GPU caching layer
to the GPU HBM rather than recomputing it"* — and its I/O price γ is *"obtain[ed] … via one-time offline profiling"*,
*"α : β : γ ≈ 1:10.71:0.07"* on Mistral-7B/A10, host memory only. It prices I/O to **charge** a tenant; we price it to
**choose**. Orthogonal (scheduler above the load path; our hook inside it), composable, and its fixed γ = 0.07 α is
the constant our measurement contradicts (Llama on the Crucial: load 767 vs prefill 274 µs/token, γ/α ≈ 2.8). Say
"they schedule across tenants for fairness with a profiled price; nobody on that stack declines a hit on a measured
one" — never "FairCache does not consider I/O" (it does, as a constant).

**The professors' counter-proposal — "decide by token size" (LMCache §8.7's own sentence) — is not novel as
stated, and the record says why:** (1) it is LMCache's published recommendation, which the authors can ship in any
release; (2) it is already implemented as **MTDS Policy #3** (No Load when transfer time exceeds recompute time,
Eq. 9, Jan 2026) and, in continuous form, as **CacheFlow's** length threshold L_Δ; (3) at RAG lengths both sides
are linear in tokens, so **tokens cancel** (`results/notes/mtds_eq9_binding_2026-09-10.md`): the rule reduces to
`bytes_per_token / B_w ≥ c`, a per-(model, device) constant that selects always-fetch or never-fetch. We ran it
inside LMCache: **T82**, nominal bandwidth, **declined 0 of 575 hits** (always-fetch under another name); at the
*measured* rate it declines 84 % and ties our rule (+54 ± 30). LMCache's 256K-token crossover is the long-context /
32 Gbps-network regime (quadratic attention on B200), not ours. What survives of their instinct: length re-enters
at the two ends — a per-load **setup cost** at short hits (LMCache §8.4's "short context") and the **quadratic
prefill term** at very long ones — so the general rule has three terms, `t_setup + bytes/B_measured(queue)` vs
`c₁L + c₂L²`, and the token-only rule is its fixed-bandwidth special case. Accept their rung as the first arm of
the ladder and show where it is silent; that is the argument, not a refusal. Full write-up:
`docs/meetings/meeting_2026-09-14_feedback.md`.

## 1. True three-tier peers (GPU / DRAM / SSD)

| work | what it is | relation to us | could our rules improve it? |
|---|---|---|---|
| **PCR** (2603.23049) **[read]** | prefix-tree cache + look-ahead LRU over the pending queue + **queue-based SSD→DRAM prefetch**; vLLM, RAG. ~15% avg TTFT, up to 2.47× | **nearest neighbour.** We reproduced its 1.87× and showed its eviction ≡ LRU (44 ms). It triggers prefetch on *queue depth* — the opposite of our measured optimum | **yes in principle** — its prefetch timing is the thing we measure to be backwards; no public code found, so the comparison stays analytical |
| **Cake** (ICML'25, arXiv 2410.03065) **[read full 09-02]** | *"Compute or Load KV Cache? Why Not Both?"* — **extends LMCache + vLLM (~1,000 LOC)**; GPU/CPU/**disk**; bidirectional scheduling computes forward from the first chunk while loading backward from the last until the pointers meet. 2.6× TTFT vs compute-only and I/O-only | **closest by substrate and question.** It answers "why not both?" by *never deciding* — and its own limitations concede both loses "when the sequence is short", proposing our adaptive fallback as FUTURE WORK (twice: §5.3, §5.4). Claims optimality, proves no bound; the disk is a **delay simulator** (§5.1) with every KV precomputed; loses **0.99×** vs compute-only at 4k/7 Gbps and **0.80–0.98×** vs I/O-only on GQA models (Tables 4–5) | **no public code** (PMLR + OpenReview checked 09-02), so the comparison stays analytical — and reimplementing a scheduler to beat it is a losing move. Cite as the parallelism baseline and separate on regime |
| **CacheFlow** (arXiv 2604.25080, Apr 2026) **[read full 09-02] — ADMITTED #2** | *3D-Parallel KV Cache Restoration* — **on vLLM + LMCache**; Cake's two-pointer split extended to tokens, layers and pipeline stages, plus a **batch-aware scheduler** that gives the I/O link to the request with the largest remaining recompute cost. TTFT −10–62 % vs vLLM / SGLang HiCache / LMCache / Cake; keeps GPU 88 % and I/O 78 % busy | **closest by framing**: names *"resource contention under batched serving"* and states a bound (optimal split = harmonic mean ≤ min). But the link is an **emulated fixed bandwidth** (10–80 Gbps), there is no SSD, no write stream, no thermal, and it **never withholds** the tier — it allocates a channel, we decide whether to touch a device whose delivered bandwidth depends on our own load. Bound is analytical, never measured against an oracle | no code stated; the comparison is analytical. Composes with ours: gate first, split second |
| **MTDS** (Complex & Intell. Syst. 12:104, 01/2026) **[read full; quotes verified 09-02]** | GPU+DRAM+SSD on **vLLM** (the loader prices only the DRAM→GPU PCIe hop; the SSD is an eviction sink absent from its cost model); a *Selective KV Cache Loader* predicts load time vs recompute time per request and picks Full Load / Partial Load / **No Load**. Lossless. 4× A10 24 GB, 64 GB DRAM, 2 TB SSD; beats vLLM, Mooncake **and** LMCache. TTFT −25–31% | **nearest neighbour on the decision axis** — the one paper that declines a hit. Cold-start rule is `T_saved ≤ V/B_w`, a *nominal* PCIe model they admit ignores setup and chunking overheads | **no code published.** Their Eq. 9 rule is ~10 lines against our harness — run it as an arm beside our rule and the Belady bound |
| **HBF Sucks?** (arXiv 2608.11668, 08/2026) **[read full 09-02]** | *"A faster storage device should make serving faster. We find the opposite."* Swaps the SSD tier of a Mooncake-style offload stack for package-local High-Bandwidth Flash — **in simulation** (TokenSim + 3D-ICE, 8× H100/B200, four 2-h Qwen-Bailian traces, 2028–2030 hardware). E2E 2–5.5× worse; **writes outnumber reads on every trace (1.14–4.90× by bytes)**; thermal limit binds at 202 GB/s per stack; wears out at 0.56× the SSD pool. Bounds the **device-speed lever** (ΔT/T ≤ f, f≈1 % of E2E) | **corroboration, not competition.** Its three findings on the write side are our T21 / keeper / cool-down motivations measured elsewhere, and its synthesis names *reuse-aware admission, write budgeting, thermal-aware coordination* as required and builds none. Its SSD pool is 55–219 GB/s — never a bottleneck, so it has no per-lookup wait and no decision. ⚠ a reviewer may quote "f≈1 %" against "tier I/O matters": that is an E2E number (its own Fig. 4 has TTFT 2.65× worse); ours is TTFT on a 1.2–3.3 GB/s device | **yes, all three** — it is the paper that says so. Not runnable (simulated, projected hardware); cite for the write/read ratio, the thermal ceiling, and the "fixed-bandwidth scheduler mispredicts" sentence against nominal models |
| **IMPRESS** (FAST'25) **[read full; quotes verified 09-02]** | GPU+CPU+disk prefix KV store; loads only *important* tokens. Built on **FlexGen** with **pre-warmed caches** — single-stream, no arrival process, no queue; 2 TB Intel SSD at ~5 GB/s and the hit still loses to recompute. 1× A100 80 GB, OPT-6.7B/13B/30B. 1.2–2.8× TTFT, <1% accuracy drop | co-citation for claim 1: measures SSD→GPU I/O at **51–98% of TTFT** and reports baselines exceeding recompute. **Lossy** — buys the win with token retention of 25–50% | not directly; it is the lossy answer to our question |
| **CachedAttention / AttentionStore** (ATC'24, arXiv 2403.19708) **[read full 09-02]** | HBM → DRAM (128 GB) → **SSD (10 TB, '<5 GB/s')**, 4× A100, own engine; multi-turn ShareGPT. Layer-wise pre-loading, async saving, **scheduler-aware fetching from the job queue** (disk→DRAM) and a Belady-over-the-known-queue eviction; decoupled PE for truncation. TTFT −61–87 %, prefill 2.6–7.8× vs recompute | **the origin of the queue-driven prefetch family** (PCR, LMCache §5.2 inherit its trigger) and the oldest 'prefetch the queue and the SSD disappears' objection: *'over 99.6% of the hits occurring in DRAM due to its scheduler-aware policy'*. Never decides — recompute is its baseline; states the balance in numbers (2K prefill 360 ms vs 5 GB from DRAM 192 ms) and draws the placement conclusion, not the decision one. Cited by 8 of our 10 | not runnable (own engine, no code); cite as the family's origin and separate on the premise: its 99.6 % is an unsaturated tier under a known queue; we measure what the fetch does to the queue it hides in |
| **Cache-Craft** (SIGMOD'25, Adobe) **[read full; quotes verified 09-02; SSD is 16 GB/s, load/queue 8 % at high load]** | GPU+CPU+SSD chunk-cache store for production RAG; **layer-wise preloading** with depth `L_p = f(1 − T_prefill/T_load)`. 8× A100, LLaMA-3-8B/70B. −51% redundant compute vs prefix caching | **the sharpest objection to us:** it hides the SSD load rather than declining it, and reports beating recompute even "when the system is idle". Note their masking is paid out of *queue slack* — the resource that vanishes under the congestion our rule keys on | no code; the defence is scope (stock vLLM path) + the congestion regime |
| **LMCache** (repo + paper 2510.09665) **[read full; quotes verified 09-02]** | production KV layer: CPU RAM + local disk + remote (Redis/Mooncake/S3/GDS); on vLLM **and SGLang**. Paper evaluates **v0.3.6**; its one low-bandwidth arm is a **15 Gbps remote server (§8.4) = 1.9 GB/s, our SSD tier's bandwidth** — and that is where it calls for the adaptive rule. Connector API has a **defer** lever (`get_num_new_matched_tokens` → None, re-queue) but no **decline** lever. Paper: 1.9–8.1× TTFT, 2.3–14× query rate vs vLLM's *own* CPU offloading, on **8× H100 with 500 GB DRAM — no SSD arm** | deployment SOTA; Tutti's own baseline. Its paper calls stock vLLM offloading "per-layer and per-16-token … unable to fully utilize the loading bandwidth" — cite this for why our substrate is improvable | **PRIMARY TARGET — composition running next.** Our warming is client-side, needs zero LMCache changes; tier-mediation finding says its tier is exactly what warming needs |
| **Mooncake** (2407.00079 + repo) **[read full 2026-09-22; the SSD is NAMED and never evaluated -- 6 mentions in 23 pp, zero 'GB/s', zero 'NVMe'; the pool is CPU memory over 800 Gbps RDMA. This PDF is the arXiv preprint, NOT the FAST'25 paper]** | disaggregated KVCache pool over cluster CPU/DRAM/SSD; production (Kimi) | production anchor citation | in principle yes (it exposes a store our warming would populate) — but multi-node; **not runnable on one 2×3090 box** |
| **Bayesian multi-tier** (2604.26968) **[read]** | 6 tiers, Beta-conjugate reuse prediction | closest "predictive multi-tier management" — but its end-to-end numbers are **analytical projections**; we measure | nothing to run |

## 2. Partial-tier / characterization

| work | tiers | relation |
|---|---|---|
| **KVCache Cache in the Wild** (ATC'25, SJTU + Alibaba) **[read full 09-02]** | production traces (Aliyun to-C chat, to-B API); GPU + CPU cache in vLLM | the trace study the corpus cites for reuse predictability (exponential per request category, stable hour to hour). **Its capacity finding is a risk to our motivation**: for GQA models a cache of 2–4× HBM reaches the ideal hit rate, *"without the need for more storage hierarchies like remote memory or SSD"*; MHA, reasoning (excluded by them), agentic 20K+ contexts and small-DRAM boxes are the regimes where a tier is needed — name them. Also a production-trace caveat on the Cake line: caching tail tokens *"yields minimal benefits for multi-turn conversations"*. Trace sample public. Risk R13 |
| **Bounded-State Restoration** (2608.17826, single author) **[read full 09-02]** | pinned upstream **LMCache + vLLM**, DeepSeek-V4-Flash TP=2 on two DGX Spark, Mooncake over RDMA + local SSD; one request at a time | a capacity contract, not a decision: LMCache's whole-plan restore **stages the entire hit in host memory** before install (peak L1 = 1.96 / 7.82 / 15.65 GiB per rank for 32K / 128K / 256K); BSR bounds it to W chunks. Its SSD A/B is the fact we keep: *"the filesystem adapter originally loaded objects serially"* — load concurrency 1 → 4 cuts a 512K restore from 43.1 to 17.6 s. Third published deficiency of LMCache's disk path (with IMNS's buffered I/O and Unified KV Pooling's 84 % filesystem share) |
| **Unified KV Pooling** (2606.14779, Korea U + KT) **[read full 09-02]** | vLLM 0.13 + **LMCache 0.3.10**, one H100, two DRAM modules + two Gen5 SSDs; single request, 1K–128K | the mechanism paper on LMCache's own SSD path: retrieval serialised through one DRAM module + one SSD (queue ×132), and **84 % of SSD retrieval time in the kernel filesystem**; fix = bandwidth-proportional striping + SPDK passthrough → TTFT at 128K 2.1–4.1× lower, blocked I/O up to 23× lower. Per-request only, no decision. **Re-prices our fetch**: C2's ceilings are priced on the shipped file-backed path; a passthrough backend moves the fetch-vs-recompute boundary. Kernel-path cluster with Dual-Blade |
| **Dual-Blade** (2604.26557, Sogang + Samsung) **[read full 09-02]** | FlexLLMGen decode-side KV offload; page-cache path + **io_uring_cmd NVMe-direct** path split by a memory budget; single RTX 5060 Ti, two Samsung SSDs | the sharpest witness of the **page-cache cliff** (decode hit ratio 42 % → < 1 % below the working set, with gigabytes of cache idle) and of the kernel stack as the bottleneck on a fast SSD (device 45–55 % busy; a 256 KB write 4.91 → 0.06 ms at identical device busy). Decode −42 %, read throughput 2.2×. No reuse, no content decision. Regime contrast for C1/C9: mechanism wins where the stack limits, decision wins where the device does. Says its path *"can be applied to … LMCache"* — an unshipped mechanism lane, not ours |
| **Ren et al., CHEOPS'25** (DOI 10.1145/3719330.3721230) **[read full 09-02]** | DeepSpeed / FlexGen offload to an **emulated** NVMe (NVMeVirt in DRAM), one L4 | first block-layer characterization of SSD offloading; decode-side FlexGen KV re-reads give **186:1 reads** — the opposite sign of HBF's and our **write-heavy** prefix traffic, because the workload, not the device, sets the ratio. No policy, no serving engine, emulated device; cited by 4 of the ten; traces public. Co-cite for C1's lineage and C9's microbenchmark-vs-delivered trap |
| **InKubeator** (ICC 2026, on LMCache + vLLM) **[read full 09-02]** | disk → pinned DRAM at pod **startup**, before Ready; A100/H100 | the **startup-time** endpoint of the warming axis (LMCache §5.2 warms in the queue wait, PBKV on idle capacity, ours idle-gated at runtime on a tier); TTFT −48–82 % on cold starts; names **page-cache thrashing** as its own failure mode — second witness after IMNS for T34a's device-read sampling. No decision |
| **H3** (SK hynix, IEEE CAL 2026) **[read full 09-02]** | HBM + HBF hybrid, **simulated** | hardware letter: read-only objects in flash, a latency-hiding buffer; the object-split precedent HBF Sucks? argues against. Background only |
| **Tutti** (2605.03375) **[read]** | GPU↔SSD, bypasses DRAM; −78.3% TTFT vs GDS-LMCache; **needs no GDS** | the direct rebuttal to claim 1 ("SSD fetch can be made fast") — which is why claim 1 is scoped to the stock path and the crossover sweep matters. Code availability unknown |
| **HyMCache** (2607.18141) **[read]** | CXL DRAM+SSD hardware rack | prefetches an **arrived** request's own prefix (reactive, no speculation); flushes writes "when read pressure is low" = our idle-gating hard-coded at device level. Complementary; needs CXL hardware |
| **Meng, Lee & Zhang** (2601.19910) **[read]** | GPU+DRAM, GQA | defines κ_crit; 99% of latency on transfers, GPUs at 28% TDP; **never tests the recompute counterfactual**; §7 proposals unimplemented. **Our framing citation, not a competitor** |
| **HotCarbon '26** (Mao & Zhou) **[read]** | GPU+DRAM, energy | offloading saves energy above ~90% KV-utilization threshold; assumes offloading *avoids* recompute; GQA only |
| **CHEOPS '25** (Ren et al.) **[read-summary]** | model+KV → NVMe | pure I/O characterization (block sizes, libaio vs POSIX); no policy, no recompute comparison |
| **KVSwap** (2511.11907) **[unread]** | on-device disk offloading | flagged, unread |
| **KVDrive** (2605.18071) **[read full; quotes verified 09-02]** | GPU HBM + DRAM + **SSD** | the strongest three-tier system in the corpus, and **not a competitor** — it is *decode-side* (sparse critical-entry fetch per decoding step) and measures **throughput**, not TTFT. Lossy. L20 / H20 / **RTX 4090**. Up to 1.74×. See the decode-vs-prefill split below |
| **CacheTune** (2605.24022) **[read full; quotes verified 09-02] — displaced from the ten 09-02 by CacheFlow** | GPU+CPU+**SSD/HDD** | *hardware-aware adaptive recomputation ratio*: "HDD-based reuse benefits from a larger recomputation ratio, since direct reuse can make I/O the dominant cost". **2.34–2.36× TTFT on I/O-bound SSD/HDD.** Evaluated on 2× A100-40GB (HDD) and **2× RTX 4090-24GB (SSD)** — the closest hardware match to our box. Lossy (PIC line): the ratio is spent on cross-chunk quality, and is chosen per *medium* (static) not per *request* (dynamic) |
| **DUAL-BLADE** (2604.26557), **CacheFlow** (2604.25080) **[unread]** | SSD-path engineering | not in `reference_papers/`; cite-with-care only after reading |

**The split that retires the "multi-tier KV is already solved" objection.** Two different problems
share the phrase:

> **Decode-side offloading** (KVDrive, InfiniGen, the sparse-attention line) moves *one sequence's own*
> KV between tiers, every decoding step, to fit a long context. The question is "which entries do I
> need next?" — a *sparsity* question — and **recompute is not available**, because those tokens are
> already generated.
>
> **Prefill-side prefix/document reuse** (ours, PCR, MTDS, IMPRESS, RAGCache, Cache-Craft, LMCache)
> moves *another request's* KV between tiers, once, before prefill. The question is "is this hit worth
> taking?" — an *admission* question — and **recompute is always available**, because prefill can just
> run.

The recompute alternative is what lets a cached block have **negative** value in our setting and
structurally non-negative value in theirs. It is also why the classical flash-admission transfer (§6)
applies to us and not to them.

## 3. GPU-only scheduling / eviction (adjacent, not peers)

| work | relation |
|---|---|
| **LPC** (NeurIPS 2025, Princeton; code public) **[read full 09-03]** | *"the first learned method to perform LLM prefix cache eviction"*: a frozen e5-small embedding of the last five user prompts + an MLP predicts conversation continuation; min-heap eviction on the time-decayed probability in **vLLM's GPU prefix cache**. Hit ratio +13–98 % over LRU, 18–47 % smaller cache; trained **offline** on a held-out trace half. **TTFT and throughput are inferred from a hit-ratio→throughput microbenchmark** (*"in an emulated environment"*), never measured under the policy — C4's canonical proxy case. Names one of our six train/serve gaps itself (synthetic timestamps). Oracle ceiling on hit ratio (C2 precedent for the framing, different metric and substrate). GPU only, no tier, no decision |
| **LCR / LARU** (2509.20979, ZJU + Kuaishou) **[read full 09-02]** | learning-augmented LRU for the **GPU-resident** KV index (SGLang RadixTree): the rule keeps control, the LightGBM predictor picks only inside a candidate set that shrinks on every detected misprediction; 1-consistent, O(k)-robust; P99 TTFT −6 to −28 %. GPU only, eviction only. Trains **online inside the engine** — the exception to 'the learned line trains in simulators' (C3); hit rate and TTFT co-move in its GPU-only plots (C4's contrast); states that RL caching *"adapt[s] slowly … ill-suited for dynamic LLM workloads"* (C6); its bounded-advice pattern is the shape a rule+learner hybrid should take |
| **PEEK** (2607.02525) **[read]** | radix tree over pending queue, admits "cluster pioneers"; up to 7.9× TTFT on vLLM. **Single-tier, no prefetching, no idle-gating** (verified in full text). The TTFT-headline adjacent work we must position against, never race |
| **SAE-Cache** (2605.18825) **[read]** | online-learned semantic eviction, GPU-only; trails LRU 12–34% on single-turn workloads = in-the-wild instance of our compute-tax finding |
| **KVP** (2602.10238) **[read]** | per-head RL agents rank tokens for **lossy** deletion within one sequence; GPU-only; reward = future attention from offline traces. **Why RL works there and not here**: lossy ⇒ a real quality gradient exists; our lossless setting has only latency signal, whose ceiling we measured. Names multi-tier as its own future work |
| **The GPU-only eviction line** **[read]** | H2O (2306.14048), StreamingLLM (2309.17453), SnapKV (2404.14469), LOOK-M (2406.18139), LaProx (2605.07234), AnDPro, VASE (2606.03928), ChunkAttention (2402.15220). All lossy, all single-tier, all scoring token importance. **This line is the structural proof the advisor asked for**: learned scoring works there because a *quality gradient* exists (AnDPro holds 96% accuracy at a 3.44% budget); our lossless decision has no quality dimension at all and only a latency signal whose noise floor (±2–2.5 pp) is comparable to the effect size. See `reference_notes/gpu-eviction-line.md` |
| **EvicPress, ForesightKV** **[abstract/unread]** | compression+eviction line; engage only if a reviewer raises them. **CacheTune was mislisted here — it is a multi-tier SSD/HDD TTFT system; moved to §2** |

## 4. RAG-axis caching

Two lines share the "RAG KV cache" name. **Tier-serving** (where a document's KV lives and what
happens on a hit) is our axis. **Reuse-generation** (how to reuse a chunk's KV out of position, by
recomputing some tokens) is background: every paper in it changes the model's output. Checked
08-27 on the labmate's list; full-text reads are marked.

| work | what it does | tiers | lossless? | decides fetch-vs-recompute? | code | relation to ours |
|---|---|---|---|---|---|---|
| **RAGCache** (2404.12457 → ACM TOCS) **[read]** | per-document KV in a knowledge tree; PGDSF eviction (clock + freq × cost ÷ size); speculative pipelining overlaps vector search with prefill; Mistral-7B, LLaMA2-7B on one A10G | GPU + host DRAM (192 GiB). **No SSD/disk anywhere in the paper** | yes | no — always loads | none | strongest classical prior on our workload; decides *what to keep*, we decide *whether to fetch*. Slide 3b of the 08-28 deck |
| **Shared RAG-DCache** (2504.11765) **[HTML read]** | per-document KV on a disk shared by several LLM instances; a generator prefetches KV for queries that have waited in the queue past a threshold; custom engine (not vLLM); OPT-1.3B/2.7B/6.7B and Llama-3.2-1B on 2× RTX 2080 SUPER (8 GB), 970 EVO NVMe | GPU + CPU RAM + NVMe — **the only one of the six with a real disk tier** | **no**: documents are encoded independently, "we do not calculate cross-attention between the documents"; accuracy below plain RAG at top-k > 1 | no — always loads; asserts load + cached prefill is "typically much less" than prefill | none | nearest thing to a "multi-tier RAG KV cache with SSD". Reports its own caching "sometimes incurred overhead that offset its benefit" when one GPU is shared (295 s vs 208 s), attributed to GPU saturation, not to the tier. 12–29% gains on 1–7B models on 8 GB cards; no fetch-or-recompute rule; no architecture comparison |
| **CacheBlend** (2405.16444, EuroSys'25) **[HTML read]** | position-independent chunk reuse; recomputes 5–18% of tokens per layer for cross-chunk attention; the recompute ratio is chosen so T_recompute = T_load, which hides slower storage; Mistral-7B, Yi-34B, Llama-70B on A40, NVMe at 4.8 GB/s | GPU + CPU RAM + NVMe | near: ≤ 0.002 F1 / Rouge-L loss, not bit-identical | partly — picks *how much* to recompute to hide the load; never declines a load | in LMCache | prior art for "recompute against load time", but the recompute is for **quality**, sized to the load, and **in addition to** the load. Ours recomputes **instead of** loading, for the **queue's latency**, on a congestion signal |
| **CacheClip** (2510.10129) **[HTML read]** | CacheBlend line; a 135M auxiliary model picks the tokens to recompute; Qwen2.5-14B on L20 | GPU (+ CPU for the aux model); no disk | no (79–95% of full-attention quality at 20% recompute) | no | none | reuse-generation; not a tier system |
| **QCFuse** (2604.08585, 03/2026) **[HTML read]** | CacheBlend line on SGLang; query-centric token selection, 40% recompute; Llama3.1-8B, Qwen3-8B, Mistral-7B on one A100 | precomputed KV on SSD, anchor tokens in CPU RAM | no (≈ full computation at 40% recompute) | no — loads unconditionally | not stated | reuse-generation; stores on SSD but never asks whether the load pays |
| **SubGCache** (2505.10951) **[HTML read]** | graph-RAG: clusters queries, precomputes the KV of one representative merged subgraph per cluster and reuses it for every query in the cluster; Llama-3.2-3B, Llama-2-7B, Mistral-7B, Falcon-7B on 2× A100 | GPU only | no — the context itself is swapped for the cluster's representative | no | none | different problem: changes what the model reads |
| **Beyond RAG / task-aware KV compression** (2503.04973) **[HTML read]** | compresses the corpus KV 30× task-aware and reasons over it instead of retrieving; Llama-3.1-8B, Qwen2.5-7B | not a serving paper; no tiers, no loading discussed | no (lossy compression) | no | none | orthogonal: replaces retrieval, not caching |

**What the six add up to.** None **of these six** decides whether a hit is worth taking — a claim
that must now be stated with that scope, because **MTDS (§1) does**, outside this set. The one with a real
SSD tier and a serving loop (Shared RAG-DCache) loads unconditionally, on 1–7B models and 8 GB
GPUs, and reports its own overhead offsetting its benefit without naming the tier as the cause.
The CacheBlend line is the closest *phrase* ("recompute vs load") but recomputes for quality,
sized to hide the load, never instead of it. **PromptCache (2311.04934), TurboRAG (2410.07590),
CacheGen (2310.07240), KVLink (2502.16002), REFRAG (2509.01092), ProphetKV (2602.02579), Native-PIC
encoder (2602.01519), CAG (2412.15605)** **[read — see `reference_notes/pic-reuse-generation-line.md`]**:
same reuse-generation background. Two cautions from that pass — **REFRAG is from Meta and headlines
30.85× TTFT**, so apply the PEEK rule and never race a TTFT number; and **KVLink requires training**,
which is the line's endpoint and the thing a serving-layer contribution must stay clear of.

**The pipelining objection, and our answer.** The strongest systems response to claim 1 is not to
decide — it is to *hide*. **Cache-Craft** (SIGMOD'25) sets preload depth from `1 − T_prefill/T_load`
and drives SSD overhead from 0.32 s to 0.12 s, claiming it beats recompute even "when the system is
idle". **FusionRAG** (SIGMOD'26, DISK–CPU–GPU, 4× L20 + 7 TB NVMe) removes GPU idle by overlapping
I/O with compute. **LayerKV** (via the 2603.20397 survey) picks how many layers to keep on the GPU so
that `offload time ≤ prefill time`. A reviewer will say the problem is an engineering one, already
solved.

Three-part answer, all of it citable:
1. **Scope.** Our ceiling is measured on vLLM's shipped `OffloadingConnector`, which LMCache's own
   paper describes as per-layer, per-16-token, and bandwidth-underutilising. The gap is an
   implementation gap in the stack people actually run — which is what makes it worth fixing.
2. **Bandwidth, not time — the queue-slack rebuttal is dead, do not use it.** Cache-Craft
   **explicitly anticipates it**: *"For higher loads, the queue time can completely mask the loading
   time, even from the SSD."* Their reasoning holds on its own terms — queue wait grows with load, so
   there is *more* wall-clock time to hide a transfer in. What their argument omits is that
   concurrent preloads contend for one SSD→GPU path: masking improves only if queue time grows
   faster than per-request available bandwidth falls, and the hidden traffic still competes with
   executing prefills (our claim-2 externality). **The literature already disagrees with itself here**
   — IMPRESS (FAST'25) reports AS-like disk reuse at p99 **9.3 s vs ReComp's 3.9 s** and says disk
   reuse *"may fail under heavy request loads"*, while Cache-Craft (SIGMOD'25) says load makes
   masking better. **That contradiction is ours to settle, and it is a measurement, not an argument.**
3. **Their hot set fits in GPU memory — the better scoping argument.** Cache-Craft's own workload
   data: 85% of Sys-X requests hit **13.5% of chunks**, a stable **119 GB** hot set inside a **135 GB**
   free GPU budget on 4× A100-80GB. Their SSD numbers describe a cold tail. Our regime (16 GiB GPU,
   working set ≫ GPU) is where the tier decision binds, and by their own data it does not bind for them.
4. **They are lossy; we are not.** Cache-Craft's headline is quoted at 30% recompute and **~90% of
   base ROUGE F1** — roughly 10% quality loss. We have no such currency, so hiding is our only
   alternative to deciding, and hiding has a bandwidth ceiling.
5. **And Cache-Craft does decline loads — badly.** *"If the caches are available in GPU memory when
   the request is ready to be executed, Cache-Craft uses it; otherwise, it defaults to prefill from
   scratch."* That is a **deadline miss**, not a choice: it never declines to *start* the transfer, so
   a miss pays the bytes **and** the recompute. The strongest argument for deciding before spending
   the bandwidth rather than after.

## 5. Agentic / client-side

**LLM-Prefetch** (ISCAIT 2026, USTC) **[read full 09-02]** — client–server co-design: a *frontend* "user started typing" hint promotes the session's host-resident KV into a 30 % GPU quota, with **all transfers serialised on one CUDA stream and demand migrations preempting prefetch at chunk boundaries** (speculative I/O only in *"transient idle windows"*). GPU↔DRAM only, no SSD, no decision. Aliyun traces: thinking time 275 s vs LRU retention 72 s, so 63.7 % of sessions are evicted before the user returns; hit rate 3 % → 46 %, TTFT −36 %. **Third member of the idle-window prefetch family** (with PBKV and MORI) against the queue-trigger family (AttentionStore, PCR, LMCache §5.2) — C7's two sides now have three named members each. Its bibliography names two **learned eviction** systems on C3's axis: LPC (NeurIPS'25) and LCR (2509.20979). See `reference_notes/llm-prefetch-iscait2026.md`.
**CacheScout** (2608.14624, UCSC + the LMCache group at UChicago; vLLM v0.11) **[read full 09-02]** — an online first-order Markov model of *which agent runs next* (fingerprinted from prefix-block hashes, < 25 KB state, < 8 µs hot path) drives (i) GPU-tier eviction by a survival score that multiplies reuse probability by **reconstruction cost** and prefers blocks already resident in the CPU tier, and (ii) an idle-time **warmup request** for the predicted agent's anchor, **gated** on execution predictability. Hit rate +10–18 pp, mean TTFT −18–45 %; eviction is 18–22 pp of it, prefetch alone ≤ 1 pp. **Ablates its own gate: ungated warmup costs up to 22 % latency at small cache** because it *"competes with foreground inference for GPU resources"* — the C7 result's shape, on the GPU axis. No SSD decision. See `reference_notes/cachescout-2608.14624.md`.
**Keepalive Economics** (2607.19214) **[read]**: client-side prefix replay against provider
TTLs — closest *mechanism* to our warming, but no contention (elastic remote cache) and no
occupancy decision.

**PBKV** (2605.06472) **[read — was `[abstract]`, and that under-read was costly]**: prediction-based
KV management for dynamic agent workflows, 8× A6000, 1.85× over LRU. **It is the closest published
work to our idle-gated warming, and it argues for it from our exact asymmetry:**

> "Conservative prefetching is motivated by the asymmetry that **a prefetch always pays its cost while
> the benefit materializes only when the prediction is correct**. PBKV therefore **restricts
> prefetching to otherwise-idle GPU space and PCIe bandwidth**."

Mechanically: never evicts active cache for a prefetch; activates prefetching **only on pure-decode
batches** (>90% of batches); doses the transfer as `S_bw = Bandwidth × StepDuration` from runtime
averages — the same shape as our `pcie_dose` budget. **What it gives us is worth more than what it
costs**: an independent group reaching the same design on a different workload, and a citable ally
against PCR. The literature now openly disagrees about prefetch timing — **PCR prefetches on queue
depth (when busy), PBKV prefetches only when idle** — and our measurement is the arbitration. It has
**no SSD tier**, so it never meets the tier asymmetry, and it is engine-side where we are client-side.
**KVFlow** **[abstract]**: workflow-step prediction for agent caches.

## 6. Classical flash-cache admission (the prior art for our store-admission result)

**Flashield** (NSDI'19), **CacheLib**, **CacheSack** (ATC'22), **Baleen** (FAST'24)
**[read-summaries]**: learned/counted admission to protect flash. Our `touch>=3` result is
a domain *transfer*; the domain difference is the **recompute alternative** (their misses
must be fetched; ours can be recomputed, so cached-block value can be negative).

---

## 7. Which systems could we actually improve, besides LMCache?

Criteria: has a tier our client-side warming can populate · accepts stock API traffic ·
code runnable on 2×RTX 3090.

| target | verdict |
|---|---|
| **vLLM + stock OffloadingConnector** | **already done — and worth stating in the paper.** Our substrate IS vLLM's official offloading stack; trough improved it 48.4% pre-v4 (re-measured 09-06 on the Crucial, T43: inert, -84 +/- 69 ms; the 48.4% was the sick substrate; C7 withdrawn) with zero engine changes — and v4 adds two root-caused fixes to this stack's shipped tiering. That is a system people run today |
| **LMCache** | primary external target (composition queued) |
| **SGLang HiCache** | **the best second target**: hierarchical (DRAM/disk) cache in SGLang, open source, single-node, OpenAI-compatible API — our client harness points at it unchanged. Cost ≈ LMCache's (separate venv + 3 arms) |
| Mooncake | in principle, but needs a cluster — cite, don't run |
| PCR | no public code found — analytical contrast only |
| Tutti / HyMCache | code unknown / CXL hardware — cite and scope |

**Is LMCache alone enough?** For the paper's claim, *nearly*: "improves stock vLLM
offloading (48.4%) **and** composes with LMCache (+X%)" is already a two-system
demonstration, because our own baseline is not a strawman — it is vLLM's shipped stack.
A third point (SGLang HiCache) would upgrade "works on two vLLM-family stacks" to "works
across serving engines", which is the difference between a good evaluation and an
unarguable one. Recommended: run LMCache; run HiCache only if it lands cleanly in a day;
never claim beyond what ran.

## 8. The one-line competitor summary (for the meeting) — rewritten 08-27

(**12-30:** the two works to name first are now Cascade version 2 and WicketKV; see "THE 12-30 SWEEP" in §0. The paragraph below is
kept as it was written.)

> **MTDS** already declines a hit when its *modelled* transfer time beats recompute — on vLLM, on
> A10s — so the decision is not ours; **what it is worth**, measured against a clairvoyant bound and a
> *real* transfer cost, still is. **IMPRESS** (FAST'25) and **Cache-Craft** (SIGMOD'25) both report
> that an SSD hit can lose to recompute; IMPRESS pays with dropped tokens, Cache-Craft hides the
> load in queue slack — neither option exists for us under congestion, losslessly. The field
> contradicts itself on prefetch timing — **PCR** fires when the queue is full, **PBKV** only when the
> system is idle — and we measured which way the hardware votes. **LMCache** is the tier we compose
> with, and its own paper says the stock vLLM offload path wastes bandwidth. **KVDrive** and the
> offloading line are decode-side sparsity, a different question with no recompute alternative.
> **PEEK** and **REFRAG** own the TTFT headlines; we never race them.

## 9. Papers named by this corpus that we do not have

From reference lists and survey sections during the 08-27 pass. Ranked by what they would change.

| paper | why | named by |
|---|---|---|
| **LPC — Learned prefix caching for efficient LLM inference** (Yang, Li, Li, Lloyd, NeurIPS 2025) — **read in full 09-03 → reference_notes/lpc-neurips25.md; not admitted (GPU-only, no tier, no decision); cite for C4/C3/C2** | a LEARNED eviction policy for KV prefix caches — directly on C3's axis, where we currently say 'none found' | LLM-Prefetch [10] |
| **LCR** (2509.20979) — **held, read 09-02 → §3** | learning-augmented caching with consistency + robustness guarantees for GPU inference caches; C3/C4 axis | LLM-Prefetch [11] |
| **AttentionStore** | **now held and read in full (09-02)** — admitted to the ten as #9; see `reference_notes/cachedattention-2403.19708.md` and the §1 row | IMPRESS [5]; cited by 8 of the ten |
| **LayerKV** | keeps the minimum layers on GPU such that `offload time ≤ prefill time`, plus an **SLO-aware admission scheduler** — a load-vs-compute inequality used for placement | 2603.20397 survey [24] |
| **InfiniGen** | predictive prefetching CPU→GPU using an approximate next-layer query vector; the canonical decode-side speculative prefetch | 2603.20397 survey [23] |
| **EPIC** / **KVShare** | named as SOTA position-independent reuse by ProphetKV and CacheSlide; we cite the line but have neither | ProphetKV, CacheSlide |
| **INF2** | computational-storage SSDs (FPGA near storage) computing attention next to the KV — the hardware endpoint of "don't move the bytes" | 2603.20397 survey [25] |
| **MemServe** | listed beside Mooncake/LMCache as production tiered KV serving | Kareto 2603.08739 |
| **ContextCache** | the PDC exemplar CacheSlide positions against | CacheSlide |
| **ReComp** | the "recompute everything" baseline IMPRESS compares to | IMPRESS [35] |

**Already flagged elsewhere and still missing:** KVSwap (2511.11907), DUAL-BLADE (2604.26557),
CacheFlow (2604.25080), Mooncake (2407.00079, we have repo + abstract only), HyMCache (2607.18141),
PEEK (2607.02525), SAE-Cache (2605.18825), Keepalive Economics (2607.19214) — several of these are
cited above as **[read]** from HTML/source rather than from a PDF in the folder.

**Added 12-30, title and authors only (no abstract or PDF found):** CascadeKV: Efficiently Cascading I/O Stages for Fast LLM KVCache
Access (Beihang, FAST '27); KVFilter: Lifetime-Aware Flash Admission for Agentic LLM Serving (Seoul National University, FAST '27);
MosaicKV: SLO-Aware KV-Cache Virtualization for Multi-Tenant LLM Serving in the Cloud (SoCC '26).
