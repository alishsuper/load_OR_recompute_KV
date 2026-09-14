# FairCache: Demystifying Cache-Induced Unfairness in Multi-Tenant LLM Serving (IEEE TPDS 2026)

Bai, Gao, Xu, Zhao, Zhou, Wong — East China Normal University / NUS / Alibaba PAI / Sun Yat-sen ·
DOI 10.1109/TPDS.2026.3729988 (accepted, author version; the PDF in `reference_papers/` was downloaded from
IEEE Xplore on 2026-09-11 by the professors' institution) · 17 pp ·
**[read: full text 2026-09-14; every quotation below grepped in the reading-order `pdftotext` output]** ·
**code public**: github.com/icloud-ecnu/FairCache (vLLM 0.6.2 modified + LMCache modified + an adapter; checked 09-14)

> ### Why this note exists
> At the Mon 09-14 meeting the professors matched our fetch-or-recompute idea to this paper ("there is already a
> paper discussing this") when the user pitched it as *smart scheduling under heavy load*. The match is on the word
> **scheduling**, not on the decision. FairCache decides **which tenant's request runs next** and **which block to
> evict**; it never decides **whether a hit is loaded or recomputed**. Read the "what it decides" row before the
> next conversation with them.

| axis | answer |
|---|---|
| problem | *"tenants with high cache hit rates are perceived as having lower compute costs"* under compute-fair scheduling (VTC), so they are prioritised (a Matthew effect); and *"the first tenant to compute a shared prefix fully bears the prefill cost"* (free-riding). A **fairness** paper |
| what it decides | (1) the next request: `u* = argmin_u CPI_u(t)`, a start-time-fair-queuing scheduler over a *Combined Price Index*; (2) the eviction victim: cold-first by an exponential reuse model, then the tenant with the largest effective footprint. **Nothing about load-vs-recompute** |
| what it never decides | whether to load a hit. §II: *"When a new request's prefix matches the KV cache in the caching system, the serving system retrieves the hit KV cache from the off-GPU caching layer to the GPU HBM rather than recomputing it."* §IV-A: the engine *"reuses cached KV blocks when possible"*. §IV-B1: *"A cache hit triggers the transfer of KV states corresponding to T_C^r tokens from host memory to the GPU over PCIe."* The word "recompute/recomputation" appears **twice** in 17 pages, both in Background, as the thing caching avoids |
| the I/O price | `CPI(r) = α(T_P − T_C) + β T_D + γ T_C`. γ is a **constant profiled once offline**: *"We obtain these coefficients via one-time offline profiling"*; γ *"is derived from the per-token KV-cache transfer time, determined by the KV-cache size per token and the sustained PCIe bandwidth B"*; *"we adopt α : β : γ ≈ 1:10.71:0.07"* (Mistral-7B / A10), re-profiled to *"α : β : γ ≈ 1:7.50:0.054"* (Qwen2.5-13B / H20); *"which can be reused across deployments with the same model–hardware pair"*. So a hit's transfer is priced at **5–7 % of a prefill token**, fixed for the deployment — and the number exists to **charge** the tenant (*"The cache-hit tenant saves the prefill term but pays for the I/O it triggers"*), not to choose |
| tier | **host memory** over PCIe. "hard disk" appears once, in the abstract's parenthetical; no SSD, no disk bandwidth, no device state anywhere in the cost model |
| objective | fairness (Gini over per-tenant cache share, per-tenant served tokens); TTFT appears as per-tenant CDFs (Fig. 10) to show equalisation. *"While FairCache may trade a bit of cache efficiency for fairness"* |
| substrate | *"We have implemented and open-sourced FairCache on GitHub"*; *"We couple LMCache [30] as a module through a lightweight metadata exchange protocol"*; *"We replace the default FCFS scheduler in vLLM with a CPI-based priority mechanism using a min-heap"*; *"We implement the storage backend within LMCache to manage KV block lifecycles"* |
| hardware / models | *"we conduct experiments on a system equipped with 4 NVIDIA A10 GPUs"*, *"using the Mistral-7B-instruct-v0.2 model"*, cache 40–120 GB; cross-platform *"we deploy Qwen2.5-13B on an NVIDIA H20"* |
| overhead | µs-level: tenant selection ~5 µs at N = 100, miss-path eviction ~95 µs |
| decides fetch-vs-recompute? | **no** |
| real SSD tier? | **no** |

## Where it sits relative to us

**Orthogonal and composable.** FairCache runs *above* the load path (which request enters the batch; which block
leaves the cache). Our two rules run *inside* the load path (`LocalDiskBackend.batched_contains` — a declined chunk
reads as absent; `submit_put_task` — admission). A FairCache-scheduled request would still pass through our hook.
Same stack (vLLM + LMCache), different layer, different objective (fairness vs TTFT).

**Their cost model is the one our measurement corrects.** FairCache charges a hit γ = 0.07 α per token, offline. On
our Llama-2 / Crucial path the *measured* load cost under the working footprint is 767 µs/token against a 274 µs/token
prefill (`results/notes/mtds_eq9_binding_2026-09-10.md`) — γ/α ≈ 2.8, forty times their constant. A CPI built on
a profiled γ under-charges a hit exactly where the tier is saturated, which *strengthens* their Matthew-effect
argument (the "cheap" hit tenant is cheaper still on paper) and is the reason the price has to be measured in-run.
That is a constructive sentence for the professors: our rule is what FairCache's γ would need to be under load.

**Not admitted to the ten.** Fails both criteria we hold (makes the decision; real SSD tier) and is off-axis on
objective. Cite in the related-work paragraph on scheduling-layer work (with Preble, DLPM, VTC) as the fairness
counterpart of the pricing idea — they price I/O to *charge*, we price it to *choose*.

## Quotes verified (reading-order text, hyphenation joined)

All quotations above: OK. One sentence from §VIII ("Efficiency-oriented works like Mooncake …") did not survive the
hyphen join and is not used.
