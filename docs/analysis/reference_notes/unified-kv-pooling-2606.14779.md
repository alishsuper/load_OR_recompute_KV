# Unified KV Pooling to Accelerate Long-Context LLM Serving (arXiv 2606.14779, Jun 2026)

Kang, Shin, Jeong, Park, Kim, Gu, Kang, Yang, Yoo — Korea University + **KT Corporation** · `reference_papers/unified-kv-pooling-2606.14779.pdf`
(7 pp) · **[read: full text 2026-09-02; quotes grepped]** · **vLLM v0.13.0 + LMCache v0.3.10** on one H100, two DDR4 modules
(21.3 GB/s), two 2 TB Gen5 NVMe (63 GB/s combined); 20 GB host + 200 GB SSD for offload; Long Doc QA 1K–128K, 100 output tokens

> ### The mechanism paper aimed straight at LMCache's SSD retrieval path: two findings (serialised through one device; 84 % of
> SSD retrieval time in the kernel filesystem) and two fixes (bandwidth-proportional striping across DRAM modules and SSDs;
> SPDK passthrough). Single-request evaluation, no decision. It moves the price of a fetch, which is the input to our decision.

| axis | answer |
|---|---|
| finding 1 | with layerwise pipelining + async loading on, TTFT at 128K is 30.7 s and blocked I/O 13.8 s; one SSD saturated, the other idle; *"the number of requests waiting in the SSD hardware queue grows by ∼132×"*; *"the current version of LMCache uses a single set of host-memory module and SSD"* |
| finding 2 | SSD retrieval *"takes ∼11× longer than reading them from host-memory"*; bpftrace: *"84 % of the total KV retrieval time is spent in filesystem processing"* — the engine already knows the object and its location, the filesystem's generality is pure overhead |
| mechanism | a global lookup table (key → device, type, pointer/LBA); a pool organiser that assigns traffic in proportion to measured device bandwidth; a per-device worker thread; **KV-passthrough over SPDK** (contiguous LBA range per offload set, async NVMe commands, one polling core) |
| results | TTFT at 128K: LLaMA-3.1-8B 5.6 s (2.1× lower than LMCache+LP+AsyncKV, 2.9× lower than plain LMCache); GPT-OSS-20B 5.2 s (up to 4.1×); Qwen3-30B-A3B 9.8 s (3.1–3.7×). Blocked I/O 7.8–23.2× lower. Ablation: striping alone or passthrough alone each lose 1.8–2.3× against both. Orchestrator overhead < 84 ms (0.8 % of TTFT) |
| workload | **one request at a time** — *"we … evaluate unified KV pooling on a per-request basis to clearly attribute overheads to KV retrieval"*; multi-tenant is future work (*"multi-tenant settings where multi-turn requests arrive concurrently"*). No cross-request contention, no admission, no fetch-vs-recompute |
| decision | none |

## What it means for us
- **C2's price tags are path-specific.** Our ceilings price a fetch on LMCache's file-backed, buffered path. This paper shows
  that path spends 84 % of its time above the device; a kernel-bypass backend would cut the fetch cost several-fold and move the
  fetch-vs-recompute boundary toward fetching. Say so in the paper: "priced on the shipped LMCache disk path; a passthrough
  backend (Unified KV Pooling, Dual-Blade) lowers the fetch price and shrinks the recompute region — the method re-prices,
  the sign need not survive."
- **C9 / C1 (delivered vs microbenchmark)**: 13.8 s blocked for a 128K prefix on a 31.5 GB/s device is the delivered-vs-device
  gap again, measured on the same stack we use. Second LMCache-path witness after Bounded-State Restoration (unread).
- **LMCache focus**: this is a mechanism lane on LMCache that nobody has shipped (0.3.10 measured; our 0.5.4's disk backend is
  still one file per chunk through the kernel FS — checked when we diffed 0.5.3→0.5.4). It is orthogonal to our adaptive-
  loading gap and could be stacked under it; together with Dual-Blade it forms the "kernel-path" cluster in RELATED_WORK §2.
- **Single-request caveat**: their 4.1× is for one request's retrieval with the rest of the machine idle. Our whole subject is
  what happens when many requests contend for the tier; nothing here speaks to that.

**Verdict for the ten:** not admitted (mechanism only, single-request, no decision). Recorded in `_considered`. Required
co-citation for C2's price caveat and for the kernel-path cluster.
