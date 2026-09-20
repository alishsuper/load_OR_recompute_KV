# py-kvcache — Building py-kvcache: A Performance Characterization of External KV Caching for vLLM with NVMe SSDs (arXiv 2609.11744v1, 10 Sep 2026)

Kanichai, De Matteis (VU Amsterdam), Trivedi (IBM Research Zurich) · `reference_papers/py-kvcache-2609.11744.pdf` (24 pp, preprint; work done
Jan–Jul 2026) · **code public, Apache-2.0**: github.com/atlarge-research/py-kvcache (`3abba7a5`, last push 2026-07-26) ·
**[read: full text 2026-09-20; every quotation below grepped in the PDF's text; the planner lines read in the repository]** ·
found by the T100 sweep (`sweep_2026-09-20.md`)

> ### THE CLOSEST WORK TO C10 FOUND SO FAR. It declines an SSD hit, losslessly, on vLLM, on a real NVMe, with public code — by a
> break-even LENGTH calibrated offline. Its code (not its paper) also prices a modelled storage queue and the GPU backlog. It says in
> its own words what a static length gate cannot see, and names the in-run measured policy as future work.

| axis | answer |
|---|---|
| what it is | a characterisation of vLLM's KV Transfer / KV Offload APIs, LMCache 0.4.7, llm-d and native vLLM offload, and a new vLLM KV Offload connector (async direct I/O via io_uring, one reactor thread, bounded shared staging, scheduler-aware PRELOAD of waiting requests) |
| decides fetch-vs-recompute? | **yes** — *"If loading is predicted to cost more than recomputation, the manager declines the load and lets vLLM recompute the prefix."* Lossless |
| on what signal | an **offline calibration**: *"The Pareto front procedure … is run once per node and model as an offline calibration, and produces a small file holding the break-even prefix length for each source tier. Nothing is measured or fitted while serving."* Example: *"below the measured 6,203 token SSD break-even point for Qwen3 4B"* |
| why a LENGTH works for them | 1k–80k-token prompts on small GQA models (Llama-3.2-3B, 114,688 B/token; Qwen3-4B) where prefill grows faster than KV bytes: the bandwidth needed to break even falls from 23.2 GB/s at 1k tokens to 3.5 GB/s at 80k. *"Below roughly 8k tokens the prefill is short enough that no storage device we measured can load the prompt faster than the GPU rebuilds it, and on a mid-range drive that threshold moves out to 32k."* |
| tier / device | GPU + DRAM + **real enterprise NVMe** (Kioxia CM7-R and Samsung PM1743 at 13.5 GB/s, PM9A3 at 6 GB/s), `O_DIRECT`; nodes *"allocated exclusively"*; *"our workload primarily stresses the read performance"* — an idle, read-dominated drive, never a saturated one with a competing store stream |
| what the gate is worth | by their own account nothing on the upside: *"The gate therefore protects against a loss rather than producing a gain."* It is DISABLED in the head-to-head disk comparison with LMCache and shown only to avoid a regression on the Bailian traces |
| store side | *"The cache should avoid loading or storing prefixes below the measured break-even point"* — the store is withheld by the same static length |
| the code goes further | `py_kvcache/load_planner.py` (read 09-20): `t_load = max(storage_done, gpu_wait) + load_mem_s(blocks)`, `t_recompute = gpu_wait + recompute_s(tokens)`, outcome load / defer / DECLINE — the queue-and-GPU-backlog inequality, on **modelled** service times interpolated from the offline curves. The word "planner" does not occur in the paper; it is unevaluated |
| what it concedes | *"A static threshold based only on prefix length and device bandwidth cannot distinguish a demand read from a preload that may be hidden by queueing."* *"A stronger policy would combine prefix size, source tier, current staging capacity, measured transfer rates of each medium, expected queue time."* |
| future work = our rule | *"A dynamic serving engine could continuously estimate prefill time, tier bandwidth, queue delay, and promotion success, then update store, load, and defer decisions as the workload changes."* |
| its gap statement | *"they provide mechanisms for storing and retrieving KV blocks from larger tiers, but pair them with a fixed policy that treats every prefix hit as a win. What is missing is a policy that decides when a lookup pays for itself"* |
| related work it knows | IMPRESS, **Bidaw** (*"the closest published relative of the break-even gate"*), Tutti, DUAL-BLADE, CachedAttention, PCR, HyMCache, Mooncake, MemServe. **0 hits for MTDS, Cake, CacheFlow, or LMCache's §8.4/§8.7 recommendation** — reached independently of the line we position against |
| also useful | measures LMCache's disk path as slow (*"At 80k tokens, py-kvcache loading from disk is 2.0× faster than LMCache"*) — a fourth published deficiency of the path our numbers are priced on; and shows native vLLM's unbounded speculative promotions reading 3.4 TB for 85 GB of useful data (a prefetch footprint, cf. withdrawn C7) |

## What it changes for us

- **C10's "nobody" sentence narrows again.** Not "no one declines an SSD hit on a measured device signal" — py-kvcache declines an SSD
  hit on a break-even *measured offline on that device*. The sentence that survives: **nobody declines a tier hit on a rate measured
  IN-RUN** (MTDS: nominal PCIe bandwidth; py-kvcache: an offline calibration and, in code only, a modelled queue; LMCache and HiCache: a
  constant), **under saturation, with a same-session control and an oracle ceiling, inside LMCache.**
- **It is prior art for the professors' token-size condition** — a calibrated length gate, on a real NVMe, with public code — and it is
  also the best witness for why that condition is not enough: its own §8 says a static length threshold cannot see queueing.
- **Regimes are complementary, and that is the honest framing.** Theirs: long prompts (to 80k), small-KV models, an idle enterprise drive
  — the crossover IS a length, and the gate only avoids a loss. Ours: 3–7k-token hits, a 0.5 MB/token model, a saturated consumer drive
  with a store stream — T104 shows length moves the win share only 50 % → 56 %, the size-independent wait per load is +1,078 ms where every
  block is written against +270 ms under admission, and the rule that measures it recovers 2.9 of the 3.4 s the tier costs.
- **C11**: it is the one system that withholds a STORE where a read would lose to recompute (by the same static length). "Nobody on the
  store side conditions admission on read-vs-recompute" is withdrawn; "nobody conditions it on the *measured* read price, and nobody
  reports what the stored bytes were causally worth" stands.
- **A reviewer can ask for it as a baseline.** Its gate is a calibrated-constant arm — T82's MTDS-nominal arm in another form — and
  LMCache's own `min_retrieve_tokens` knob is the shipped version of the same thing.

**Verdict for the ten:** by the registry's rule (makes the decision; real SSD tier; composes with vLLM; public code) it is **rank 1**.
NOT re-ranked on 09-20: `tools/fig_0905.py` pins every approved paper-survey figure to its work's rank, so the insertion renumbers that
deck and needs the user's go. Recorded in `data/related_top10.json` `_considered` as ADMITTED, re-rank owed.
