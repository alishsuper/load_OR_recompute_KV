# An I/O Characterizing Study of Offloading LLM Models and KV Caches to NVMe SSD (CHEOPS '25)

Ren, Doekemeijer, De Matteis (VU Amsterdam), Pinto, Stoica, Trivedi (IBM Research Europe) · CHEOPS '25 @ EuroSys, Rotterdam,
DOI 10.1145/3719330.3721230, CC-BY · `reference_papers/cheops25-io-offload-nvme-2025.pdf` (11 pp; the user's copy is the
spaced filename beside it) · **[read: full text 2026-09-02]** · cited by 4 of our ten (LMCache, MTDS, KVDrive, CacheTune)
· **code + traces public**: github.com/stonet-research/cheops25-IO-characterization-of-LLM-model-kv-cache-offloading-nvme

> ### The first block-layer characterization of SSD offloading — on an EMULATED device, for a decode-side workload with no
> serving engine and no reuse. Co-cite for C1's lineage; it cannot be a competitor and it says so.

| axis | answer |
|---|---|
| what | bpftrace `block_rq_issue` traces of **DeepSpeed** (model offload) and **FlexGen** (model + KV offload) on GCP g2-standard-32, one **L4** (24 GB), 128 GiB RAM |
| device | **NVMeVirt, an SSD emulated in DRAM** (96 GiB; 5.3 GiB/s single-thread, 16.9 GiB/s four threads) — chosen *"to ensure that the speed of the NVMe SSD is not the bottleneck"*. No real flash, no thermal, no wear |
| workload | OPT-13B/30B dummy models for model offload; **OPT-6.7B, 256 in / 256 out, batch 64** for KV offload; single request stream, no arrivals, no cross-request reuse |
| findings | (i) libaio beats POSIX up to **5.5×** yet stays 22.6 % below fio; (ii) 128 KiB requests dominate; (iii) model offload does not saturate the device (4.9 / 2.6 GiB/s); (iv) KV offload: **reads 2.0 GiB/s vs writes 11.0 MiB/s (186×)**, sectors read up to ~256 times each — the decode loop re-reads one request's KV per token |
| decision / policy | **none** — *"we take the simplest offloading strategy, which is to offload the whole model and KV cache"* |
| bound | none |

## What it gives us
- **A citable read/write-ratio contrast that is workload-determined.** FlexGen's decode-side offload is **186:1 reads**; HBF's
  production traces are **1.1–4.9:1 writes**; ours is **6:1 writes** (T21). Same block layer, opposite sign — because cross-request
  prefix KV is written once per new context and read only on a hit, while decode offload re-reads one context per token. State
  this when a reviewer cites their ratio.
- **Method precedent for C1/C9**: block-layer tracing with bpftrace, and the finding that a library (DeepNVMe) cannot reach the
  device's fio bandwidth — the "microbenchmark ≠ delivered" gap we catalogue as a trap.
- **Their own limits, in their words**: single machine, single GPU, emulated device; *"we are planning to explore the impact of
  more powerful GPUs … multi-GPU and multi-SSD … PCIe complex, lane sharing, and oversubscription"* — the contention regime is
  named as future work. They note AttentionStore's *"code is not publicly available"* and that LMCache *"externalize[s] the KV
  cache … for distributed or GPU-parallel setups"* (excluded for that reason).

**Verdict for the ten:** not admitted (no serving engine, no reuse, no policy, emulated device). Recorded in `_considered`.
