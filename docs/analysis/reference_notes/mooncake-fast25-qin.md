# Mooncake (FAST'25) — "Mooncake: Trading More Storage for Less Computation — A KVCache-centric Architecture for Serving LLM Chatbot"

Ruoyu Qin, Zheming Li, Weiran He, Jialei Cui (Moonshot AI) · Feng Ren, Mingxing Zhang, Yongwei Wu, Weimin Zheng (Tsinghua) · Xinran Xu
(Moonshot AI) · 23rd USENIX FAST, February 2025, pp. 155-170 · `reference_papers/fast25-qin.pdf` (shared by Prof. Du, 2026-10-19:
"it might be relevant to our research") · **[read: full text 2026-10-19; every quotation below grepped in the extracted PDF
text]** · the peer-reviewed sibling of the preprint we read on 09-22 (`mooncake-2407.00079.md`, which flagged this paper as unread).

> ### VERDICT UP FRONT: **relevant, and already in our map — it is the closest structural precedent to our decision, and it
> stops exactly where we start.** Algorithm 1 prices a request per prefill instance as *transfer + queue + prefill* from
> **estimates fitted offline**, and the authors say the transfer term is the hard one because it depends on *"the current
> network status, especially whether the sending node is under congestion"* — then solve that by **replicating hot blocks**,
> not by measuring the state at the hit. The tier priced is **remote DRAM over RDMA** (87-190 GB/s); the word SSD appears
> **five times** (abstract, intro, two figure labels, §3) and **never in the evaluation**. Their Eq. 2 is a **static bandwidth
> criterion** for "reuse beats recompute" that moves with the model's hidden size — which is what T175 measured on a drive
> (slide 3 of the 10-26 deck). Prof. Du is right that it is relevant; nothing in it retires a claim we still make.

## (a) What it is

| axis | answer |
|---|---|
| system | Kimi's serving platform: disaggregated prefill / decoding instances; **Conductor** (the global scheduler); **Mooncake Store**, a distributed KVCache pool *"pooling CPU, DRAM, SSD and RDMA resources of the GPU cluster"* (§1) |
| the tier evaluated | inter-node **DRAM over RDMA**: the transfer engine *"achieves bandwidth of 87 GB/s and 190 GB/s under network configurations of 4×200 Gbps and 8×400 Gbps"* (§5.4.1). No storage device is measured anywhere |
| the model | *"a dummy LLaMA3-70B model"* (§5), replayed traces; 8×A800 nodes, four 200 Gbps RDMA NICs (§5.1) |
| the crossing, in closed form | Eq. 2: reuse pays for TTFT if B/G > 2ds / (gqa·(apd + bd²)); *"a minimum required B of 6 GB/s"* for LLaMA3-70B on 8×A800 at prefix 8192, *"19 GB/s for an 8×H800 machine"* (§2) |
| what the crossing depends on | *"The criteria for bandwidth B relative to computation throughput G are more readily met with larger values of d, which is proportional to the model size."* (§2) — i.e. small models recompute, large ones load, at a given bandwidth |
| headline | *"Kimi to handle 115% and 107% more requests on the A800 and H800 clusters, respectively"* (§5); on the synthetic workload *"When the total communication bandwidth exceeds 100 Gbps, the average TTFT remains below 2 s, significantly less than the TTFT of the recomputation baseline."* (§5.4.2) |

## (b) The decision, quoted (§4.1, Algorithm 1)

Per request, per prefill instance: `Ttransfer ← EstimateKVCacheTransferTime(transfer_len)`, `Tqueue ← EstimatePrefillQueueTime(instance)`,
`Tprefill ← EstimatePrefillExecutionTime(len(R.prompt_tokens), prefix_len)`, take the instance with the smallest
`Ttransfer + Tqueue + Tprefill`; *"If the SLO is not achievable, Conductor directly returns the HTTP 429 Too Many Requests
response status code"*.

How each term is obtained:
- prefill: *"a polynomial regression model fitted with offline data"*; *"the error bound of this prediction is small as long as
  enough offline data is available"*;
- queue: *"The queuing time for a request is calculated by aggregating the prefill times of all queued requests"*;
- transfer: *"More difficulty lies in predicting the transfer time because it is determined not only by the size of the
  transferred data but also by the current network status, especially whether the sending node is under congestion. This also
  necessitates the replication of hot KVCache blocks"* (§4.1 → §4.2).

The compute-instead branch is a **fixed ratio**: *"we prefer to compute the input tokens if the best remote prefix match length
is no larger than the current local reusable prefix"* *"multiplied by a threshold"* (the page break falls between), footnote: *"This threshold is currently
adjusted manually but can be adaptively"* tuned (§4.2). Overhead: *"The Schedule, Transfer, and Load Cache components can
proceed asynchronously with model inference and therefore do not affect MOONCAKE's throughput."* (§5.4.3) — asserted for
throughput, not measured per decision.

Congestion is acknowledged as the failure mode of the estimate: *"network congestion, as demonstrated by the substantial
divergence between actual and theoretical transfer times illustrated in Figure 13b. Consequently, we recommend a minimum
network bandwidth of 100 Gbps"* (§5.4.2). Their answer to a source whose state varies is **provision above the crossing**.

## (c) Against our claims (the 10-26 deck)

| ours | Mooncake FAST'25 | what remains ours |
|---|---|---|
| the five terms, every one measured in-run (slide 2) | three estimated terms (transfer, queue, prefill), fitted offline; no term for the CPU-side copy or the GPU hit | the terms **measured at the hit**, the tier a **drive**, not DRAM over RDMA |
| the decision reads the drive's state at the hit (slide 4) | the transfer estimate is admitted to depend on *"the current network status"*; handled by replicating hot blocks | **no state read at the hit**; theirs is a size-and-fitted-rate estimate |
| a shared drive flips the decision (slide 5) | the congestion case is shown (Fig. 13b) and provisioned away (≥ 100 Gbps) | we **decide under** it instead of provisioning above it |
| the faster path flips with the KV bytes per token (slide 3, T175) | Eq. 2 predicts this (the crossing moves with d) for DRAM-over-RDMA, in closed form | the **measurement** of the crossing on three models on one drive; Eq. 2 is the citation to put beside it |
| the measured defer at admission (T170/T181) | the SLO check **rejects** (HTTP 429) on the estimate; no wait-for-the-preload branch | a third choice between load and recompute: wait, priced from the preload's realized rate |

**Wording to keep.** Never "first to compare a transfer time with a recompute time" (Mooncake, 2024/2025, did, with a queue term).
Say: Mooncake's Conductor prices load against compute from offline-fitted estimates and provisions bandwidth above the
crossing; ours prices them from the drive's state measured at the hit, on a tier below the crossing. Cite the FAST'25 paper,
not the preprint; the two differ in title and the FAST'25 one is the peer-reviewed record.

## (d) Register

`peer_reviewed: true` (FAST'25). Rule score as the preprint's (1.5 of 4): the compare structure (1), estimates not measurements (0),
DRAM not drive (0), nothing bounded (0), a manual threshold (0.5). Displaces nobody. Related: `mooncake-2407.00079.md` (the preprint,
read 09-22), `sglang-hicache.md` (the prior-art admission policies T181 runs beside), `RELATED_WORK.md` §0.

## (e) The code — `github.com/kvcache-ai/Mooncake` (Apache-2.0; tree read 2026-10-19, 3,314 files, pushed the same day)

The user, 10-19: "they provide the open source code too ... did you check it before?" On 09-22 the repo was consulted for two
things only — the open-source trace (§(d) of the preprint note: "a genuine asset ... worth a queue item", never queued) and the
LMCache `mooncakestore://` composition. The scheduler of Algorithm 1 was not there to read, and still is not:

| component | what is released | what it decides |
|---|---|---|
| `mooncake-conductor/` (new) | *"the kv-cache indexer used by cache-aware routers"* — it answers *"which registered instance has the best reusable KV cache locality, and on which cache tiers is that prefix available?"* (docs/design/conductor) | locality only; no `Ttransfer`, `Tqueue`, `Tprefill`, no SLO check, no TTFT estimate anywhere in its 91 files. **Algorithm 1 is not open source.** |
| `mooncake-store/` SSD offload (docs/deployment/ssd) | DRAM → local NVMe: `--offload_on_evict` (persist under memory pressure), `--promotion_on_hit` gated by a CountMinSketch second-touch count (`--promotion_admission_threshold 2`), disk watermarks 0.90 / 0.80 | capacity and frequency rules; **a found object is always loaded**; nothing reads the drive's load or compares a load with recompute |
| their SSD benchmark (docs/performance) | Qwen3-8B, one DGX (8 × A100-40GB), five datacenter NVMe in RAID0 (about 27 GB/s sequential), SGLang multi-turn: SSD offload cuts TTFT *"by **57%** relative to GPU only and by **34%**"* against host memory; *"a slight increase in TTFT is visible in round 8 with SSD offload (9.4s vs 7.4s in round 7), reflecting the additional latency of reading evicted entries from NVMe storage"* | the drive's cost is seen, never decided on; the array sits above Eq. 2's crossing by construction — our single consumer drive at 1-3 GB/s under load is below it (the hardware ask on the closing slide) |
| `docs/design/hicache-design.md` | SGLang HiCache's L3 prefetch with the three stop policies; *"We find that in real-world deployments, the `timeout` strategy tends to be more practical. On one hand, prefetch latency is inherently unpredictable"*; `timeout = prefetch_timeout_base + prefetch_timeout_per_ki_token * num_token_to_fetch / 1024` | the constant T181 runs beside; "unpredictable" is their reason for a constant, and the measured defer's reason to measure |
| `FAST25-release/traces/` | conversation 12,031 requests (avg input 12,035), tool-and-agent 23,608 (avg 8,596), synthetic 3,993 (avg 15,325); each line `timestamp, input_length, output_length, hash_ids` | replayable without a model: arrivals and prefix structure for our harness (Qwen2.5 / Llama-3; the conversation trace exceeds Llama-2's 8,192 window). A candidate for after the meeting, not queued. |

Nothing in the code changes §(c): the released pieces move bytes and index prefixes; the pricing stays in the paper.
