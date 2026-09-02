# CachedAttention / AttentionStore — Cost-Efficient LLM Serving for Multi-turn Conversations (USENIX ATC'24)

arXiv 2403.19708v3 (30 Jun 2024) · Gao, He, Sharma, Kang, Jevdjic, Deng, Yang, Yu, **Pengfei Zuo** — NUS + SJTU +
**Huawei Cloud** · `reference_papers/top10/cachedattention-2403.19708.pdf` (16 pp) · **[read: full text 2026-09-02]**
· found by the backward-citation pass: **cited by 8 of our 10 closest works** (Cake, HBF, MTDS, IMPRESS, LMCache,
Cache-Craft, KVDrive, CacheTune); IMPRESS's "AS-like" baseline is this system reimplemented.

> ### The ancestor of the whole "prefetch the queue's KV from disk" line, with a real 10 TB SSD tier — and the
> paper that first says, in numbers, why the disk must never be on the critical path. It never decides; it predicts.

## What the paper is (verified against the text)

| axis | answer |
|---|---|
| substrate | own engine: PyTorch + HuggingFace Transformers, continuous batching (ORCA-style), dedicated CUDA streams; **not vLLM/LMCache** |
| tiers | **HBM → host DRAM (128 GB) → SSD (10 TB)**, 4× A100 80 GB, PCIe Gen 4. *"the disks have an access bandwidth of less than 5 GB/s"* (§2.4) |
| workload | ShareGPT, 9K sessions, avg 5.75 turns (~52K turns), Poisson λ = 1.0 sessions/s; warm-up on the first 10K turns; 73 % of conversations multi-turn, 30 % > 4K tokens |
| models | LLaMA-13B (2 GPUs), LLaMA-65B, LLaMA-2-70B, Falcon-40B (4 GPUs), Mistral-7B; FP16; batch 24 |
| mechanisms | (1) **layer-wise pre-loading** DRAM→HBM with a read buffer; (2) **asynchronous saving**; (3) **scheduler-aware fetching** disk→DRAM from the job queue's look-ahead window, `L_pw = C_mem / S_kv`; (4) **scheduler-aware eviction** with a look-ahead window `(C_mem + C_disk) / S_kv` — items in the window are exempt, the tail is evicted first (a Belady over the *known* queue); (5) **decoupled positional encoding** so truncated KV stays valid (RPE models) |
| decision | **none.** Recompute ("RE") is the *baseline*, never a runtime option. A hit is always loaded |
| result | TTFT **−85 / −61 / −87 / −86 %** (13B / 65B / 70B / Falcon-40B) vs RE; prefill throughput **6.8× / 2.6× / 7.8× / 7.2×**; GPU time 4.0× / 1.9× / 3.3× / 3.4×; cost −70 / −43 / −66 / −68 % (storage is 9–16 % of cost); hit rates 86 / 71 / 89 / 90 % |
| bound | **none** — the look-ahead eviction is Belady over a known queue, used as a policy, not as a ceiling |
| code | not stated; IMPRESS reports it *"is not open-source"* and reimplemented it |

## The three sentences that matter to us

**1. They state the compute/load balance, on DRAM and by implication on disk.** §2.4: on 4× A100,
*"prefilling 2K tokens of a prompt consumes about 360 ms. In contrast, loading the KV cache of the 2K tokens
(5 GB) from host memory to GPUs consumes about 192 ms"* at ~26 GB/s PCIe 4. From a *"less than 5 GB/s"* disk
the same 5 GB is > 1 s, i.e. **a disk hit loses to recompute by ~3×** in their own numbers — and the paper draws
the placement conclusion, not the decision one: *"It is essential to ensure that the KV cache to be accessed in
the immediate future is always placed in the host memory instead of disks."*

**2. The disk is never on the critical path in their evaluation.** §4.3.3: with scheduler-aware fetching, CA
reaches an 86 % hit rate *"with over 99.6% of the hits occurring in DRAM due to its scheduler-aware policy"*;
LRU/FIFO manage 0.5–0.6 % DRAM hits. **This is the strongest published form of the "prefetch the queue and the
SSD disappears" objection** — older and with a real SSD, where Cache-Craft's was a ratio and Cake's a simulation.
Its premise is that the job queue is a reliable oracle of the near future and that the queue wait is long enough
to move a session's KV (GBs) from disk at < 5 GB/s. That premise is the thing our load-dependence measurements
test: under tier saturation the fetch itself lengthens the queue it hides in.

**3. The overlap condition is stated as a formula, never as a choice.** §3.2.1: imperfect overlap when
`T_load · L_hist > T_pref · L_new`, fixed by a read buffer of `S_buf = B (T_load L_hist − T_pref L_new)`. Same
shape as Cache-Craft's `L_p` and Cake's split — a *sizing* of how much to hide, with no branch for "hide nothing,
recompute".

## Where it sits in the ten

Closer to our axis than KVDrive (decode-side, throughput metric): prefill-side prefix reuse across sessions, a
real 10 TB SSD, TTFT as the metric, and **queue-driven prefetch timing — the exact axis of C7**. PCR (queue-depth
trigger), LMCache §5.2 (prefetch queued queries' KV) and this paper are one family: prefetch *on arrival into the
queue*. PBKV gates on idle capacity. We measured which side is right under tier saturation. **Cite this as the
origin of the family, not PCR.**

Separation, stated precisely: AttentionStore predicts *which* KV the near future needs and moves it early; it
never asks *whether* moving it is worth more than recomputing it, and it never measures what the move costs the
requests already running. Its 99.6 %-in-DRAM number is the outcome of an unsaturated tier under a known queue.

## Smaller facts worth holding
- Session arrival 0.5 → 2.0/s: hit rate 82 → 77 %, TTFT 0.122 → 0.154 s, prefill throughput 858K → 681K tok/s
  (§4.3.8) — mild load-dependence, all within the DRAM-hit regime.
- Storage sizing rule: required capacity vs `CCpUT = DSpUT × CCpS` (distinct sessions per unit time × per-session
  capacity); 25 % of it already gives a 98 % hit rate with a 1 h TTL (§4.3.6) — a citable working-set argument.
- HBM-only caching hits ~0 %; HBM+DRAM 1.7–19 %; +SSD 71–90 % (§4.3.7): the SSD tier is where the hit rate comes from.
- Read buffer ablation (LLaMA-13B, 1K hist / 100 new): pre-loading −35 % prefill time with no buffer, −61 % with a
  15-layer buffer (§4.3.2). Async saving −13–15 %.
- Context-overflow truncation invalidates 17.6–41.5 % of hits without decoupled PE (§4.3.4).
