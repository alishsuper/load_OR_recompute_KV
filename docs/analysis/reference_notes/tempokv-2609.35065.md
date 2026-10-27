# TempoKV — Timely Staging of LLM KV Caches for Memory-Semantic Flash (arXiv 2609.35065v1, 28 Sep 2026)

Park, Kim, Kim (Samsung Semiconductor) · `reference_papers/top10/tempokv-2609.35065.pdf` (preprint) · code not stated ·
**[read: full text 2026-10-27; every quotation below grepped in the PDF's text]** · found by the 10-27 sweep (new papers and the
forward citations of IMPRESS, CachedAttention and LMCache both returned it)

> ### THE CLOSEST WORK TO OUR PART 2 FOUND SO FAR. For a request waiting in the queue it compares the time until the request's KV
> will be read with the time the storage needs to make that KV ready, and starts the SSD-to-fast-tier staging when the first falls
> to the second -- the storage side's time from a rate updated on completed operations. Its aim is to hold fast-tier capacity no
> longer than needed: it times WHEN to stage, never WHETHER to load, and it never recomputes.

| axis | answer |
|---|---|
| what it is | *"a timing-aware resource-commitment layer that separates early knowledge of reuse from the acquisition of staging resources"*; it *"records reusable-KV hits as metadata-only claims and requests commitment when the runtime-estimated time until retrieval falls to the storage-estimated time needed to make KV resident and protected against eviction"* |
| the two estimates | TTU (time-to-use), from the runtime: *"The adapter makes a read-only projection of running requests and queued requests ahead of the target, mapping unfinished prefill and expected decode work to time using calibrated execution costs"*; TTR (time-to-ready), from the storage side: *"Concurrent operations share an effective aggregate service rate calibrated and updated from completed operations over active staging intervals"* and *"It estimates TTR from known residency, tracked staging work, and the observed effective staging rate"* |
| the rule | laxity = TTU - TTR; a claim becomes eligible when the laxity is at most zero *"or the runtime requests retrieval"*; *"successful commitment remains subject to the provider's validity and capacity checks"*; *"Eligibility does not itself reserve fast-tier capacity"* |
| does it decide fetch vs recompute? | **no**. *"If an uncommitted claim cannot obtain protection when the runtime requests retrieval, the request proceeds through the existing demand retrieval path"*; *"Ordinary retrieval preserves KV reuse but does not provide the stage-ready guarantee: nonresident data is fetched from SSD on demand"*. Every hit is loaded; the paper never prices recomputation |
| what it optimises | protected fast-tier capacity over time: *"The goal is to make matched KV stage-ready by the expected start of retrieval without reserving fast-tier capacity unnecessarily early"*; headline *"TempoKV reduces protected fast-tier byte-time per request by 63–91% versus immediate staging while retaining much of the serving benefit of advance staging"* |
| its argument against queue rank | §2.3, *"Queue rank is not a staging deadline"* -- the same argument we make against a queue-position trigger (PCR) |
| tier / device | *"A memory-semantic flash device has 128 GiB of DRAM and is backed by a 15.36 TB Samsung PM1753 NVMe SSD connected over PCIe Gen5×4. The device connects to the host over CXL×8"*; the provider is *"XCENA MX1P"*, *"a CXL Type-3 memory device with an SSD backing tier and device DRAM as its fast tier"* -- the SSD sits behind the device's own DRAM, not a host page cache and a file system |
| stack | *"modified vLLM v0.23.0 and LMCache v0.5.1"*, in *"LMCache's multiprocess service"*; *"vLLM's FCFS with up to four active sequences and GPU prefix caching disabled"*; Qwen2.5-14B-Instruct and Llama-3.1-8B-Instruct |
| workload | 12 NarrativeQA documents (16,078-67,744 tokens), *"Requests arrive at fixed 0.5-s intervals"*; 128 output tokens; the DAX comparison at 0.2-4 requests/s on NarrativeQA and LooGLE |
| measured state? | partly. TTR uses the observed staging rate and the staging queue; TTU uses calibrated execution costs (*"initialize predictors from the same model-specific calibration"*). Its static ablation holds *"a premeasured, model-specific staging rate held fixed during evaluation (approximately 11 GiB/s)"*. No outcome measure: nothing checks whether committed staging actually finished in time |
| the drive under another job | not studied: no co-tenant, no write stream; contention is only its own concurrent staging |

## Where it stands against us

- **Part 1 (load or recompute at admission):** nothing. It never declines a hit and never recomputes.
- **Part 2 (the wait before admission):** the closest work. Its TTU-against-TTR comparison is the same form as our timing choice
  (the expected wait against the bytes over the drive's measured rate plus the preloads queued ahead). The differences: (a) its
  trigger delays a staging that will always happen, to save fast-tier capacity; ours decides whether to preload at all and leaves a
  hit that will not finish to the admission decision, which may recompute it; (b) our expected wait is the queue's length over its
  measured admission rate, theirs a work projection from calibrated costs; (c) we gate on the measured share of started preloads that
  finished (T193's outcome gate), they have no outcome check; (d) a real host NVMe under another job's writes (T197), against a
  CXL device's internal DRAM with no co-tenant.
- **Wording consequence:** never "no system times a preload against the wait" -- TempoKV does. Say "none decides WHETHER the read
  pays, against recomputing; TempoKV times when to stage, to save memory, and always loads".

## Rule score (five criteria, 10-27)

(1) fetch-vs-recompute decision: 0 -- (2) real SSD tier: 1 (an NVMe behind a CXL device) -- (3) composes with LMCache / vLLM: 1 --
(4) priced from measured state: 0.5 (the staging rate measured; the decision priced is staging time, not load against recompute) --
(5) uses the wait, deciding when that pays: 1. **3.5 of 5.** ADMITTED 2026-10-27 at rank 2 with the user's go ("yes").
