# Dual-Blade: Dual-Path NVMe-Direct KV-Cache Offloading for Edge LLM Inference (arXiv 2604.26557, Apr 2026)

Jeong, Byun, Kim, Yu, Lee, Yang, Park — Sogang U., Florida State, **Samsung Electronics** ·
`reference_papers/dual-blade-2604.26557.pdf` (11 pp) · **[read: full text 2026-09-02; quotes grepped]** · FlexLLMGen (commit
004ffef), single RTX 5060 Ti (16 GB), 16 GB host, OPT-6.7B, batch 32, 512 in / 32 out; two SSDs (Samsung PM9D3a Gen5, 990 PRO Gen4)

> ### A mechanism paper for the decode-side, single-request FlexGen workload: route KV tensors either through the page cache or
> through a kernel-bypass NVMe path by a memory budget. No cross-request reuse, no policy over *what* to keep, no serving engine.
> It is the sharpest published witness of the page-cache cliff, and the cleanest statement of "software, not the device, is the
> bottleneck" on a fast SSD — the opposite regime from ours.

| axis | answer |
|---|---|
| problem | FlexLLMGen's mmap-based KV offload under a host-memory limit of 2–11 GB against an 8.6–9.1 GB KV footprint |
| finding 1: the cliff | decode page-cache hit ratio *"collapses from 42 % to < 1 %"* once the limit drops below the working set, *"despite several GB of page-cache being available"*; root cause = LRU against a cyclic re-read larger than the cache. Claimed as *"the first experimental identification of page-cache thrashing as a major bottleneck in KV offloading for LLM inference"* |
| finding 2: the stack | 128 MB requests are chunked at the block layer, each chunk pays the full VFS→FS→blk-mq→driver cost: NVMe busy only 45–55 %; the 256 KB decode write goes 4.91 → 0.06 ms with the same 100 % device busy — *"dominated by software overheads in the conventional I/O path rather than device processing"* |
| finding 3: locality | blk-mq fans one logical sequential read across many submission queues → interleaved LBA stream at the controller |
| mechanism | (i) **dual-path residency**: layers that fit the estimated page-cache budget → mmap path; the rest → **NVMe-direct via io_uring_cmd passthrough** onto one contiguous LBA extent; (ii) sequential-LBA placement, TRIM on teardown; (iii) adaptive pipeline parallelism: profile two decode iterations (overlap-intra vs overlap-cross) and fix the winner |
| results | prefill −33.1 %, decode −8.2 to −42.4 % (SSD A); decode −11.7 to −57.8 % (SSD B); decode-read throughput 2.2× / 1.88×; *"a single copy-thread alone is sufficient to saturate the SSD's peak sequential read bandwidth"* |
| decision | none over content — the split is by layer index up to a byte budget ("the design is pluggable" for a ranker) |
| relation to LMCache | "orthogonal to FlexLLMGen"; *"can be applied to KV offloading backends (e.g., LMCache)"* — a mechanism lane on LMCache that nobody has shipped; not our lane |

## What it means for us
- **Risk 9 / T34a (page cache in LMCache's buffered disk path)**: third independent witness after IMNS and InKubeator, and the
  only one that shows the failure is a **cliff, not a slope** — hit ratio 42 % → < 1 % while gigabytes of page cache sit idle.
  T34a's device-read sampling is the right instrument: a cliff shows up as reads jumping from ~0 to the full footprint.
- **C1 / C9 (which bottleneck)**: on a Gen5 SSD with a single stream, the kernel path leaves the device 45–55 % busy and the
  fix is mechanism (kernel bypass). On our substrate the device runs saturated and hot, and the lever is *which bytes to move*.
  State the regime explicitly: mechanism papers win where the stack is the bottleneck, decision papers where the device is —
  and the reviewer's "why not just bypass the kernel?" has the answer "because the Crucial is already at its ceiling".
- **Read/write sign, again**: decode-side FlexGen is read-dominated (decode re-reads the whole KV every token) — same workload
  family as CHEOPS'25, opposite of our write-heavy prefix traffic.
- **A tiny adaptive rule of their own**: pipeline strategy chosen by profiling two iterations and fixing the winner — measured
  signal, no model. Same family as our gate, at a different layer; one clause at most.

**Verdict for the ten:** not admitted (single-request decode offload, no reuse, no content decision, no serving engine).
Recorded in `_considered`. Co-cite on risk 9 (the cliff) and C1/C9 (the regime contrast).
