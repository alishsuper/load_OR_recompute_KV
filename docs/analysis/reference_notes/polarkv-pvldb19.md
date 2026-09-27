# PolarKV — "Tier Locally, Serve Globally: A KV Cache over Cloud Memory and Storage" (PVLDB 19(12): 4480–4493, Aug 2026)

Yingqiang Zhang, Xinjun Yang, Hao Chen (corresponding), Feifei Li, Shuwen Wang, Chuan Sun, Sai Wu, Ninglong Weng — Alibaba Cloud
Computing + Zhejiang University · DOI 10.14778/3827998.3828047 · CC BY-NC-ND · `reference_papers/top10/polarkv-pvldb19.pdf` (14 pp,
fetched by hand from vldb.org after the ACM DL 403) · code: none (a commercial service: "PolarKV is already commercially available as an
independent KV cache service on Alibaba Cloud").
**[read: full text 2026-09-27; every quotation below grepped in the `pdftotext` output (two hyphenated words appear joined there)]** ·
surfaced by the 09-27 forward-citation sweep (cites LMCache), fetched on the user's request.

> ### Verdict: **not admitted (1.5 of 4).** A cloud-native distributed KV pool — disaggregated DRAM over RDMA as the bandwidth tier,
> cloud block storage (ESSD, RAID-0 of PL0 volumes) as the capacity tier, co-located shard pairs so tiering stays inside one VM. It
> ALWAYS loads a hit; recompute is only the miss/failure path: "Correctness is preserved by falling back to local recomputation on
> cache misses or failures"; "KV cache entries are treated as performance optimizations rather than correctness-critical state".
> Nothing prices a load against a recompute, nothing reads load at the hit, and no decision cost is measured. Score: (1) 0, (2) 0.5
> (a real SSD-backed tier, but network-attached cloud block storage behind the memory node — the engine only ever RDMA-reads DRAM),
> (3) 1 (drop-in client library for vLLM and SGLang: "without any changes to vLLM or SGLang"), (4) 0.

## (a) What it is

| axis | answer |
|---|---|
| problem | cloud "bandwidth–capacity–cost coupling": block-storage bandwidth scales with provisioned capacity, VM network bandwidth with instance size; "memory is a bandwidth resource, while storage is a capacity resource" |
| what it decides | placement and eviction (two LRU lists, a background offload thread, a storage-utilization threshold); which inference node serves a request (a proxy routes to "the node with the highest cache affinity"). Never load-vs-recompute |
| the recompute path | miss or failure only: "the client library detects the failure and transparently reports a cache miss to the inference engine" |
| the storage read | staged, not direct: on a storage-resident hit the manager allocates memory on the paired slab node and the disk server "reads the data from storage back into memory and confirms completion", then the engine RDMA-reads it |
| tiers | GPU HBM → local DRAM (engine) → disaggregated DRAM (RDMA) → ESSD; "we construct a RAID-0 array from multiple cost-efficient, low-bandwidth Alibaba ESSDs (PL0)" |
| engines / hardware | vLLM and SGLang via a client library; 8× H20 96 GB per GPU instance; DeepSeek-R1, Qwen3-235B-A22B, GLM-4.7 |
| the two numbers we can use | "loading a 20K-token KV cache from PolarKV takes only ∼0.5 seconds, compared with ∼3 seconds for recomputation" (a 6× gap on H20 at 12 GB/s); "TTFT decreases sharply as bandwidth increases from 3 GB/s to 12 GB/s" then "Beyond 12 GB/s, further bandwidth increases yield only marginal improvements" — an empirical TTFT-vs-tier-bandwidth curve with a knee |
| the thesis it shares with us | "bandwidth, rather than raw storage capacity, is the primary determinant of KV cache efficiency" — but it answers by PROVISIONING bandwidth (RAID-0, VM choice), never by deciding per hit |
| production trace | a coding-agent service: prompt length "ranges from 192 to 160K tokens", average input 71K, output 423; hit rate "approximately 30%" node-local → "about 85%" shared; "one of the first public characterizations of KV cache behavior in a production coding-agent deployment" |

## (b) Why it matters to us (and where it does not)

* **A shipped, commercial tiered KV cache with no fetch decision** — the strongest possible form of the "no adaptive rule ships" sentence:
  even a database group's production service loads every hit and recomputes only on miss or failure.
* **Its bandwidth knee is our SSD term from the other side.** They sweep provisioned bandwidth and read TTFT (sharp below 12 GB/s, flat
  above); we hold the drive fixed and read TTFT against the load on it. Cite the curve when the professors ask whether the SSD term is
  real at datacentre bandwidths: it is, and it has a knee.
* **The production trace (192–160K tokens, mean 71K)** is a public anchor for T97's production-derived generator.
* Not ours to compare against: cloud block storage behind RDMA is not a local drive; the 0.5 s vs 3 s gap is H20 + 200 Gbps, not a
  consumer box. Never write that PolarKV "declines" or "prices" anything.
