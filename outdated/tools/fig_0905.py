#!/usr/bin/env python3
"""Figures for the 2026-09-05 related-work deck: the ten closest works, two to three figures each.

    fig_0905.py [meeting_dir]  -> <meeting_dir>/svg/*.svg

One figure set per work, in the rank order of `data/related_top10.json`, numbered <rank><letter>:
01a/01b/01c for py-kvcache (rank 1 since the 2026-09-20 sweep; PBKV left the ten that day), 02a/... for Cake, 03a/... for
SGLang HiCache (rank 3 since 2026-09-22; 'HBF Sucks?' left the ten that day), and so on. Each set answers three questions an
advisor asks about a related work — what is its idea (a), what did it build and show (b), and
where does our work differ or pick up (c) — in pictures that need no prior reading of the paper.

Rules inherited from the 09-03 deck (`tools/fig_0903.py`):
  * every quotation printed in curly quotes is registered in QUOTES and grepped in the pdftotext
    output of the paper it cites (memory: quotes-verified-at-source);
  * every number printed from a paper's tables is registered in FACTS as the table cell it comes
    from, and the test greps that cell in the PDF text too;
  * no measurement of ours on any figure — this is a related-work deck, our results live in the
    result files and the report; a test refuses a ±, a t-value or a result file;
  * plain SVG 1280x720, no <tspan>, no marker-end, no stroke-dasharray, no opacity; every string in
    a box goes through fit(), which refuses a line that does not fit its column.

Built paper by paper: the user checks each set before the next is drawn.
"""
import math
import os
import sys
import textwrap

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fig_1on1 import W, H, INK, MUTED, GRID, RED, BLUE, GREEN, Svg, _blend            # noqa: E402
from fig_0831 import (rrect, poly, polyline, arrow_down, arrow_right, head, rule, write,  # noqa: E402
                      AMBER, PURPLE, SLATE)
from fig_0903 import (fit, para, wrap, flow, label, card, box, arrow_v, arrow_h, badge,   # noqa: E402
                      footer, centered, _adv)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(REPO, "slides", "paper_survey")
PDFS = os.path.join(REPO, "reference_papers", "top10")

# The two resources every work on this deck is about, in the colours the 08-31 and 09-03 decks
# gave them: the GPU (compute) is blue, the storage tier (load) is red, the decision is amber.
GPU_C, IO_C, OURS_C = BLUE, RED, AMBER

# ------------------------------------------------------------------ the works, in rank order
# rank and pdf must agree with data/related_top10.json (a test checks); col is the work's colour
# on its title cards.
PAPERS = {
    "pykv": dict(rank=1, short="py-kvcache", title="External KV caching for vLLM with NVMe SSDs",
                 cite="Kanichai, De Matteis, Trivedi · VU Amsterdam + IBM Zurich · arXiv 2609.11744, Sep 2026",
                 pdf="py-kvcache-2609.11744.pdf", col=GPU_C),
    "cake": dict(rank=2, short="Cake", title="Compute or Load KV Cache? Why Not Both?",
                 cite="Jin, Liu, Zhang, Mao · University of Michigan · ICML 2025 · arXiv 2410.03065",
                 pdf="cake-2410.03065.pdf", col=BLUE),
    # a shipped system, not a paper: `pdf` names the pinned source on the shelf (reference_papers/top10/<dir>), and every
    # quotation and number is grepped in those files exactly as a paper's are in its PDF text
    "hicache": dict(rank=3, short="SGLang HiCache", title="Hierarchical KV cache with GPU-gated storage prefetch",
                    cite="sgl-project/sglang · shipped code, no paper · read at c79510cc, 09-2026",
                    pdf="sglang-hicache-c79510cc", ref="c79510cc", col=SLATE),
    "cacheflow": dict(rank=4, short="CacheFlow", title="3D-Parallel KV Cache Restoration",
                      cite="Nian, Fang, Feng, Wu, Lai · UIUC + NUS · arXiv 2604.25080, preprint, April 2026",
                      pdf="cacheflow-2604.25080.pdf", col=PURPLE),
    "mtds": dict(rank=5, short="MTDS", title="Multi-tier dynamic storage of KV cache",
                 cite="Wang, Hu, Cao, Zhu, Lin · China Telecom · Complex & Intelligent Systems, January 2026",
                 pdf="mtds-s40747-025-02200-4.pdf", col=GREEN),
    "impress": dict(rank=6, short="IMPRESS", title="Importance-informed multi-tier prefix KV storage",
                    cite="Chen, He, et al. · Zhejiang University + Huawei Cloud · USENIX FAST 2025",
                    pdf="impress-fast25.pdf", col=RED),
    "lmcache": dict(rank=7, short="LMCache", title="Efficient KV cache layer for enterprise-scale inference",
                    cite="Liu, Yao, Cheng, Jiang et al. · Tensormesh + UChicago · arXiv 2510.09665, Oct 2025",
                    pdf="lmcache-2510.09665.pdf", col=OURS_C),
    "cachecraft": dict(rank=8, short="Cache-Craft", title="Managing chunk-caches for efficient RAG",
                       cite="Agarwal, Sundaresan, Mitra et al. · Adobe Research + IIT · SIGMOD 2025 · arXiv 2502.15734",
                       pdf="cache-craft-2502.15734.pdf", col=PURPLE),
    "imns": dict(rank=9, short="IMNS'26", title="KV-cache SSD offloading in LMCache, characterized",
                 cite="He, Shi, Dai, Chen, Fu, Tsu, Feng, Fu · North Texas + Initio · IEEE IMNS 2026",
                 pdf="kvcache-ssd-offload-lmcache-imns26.pdf", col=GPU_C),
    "cachedattention": dict(rank=10, short="CachedAttention", title="Cost-efficient serving for multi-turn conversations",
                            cite="Gao, He, Jevdjic, Zuo et al. · NUS + SJTU + Huawei Cloud · USENIX ATC 2024",
                            pdf="cachedattention-2403.19708.pdf", col=PURPLE),
}
N_PAPERS = 10

# ------------------------------------------------------------------ the quotations, verified
# paper -> quotations; each is a tuple of fragments, each of which must appear verbatim
# (whitespace-normalised) in the pdftotext output of that paper.
QUOTES = {
    "py-kvcache-2609.11744.pdf": [
        ("If loading is predicted to cost more than recomputation, the manager declines the load and lets vLLM "
         "recompute the prefix",),                                                                          # 0
        ("is run once per node and model as an offline calibration",),                                       # 1
        ("Nothing is measured or fitted while serving",),                                                    # 2
        # one sentence; pdftotext drops Figure 6's text into the middle of it, so it is registered as its two halves
        ("Below roughly 8k tokens the prefill is short enough that no storage device we measured can load the "
         "prompt faster than the GPU", "rebuilds it, and on a mid-range drive that threshold moves out to 32k"),   # 3
        ("GPU prefix caching and the break-even gate are disabled so that every matched prefix exercises the disk "
         "path",),                                                                                          # 4
        ("The gate therefore protects against a loss rather than producing a gain",),                        # 5
        ("External KV caching should therefore be treated as a setup specific admission decision",),          # 6
        ("A static threshold based only on prefix length and device bandwidth cannot distinguish a demand read "
         "from a preload that may be hidden by queueing",),                                                 # 7
        ("for short prefixes or fast GPUs, recomputation can be faster than loading from an external cache",),   # 8
        ("which starts disk reads while requests are still waiting, overlapping with compute",),              # 9
        ("allocated exclusively",),                                                                          # 10
        ("our workload primarily stresses the read performance",),                                           # 11
        ("pair them with a fixed policy that treats every prefix hit as a win",),                             # 12
        ("What is missing is a policy that decides when a lookup pays for itself",),                          # 13
        ("A dynamic serving engine could continuously estimate prefill time, tier bandwidth, queue delay, and "
         "promotion success, then update store, load, and defer decisions as the workload changes",),        # 14
    ],
    "cake-2410.03065.pdf": [
        ("Cake employs a bidirectional scheduling strategy that dynamically balances KV cache computation "
         "and loading",),
        ("This bidirectional strategy continues until the two processes meet in the middle",),
        ("Compute cost increases for later tokens, while I/O cost remains constant regardless of token "
         "position",),
        ("the merging point of the two processes shifts accordingly, always ensuring minimal latency",),
        ("adding approximately 1,000 lines of code",),
        ("We simulate the chunk I/O loading process by calculating the appropriate delay time based on the "
         "chunk size and network bandwidth",),
        ("we precompute and store all requests’ KV cache in advance",),
        ("comparing Cake’s speedup relative to an extremely weak baseline would be misleading",),
        ("Cake achieves on average 2.6× reduction in Time to First Token (TTFT) compared to compute-only "
         "and I/O-only methods",),
        ("there is a single scenario where Cake underperforms compared to compute-only methods. This occurs "
         "when the sequence is short",),
        ("it still assigns a portion of the workload to the I/O-only method, introducing overhead",),
        ("If one resource significantly outperforms the other, Cake could adaptively fall back to a "
         "single-resource mode, utilizing only the more efficient resource to minimize overhead",),
        ("We also identified four data points where Cake did not outperform the baseline",),
        ("This can be mitigated by incorporating a fallback mechanism that dynamically adjusts resource "
         "allocation when one resource significantly outperforms the other",),
    ],
    "sglang-hicache-c79510cc": [
        ("the L1 and L2 KV caches are private to each inference instance, whereas the L3 KV cache is shared among all "
         "inference instances within the cluster",),                                                      # 0  design doc
        ("If the length of hit cache in L3 exceeds a threshold (default: 256 tokens, configurable), a prefetch "
         "operation is triggered",),                                                                        # 1  design doc
        ("Terminates immediately when GPU can execute prefill computation, with no waiting time, suitable for "
         "scenarios extremely sensitive to latency",),                                                      # 2  best_effort
        ("Must wait for all prefetch operations to complete, suitable for scenarios requiring high cache hit rates",),  # 3
        ("Terminates after specified time or when complete, balancing latency and cache hit rate needs",),  # 4  timeout
        ("After prefetching stops, the data already fetched is used together with the local data for the prefill "
         "computation",),                                                                                   # 5
        ("A simple file-based storage backend for demonstration purposes",),                                # 6
        ("HiRadixTree does not store or continuously synchronize metadata for L3 KV cache",),               # 7
        ("todo: more sophisticated rate limiting based on storage backend performance",),                   # 8
        ("todo: threshold policy for prefetching",),                                                        # 9
        ("TODO: support more timeout check functions",),                                                    # 10
        # one docstring split across two string literals in the source, so registered as its two halves
        ("Histogram of per-op L3 prefetch wire bandwidth in", "GB/s: transferred bytes"),                   # 11
        ("terminate in-flight prefetching if a request becomes due for scheduling to minimize TTFT",),      # 12 blog
        ("skip staging requests that are ongoing prefetch",),                                               # 13 scheduler.py
        ("Rate limit the prefetching operations to avoid overwhelming the storage backend",),               # 14
        ("cancel prefetch if too much memory is occupied",),                                                # 15
    ],
    "cacheflow-2604.25080.pdf": [
        ("treat restoration as a per-request tradeoff between recomputation and I/O transfer",),          # 0
        ("rendering per-request optimization insufficient for maximizing overall efficiency",),           # 1
        ("The two processes proceed concurrently and meet at an intermediate chunk, at which point "
         "restoration completes without redundant work",),                                                # 2
        ("pipelining recomputation of lower layers with transfer of higher-layer KV cache",),             # 3
        ("each GPU can independently reconstruct the KV cache for its local shard",),                     # 4
        ("prioritizes requests with the largest remaining recomputation cost",),                          # 5
        ("the harmonic mean of computation and I/O costs",),                                              # 6
        ("is largely content-agnostic, depending primarily on hardware characteristics",),               # 7
        ("80 Gbps, 40 Gbps, and 10 Gbps",),                                                               # 8
        ("By default, we use 10 Gbps",),                                                                  # 9
        ("LMCache saturates I/O bandwidth but achieves only 10% GPU utilization, as KV transfers throttle "
         "execution. Conversely, vLLM is compute-bound with 91% GPU utilization but idle I/O. In contrast, "
         "CacheFlow achieves 88% GPU and 78% I/O utilization",),                                          # 10
        ("critically ignore resource contention under batched serving",),                                 # 11
    ],
    "mtds-s40747-025-02200-4.pdf": [
        ("the transfer time for the match exceeds the recomputation time",),                              # 0
        ("no KV cache will be loaded, and the entire KV cache is recomputed on the GPU",),                # 1
        ("In this case, reusing the KV cache does not save time and may even increase TTFT",),           # 2
        ("loading time exhibits a non-linear slow-then-fast growth trend, while the KV cache recomputation "
         "time grows linearly",),                                                                         # 3
        ("overlooks GPU computation initialization overhead and PCIe transfer setup time",),             # 4
        ("fully matches an existing KV cache in the DRAM database",),                                     # 5
        ("the PCIe transfer bandwidth",),                                                                 # 6
        ("KV cache entries with low utilization need to be evicted to SSD",),                             # 7
        ("This improvement primarily stems from MTDS providing additional storage space with higher "
         "utilization for historical KV caches",),                                                        # 8
        ("they are limited to fixed strategies, namely either fully reusing all KV caches or fully "
         "recomputing them",),                                                                            # 9
        ("this functionality cannot be deactivated once enabled during inference",),                      # 10
        ("When α becomes very high, the module again adapts by selecting recomputation",),               # 11
        ("when input sequences become excessively long, MTDS requires a relatively long time to complete "
         "policy selection",),                                                                            # 12
    ],
    "impress-fast25.pdf": [
        ("reusing them does not always reduce TTFT",),                                                    # 0
        ("loading from SSD leads to longer TTFT",),                                                       # 1
        ("accounts for 51%-98% of the total TTFT",),                                                      # 2
        ("sometimes exceeding ReComp’s TTFT",),                                                           # 3
        ("there is significant similarity in important token index sets across attention heads",),       # 4
        ("only loading important prefix KVs",),                                                           # 5
        ("The KVs of unimportant tokens in R are not reused and do not participate in further inference",),  # 6
        ("We chose to implement IMPRESS on top of FlexGen",),                                             # 7
        ("We pre-warm both CPU and GPU caches for all systems, except ReComp",),                          # 8
        ("we disable its scheduler-aware optimizations to make it more suitable for general scenarios",),  # 9
        ("may fail under heavy request loads or in preemptive scheduling scenarios, due to the bottleneck "
         "of disk I/O",),                                                                                 # 10
        ("one 2TB Intel SSD whose measured read throughput is around 5GB/s",),                            # 11
        ("reuse frequency following a normal distribution",),                                             # 12
        ("load entire prefix KVs, causing high I/O latency when KVs are on disk",),                       # 13
        ("the p99 latencies for ReComp, AS-like, AS+H2O+LRU, AS+H2O+LFU, and IMPRESS are 3.9s, 9.3s, 6.6s, "
         "5.9s, and 2.95s, respectively",),                                                               # 14
        ("shortening TTFT also reduces decoding latency for other requests, as modern systems use "
         "continuous batching",),                                                                         # 15
        ("Since it is not open-source, we reimplement it to the best of our ability based on the paper",),  # 16 (of AS)
    ],
    "lmcache-2510.09665.pdf": [                      # verified on the 09-03 deck too (tools/fig_0903.py)
        ("the first and so far the most efficient open-source KV caching solution",),                     # 0
        ("sits between LLM inference engines and heterogeneous storage/network devices",),                # 1
        ("per-layer and per-16-token transmission and is unable to fully utilize the loading bandwidth",),  # 2
        ("Returns None if the LMCACHE decides to let vLLM process other requests first and put this "
         "request back to waiting queue",),                                                               # 3
        ("1.9 to 8.1× smaller TTFT",),                                                                    # 4
        ("2.3–14× higher query processing rate",),                                                        # 5
        ("up to 15× improvement in throughput",),                                                         # 6
        ("connected to the GPU instance with a bandwidth of 15 Gbps",),                                   # 7
        ("22–32% lower TTFT compared to full prefill",),                                                  # 8
        ("prefix cache hit ratios drop from roughly 85% to 45%",),                                        # 9
        ("the loading delay may even surpass the",                                                        # 10 (a figure
         "prefill delay, particularly when the input context is short or model is small"),               #  caption cuts it)
        ("adaptive decisions between KV cache loading and prefilling need to be made",),                  # 11
        ("LMCACHE’s KV cache loading should be adaptive: under low bandwidth, loading should be enabled "
         "only when the context length surpasses the crossover point where loading becomes faster than "
         "prefilling",),                                                                                  # 12
        ("reduces the end-to-end delay by 1.46×",),                                                       # 13
        ("outperforms naive prefilling only when the input context length exceeds 256K",),               # 14
    ],
    "cache-craft-2502.15734.pdf": [
        ("exact prefix caching applies to only a small fraction (8%) of requests and 18% of total prefill tokens",),  # 0
        ("must not negate the savings from bypassing recomputation",),                                   # 1
        ("For higher loads, queue time can completely mask the loading time even from the SSD.",),       # 2
        ("otherwise, it defaults to prefill from scratch starting from input text tokens",),             # 3
        ("Cache loading takes 0.03s from the CPU and 0.59s from the SSD",),                              # 4
        ("the most frequently used chunk-caches are stored in GPU, less frequently ones in CPU, and infrequent "
         "ones in SSD",),                                                                                # 5
        ("Cache-Craft uses a layer-wise preloading technique to minimize cache loading delays",),        # 6
        ("an 8 TB NVMe SSD with a read throughput of 16 GB/s",),                                         # 7
        ("85% of requests hitting only 13.5% of chunks",),                                               # 8
        ("fit comfortably within the 135 GB free GPU memory budget",),                                   # 9
        ("plan to open-source it",),                                                                     # 10
        ("30% tokens are recomputed which maintains 90% of the base ROUGE F1 score on average",),        # 11
        ("Cache-Craft provides 3× reduction in the 99th percentile TTFT latency",),                      # 12
        ("a small fraction of recomputation to fix the cache to maintain output quality",),              # 13
    ],
    "kvcache-ssd-offload-lmcache-imns26.pdf": [
        ("We do not propose a new serving engine or a new KV policy.",),                                # 0
        ("loading the reused KV object can cost more than recomputing the tail it is meant to save",),  # 1
        ("implicitly assumes that loading a cached object is worthwhile once it exists",),              # 2
        ("If the remaining unmatched suffix is tiny, retrieving a whole partial chunk may be worse than "
         "recomputation.",),                                                                            # 3
        ("Our comparison is observational rather than factorial",),                                     # 4
        ("the legacy stack appears almost read-free at the SSD layer in all four workloads",),          # 5
        ("once the cache is evicted, the same path issues about 1 GB of sequential reads in 683 ms",),  # 6
        ("one set collapses from 1.62 GB to 11.75 MB of writes",),                                      # 7
        ("O_DIRECT converts a hidden and bimodal read cost into an explicit and stable one",),          # 8
        ("warm TTFT rises from 27 ms to 93 ms because each of the 99 warm requests re-reads the same ∼12 MB "
         "partial chunk from SSD",),                                                                    # 9
        ("a system trade-off: predictability versus average-case latency",),                            # 10
        ("Only recently have disk-mediated KV sharing and compute-vs-load orchestration been studied directly",),  # 11
        ("Cake explicitly argues that prefill computation and KV loading should be co-optimized rather than "
         "treated as separate choices",),                                                               # 12
        ("Our measurements provide a block-level explanation for why that policy is necessary even on local "
         "SSDs.",),                                                                                     # 13
        ("exact KV reuse is not automatically a latency win when the reused object is too coarse",),   # 14
        ("loading the partial chunk from SSD can cost more than simply recomputing a few hundred tokens on "
         "the GPU",),                                                                                   # 15
    ],
    "cachedattention-2403.19708.pdf": [
        ("The block time is non-negligible compared to the repetitive computation time of the KV cache, "
         "making the KV caching solution lose efficacy",),                                                # 0
        ("prefilling 2K tokens of a prompt consumes about 360 ms",),                                      # 1
        ("loading the KV cache of the 2K tokens (5 GB) from host memory to GPUs consumes about 192 ms",),  # 2
        ("the disks have an access bandwidth of less than 5 GB/s",),                                      # 3
        ("It is essential to ensure that the KV cache to be accessed in the immediate future is always "
         "placed in the host memory instead of disks",),                                                  # 4
        ("the job scheduler maintains a job queue, thus having the full knowledge of waiting jobs",),      # 5
        ("CachedAttention will pre-fetch the KV cache of waiting jobs from the disks to host memory "
         "before these waiting jobs are executed",),                                                      # 6
        ("if finding the item to be evicted in the look-ahead eviction window, the item is exempted",),    # 7
        ("leverage the future access information of KV caches to achieve a higher cache hit rate",),       # 8
        ("the transmission time is larger than the partial prefilling time",),                            # 9
        ("with over 99.6% of the hits occurring in DRAM due to its scheduler-aware policy",),             # 10
        ("LRU and FIFO lack awareness of future KV cache information and cannot pre-fetch KV caches "
         "from disks to host memory",),                                                                   # 11
        ("We compare CachedAttention (CA) with recomputation (RE)",),                                     # 12
        ("the KV cache in the same conversation session is either all used or none of it is used",),      # 13
        ("the impact of varying session arrival rates has a minimal impact on the effectiveness",),       # 14
        ("The hit rate of the HBM-only caching method is nearly 0% for all models due to the limited "
         "capacity of HBM",),                                                                             # 15
        ("As conversation requests arrive randomly, their corresponding KV caches are more likely to be "
         "located in disks",),                                                                            # 16
        ("most KV caches are retained in disks",),                                                        # 17
        ("the cache hit rate has a slight drop down, from 82% to 77%",),                                  # 18
        ("Dedicated CUDA streams are used for moving data between the GPUs and the host memory",),        # 19
    ],
}

# ------------------------------------------------------------------ the numbers, traced to a cell
# paper -> [(what the figure prints, the token in the PDF text it comes from)]. Table cells in Cake
# read "I/O-only \ compute-only", so a cell pins both the value and the column it was read from.
FACTS = {
    "py-kvcache-2609.11744.pdf": [
        ("23.2 GB/s", "23.2 GB/s at 1k tokens"), ("10.4 GB/s", "10.4 GB/s at 8k"), ("3.5 GB/s", "3.5 GB/s at 80k"),   # §4.1
        ("114,688", "114,688 bytes per token"),
        ("13.5 GB/s", "fio measured 13.5 GB/s"), ("6.5 GB/s", "Samsung PM9A3 (6.5 GB/s)"),
        ("4× Nvidia H100", "4× Nvidia H100"), ("v0.4.7", "LMCache (v0.4.7)"),
        ("2.0×", "py-kvcache loading from disk is 2.0× faster than LMCache"), ("1.34×", "with preloading contributing 1.34×"),
        ("1.12–1.79×", "1.12–1.79× faster than GPU prefix caching"),
        ("3.4 TB", "read 3.4 TB from disk"), ("85 GB", "bounded staging reads 85 GB"),
        ("6,203", "6,203 token SSD break-even point"),
    ],
    "cake-2410.03065.pdf": [
        ("2.23×", "2.23x"), ("3.76×", "3.76x"),                       # Table 3 averages, §5.2
        ("0.99", "9.06\\0.99"), ("1.04", "8.65\\1.04"),                # Table 4, 7 Gbps / 100 %, vs compute-only
        ("1.08", "8.43\\1.08"), ("1.10", "8.10\\1.10"),
        ("0.98", "0.98\\19.47"), ("0.80", "0.80\\44.26"),              # Table 5, vs I/O-only (GQA models)
        ("0.91", "0.91\\12.24"), ("0.99", "0.99\\12.92"),
        ("v0.1.4", "v0.1.4"), ("v0.6.2", "v0.6.2"),                   # the two baselines' versions
        ("512 tokens", "fixed 512 tokens"), ("128 tokens", "128 tokens"),
        ("7 · 25 · 32 · 56 · 100 Gbps", "7 Gbps 25 Gbps 32 Gbps 56 Gbps 100 Gbps"),   # Table 2
    ],
    "sglang-hicache-c79510cc": [   # source defaults and the blog's sentences
        ("256 tokens", 'extra_config.pop("prefetch_threshold", 256)'),
        ("2.0 s", "base: float = 2.0"), ("0.1 s", "per_ki_token: float = 0.1"), ("30 s", "max: float = 30.0"),
        ("128 pages", "STORAGE_BATCH_SIZE = 128"), ("half the host pool", "Budget speculative prefetch at half the host pool"),
        ("6×", "up to 6× throughput improvement"), ("80%", "up to 80% reduction in TTFT"),
        ("56%", "average TTFT dropped by 56%"), ("40% to 80%", "jumped from 40% to 80%"),
        ("84%", "cache hits achieved an 84% reduction in TTFT"),
    ],
    "cacheflow-2604.25080.pdf": [
        ("10%–62%", "reduces TTFT by 10%–62%"), ("1.6×–2.6×", "1.6×–2.6× across batch sizes"),
        ("91%", "91% GPU utilization"), ("10%", "only 10% GPU utilization"),          # Figure 5, in the text
        ("88%", "88% GPU"), ("78%", "78% I/O utilization"),
        ("v0.3.1", "LMCache (Liu et al., 2025) v0.3.1"), ("512-token", "typically 512 tokens"),
    ],
    "mtds-s40747-025-02200-4.pdf": [
        ("25–31%", "reduces TTFT by 25–31%"), ("more than 20%", "increases active cache hit rate by more than 20%"),
        ("12 s", "up to 12 s"), ("4× NVIDIA A10", "four NVIDIA A10 GPUs"), ("24 GB", "24 GB of VRAM"),
        ("64 GB DRAM", "64 GB of DRAM"), ("2 TB SSD", "2 TB SSD"),
        ("7.8 GB/s", "around 7.8 GB/s"), ("32 GB/s", "does not exceed 32 GB/s"),
    ],
    "impress-fast25.pdf": [
        ("2.8×", "up to 2.8⇥"), ("3.8×", "3.8⇥ reduction in I/O time"), ("0.2%", "accuracy drop of less than 0.2%"),
        ("1.7×–2.7×", "1.7⇥-2.7⇥ speedup on Llama models"),
        ("3.9 s", "3.9s"), ("9.3 s", "9.3s"), ("6.6 s", "6.6s"), ("5.9 s", "5.9s"), ("2.95 s", "2.95s"),   # §6.2 p99
        ("5 GB/s", "around 5GB/s"), ("A100", "one NVIDIA A100 GPU with 80GB HBM"), ("128 GB DRAM", "128 GB DRAM"),
        ("10 GB", "10GB of GPU cache"), ("32 GB", "32GB of CPU"), ("4.8k to 5.7k", "4.8k to 5.7k"),
        ("25%", "25% for the other three"), ("50%", "50% for COPA"),
    ],
    "lmcache-2510.09665.pdf": [
        ("400 Gbps", "400 Gbps 88 Gbps"), ("88 Gbps", "400 Gbps 88 Gbps"),        # Table 5
        ("16 tokens", "16 tokens for a single layer"), ("256 tokens", "256 tokens per chunk"),
        ("v0.3.6", "LMCACHE v0.3.6"), ("8× H100", "8×H100 server"), ("500 GB", "500 GB"),
        ("1.9–8.1×", "1.9 to 8.1× smaller TTFT"), ("2.3–14×", "2.3–14× higher"), ("15×", "up to 15× improvement"),
        ("256K", "exceeds 256K"), ("32 Gbps", "32 Gbps"),
    ],
    "cache-craft-2502.15734.pdf": [
        ("0.59 s", "0.59s from the SSD"), ("0.27 s", "SSD overhead to 0.27s"), ("0.12 s", "SSD overhead to 0.12s"),
        ("0.32 s", "queue wait time of 0.32s"), ("2.15 s", "≈2.15s"), ("7.15 s", "≈7.15s"),
        ("24 of 32", "first 24 (out of a total of 32) layers"), ("1152 GB", "1152 GB of main memory"),
        ("51%", "by 51%"), ("75%", "75% over full recomputation"), ("1.6×", "1.6× speedup"), ("2×", "2× reduction"),
        ("30%", "30% tokens are recomputed"), ("90%", "90% of the base ROUGE"),
        ("119 GB", "119 GB for LLaMA-3-70B"), ("135 GB", "135 GB free GPU memory"),
    ],
    "kvcache-ssd-offload-lmcache-imns26.pdf": [
        ("0.3.0", "LMCache 0.3.0"), ("0.3.16", "LMCache 0.3.16"), ("vLLM 0.9.0", "vLLM 0.9.0"), ("vLLM 0.11.0", "vLLM 0.11.0"),
        ("Samsung 980", "Samsung 980 SSD"), ("Crucial P310", "Crucial P310 NVMe SSD"), ("RTX 5090", "RTX 5090 (32 GB)"),
        ("September 2025", "September 2025"), ("March–April 2026", "March–April 2026"),
        ("27 ms", "27 ms"), ("93.1 ms", "93.1 49.5 40.1 59.2"), ("49.5 ms", "93.1 49.5 40.1 59.2"),      # Table II
        ("40.1 ms", "93.1 49.5 40.1 59.2"), ("59.2 ms", "93.1 49.5 40.1 59.2"),
        ("1.62 GB", "1.62 GB"), ("11.75 MB", "11.75 MB"), ("1 GB", "about 1 GB"), ("683 ms", "683 ms"),
        ("~94", "∼94"), ("~318", "∼318"), ("150–220", "150–220"), ("350–450", "350–450"), ("100 requests", "100 requests"),
        ("16-token", "16-token blocks"), ("256-token", "256-token chunk"),
    ],
    "cachedattention-2403.19708.pdf": [
        ("360 ms", "consumes about 360 ms"), ("192 ms", "consumes about 192 ms"),               # §2.4, the asymmetry
        ("5 GB", "(5 GB) from host memory"), ("26 GB/s", "about 26 GB/s of effective data transmission bandwidth"),
        ("5 GB/s", "less than 5 GB/s"),
        ("4× A100", "4 NVIDIA A100 GPUs"), ("80 GB HBM", "each with 80GB HBM"), ("128 GB", "128GB DRAM"),
        ("10 TB", "10TB SSDs"), ("PCIe Gen 4", "PCIe Gen 4"),                                   # §4.1, the testbed
        ("9K", "9K conversation sessions are used"), ("5.75", "average number of turns in these conversations is 5.75"),
        ("52K", "total number of conversation turns is about 52K"),
        ("10K", "warm up AttentionStore using the first 10K conversation turns"),
        ("42K", "evaluate the performance on the following 42K turns"), ("λ = 1.0", "(with λ = 1.0)"),
        ("85%", "reduces the TTFT by 85%, 61%, 87%, and 86%"), ("61%", "reduces the TTFT by 85%, 61%, 87%, and 86%"),
        ("87%", "reduces the TTFT by 85%, 61%, 87%, and 86%"), ("86%", "reduces the TTFT by 85%, 61%, 87%, and 86%"),
        ("6.8×", "speedups of 6.8×, 2.6×, 7.8× and 7.2×"), ("2.6×", "speedups of 6.8×, 2.6×, 7.8× and 7.2×"),
        ("7.8×", "speedups of 6.8×, 2.6×, 7.8× and 7.2×"), ("7.2×", "speedups of 6.8×, 2.6×, 7.8× and 7.2×"),
        ("4.0×", "speedups of 4.0×, 1.9×, 3.3×, and 3.4×"),
        ("71%", "hit rates around 86%, 71% 89%, and 90%"), ("89%", "hit rates around 86%, 71% 89%, and 90%"),
        ("90%", "hit rates around 86%, 71% 89%, and 90%"), ("70%", "inference cost by up to 70%"),
        ("58%", "surpassing LRU (58%) and FIFO (48%)"), ("48%", "surpassing LRU (58%) and FIFO (48%)"),   # §4.3.3
        ("99.6%", "over 99.6% of the hits"), ("0.6%", "approximately 0.6% and 0.5%"), ("0.5%", "0.5% and 0.5%"),
        ("1.7%", "3.4%, 1.7%, 7.7%, and 19.1%"), ("19.1%", "3.4%, 1.7%, 7.7%, and 19.1%"),      # §4.3.7
        ("0.122 s", "from 0.122s to 0.154s"), ("0.154 s", "from 0.122s to 0.154s"),             # §4.3.8
        ("0.5 to 2.0", "session arrival rates varying from 0.5/s to 2.0/s"),
    ],
}


def quote_text(fragments):
    key = tuple(fragments)
    if not any(key == quote for quotes in QUOTES.values() for quote in quotes):
        raise SystemExit(f"unregistered quotation: {fragments!r}")
    # the paper's small caps as the room says it; the IMNS tilde (U+223C) as the plain one the renderer has
    return " ".join(fragments).replace("LMCACHE", "LMCache").replace("∼", "~")


def q(*fragments):
    """A quotation on one line, in curly quotes."""
    return "“" + quote_text(fragments) + "”"


def qwrap(fragments, width, lead="", tail=""):
    """A quotation wrapped to `width` characters per line."""
    return textwrap.wrap(lead + "“" + quote_text(fragments) + "”" + tail, width,
                         break_long_words=False, break_on_hyphens=False)


def fact(paper, printed):
    """A number that appears on a figure must be registered as the table cell it comes from."""
    if not any(p == printed for p, _ in FACTS[paper]):
        raise SystemExit(f"unregistered fact for {paper}: {printed!r}")
    return printed


# ------------------------------------------------------------------ shared pieces
def deck_head(s, key, i, n, title, sub, method=None):
    """The 09-03 header plus, on the top line, who wrote the paper (left) and where this figure sits
    in the deck (right) — so any single png can be read on its own."""
    P = PAPERS[key]
    head(s, title, sub, method)
    fit(s, 40, 28, f"#{P['rank']} · {P['short']} — {P['title']}  ·  {P['cite']}", 12, right=1000, fill=MUTED)
    fit(s, 1240, 28, f"paper {P['rank']} of {N_PAPERS} · figure {i} of {n}", 12, left=1010, anchor="end",
        fill=MUTED, weight="bold")


def bullet(s, x, y, txt, size=12, lh=17, right=1240, fill=INK, mark="•", mark_col=None):
    """A wrapped bullet with a hanging indent. Returns the y after its last line."""
    lines = wrap(txt, x + 14, right, size)
    fit(s, x, y, mark, size, right=x + 14, fill=mark_col or fill, weight="bold")
    return para(s, x + 14, y, lines, size, lh, right, fill)


def quote_block(s, x, y, fragments, width, size=12, lh=17, right=1240, fill=INK, lead="", tail=""):
    return para(s, x, y, qwrap(fragments, width, lead, tail), size, lh, right, fill)


def chunk_strip(s, x, y, n, cw, gap, h, split, front_col, back_col, size=12):
    """A prompt drawn as n chunks in a row; the first `split` chunks in front_col, the rest in
    back_col. Returns the x of the boundary between the two colours."""
    for i in range(n):
        cx = x + i * (cw + gap)
        col = front_col if i < split else back_col
        rrect(s, cx, y, cw, h, _blend(col, 0.16), stroke=col, sw=1.5, rx=6)
        centered(s, cx + cw / 2, y + h / 2 + 4, f"chunk {i + 1}", size, cx, cx + cw, col, "bold")
    return x + split * (cw + gap) - gap / 2


# ============================================================== 01  py-kvcache
PK = "py-kvcache-2609.11744.pdf"
PK_NEED = [   # prompt length (label, tokens) and the bandwidth loading needs to break even with prefill, as printed (registered facts)
    ("1k", 1_000, "23.2 GB/s"), ("8k", 8_000, "10.4 GB/s"), ("80k", 80_000, "3.5 GB/s"),
]
PK_DRIVES = [("Kioxia CM7-R / Samsung PM1743", "13.5 GB/s"), ("Samsung PM9A3", "6.5 GB/s")]
PK_AXES = [   # heading, py-kvcache, ours
    ("the signal", "the reusable prefix LENGTH against a break-even length per source tier",
     "bytes queued ahead and the rate the drive is delivering, against this hit's prefill cost"),
    ("when it is measured", "once per node and model, offline; nothing while serving",
     "at every lookup, while serving"),
    ("the regime", "prompts of 1k to 80k tokens, small-KV models, an idle enterprise drive allocated exclusively, reads only",
     "hits of a few thousand tokens, a large-KV model, a saturated consumer drive with the store stream writing"),
    ("the store side", "withholds a store below the same static length",
     "admits a block on its second sighting, gated on the measured sign of read against recompute"),
    ("what the decision is worth", "by their own account it avoids a loss; never priced against a bound",
     "priced against a clairvoyant gate in the same run"),
    ("code", "public, a vLLM connector; its calibrated gate is runnable as an arm beside ours",
     "on LMCache's public code"),
]


def _gbps(printed):
    return float(printed.split()[0])


def fig_pykv_idea(out):
    Q = QUOTES[PK]
    s = Svg("py-kvcache in one picture: at every lookup the manager compares the reusable prefix length with a break-even "
            "length calibrated offline for that node, model and tier; shorter prefixes are declined and recomputed")
    deck_head(s, "pykv", 1, 3,
              "py-kvcache: a break-even LENGTH, calibrated offline, declines an SSD hit",
              "A vLLM KV Offload connector over GPU, CPU and NVMe tiers. At every lookup it asks: is this prefix long enough "
              "for loading to beat recomputing it?",
              "Their motivation: " + q(*Q[8]))
    # ---------------------------------------------------------------- left · the gate
    X0, X1 = 40, 640
    label(s, X0, 140, "THE GATE, AT EVERY LOOKUP", INK, right=X1)
    rrect(s, 60, 156, 250, 40, _blend(SLATE, 0.12), stroke=SLATE, sw=1.5, rx=8)
    centered(s, 185, 181, "a prefix hit on the CPU or the SSD tier", 12, 60, 310, INK, "bold")
    arrow_h(s, 314, 340, 176, INK, 2, 6)
    rrect(s, 344, 156, 276, 40, _blend(OURS_C, 0.12), stroke=OURS_C, sw=1.5, rx=8)
    centered(s, 482, 181, "is it longer than this tier's break-even?", 12, 344, 620, OURS_C, "bold")
    arrow_v(s, 482, 196, 220, INK, 2, 6)
    outcomes = [("LONGER · LOAD IT", GREEN, "The read may start while the request still waits in the queue (preload), so it overlaps "
                                            "with compute already running."),
                ("SHORTER · DECLINE IT", RED, "vLLM recomputes the prefix. Lossless: nothing is dropped, the saved KV stays where it is.")]
    for i, (name, col, what) in enumerate(outcomes):
        y = 224 + i * 76
        rrect(s, 60, y, 560, 66, _blend(col, 0.08), stroke=col, sw=1.5, rx=8)
        fit(s, 76, y + 24, name, 14, right=600, fill=col, weight="bold")
        para(s, 76, y + 44, wrap(what, 76, 604, 11), 11, 14, 604, INK)
    quote_block(s, X0, 398, Q[0], 96, 11, 14, X1, MUTED, lead="In their words: ")
    label(s, X0, 452, "WHAT THE CONNECTOR IS", INK, right=X1)
    y = 474
    for b in ("asynchronous direct I/O through io_uring, driven by one reactor thread",
              "a bounded staging area in host memory, shared by all transfers",
              "scheduler-aware preload: " + q(*Q[9])):
        y = bullet(s, X0, y, b, 11, 15, X1) + 4
    para(s, X0, y + 12, wrap("Compared, in the same paper, with LMCache, llm-d and vLLM's native KV offload. Public code.", X0, X1, 11, True),
         11, 14, X1, INK, "bold")
    # ---------------------------------------------------------------- right · where the break-even comes from
    BX0, BX1 = 680, 1240
    label(s, BX0, 140, "THE BREAK-EVEN COMES FROM AN OFFLINE CURVE", INK, right=BX1)
    ox, oy, tx, ty = 750, 410, 1200, 166
    vmax = 26.0

    def X(tokens):
        return ox + 40 + (math.log10(tokens) - 3.0) / (math.log10(80_000) - 3.0) * (tx - ox - 80)

    def Y(v):
        return oy - v / vmax * (oy - ty - 8)

    s.line(ox, oy, tx + 6, oy, INK, 1.5)
    s.line(ox, oy, ox, ty - 6, INK, 1.5)
    for name, rate in PK_DRIVES:
        yy = Y(_gbps(fact(PK, rate)))
        s.dashed(ox, yy, tx, yy, IO_C, 1.5, 6, 4)
        fit(s, tx, yy - 6, f"{name}: {rate}", 10, left=ox + 150, anchor="end", fill=IO_C, weight="bold")
    pts = [(X(tok), Y(_gbps(fact(PK, need)))) for _, tok, need in PK_NEED]
    polyline(s, pts, GPU_C, 3)
    for (lab, tok, need), (px, py) in zip(PK_NEED, pts):
        s.parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="{GPU_C}"/>')
        fit(s, px + 8, py - 8, need, 11, right=px + 90, fill=GPU_C, weight="bold")
        centered(s, px, oy + 16, lab + " tokens", 10, px - 40, px + 40, MUTED)
    fit(s, ox - 8, ty + 4, "GB/s", 10, left=BX0, anchor="end", fill=MUTED)
    centered(s, (ox + tx) / 2, oy + 34, "prompt length →", 11, ox, tx, MUTED)
    para(s, BX0, oy + 54, wrap("Blue: the bandwidth loading needs to break even with prefill (their three stated values, Llama-3.2-3B, "
                               f"{fact(PK, '114,688')} bytes of KV per token; straight lines between them are ours). It FALLS with length, because prefill "
                               "grows faster than the KV. Where it drops under a drive's line, loading starts to win: that length is the threshold.",
                               BX0, BX1, 11), 11, 14, BX1, INK)
    quote_block(s, BX0, 538, Q[1], 92, 11, 14, BX1, MUTED, lead="The Pareto front procedure ", tail=" — and then: " + q(*Q[2]))
    quote_block(s, BX0, 590, Q[3], 92, 11, 14, BX1, MUTED, lead="What it means in practice: ")
    footer(s, 692, "A per-machine answer, fixed before serving, to the question we ask per request: is this hit worth loading? What a fixed length cannot see is figure 3.", 14)
    write(s, out)


def fig_pykv_evidence(out):
    Q = QUOTES[PK]
    s = Svg("py-kvcache: what was built and where it ran (idle enterprise NVMe, reads only), what it reports against LMCache, "
            "and what the break-even gate itself is worth by the authors' own account")
    deck_head(s, "pykv", 2, 3,
              "py-kvcache: where it ran, what it reports, and what the gate itself is worth",
              "A performance characterisation first, a connector second. The gate is one section of it, and the authors size its value "
              "themselves.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · the testbed
    card(s, 40, top, 380, hgt, SLATE, tint=0.05)
    label(s, 62, top + 28, "WHERE IT RAN", SLATE, right=408)
    y = top + 52
    for b in (f"two nodes: a workstation GPU, and a cluster node with {fact(PK, '4× Nvidia H100')}",
              f"drives: enterprise NVMe at {fact(PK, '13.5 GB/s')} (Kioxia CM7-R, Samsung PM1743) and a mid-range Samsung PM9A3 at {fact(PK, '6.5 GB/s')}, read with direct I/O",
              "models with a small KV footprint (Llama-3.2-3B, Qwen3-4B); prompts from 1k to 80k tokens",
              f"baselines: LMCache {fact(PK, 'v0.4.7')}, llm-d, vLLM's native KV offload",
              "the nodes were " + q(*Q[10]) + " — nothing else touches the drive",
              q(*Q[11]) + " — no write stream competes with a load"):
        y = bullet(s, 62, y, b, 12, 17, 406) + 8
    label(s, 62, y + 18, "NEVER IN THE EVALUATION", RED, right=408)
    para(s, 62, y + 40, wrap("A saturated drive. A store stream writing while hits are read. A threshold that has to move during a run.",
                             62, 406, 12, True), 12, 17, 406, RED, "bold")
    # ---------------------------------------------------------------- middle · what it reports
    MX0, MX1 = 450, 830
    card(s, MX0, top, 380, hgt, GPU_C, tint=0.05)
    label(s, MX0 + 22, top + 28, "WHAT IT REPORTS", GPU_C, right=MX1 - 10)
    rows = [(fact(PK, "2.0×"), "faster than LMCache loading from disk at 80k tokens"),
            (fact(PK, "1.34×"), "of that is preload: the read starts while the request waits"),
            (fact(PK, "1.12–1.79×"), "over GPU-only prefix caching on production traces, on the smaller GPU"),
            (fact(PK, "3.4 TB"), f"read by native vLLM's unbounded promotions where bounded staging reads {fact(PK, '85 GB')}")]
    y = top + 56
    for big, what in rows:
        fit(s, MX0 + 22, y + 8, big, 22, right=MX0 + 150, fill=GPU_C, weight="bold")
        para(s, MX0 + 156, y - 6, wrap(what, MX0 + 156, MX1 - 14, 11), 11, 14, MX1 - 14, INK)
        y += 62
    label(s, MX0 + 22, y + 10, "THE HEAD-TO-HEAD, AS RUN", INK, right=MX1 - 10)
    y = quote_block(s, MX0 + 22, y + 32, Q[4], 58, 11, 15, MX1 - 12, MUTED)
    para(s, MX0 + 22, y + 10, wrap("So the headline measures the transfer engine, with the gate switched off. It is not evidence for the gate.",
                                   MX0 + 22, MX1 - 12, 12, True), 12, 17, MX1 - 12, INK, "bold")
    # ---------------------------------------------------------------- right · what the gate is worth
    RX0, RX1 = 860, 1240
    card(s, RX0, top, 380, hgt, OURS_C, tint=0.05)
    label(s, RX0 + 22, top + 28, "WHAT THE GATE IS WORTH", OURS_C, right=RX1 - 10)
    y = top + 52
    y = para(s, RX0 + 22, y, wrap(f"On the H100 node the production traces' average request is below the calibrated break-even of "
                                  f"{fact(PK, '6,203')} tokens. The gate declines, and time to first token equals GPU-only caching.",
                                  RX0 + 22, RX1 - 12, 12), 12, 17, RX1 - 12, INK)
    y = quote_block(s, RX0 + 22, y + 12, Q[5], 56, 12, 17, RX1 - 12, OURS_C)
    y = para(s, RX0 + 22, y + 12, wrap("That is an honest sentence and the right reading of their regime: on an idle drive a short prefix is cheap "
                                       "either way, so declining it avoids wasted transfers and little else.", RX0 + 22, RX1 - 12, 12), 12, 17, RX1 - 12, INK)
    label(s, RX0 + 22, y + 22, "THEIR CONCLUSION", INK, right=RX1 - 10)
    y = quote_block(s, RX0 + 22, y + 44, Q[6], 56, 12, 17, RX1 - 12, MUTED)
    para(s, RX0 + 22, y + 12, wrap("Setup specific: one threshold per node, model and tier, set before serving.", RX0 + 22, RX1 - 12, 12, True),
         12, 17, RX1 - 12, INK, "bold")
    footer(s, 692, "A careful characterisation on an idle, read-only enterprise drive. There the question is a length, and the gate only avoids a loss.", 15)
    write(s, out)


def fig_pykv_vs_ours(out):
    Q = QUOTES[PK]
    s = Svg("Where we differ from py-kvcache: the same decision on the same hop, from a threshold fixed before serving instead of "
            "the rate and queue the drive shows while serving; their own discussion names the difference and the future work")
    deck_head(s, "pykv", 3, 3,
              "py-kvcache and us: decided before serving, or measured while serving",
              "The closest work we know: it declines an SSD hit, losslessly, on vLLM, on a real NVMe, with public code. "
              "We differ in the signal, and when.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · the same decision
    card(s, 40, top, 390, hgt, GREEN, tint=0.05)
    label(s, 62, top + 28, "SAME DECISION, SAME GAP", GREEN, right=418)
    y = top + 52
    y = bullet(s, 62, y, "Per lookup, lossless, on vLLM: load the hit from the SSD tier or let the engine recompute it", 12, 17, 414) + 8
    y = bullet(s, 62, y, "Its statement of the gap is ours — existing caches " + q(*Q[12]) + " … " + q(*Q[13]), 12, 17, 414) + 8
    y = bullet(s, 62, y, "Reached independently: it does not cite MTDS, Cake, CacheFlow or LMCache's own call for an adaptive rule", 12, 17, 414) + 8
    label(s, 62, y + 22, "A SENTENCE WE RETIRED", RED, right=418)
    y = para(s, 62, y + 44, wrap("‘No one declines an SSD hit on a signal from the device.’ py-kvcache does, on a break-even "
                                 "calibrated on the device. We never say it.", 62, 414, 12, True), 12, 17, 414, RED, "bold")
    label(s, 62, y + 22, "WHAT WE SAY INSTEAD", INK, right=418)
    flow(s, 62, y + 44, "The decision exists with a threshold fixed before serving. We make it from the rate and the queue the "
                        "drive shows while serving, under saturation, and we price it against a clairvoyant bound.",
         12, 17, 414, INK, "bold")
    # ---------------------------------------------------------------- middle · the same hit, two moments
    MX0, MX1 = 460, 820
    card(s, MX0, top, 360, hgt, OURS_C, tint=0.05)
    label(s, MX0 + 20, top + 28, "THE SAME HIT, TWO MOMENTS", OURS_C, right=MX1 - 10)
    fit(s, MX0 + 170, top + 60, "py-kvcache", 11, right=MX0 + 262, fill=GPU_C, weight="bold")
    fit(s, MX0 + 268, top + 60, "ours says", 11, right=MX1 - 10, fill=OURS_C, weight="bold")
    rows = [("quiet drive", "nothing else in flight", "load", "load", GREEN),
            ("busy drive", "reads queued, the store stream writing", "load", "recompute", RED)]
    for i, (when, why, theirs, ours, ocol) in enumerate(rows):
        y = top + 84 + i * 96
        rrect(s, MX0 + 20, y, 140, 72, _blend(IO_C, 0.08), stroke=IO_C, sw=1.5, rx=8)
        centered(s, MX0 + 90, y + 22, when, 12, MX0 + 20, MX0 + 160, IO_C, "bold")
        para(s, MX0 + 28, y + 40, wrap(why, MX0 + 28, MX0 + 154, 10), 10, 13, MX0 + 154, INK)
        rrect(s, MX0 + 176, y + 20, 76, 30, _blend(GREEN, 0.12), stroke=GREEN, sw=1.5, rx=6)
        centered(s, MX0 + 214, y + 39, theirs, 11, MX0 + 176, MX0 + 252, GREEN, "bold")
        rrect(s, MX0 + 268, y + 20, 80, 30, _blend(ocol, 0.12), stroke=ocol, sw=1.5, rx=6)
        centered(s, MX0 + 308, y + 39, ours, 11, MX0 + 268, MX0 + 348, ocol, "bold")
    y = top + 282
    y = para(s, MX0 + 20, y, wrap("The hit is as long on the busy drive as on the quiet one, so a length gives the same answer twice. "
                                  "Their discussion says so:", MX0 + 20, MX1 - 12, 11), 11, 14, MX1 - 12, INK)
    y = quote_block(s, MX0 + 20, y + 8, Q[7], 58, 11, 14, MX1 - 12, MUTED)
    label(s, MX0 + 20, y + 20, "THEIR FUTURE WORK IS OURS", OURS_C, right=MX1 - 10)
    quote_block(s, MX0 + 20, y + 40, Q[14], 58, 11, 14, MX1 - 12, MUTED)
    # ---------------------------------------------------------------- right · axis by axis
    pairs_card(s, 850, top, 390, hgt, "PY-KVCACHE VS OURS, BY AXIS", OURS_C, PK_AXES, "theirs", GPU_C)
    footer(s, 692, "py-kvcache asks our question and answers it before serving. We answer it while serving: the version its own discussion names as future work.", 15)
    write(s, out)


# ============================================================== 02a  Cake: the idea
def fig_cake_idea(out):
    C = QUOTES["cake-2410.03065.pdf"]
    s = Svg("Cake in one picture: the GPU computes the prompt's KV from the first chunk forward while storage "
            "loads it from the last chunk backward; they meet in the middle")
    deck_head(s, "cake", 1, 3,
              "Cake: compute or load the saved KV? Both at once, from opposite ends",
              "A long prompt's KV is saved on a slow tier: recompute it on the GPU, or load it back? "
              "Cake's answer: do both at once, and let them meet.",
              "Built on LMCache + vLLM. The prompt is cut into chunks; the GPU computes chunks from the front "
              "while the storage tier delivers chunks from the back.")
    # ---------------------------------------------------------------- A · the mechanism
    X0, X1 = 40, 700
    label(s, X0, 140, "THE MECHANISM — TWO POINTERS FROM OPPOSITE ENDS", INK, right=X1)
    n, cw, gap, sh = 8, 70, 6, 50
    sx, sy = 64, 245
    split_x = chunk_strip(s, sx, sy, n, cw, gap, sh, 3, GPU_C, IO_C)
    strip_end = sx + n * (cw + gap) - gap
    # the GPU, above, computing forward
    box(s, sx, 160, 330, 40, GPU_C, tint=0.10)
    centered(s, sx + 165, 185, "GPU: computes from the first chunk, forward", 13, sx, sx + 330, GPU_C, "bold")
    arrow_h(s, sx + 30, split_x - 4, 224, GPU_C, 3, 8)
    # the storage, below, loading backward
    arrow_h(s, strip_end - 30, split_x + 4, 318, IO_C, 3, 8)
    box(s, strip_end - 330, 340, 330, 40, IO_C, tint=0.10)
    centered(s, strip_end - 165, 365, "storage: loads from the last chunk, backward", 13, strip_end - 330,
             strip_end, IO_C, "bold")
    # where they meet
    s.dashed(split_x, 232, split_x, 310, OURS_C, 2.5, 6, 4)
    fit(s, split_x, 330, "they meet here", 12, left=split_x - 60, right=split_x + 60, anchor="middle",
        fill=OURS_C, weight="bold")
    para(s, X0, 410, ["The split is not chosen: it is wherever the two pointers cross.",
                      "Both resources always run, on every request."], 13, lh=19, right=X1, fill=INK)
    quote_block(s, X0, 456, C[1], 78, 12, 17, X1, MUTED)
    # ---------------------------------------------------------------- B · the insight
    BX0, BX1 = 740, 1240
    label(s, BX0, 140, "WHY THE GPU TAKES THE FRONT", INK, right=BX1)
    ox, oy, tx, ty = 790, 360, 1200, 195
    s.line(ox, oy, tx + 10, oy, INK, 1.5)
    s.line(ox, oy, ox, ty - 10, INK, 1.5)
    polyline(s, [(ox, oy - 20), (tx, ty + 15)], GPU_C, 3.5)
    s.line(ox, oy - 62, tx, oy - 62, IO_C, 3.5)
    fit(s, tx, ty - 22, "compute cost per chunk", 13, left=ox, anchor="end", fill=GPU_C, weight="bold")
    fit(s, tx, ty - 6, "grows with position: each chunk attends to all before it", 11,
        left=ox, anchor="end", fill=GPU_C)
    fit(s, tx, oy - 44, "load cost per chunk: the same bytes every time", 12, left=ox, anchor="end",
        fill=IO_C, weight="bold")
    fit(s, ox - 4, ty - 22, "cost per chunk", 11, right=ox + 100, fill=MUTED)
    centered(s, (ox + tx) / 2, oy + 20, "position of the chunk in the prompt →", 12, ox, tx, MUTED)
    fit(s, ox + 6, oy + 20, "first", 11, right=ox + 60, fill=MUTED)
    fit(s, tx, oy + 20, "last", 11, left=tx - 40, anchor="end", fill=MUTED)
    quote_block(s, BX0, 410, C[2], 68, 12, 17, BX1, MUTED, lead="Their Fig. 4: ")
    para(s, BX0, 456, ["So the GPU takes the cheap early chunks;", "the storage tier takes the expensive late ones."],
         13, lh=19, right=BX1, fill=INK, weight="bold")
    # ---------------------------------------------------------------- C · what it buys
    label(s, X0, 505, "WHAT IT BUYS — SCHEMATIC, NOT THEIR DATA", INK, right=700)
    bars = [("compute only", GPU_C, 440, 526), ("load only", IO_C, 400, 556)]
    for name, col, ln, y in bars:
        fit(s, 150, y + 13, name, 12, left=X0, anchor="end", fill=MUTED, weight="bold")
        rrect(s, 160, y, ln, 16, col, rx=4)
    fit(s, 150, 599, "Cake", 12, left=X0, anchor="end", fill=INK, weight="bold")
    rrect(s, 160, 586, 215, 11, GPU_C, rx=3)
    rrect(s, 160, 600, 215, 11, IO_C, rx=3)
    s.dashed(375, 580, 375, 616, OURS_C, 2, 5, 3)
    para(s, 390, 592, ["both run at once: done when the longer arm is done —",
                       "at best about half of the better single resource"], 11, lh=15, right=700, fill=INK)
    fit(s, 160, 636, "time →", 11, right=300, fill=MUTED)
    s.line(160, 622, 600, 622, GRID, 1)
    card(s, 740, 505, 500, 130, GREEN, tint=0.06)
    label(s, 762, 528, "THEIR HEADLINE, IN THEIR OWN NUMBERS", GREEN, right=1230)
    fit(s, 762, 566, "2.6×", 30, right=860, fill=GREEN, weight="bold")
    para(s, 850, 552, ["average TTFT reduction vs compute-only", "and load-only (abstract)"],
         12, lh=16, right=1230, fill=INK)
    P = "cake-2410.03065.pdf"
    para(s, 762, 596, [f"Table 3 (LongAlpaca-13B, 16k): {fact(P, '2.23×')} over load-only, {fact(P, '3.76×')} over compute-only,",
                       "averaged after excluding the cells where one baseline is extremely weak."],
         11, lh=15, right=1230, fill=INK)
    footer(s, 692, "Cake makes the two resources share the work. It never asks whether one of them should be used at all — the next two figures are about that.", 15)
    write(s, out)


# ============================================================== 02b  Cake: what it built, showed, and where it loses
LOSING_CELLS = [   # group, x-label lines, printed value (must be a registered fact), colour of the group title
    ("vs compute-only — 7 Gbps, GPU fully free (Table 4)", GPU_C,
     [(["4k"], "0.99"), (["8k"], "1.04"), (["12k"], "1.08"), (["16k"], "1.10")]),
    ("vs load-only — 16k, GQA models (Table 5)", IO_C,
     [(["70B", "12.5% GPU", "7 Gbps"], "0.99"), (["70B", "12.5% GPU", "32 Gbps"], "0.80"),
      (["70B", "50% GPU", "32 Gbps"], "0.91"), (["8B", "12.5% GPU", "32 Gbps"], "0.98")]),
]


def fig_cake_evidence(out):
    C = QUOTES["cake-2410.03065.pdf"]
    P = "cake-2410.03065.pdf"
    s = Svg("Cake: what was built, how storage was measured, the headline, and the cells in its own tables where "
            "it is slower than one of its baselines")
    deck_head(s, "cake", 2, 3,
              "Cake: what was built, how storage was measured, where its own tables lose",
              "Every number is the paper's own: setup §5.1 · headline Table 3 · the losing cells Tables 4–5 · "
              "the authors' explanation §5.3–5.4.")
    top, hgt, cw = 104, 300, 380
    cols = [(40, GPU_C, "WHAT THEY BUILT"), (450, IO_C, "THE STORAGE: A SIMULATOR"),
            (860, GREEN, "THE HEADLINE")]
    for x, col, title in cols:
        card(s, x, top, cw, hgt, col, tint=0.05)
        label(s, x + 22, top + 28, title, col, right=x + cw - 12)
    # built
    x, R = 62, 40 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "Built on LMCache + vLLM: " + q(*C[4]), 12, 17, R) + 6
    y = bullet(s, x, y, f"Baselines: LMCache {fact(P, 'v0.1.4')} as load-only; vLLM {fact(P, 'v0.6.2')} chunked prefill as compute-only", 12, 17, R) + 6
    y = bullet(s, x, y, f"Compute chunk {fact(P, '512 tokens')}; load chunk {fact(P, '128 tokens')}", 12, 17, R) + 6
    y = bullet(s, x, y, "Models: LongAlpaca-7B/13B (MHA) and Llama-3.1-8B/70B (GQA); prompts of 4k–16k tokens", 12, 17, R) + 6
    y = bullet(s, x, y, "Hardware: 2×A100 80 GB (NVLink) and 1×H100", 12, 17, R) + 6
    bullet(s, x, y, "Code: not published (PMLR and OpenReview checked 2026-09-02)", 12, 17, R, RED)
    # measured
    x, R = 472, 450 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "The disk is a delay simulator: " + q(*C[5]), 12, 17, R) + 6
    y = bullet(s, x, y, f"Five bandwidths stand in for devices: {fact(P, '7 · 25 · 32 · 56 · 100 Gbps')} (cloud egress, two SSD read rates, InfiniBand)", 12, 17, R) + 6
    y = bullet(s, x, y, "Every KV is precomputed: " + q(*C[6]) + " — 100% hits, no misses, no writes, nobody else on the link", 12, 17, R) + 6
    bullet(s, x, y, "The GPU share is emulated with vLLM's token budget: 12.5%, 50% or 100%", 12, 17, R)
    # headline
    x, R = 882, 860 + cw - 16
    fit(s, x, top + 84, "2.6×", 34, right=x + 90, fill=GREEN, weight="bold")
    para(s, x + 92, top + 70, ["average TTFT reduction vs", "compute-only and load-only"], 12, lh=16, right=R, fill=INK)
    y = top + 112
    y = bullet(s, x, y, f"Table 3 (LongAlpaca-13B, 16k): {fact(P, '2.23×')} over load-only, {fact(P, '3.76×')} over compute-only", 12, 17, R) + 6
    y = bullet(s, x, y, "Averaged after excluding cells where one baseline is very weak: " + q(*C[7]), 12, 17, R) + 6
    bullet(s, x, y, "Best case: both resources balanced, so each does about half the work", 12, 17, R)
    # ---------------------------------------------------------------- the losing cells
    label(s, 40, 440, "WHERE IT LOSES — IN ITS OWN TABLES", INK, right=640)
    fit(s, 470, 440, "speedup below 1.0 = Cake slower than that baseline", 11, right=900, fill=MUTED)
    base, scale, bw = 538, 300, 34
    s.line(60, base, 630, base, INK, 1.5)
    fit(s, 628, base - 6, "1.0 = as fast as the baseline", 10, left=400, anchor="end", fill=MUTED)
    gx = [(80, 50), (400, 64)]
    for (title, col, cells), (x0, step) in zip(LOSING_CELLS, gx):
        fit(s, x0 - 20, 468, title, 11, right=x0 + 330, fill=col, weight="bold")
        for j, (lines, val) in enumerate(cells):
            v = float(fact(P, val))
            x = x0 + j * step
            h = abs(v - 1.0) * scale
            colv = RED if v < 1.0 else GREEN
            if v < 1.0:
                rrect(s, x, base, bw, h, colv, rx=3)
                centered(s, x + bw / 2, base + h + 14, val, 11, x - 10, x + bw + 10, colv, "bold")
            else:
                rrect(s, x, base - h, bw, h, colv, rx=3)
                centered(s, x + bw / 2, base - h - 5, val, 11, x - 10, x + bw + 10, colv, "bold")
            for k, ln in enumerate(lines):
                centered(s, x + bw / 2, 626 + k * 12, ln, 10, x - 18, x + bw + 18, MUTED)
    # the authors' explanation
    card(s, 660, 458, 580, 192, IO_C, tint=0.05)
    label(s, 682, 482, "THE AUTHORS' OWN EXPLANATION (§5.3, §5.4)", IO_C, right=1230)
    y = quote_block(s, 682, 506, C[9], 66, 12, 17, 1228)
    y = quote_block(s, 682, y + 2, C[10], 66, 12, 17, 1228, lead="… ")
    y = quote_block(s, 682, y + 8, C[12], 66, 12, 17, 1228, lead="And on the GQA models: ")
    footer(s, 692, "Splitting costs when one side clearly wins: Cake loses to the GPU on a slow link and to the link on a busy GPU. That is exactly the case a decision handles.", 14)
    write(s, out)


# ============================================================== 02c  Cake: where we differ
CANNOT_SEE = [   # heading, what Cake has, what we do
    ("the storage", "a programmed delay at one constant bandwidth; no device, no contention",
     "a real NVMe under our own load, inside LMCache's disk backend"),
    ("misses and writes", "every KV precomputed in advance; nothing is ever stored",
     "real hits and misses, with the store path running beside the reads"),
    ("a bound", "calls its merge point optimal, proves no bound",
     "a clairvoyant gate that knows each hit's cost: how much of the possible gain does the rule capture?"),
    ("the workload", "one long prompt at a time, 4k–16k tokens, on a link nobody else is using",
     "many requests at once on one box; the drive is shared by all of them, and its speed depends on that load"),
    ("code", "not published", "on LMCache's public code, as a branch in its disk lookup"),
]


def fig_cake_vs_ours(out):
    C = QUOTES["cake-2410.03065.pdf"]
    s = Svg("Where we differ from Cake: its own future work is a rule that picks one resource when one clearly "
            "wins; we build that rule on the same substrate and price it on a real drive")
    deck_head(s, "cake", 3, 3,
              "Cake and us: choose first, split only when balanced",
              "Cake names our rule as its future work, twice, and never builds it. We build it on the same "
              "substrate, LMCache + vLLM, on a real drive.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · their words
    card(s, 40, top, 390, hgt, GPU_C, tint=0.05)
    label(s, 62, top + 28, "NAMED TWICE, NEVER BUILT", GPU_C, right=418)
    fit(s, 62, top + 56, "§5.3, after the cell where Cake is slower than compute-only:", 11, right=414, fill=MUTED)
    y = quote_block(s, 62, top + 74, C[11], 48, 12, 17, 414)
    fit(s, 62, y + 12, "§5.4, after the four cells where it is slower than load-only:", 11, right=414, fill=MUTED)
    y = quote_block(s, 62, y + 30, C[13], 48, 12, 17, 414)
    y = flow(s, 62, y + 14, "What that needs is an estimate, taken before the split, of which resource wins right now. "
                            "That estimate is our rule — and it has to come from the machine, not from a "
                            "bandwidth number typed in.", 12, 17, 414, INK, "bold")
    label(s, 62, y + 26, "HOW THE TWO COMPOSE", INK, right=418)
    for i, (case, what, col) in enumerate([("one side clearly wins", "use only that one: their future work, our rule", OURS_C),
                                           ("neither clearly wins", "split the chunks between both: Cake", GPU_C)]):
        yy = y + 40 + i * 52
        rrect(s, 62, yy, 150, 40, _blend(col, 0.10), stroke=col, sw=1.5, rx=6)
        centered(s, 137, yy + 24, case, 11, 62, 212, col, "bold")
        arrow_h(s, 216, 238, yy + 20, col, 2, 6)
        para(s, 244, yy + 16, wrap(what, 244, 414, 11), 11, 14, 414, INK)
    # ---------------------------------------------------------------- middle · the decision
    MX0, MX1 = 460, 820
    cx = (MX0 + MX1) / 2
    label(s, MX0, top + 28, "THE RULE, PER HIT", OURS_C, right=MX1)
    rrect(s, cx - 130, top + 44, 260, 40, _blend(IO_C, 0.10), stroke=IO_C, sw=2, rx=8)
    centered(s, cx, top + 69, "a chunk is found on the disk tier", 13, cx - 125, cx + 125, IO_C, "bold")
    dy, hw, hh = top + 172, 165, 56
    arrow_v(s, cx, top + 84, dy - hh, INK)
    poly(s, [(cx, dy - hh), (cx + hw, dy), (cx, dy + hh), (cx - hw, dy)], _blend(OURS_C, 0.10))
    polyline(s, [(cx, dy - hh), (cx + hw, dy), (cx, dy + hh), (cx - hw, dy), (cx, dy - hh)], OURS_C, 2.5)
    centered(s, cx, dy - 6, "is loading cheaper than", 14, cx - hw + 30, cx + hw - 30, OURS_C, "bold")
    centered(s, cx, dy + 14, "recomputing, right now?", 14, cx - hw + 30, cx + hw - 30, OURS_C, "bold")
    by = dy + hh + 40
    arrow_v(s, cx - 90, dy + 30, by, GREEN)
    fit(s, cx - 100, by - 14, "yes", 13, right=cx - 90, anchor="end", fill=GREEN, weight="bold")
    arrow_v(s, cx + 90, dy + 30, by, RED)
    fit(s, cx + 100, by - 14, "no", 13, right=cx + 140, fill=RED, weight="bold")
    rrect(s, MX0, by, 172, 104, _blend(GREEN, 0.10), stroke=GREEN, sw=2, rx=8)
    centered(s, MX0 + 86, by + 24, "load it", 15, MX0, MX0 + 172, GREEN, "bold")
    para(s, MX0 + 12, by + 46, ["LMCache, as today.", "Cake's split fits in here,", "when the two are close."],
         11, lh=15, right=MX0 + 166, fill=INK)
    rrect(s, MX1 - 172, by, 172, 104, _blend(RED, 0.10), stroke=RED, sw=2, rx=8)
    centered(s, MX1 - 86, by + 24, "recompute it", 15, MX1 - 172, MX1, RED, "bold")
    para(s, MX1 - 160, by + 46, ["report a miss for now;", "vLLM prefills the tokens,", "the KV stays on disk."],
         11, lh=15, right=MX1 - 6, fill=INK)
    label(s, MX0, by + 138, "THE SIGNAL, MEASURED PER HIT", INK, right=MX1)
    para(s, MX0, by + 160, ["bytes already in flight on the disk path · the drive's",
                            "read rate right now · this hit's size · the prefill speed"],
         12, lh=17, right=MX1, fill=INK)
    para(s, MX0, by + 208, ["Cake keeps all of LMCache's loading machinery; so do we.",
                            "Ours adds the question Cake never asks: whether to load."],
         12, lh=17, right=MX1, fill=MUTED)
    # ---------------------------------------------------------------- right · what Cake cannot see
    card(s, 850, top, 390, hgt, OURS_C, tint=0.05)
    label(s, 872, top + 28, "WHAT CAKE CANNOT SEE", OURS_C, right=1228)
    y = top + 52
    for heading, theirs, ours in CANNOT_SEE:
        fit(s, 872, y, heading, 13, right=1228, fill=INK, weight="bold")
        y += 18
        y = _pair(s, 872, y, "Cake", theirs, GPU_C, 1226)
        y = _pair(s, 872, y, "ours", ours, OURS_C, 1226) + 12
    footer(s, 692, "Complementary, not competing: our rule chooses the resource; Cake's split is the special case where neither side clearly wins.", 15)
    write(s, out)


def _pair(s, x, y, who, txt, col, right):
    """'who:' in colour, then the wrapped text with a hanging indent sized to the name."""
    indent = max(42, _adv(who + ":", 11, True) + 10)     # the same width rule fit() guards with
    fit(s, x, y, who + ":", 11, right=x + indent - 4, fill=col, weight="bold")
    return para(s, x + indent, y, wrap(txt, x + indent, right, 11), 11, 15, right, INK)


# ============================================================== 03  SGLang HiCache (a shipped system, entered 2026-09-22)
HC = "sglang-hicache-c79510cc"
HC_POLICIES = [   # --hicache-storage-prefetch-policy, the design doc's sentence for it (QUOTES index), what the timeline draws
    ("best_effort", 2, "cut the moment a slot is free"),
    ("wait_complete", 3, "hold the request until every page lands"),
    ("timeout · the default", 4, "cut when a stopwatch runs out, or on completion"),
]
HC_AXES = [   # heading, HiCache, ours
    ("the engine", "SGLang's own scheduler and radix tree", "vLLM with LMCache"),
    ("what stops a read", "a free prefill slot (best_effort), or a stopwatch set from the token count (timeout, the default)",
     "the sign of read against recompute for this hit"),
    ("the tier's rate", "measured per operation for a dashboard; no policy reads it back",
     "measured from finished loads and read at every lookup"),
    ("the recompute cost", "not modelled anywhere on the path", "this hit's prefill cost"),
    ("the admission gate", "a fixed 256 tokens", "a threshold that moves with the drive's state"),
    ("what the decision is worth", "never measured: no published run compares the three policies",
     "priced against a clairvoyant gate in the same run"),
    ("code", "public and shipped", "on LMCache's public code"),
]


def _hc_bar(s, x0, x1, y, h, col, txt, size=10):
    rrect(s, x0, y, x1 - x0, h, _blend(col, 0.16), stroke=col, sw=1.5, rx=4)
    if txt:
        centered(s, (x0 + x1) / 2, y + h / 2 + 4, txt, size, x0, x1, col, "bold")


def fig_hicache_idea(out):
    Q = QUOTES[HC]
    s = Svg("SGLang HiCache in one picture: a storage read starts while the request waits, and races the scheduler; "
            "one of three stop policies decides whether the read is cut when a prefill slot frees up, and the rest is recomputed")
    deck_head(s, "hicache", 1, 3,
              "SGLang HiCache: a storage read that races the scheduler",
              "SGLang's three-tier KV cache (GPU, host DRAM, storage). A storage hit is read while the request waits; "
              "a policy decides when to stop.",
              "No paper: shipped code and docs, read in full at repo head c79510cc. Every quotation is grepped in that source.")
    # ---------------------------------------------------------------- left · the path of one request
    X0, X1 = 40, 640
    label(s, X0, 140, "THE PATH OF ONE REQUEST", INK, right=X1)
    steps = [
        (SLATE, "1 · enqueued", "its prefix is found on the storage tier (L3): a live query to the backend, every time"),
        (OURS_C, "2 · is the L3 hit long enough?", f"at least {fact(HC, '256 tokens')}, a fixed default; shorter is never read"),
        (IO_C, "3 · the read starts", "L3 into host DRAM, while the request waits in the queue"),
        (GPU_C, "4 · the scheduler reaches it", "a prefill batch is being formed and there is a free slot"),
        (OURS_C, "5 · the stop policy decides", "stop the read now, or keep the request waiting"),
    ]
    y = 156
    for i, (col, name, what) in enumerate(steps):
        rrect(s, 60, y, 560, 44, _blend(col, 0.10), stroke=col, sw=1.5, rx=8)
        fit(s, 76, y + 19, name, 12, right=290, fill=col, weight="bold")
        para(s, 290, y + 19, wrap(what, 290, 608, 11), 11, 14, 608, INK)
        if i < len(steps) - 1:
            arrow_v(s, 340, y + 44, y + 56, INK, 2, 5)
        y += 56
    rrect(s, 60, y + 4, 560, 44, _blend(GREEN, 0.10), stroke=GREEN, sw=1.5, rx=8)
    fit(s, 76, y + 23, "what landed is used, the rest is prefilled", 12, right=608, fill=GREEN, weight="bold")
    fit(s, 76, y + 39, "Lossless: a cut read loses time, never accuracy.", 11, right=608, fill=INK)
    y = quote_block(s, X0, y + 72, Q[5], 100, 11, 14, X1, MUTED, lead="Their design doc: ")
    quote_block(s, X0, y + 6, Q[1], 100, 11, 14, X1, MUTED, lead="And on step 2: ")
    # ---------------------------------------------------------------- right · the race, three ways
    BX0, BX1 = 680, 1240
    label(s, BX0, 140, "THE RACE, UNDER EACH STOP POLICY", INK, right=BX1)
    fit(s, BX1, 140, "SCHEMATIC, NOT THEIR DATA", 10, left=BX0 + 330, anchor="end", fill=MUTED, weight="bold")
    tx0, tx1 = 850, 1230          # the time axis
    t_slot, t_budget, t_done = 960, 1060, 1150
    rows_y = [184, 272, 360]
    for x, txt, col in ((t_slot, "slot free", GPU_C), (t_budget, "stopwatch", OURS_C), (t_done, "last page", IO_C)):
        s.line(x, 176, x, 428, col, 1.2)
        centered(s, x, 444, txt, 10, x - 50, x + 50, col, "bold")
    for (name, qi, what), ry in zip(HC_POLICIES, rows_y):
        fit(s, BX0, ry + 14, name, 12, right=tx0 - 8, fill=OURS_C, weight="bold")
        para(s, BX0, ry + 32, wrap(what, BX0, tx0 - 8, 10), 10, 13, tx0 - 8, INK)
        cut = {"best_effort": t_slot, "wait_complete": t_done}.get(name, t_budget)
        _hc_bar(s, tx0, cut, ry, 22, IO_C, "read from L3")
        if cut < t_done:                                   # the pages that were never read are prefilled
            _hc_bar(s, cut, t_done, ry + 28, 22, GPU_C, "prefill the rest")
        else:                                              # the request waits for the last page, then prefills its own tail
            s.dashed(t_slot, ry + 39, t_done, ry + 39, GPU_C, 2, 6, 4)
            fit(s, t_slot + 6, ry + 53, "request held", 10, right=t_budget - 4, fill=GPU_C)
    s.line(tx0, 432, tx1, 432, INK, 1.2)
    fit(s, tx1, 460, "time →", 10, left=tx1 - 60, anchor="end", fill=MUTED)
    y = para(s, BX0, 486, wrap(f"The stopwatch is {fact(HC, '2.0 s')} plus {fact(HC, '0.1 s')} per 1,024 tokens, at most {fact(HC, '30 s')}: "
                               "set from the token count, the same on every drive. The read moves in batches of "
                               f"{fact(HC, '128 pages')} and checks for a stop between batches; pages that land after the cut are freed.",
                               BX0, BX1, 11), 11, 14, BX1, INK)
    y = quote_block(s, BX0, y + 8, Q[2], 94, 11, 14, BX1, MUTED, lead="best_effort, in their words: ")
    quote_block(s, BX0, y + 6, Q[12], 94, 11, 14, BX1, MUTED, lead="The announcement: it can ")
    footer(s, 692, "The only shipped system that stops a storage read on the engine's state. The state is a free slot, not a price: figure 3.", 15)
    write(s, out)


def fig_hicache_evidence(out):
    Q = QUOTES[HC]
    s = Svg("SGLang HiCache: what ships (backends, write policy, L3 lookup), what the announcement reports (throughput and "
            "time-to-first-token against a smaller cache), and that the stop policy which reads the GPU is in no published run")
    deck_head(s, "hicache", 2, 3,
              "SGLang HiCache: what ships, what is reported, and what is never tested",
              "No paper and no controlled study: a subsystem of a production engine, an announcement with cluster numbers, "
              "and the project's own tests.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · what ships
    card(s, 40, top, 380, hgt, SLATE, tint=0.05)
    label(s, 62, top + 28, "WHAT SHIPS", SLATE, right=408)
    y = top + 52
    for b in ("a subsystem of the SGLang engine, switched on by a flag; GPU and host DRAM per instance, storage shared: "
              + q(*Q[0]),
              "storage backends: a local file backend, 3FS, Mooncake, NIXL (POSIX and GPUDirect Storage) and more; "
              "the file one is " + q(*Q[6]),
              "the storage tier is not tracked in the tree: " + q(*Q[7]) + ", so every lookup asks the backend",
              "stores: write-through by default, so every new block goes down to storage"):
        y = bullet(s, 62, y, b, 11, 15, 406) + 8
    para(s, 62, y + 10, wrap("Public code, the whole system.", 62, 406, 12, True), 12, 17, 406, GREEN, "bold")
    # ---------------------------------------------------------------- middle · what is reported
    MX0, MX1 = 450, 830
    card(s, MX0, top, 380, hgt, GPU_C, tint=0.05)
    label(s, MX0 + 22, top + 28, "WHAT IS REPORTED", GPU_C, right=MX1 - 10)
    rows = [(fact(HC, "6×"), "throughput, up to, in the project's announcement (3FS and Mooncake-over-RDMA clusters)"),
            (fact(HC, "80%"), "less time to first token, up to, same setups"),
            (fact(HC, "56%"), f"less, a partner's coding agent on Qwen3-Coder-480B, hit rate {fact(HC, '40% to 80%')}"),
            (fact(HC, "84%"), "less than full recompute on a hit, a partner's DeepSeek-R1 deployment")]
    y = top + 56
    for big, what in rows:
        fit(s, MX0 + 22, y + 8, big, 22, right=MX0 + 110, fill=GPU_C, weight="bold")
        para(s, MX0 + 116, y - 6, wrap(what, MX0 + 116, MX1 - 14, 11), 11, 14, MX1 - 14, INK)
        y += 62
    label(s, MX0 + 22, y + 10, "AGAINST WHAT", INK, right=MX1 - 10)
    y = para(s, MX0 + 22, y + 32, wrap("Every number compares a larger cache with a smaller one, or none. None compares one stop "
                                       "policy with another.", MX0 + 22, MX1 - 12, 12), 12, 17, MX1 - 12, INK)
    label(s, MX0 + 22, y + 22, "NEVER PUBLISHED", RED, right=MX1 - 10)
    para(s, MX0 + 22, y + 44, wrap("A single local drive. A drive under load. The three stop policies side by side.",
                                   MX0 + 22, MX1 - 12, 12, True), 12, 17, MX1 - 12, RED, "bold")
    # ---------------------------------------------------------------- right · the policy that reads the GPU
    RX0, RX1 = 860, 1240
    card(s, RX0, top, 380, hgt, OURS_C, tint=0.05)
    label(s, RX0 + 22, top + 28, "BEST_EFFORT, UNTESTED", OURS_C, right=RX1 - 10)
    y = top + 52
    for b in ("best_effort, the one policy that stops a read on the engine's state, is opt-in: timeout is the default",
              "the announcement's configurations use wait_complete and timeout; so do the docs' examples",
              "the project's own storage tests pin wait_complete, to make hits repeatable"):
        y = bullet(s, RX0 + 22, y, b, 11, 15, RX1 - 12) + 6
    label(s, RX0 + 22, y + 18, "IT DOES MEASURE THE TIER", INK, right=RX1 - 10)
    y = para(s, RX0 + 22, y + 40, wrap("The 3FS and Mooncake backends time every read and export the rate:", RX0 + 22, RX1 - 12, 11),
             11, 15, RX1 - 12, INK)
    y = quote_block(s, RX0 + 22, y + 2, Q[11], 56, 11, 15, RX1 - 12, MUTED)
    y = para(s, RX0 + 22, y + 6, wrap("A dashboard reads it. No policy does.", RX0 + 22, RX1 - 12, 11, True), 11, 15, RX1 - 12, INK, "bold")
    label(s, RX0 + 22, y + 18, "A RATE LIMIT, NOT A RATE", INK, right=RX1 - 10)
    y = quote_block(s, RX0 + 22, y + 40, Q[14], 56, 11, 15, RX1 - 12, MUTED, lead="Its docstring: ")
    y = para(s, RX0 + 22, y + 4, wrap(f"It caps prefetch at {fact(HC, 'half the host pool')}: host memory, not the drive. The next line:",
                                      RX0 + 22, RX1 - 12, 11), 11, 15, RX1 - 12, INK)
    quote_block(s, RX0 + 22, y + 2, Q[8], 56, 11, 15, RX1 - 12, OURS_C)
    footer(s, 692, "Shipped, documented and widely deployed, but the policy that makes it prior art for us is off by default and in no published run.", 15)
    write(s, out)


def fig_hicache_vs_ours(out):
    Q = QUOTES[HC]
    s = Svg("SGLang HiCache and us: both stop a storage read per request, losslessly, at scheduling time; HiCache on a readiness "
            "edge or a stopwatch, ours on a price of read against recompute measured while serving")
    deck_head(s, "hicache", 3, 3,
              "SGLang HiCache and us: a free slot, or a price",
              "The closest thing to our rule that anyone can install today. Same place in the path, a different question at it.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · the same place
    card(s, 40, top, 390, hgt, GREEN, tint=0.05)
    label(s, 62, top + 28, "THE SAME PLACE IN THE PATH", GREEN, right=418)
    y = top + 52
    for b in ("Per request, lossless: stop the storage read and let the engine recompute what did not arrive",
              "Decided on the engine's side, at the moment the scheduler takes the request",
              f"Its gate at {fact(HC, '256 tokens')} is LMCache's static decline knob in another engine: the token-size condition, shipped"):
        y = bullet(s, 62, y, b, 12, 17, 414) + 8
    label(s, 62, y + 22, "TWO SENTENCES WE RETIRED", RED, right=418)
    y = para(s, 62, y + 44, wrap("‘No one puts the GPU's state on the load path.’ HiCache does, with best_effort. "
                                 "‘No one measures the tier.’ Its 3FS and Mooncake backends do, per read. We never say either.", 62, 414, 12, True),
             12, 17, 414, RED, "bold")
    label(s, 62, y + 22, "WHAT WE SAY INSTEAD", INK, right=418)
    flow(s, 62, y + 44, "No shipped system puts a measured tier rate into the decision. Ours weighs the read against the "
                        "recompute for each hit, from what the drive shows while serving, and prices the decision against a "
                        "clairvoyant bound.", 12, 17, 414, INK, "bold")
    # ---------------------------------------------------------------- middle · what each one reads at the decision
    MX0, MX1 = 460, 820
    card(s, MX0, top, 360, hgt, OURS_C, tint=0.05)
    label(s, MX0 + 20, top + 28, "WHAT EACH ONE READS", OURS_C, right=MX1 - 10)
    fit(s, MX0 + 20, top + 58, "HiCache", 12, right=MX1 - 10, fill=SLATE, weight="bold")
    y = top + 70
    for txt in ("is there a free slot?  yes / no",
                f"has {fact(HC, '2.0 s')} + {fact(HC, '0.1 s')} per 1,024 tokens passed?",
                f"is the hit at least {fact(HC, '256 tokens')}?"):
        rrect(s, MX0 + 20, y, 320, 28, _blend(SLATE, 0.10), stroke=SLATE, sw=1.2, rx=6)
        fit(s, MX0 + 30, y + 18, txt, 11, right=MX0 + 336, fill=INK)
        y += 34
    fit(s, MX0 + 20, y + 20, "ours", 12, right=MX1 - 10, fill=OURS_C, weight="bold")
    y += 32
    for txt in ("the bytes already queued on the drive", "the rate the drive is delivering now", "this hit's prefill cost"):
        rrect(s, MX0 + 20, y, 320, 28, _blend(OURS_C, 0.10), stroke=OURS_C, sw=1.2, rx=6)
        fit(s, MX0 + 30, y + 18, txt, 11, right=MX0 + 336, fill=INK)
        y += 34
    y = para(s, MX0 + 20, y + 14, wrap("An edge, a stopwatch and a length; against two measurements and a cost. Nothing on "
                                       "HiCache's side prices the read or the recompute.", MX0 + 20, MX1 - 12, 11), 11, 14, MX1 - 12, INK)
    label(s, MX0 + 20, y + 20, "THEIR OWN TODO NOTES", OURS_C, right=MX1 - 10)
    y += 40
    for qi in (8, 9, 10):
        y = quote_block(s, MX0 + 20, y, Q[qi], 56, 11, 14, MX1 - 12, MUTED) + 4
    # ---------------------------------------------------------------- right · axis by axis
    pairs_card(s, 850, top, 390, hgt, "HICACHE VS OURS, BY AXIS", OURS_C, HC_AXES, "HiCache", SLATE)
    footer(s, 692, "HiCache stops a read when the GPU is ready; we decide whether the read is worth it. The day its rate-limit todo lands, re-read it.", 15)
    write(s, out)


# ============================================================== 04  CacheFlow
CF = "cacheflow-2604.25080.pdf"


def pairs_card(s, x, top, w, h, title, col, rows, a_name, a_col, b_name="ours", b_col=None):
    """A card of 'heading / a: … / b: …' rows — what one work has beside what we do."""
    card(s, x, top, w, h, col, tint=0.05)
    label(s, x + 22, top + 28, title, col, right=x + w - 12)
    y = top + 52
    for heading, theirs, ours in rows:
        fit(s, x + 22, y, heading, 13, right=x + w - 12, fill=INK, weight="bold")
        y += 18
        y = _pair(s, x + 22, y, a_name, theirs, a_col, x + w - 14)
        y = _pair(s, x + 22, y, b_name, ours, b_col or OURS_C, x + w - 14) + 12
    return y


def _mini_tokens(s, x, y, w):
    """Cake's axis in miniature: six chunks, the GPU from the front, storage from the back."""
    n, gap = 6, 5
    cw = (w - (n - 1) * gap) / n
    split = chunk_strip(s, x, y, n, cw, gap, 34, 2, GPU_C, IO_C, size=10)
    fit(s, x, y - 24, "GPU recomputes from the front", 11, right=x + w, fill=GPU_C, weight="bold")
    arrow_h(s, x + 6, split - 4, y - 10, GPU_C, 2.5, 7)
    arrow_h(s, x + w - 6, split + 4, y + 44, IO_C, 2.5, 7)
    fit(s, x + w, y + 66, "storage loads from the back", 11, left=x, anchor="end", fill=IO_C, weight="bold")
    s.dashed(split, y - 16, split, y + 50, OURS_C, 2, 5, 3)


def _mini_layers(s, x, y, w):
    """The same two pointers over the layers: the GPU recomputes bottom-up, storage loads top-down."""
    n, bh, gap = 6, 20, 4
    bx, bw = x + 100, w - 200
    names = {0: "layer 0", 1: "layer 1", 2: "layer 2", 3: "…", 4: "…", 5: "layer L−1"}
    for i in range(n):                              # drawn top-down; the top box is the last layer
        li = n - 1 - i
        col = GPU_C if li < 2 else IO_C
        yy = y + i * (bh + gap)
        rrect(s, bx, yy, bw, bh, _blend(col, 0.16), stroke=col, sw=1.5, rx=4)
        centered(s, bx + bw / 2, yy + 14, names[li], 10, bx, bx + bw, col, "bold")
    bottom = y + n * (bh + gap) - gap
    arrow_v(s, bx - 22, bottom, y + 2 * (bh + gap) + 4, GPU_C, 2.5, 7)
    fit(s, bx - 32, bottom - 12, "GPU", 11, left=x, anchor="end", fill=GPU_C, weight="bold")
    fit(s, bx - 32, bottom + 2, "bottom-up", 10, left=x, anchor="end", fill=GPU_C)
    arrow_v(s, bx + bw + 22, y, y + 4 * (bh + gap) - 8, IO_C, 2.5, 7)
    fit(s, bx + bw + 32, y + 10, "storage", 11, right=x + w, fill=IO_C, weight="bold")
    fit(s, bx + bw + 32, y + 24, "top-down", 10, right=x + w, fill=IO_C)
    return bottom


def _mini_gpus(s, x, y, w):
    """Pipeline stages restoring their own shard at once, handed the small boundary activation."""
    n, gap = 3, 30
    bw = (w - (n - 1) * gap) / n
    for i in range(n):
        bx = x + i * (bw + gap)
        rrect(s, bx, y, bw, 70, _blend(PURPLE, 0.10), stroke=PURPLE, sw=1.5, rx=6)
        centered(s, bx + bw / 2, y + 24, f"GPU {i + 1}", 12, bx, bx + bw, PURPLE, "bold")
        centered(s, bx + bw / 2, y + 42, "its own layers", 10, bx, bx + bw, INK)
        centered(s, bx + bw / 2, y + 58, "restores itself", 10, bx, bx + bw, MUTED)
        if i < n - 1:
            arrow_h(s, bx + bw + 3, bx + bw + gap - 3, y + 35, SLATE, 2, 6)
    centered(s, x + w / 2, y + 94, "the small activation entering each stage is saved instead of its KV", 10, x, x + w, MUTED)


def fig_cacheflow_idea(out):
    Q = QUOTES[CF]
    s = Svg("CacheFlow in one picture: Cake's two pointers applied to tokens, layers and GPUs at once, a scheduler that "
            "hands the I/O link to the request with the most left to restore, and a bound on paper")
    deck_head(s, "cacheflow", 1, 3,
              "CacheFlow: the split on three axes, and a scheduler for the whole batch",
              "Cake's two pointers applied to tokens, layers and GPUs at once — and the I/O link handed out across the "
              "requests of a batch.",
              "On vLLM + LMCache, like Cake. Still no decision whether to load: every request always uses both the GPU "
              "and the link.")
    panels = [("1 · TOKENS — CAKE'S AXIS", GPU_C), ("2 · LAYERS — NEW HERE", IO_C), ("3 · GPUs — NEW HERE", PURPLE)]
    for i, (title, col) in enumerate(panels):
        x = 40 + i * 410
        card(s, x, 120, 380, 290, col, tint=0.04)
        label(s, x + 22, 148, title, col, right=x + 368)
    x, R = 62, 62 + 336
    _mini_tokens(s, x, 200, 336)
    para(s, x, 296, ["512-token chunks, meeting in the middle:", "Cake's mechanism (figure 1a), kept unchanged."],
         11, lh=14, right=R, fill=INK)
    quote_block(s, x, 332, Q[2], 56, 11, 14, R, MUTED)
    x, R = 472, 472 + 336
    _mini_layers(s, x, 168, 336)
    para(s, x, 336, ["The same two pointers, now over the layers: the GPU", "recomputes the lower layers while the upper layers' KV loads."],
         11, lh=14, right=R, fill=INK)
    quote_block(s, x, 372, Q[3], 56, 11, 14, R, MUTED)
    x, R = 882, 882 + 336
    _mini_gpus(s, x, 176, 336)
    para(s, x, 300, ["Each GPU restores its own layers at the same time,", "so S pipeline stages divide the time by S."],
         11, lh=14, right=R, fill=INK)
    quote_block(s, x, 336, Q[4], 56, 11, 14, R, MUTED)
    # ---------------------------------------------------------------- the scheduler
    card(s, 40, 430, 600, 210, IO_C, tint=0.05)
    label(s, 62, 458, "THE SCHEDULER — WHO GETS THE LINK NEXT", IO_C, right=630)
    lens = [340, 250, 160, 90]
    for i, ln in enumerate(lens):
        y = 474 + i * 22
        fit(s, 62, y + 11, "request " + "ABCD"[i], 10, right=130, fill=MUTED)
        rrect(s, 132, y, ln, 14, _blend(SLATE, 0.35 if i else 0.6), rx=3)
    rrect(s, 484, 470, 130, 22, IO_C, rx=6)
    centered(s, 549, 485, "the link goes here", 11, 484, 614, "#ffffff", "bold")
    fit(s, 132, 574, "how much is still left to restore →", 10, right=400, fill=MUTED)
    para(s, 62, 596, ["Each request keeps its own two pointers. At every step the one link goes to the request",
                      "with the most left to restore; every request's GPU pointer keeps advancing meanwhile."],
         11, lh=14, right=630, fill=INK)
    quote_block(s, 62, 630, Q[5], 95, 11, 14, 630, MUTED)
    # ---------------------------------------------------------------- the bound
    card(s, 670, 430, 570, 210, GREEN, tint=0.05)
    label(s, 692, 458, "THE BOUND — ON PAPER", GREEN, right=1230)
    fit(s, 692, 484, "Split each request so that both arms finish together:", 12, right=1230, fill=INK)
    fit(s, 692, 508, "T* = T_compute × T_load / (T_compute + T_load)", 14, right=1230, fill=GREEN, weight="bold")
    quote_block(s, 692, 530, Q[6], 95, 11, 14, 1230, MUTED)
    para(s, 692, 552, ["Never above the better single resource; S pipeline stages divide it by S. It assumes a link",
                       "whose speed is known and fixed, so the load time is a constant times the bytes."],
         11, lh=14, right=1230, fill=INK)
    fit(s, 692, 592, "Token-wise or layer-wise? A length threshold, profiled offline per machine:", 11, right=1230, fill=INK)
    quote_block(s, 692, 608, Q[7], 95, 11, 14, 1230, MUTED, lead="the threshold ")
    footer(s, 692, "Everything here decides how to split a request and who gets the link next. Nothing decides whether to touch the link at all.", 15)
    write(s, out)


# ============================================================== 04b  CacheFlow: what it built, showed
UTIL = [("vLLM", "91%", "idle"), ("LMCache", "10%", "saturated"), ("CacheFlow", "88%", "78%")]   # Figure 5, in the text


def fig_cacheflow_evidence(out):
    Q = QUOTES[CF]
    s = Svg("CacheFlow: what was built, how the I/O link was set, the headline, and the utilisation numbers")
    deck_head(s, "cacheflow", 2, 3,
              "CacheFlow: what was built, how the link was set, what it reports",
              "Every number is the paper's own: setup §4.1 · headline abstract · utilisation Figure 5 · batch sizes "
              "Figure 10. A preprint, April 2026.")
    top, hgt, cw = 104, 300, 380
    cols = [(40, GPU_C, "WHAT THEY BUILT"), (450, IO_C, "THE LINK: ONE FIXED NUMBER"), (860, GREEN, "THE HEADLINE")]
    for x, col, title in cols:
        card(s, x, top, cw, hgt, col, tint=0.05)
        label(s, x + 22, top + 28, title, col, right=x + cw - 12)
    x, R = 62, 40 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "On vLLM + LMCache, like Cake; no change to the model or the application", 12, 17, R) + 6
    y = bullet(s, x, y, f"Baselines: vLLM prefill (compute-only), SGLang HiCache, LMCache {fact(CF, 'v0.3.1')} (load-only), Cake", 12, 17, R) + 6
    y = bullet(s, x, y, "Models: Qwen3-8B, Qwen3-30B-A3B (MoE), Llama-3.1-8B · workloads: LMSys-Chat, WildChat, SWE-Bench", 12, 17, R) + 6
    y = bullet(s, x, y, f"GPUs: L40S, A100, H100 · {fact(CF, '512-token')} chunks", 12, 17, R) + 6
    bullet(s, x, y, "Code: none stated in the paper", 12, 17, R, RED)
    x, R = 472, 450 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "The I/O side is a link set to one of three speeds, " + q(*Q[8]) + ", standing for InfiniBand, an SSD's read speed and cloud inter-node bandwidth", 12, 17, R) + 6
    y = bullet(s, x, y, q(*Q[9]) + " — the slowest, where loading alone can lose to recompute", 12, 17, R) + 6
    y = bullet(s, x, y, "No SSD is touched and nothing is written; the link's speed does not change with the load on it", 12, 17, R) + 6
    bullet(s, x, y, "Whether a request should use the link at all is never asked", 12, 17, R)
    x, R = 882, 860 + cw - 16
    fit(s, x, top + 84, fact(CF, "10%–62%"), 28, right=R, fill=GREEN, weight="bold")
    para(s, x, top + 106, ["lower TTFT than the best existing system,", "across models, workloads and hardware (abstract)"],
         11, lh=14, right=R, fill=INK)
    y = top + 146
    y = bullet(s, x, y, f"{fact(CF, '1.6×–2.6×')} lower TTFT than vLLM as the batch grows from 2 to 8 (Figure 10: L40S, Llama-3.1-8B)", 12, 17, R) + 6
    y = bullet(s, x, y, "The gain grows with the batch — the scheduler's contribution", 12, 17, R) + 6
    bullet(s, x, y, "Compared against Cake directly: CacheFlow is the newer of the two on the same stack", 12, 17, R)
    # ---------------------------------------------------------------- utilisation
    label(s, 40, 440, "UTILISATION DURING RESTORATION (FIG. 5)", INK, right=760)
    base, scale, bw = 626, 1.15, 44
    s.line(60, base, 640, base, INK, 1.5)
    for k, (name, col) in enumerate([("GPU busy", GPU_C), ("link busy", IO_C)]):
        rrect(s, 470 + k * 90, 458, 12, 12, col, rx=2)
        fit(s, 488 + k * 90, 469, name, 11, right=640, fill=INK)
    for gi, (name, gpu, io) in enumerate(UTIL):
        x = 90 + gi * 200
        for k, (val, col) in enumerate([(gpu, GPU_C), (io, IO_C)]):
            bx = x + k * (bw + 8)
            if val.endswith("%"):
                h = float(fact(CF, val).rstrip("%")) * scale
                rrect(s, bx, base - h, bw, h, col, rx=3)
                centered(s, bx + bw / 2, base - h - 6, val, 11, bx - 10, bx + bw + 10, col, "bold")
            else:                                          # the paper gives a word, not a number
                h = 100 * scale if val == "saturated" else 6
                rrect(s, bx, base - h, bw, h, _blend(col, 0.12), stroke=col, sw=1.5, rx=3)
                centered(s, bx + bw / 2, base - h - 6, val, 11, bx - 14, bx + bw + 14, col, "bold")
        centered(s, x + bw + 4, base + 18, name, 11, x - 20, x + 2 * bw + 28, INK, "bold")
    card(s, 660, 458, 580, 192, GPU_C, tint=0.05)
    label(s, 682, 482, "IN THEIR WORDS (§4.2)", GPU_C, right=1230)
    quote_block(s, 682, 506, Q[10], 66, 12, 17, 1228)
    footer(s, 692, "By design the link stays busy. On a link whose speed does not depend on load, that is the right goal; on a real drive, it is the regime our gate exists for.", 14)
    write(s, out)


# ============================================================== 04c  CacheFlow: where we differ
CF_ASSUMES = [   # heading, what CacheFlow has, what we do
    ("the link", "one fixed, known bandwidth: the load time is a constant times the bytes",
     "a drive whose delivered rate depends on the load we put on it: the load time is not a constant"),
    ("the bound", "the harmonic mean, on paper; the paper reports no comparison against an oracle",
     "a clairvoyant gate measured in the same run, on the real tier"),
    ("misses and writes", "none: a link, no device, nothing stored",
     "the store path runs beside the reads"),
    ("the workload", "batches of 2 to 8 on one link nobody else is using",
     "many requests on one box; the drive is shared by all of them"),
    ("code", "none stated", "on LMCache's public code"),
]


TIMELINE = [   # when, what, colour — the compute/load line on LMCache, and what LMCache itself ships
    ("Oct 2024", "Cake — the split on tokens (ICML 2025)", GPU_C),
    ("Apr 2026", "CacheFlow — the split on three axes, plus the batch scheduler (preprint)", PURPLE),
    ("Sep 2026", "LMCache v0.5.5rc3 — ships neither, and has no way to decline a hit (checked 2026-09-02)", IO_C),
]


def fig_cacheflow_vs_ours(out):
    Q = QUOTES[CF]
    s = Svg("Where we differ from CacheFlow: it allocates the I/O link across a batch and never withholds it; we decide "
            "per hit whether the drive should be touched at all. Gate first, split second.")
    deck_head(s, "cacheflow", 3, 3,
              "CacheFlow and us: allocate the link, or decide whether to touch it",
              "The closest published work to our LMCache gap. It shares our stack and our problem statement, and asks "
              "a different question of the link.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · what it shares with us
    card(s, 40, top, 390, hgt, GPU_C, tint=0.05)
    label(s, 62, top + 28, "WHAT IT SHARES WITH US", GPU_C, right=418)
    y = top + 52
    y = bullet(s, 62, y, "The stack: vLLM + LMCache, the system we build on", 12, 17, 414) + 8
    y = bullet(s, 62, y, "The problem statement — earlier work " + q(*Q[0]) + " and " + q(*Q[11]), 12, 17, 414) + 8
    y = bullet(s, 62, y, "That per-request thinking is not enough: contention across the batch is " + q(*Q[1]), 12, 17, 414) + 8
    y = bullet(s, 62, y, "A bound, stated on paper — the first in this line to state one", 12, 17, 414) + 8
    y = bullet(s, 62, y, "The 10 Gbps default: the regime where loading alone can lose, which is where our decision lives", 12, 17, 414) + 8
    y = flow(s, 62, y + 10, "So the disagreement is not about the problem. It is about which question to ask of the link.",
             12, 17, 414, INK, "bold")
    label(s, 62, y + 26, "WHERE THIS LINE STANDS", INK, right=418)
    for i, (when, what, col) in enumerate(TIMELINE):
        yy = y + 46 + i * 40
        fit(s, 62, yy, when, 11, right=140, fill=col, weight="bold")
        para(s, 142, yy, wrap(what, 142, 414, 11), 11, 14, 414, INK)
    # ---------------------------------------------------------------- middle · the two questions
    MX0, MX1 = 460, 820
    card(s, MX0, top, 360, 250, GPU_C, tint=0.04)
    label(s, MX0 + 20, top + 28, "CACHEFLOW ASKS", GPU_C, right=MX1 - 10)
    para(s, MX0 + 20, top + 52, ["how to split each request between GPU and link,", "and which request gets the link next"],
         12, lh=17, right=MX1 - 10, fill=INK, weight="bold")
    for i, nm in enumerate("ABC"):
        yy = top + 108 + i * 28
        rrect(s, MX0 + 20, yy, 96, 20, _blend(SLATE, 0.30), rx=4)
        centered(s, MX0 + 68, yy + 14, f"request {nm}", 10, MX0 + 20, MX0 + 116, INK)
        arrow_h(s, MX0 + 122, MX0 + 196, yy + 10, SLATE, 1.5, 5)
    rrect(s, MX0 + 204, top + 112, 136, 64, _blend(IO_C, 0.12), stroke=IO_C, sw=2, rx=8)
    centered(s, MX0 + 272, top + 140, "the link", 14, MX0 + 204, MX0 + 340, IO_C, "bold")
    centered(s, MX0 + 272, top + 160, "always in use", 11, MX0 + 204, MX0 + 340, IO_C)
    fit(s, MX0 + 20, top + 222, f"never withheld: {fact(CF, '78%')} busy by design", 11, right=MX1 - 10, fill=MUTED)
    card(s, MX0, top + 270, 360, 280, OURS_C, tint=0.05)
    label(s, MX0 + 20, top + 298, "OURS ASKS", OURS_C, right=MX1 - 10)
    para(s, MX0 + 20, top + 322, ["should this hit touch the drive at all,", "right now?"],
         12, lh=17, right=MX1 - 10, fill=INK, weight="bold")
    rrect(s, MX0 + 20, top + 362, 120, 44, _blend(IO_C, 0.10), stroke=IO_C, sw=1.5, rx=6)
    centered(s, MX0 + 80, top + 388, "a disk hit", 12, MX0 + 20, MX0 + 140, IO_C, "bold")
    arrow_h(s, MX0 + 146, MX0 + 170, top + 374, GREEN, 2, 6)
    arrow_h(s, MX0 + 146, MX0 + 170, top + 396, RED, 2, 6)
    rrect(s, MX0 + 176, top + 358, 164, 30, _blend(GREEN, 0.10), stroke=GREEN, sw=1.5, rx=6)
    centered(s, MX0 + 258, top + 377, "yes: load it, then split it", 10, MX0 + 176, MX0 + 340, GREEN, "bold")
    rrect(s, MX0 + 176, top + 392, 164, 30, _blend(RED, 0.10), stroke=RED, sw=1.5, rx=6)
    centered(s, MX0 + 258, top + 411, "no: recompute, drive untouched", 10, MX0 + 176, MX0 + 340, RED, "bold")
    para(s, MX0 + 20, top + 452, ["Gate first, split second: the two compose.", "Ours decides whether the tier is used;",
                                  "CacheFlow's split lowers the time once it is."], 12, lh=17, right=MX1 - 10, fill=INK)
    # ---------------------------------------------------------------- right · what the bound assumes
    pairs_card(s, 850, top, 390, hgt, "WHAT THE BOUND ASSUMES", OURS_C, CF_ASSUMES, "CacheFlow", GPU_C)
    footer(s, 692, "Gate first, split second: CacheFlow lowers the floor once the tier is used; our rule decides whether it is used at all.", 15)
    write(s, out)


# ============================================================== 05  MTDS
MT = "mtds-s40747-025-02200-4.pdf"
POLICIES = [   # name, colour, what it means, said in one line each
    ("Full Load", GREEN, "every token matches, and loading beats recomputing → load it all, skip the prefill"),
    ("Partial Load", AMBER, "a prefix matches, and loading that prefix beats recomputing it → load the prefix, prefill the rest"),
    ("No Load", RED, None),                     # the paper's own words, filled in below
]


def fig_mtds_idea(out):
    Q = QUOTES[MT]
    s = Svg("MTDS in one picture: a loader at the framework door classifies every request as Full Load, Partial Load or "
            "No Load by whether loading its saved KV beats recomputing it; the decision follows their Fig. 6 curve")
    deck_head(s, "mtds", 1, 3,
              "MTDS: the one work that declines a hit — load, load part, or recompute",
              "Four small GPUs, DRAM and an SSD in one edge box. A loader at the framework door asks, per request: "
              "does loading the saved KV beat recomputing it?",
              f"Their motivation: on one A10, LLaMA-8B takes up to {fact(MT, '12 s')} to the first token without reuse — "
              "and loading a saved KV over a busy PCIe bus can be slower still.")
    # ---------------------------------------------------------------- left · the three policies
    X0, X1 = 40, 640
    label(s, X0, 140, "THE THREE POLICIES, CHOSEN PER REQUEST", INK, right=X1)
    rrect(s, 60, 156, 190, 40, _blend(SLATE, 0.12), stroke=SLATE, sw=1.5, rx=8)
    centered(s, 155, 181, "a request arrives", 13, 60, 250, INK, "bold")
    arrow_h(s, 254, 286, 176, INK, 2, 6)
    rrect(s, 290, 156, 330, 40, _blend(PURPLE, 0.10), stroke=PURPLE, sw=1.5, rx=8)
    centered(s, 455, 181, "match its tokens against the KV database in DRAM", 12, 290, 620, PURPLE, "bold")
    arrow_v(s, 455, 196, 222, INK, 2, 6)
    for i, (name, col, what) in enumerate(POLICIES):
        y = 224 + i * 88
        rrect(s, 60, y, 560, 78, _blend(col, 0.08), stroke=col, sw=1.5, rx=8)
        fit(s, 76, y + 24, f"Policy #{i + 1} · {name}", 14, right=600, fill=col, weight="bold")
        if what is None:
            lines = wrap("no match, or " + q(*Q[0]) + " → " + q(*Q[1]), 76, 604, 11)
        else:
            lines = wrap(what, 76, 604, 11)
        para(s, 76, y + 44, lines, 11, 14, 604, INK)
    quote_block(s, X0, 506, Q[2], 96, 11, 14, X1, MUTED, lead="Why decide at all: ")
    para(s, X0, 540, ["Lossless either way: the KV stays where it is when the GPU recomputes."], 11, lh=14, right=X1, fill=INK, weight="bold")
    para(s, X0, 566, ["With several matching prefix lengths, the loader picks the one closest to the best point, NoT2:",
                      "it chooses how much to load, not only whether."], 11, lh=14, right=X1, fill=INK)
    # ---------------------------------------------------------------- right · what the decision looks at
    BX0, BX1 = 680, 1240
    label(s, BX0, 140, "WHAT THE DECISION LOOKS AT — THEIR FIG. 6", INK, right=BX1)
    ox, oy, tx, ty = 730, 410, 1210, 160
    span = tx - ox

    def L(t):                                        # recompute time: linear in reused tokens
        return oy - 15 - 170 * t

    def C(t):                                        # load time: slow, then fast
        return oy - 40 - 230 * t ** 2.5

    n1, n3, tmax = 0.165, 0.70, 0.95                 # where L and C cross, for these two shapes
    for a, b, col, name in [(0, n1, RED, "recompute"), (n1, n3, GREEN, "load"), (n3, tmax, RED, "recompute")]:
        s.rect(ox + a * span, ty + 5, (b - a) * span, oy - ty - 6, _blend(col, 0.07))
        centered(s, ox + (a + b) / 2 * span, ty + 22, name, 11, ox + a * span - 6, ox + b * span + 6, col, "bold")
    s.line(ox, oy, tx + 6, oy, INK, 1.5)
    s.line(ox, oy, ox, ty - 6, INK, 1.5)
    steps = 40
    polyline(s, [(ox + (i / steps) * tmax * span, L((i / steps) * tmax)) for i in range(steps + 1)], GPU_C, 3)
    polyline(s, [(ox + (i / steps) * tmax * span, C((i / steps) * tmax)) for i in range(steps + 1)], IO_C, 3)
    for t, name in [(n1, "NoT1"), (n3, "NoT3")]:
        s.dashed(ox + t * span, ty + 5, ox + t * span, oy, OURS_C, 1.5, 5, 3)
        centered(s, ox + t * span, oy + 16, name, 10, ox + t * span - 20, ox + t * span + 20, OURS_C, "bold")
    fit(s, 1060, 206, "load time: slow, then fast", 11, left=ox, anchor="end", fill=IO_C, weight="bold")
    fit(s, 940, 302, "recompute time: linear", 11, left=ox, anchor="end", fill=GPU_C, weight="bold")
    fit(s, ox - 8, ty + 4, "time", 10, left=BX0, anchor="end", fill=MUTED)
    centered(s, (ox + tx) / 2, oy + 34, "reusable (cache-hit) tokens in the request →", 11, ox, tx, MUTED)
    fit(s, tx, oy + 50, "schematic of their figure: the shapes and the two crossings, not their data", 10, left=ox, anchor="end", fill=MUTED)
    quote_block(s, BX0, 484, Q[3], 92, 11, 14, BX1, MUTED, lead="Their observation: ")
    para(s, BX0, 522, ["Cold start, no history: a formula — recompute time saved against bytes ÷ PCIe bandwidth (Eq. 9).",
                       "With history: the recorded load and recompute times of that request."], 11, lh=14, right=BX1, fill=INK)
    quote_block(s, BX0, 556, Q[4], 92, 11, 14, BX1, MUTED, lead="Their own caveat on the formula: it ")
    footer(s, 692, "This is the decision itself, published and peer-reviewed: per request, load, load part, or recompute. Which hop it prices, and from what, is the next figure.", 14)
    write(s, out)


# ============================================================== 05b  MTDS: what it built, showed
def fig_mtds_evidence(out):
    Q = QUOTES[MT]
    s = Svg("MTDS: what was built, which hop the loader prices (DRAM to GPU over PCIe, never the SSD), the headline "
            "and who it is credited to, their view of LMCache and Mooncake, and their own ablation")
    deck_head(s, "mtds", 2, 3,
              "MTDS: what was built, which hop it prices, what it reports",
              "Every number is the paper's own: testbed and models (Evaluation) · the hop (Fig. 5, Eq. 9) · headline "
              "(abstract, Fig. 9a) · ablation (Fig. 14).")
    top, hgt, cw = 104, 300, 380
    cols = [(40, GPU_C, "WHAT THEY BUILT"), (450, IO_C, "THE HOP IT PRICES: DRAM→GPU"), (860, GREEN, "THE HEADLINE")]
    for x, col, title in cols:
        card(s, x, top, cw, hgt, col, tint=0.05)
        label(s, x + 22, top + 28, title, col, right=x + cw - 12)
    x, R = 62, 40 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "On vLLM (PyTorch and Python); compared with stock vLLM offloading, Mooncake and LMCache", 12, 17, R) + 6
    y = bullet(s, x, y, f"Testbed: {fact(MT, '4× NVIDIA A10')} ({fact(MT, '24 GB')} each), {fact(MT, '64 GB DRAM')}, a {fact(MT, '2 TB SSD')}, PCIe Gen4 — an edge box", 12, 17, R) + 6
    y = bullet(s, x, y, "Models: GPT-2 1.5B, LLaMA-2 7B, LLaMA-3 8B, Qwen-3 14B · workloads: ShareGPT with Poisson arrivals, and a random dataset", 12, 17, R) + 6
    y = bullet(s, x, y, "Peer-reviewed: Complex & Intelligent Systems, January 2026", 12, 17, R) + 6
    bullet(s, x, y, "Code: none published (the datasets only)", 12, 17, R, RED)
    x, R = 472, 450 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "The loader's world is DRAM to GPU over PCIe: a Full Load fires when a request " + q(*Q[5]), 12, 17, R) + 6
    y = bullet(s, x, y, "The bandwidth in its formula is " + q(*Q[6]), 12, 17, R) + 6
    y = bullet(s, x, y, "The SSD is where cold entries go: " + q(*Q[7]) + " — no SSD read time, bandwidth or hit enters the decision anywhere in the paper", 12, 17, R) + 6
    bullet(s, x, y, f"Their own numbers for the box: the SSD reads at around {fact(MT, '7.8 GB/s')}; PCIe Gen4 ×16 tops out at {fact(MT, '32 GB/s')}", 12, 17, R)
    x, R = 882, 860 + cw - 16
    fit(s, x, top + 84, fact(MT, "25–31%"), 30, right=x + 110, fill=GREEN, weight="bold")
    para(s, x + 114, top + 70, ["lower TTFT than stock vLLM", "with offloading (Fig. 9a)"], 12, lh=16, right=R, fill=INK)
    y = top + 112
    y = bullet(s, x, y, f"Active (DRAM) hit rate up by {fact(MT, 'more than 20%')}", 12, 17, R) + 6
    y = bullet(s, x, y, "Credited by the authors to hit rate, not to the decision: " + q(*Q[8]), 12, 17, R) + 6
    bullet(s, x, y, "The loader is isolated in one ablation only (Fig. 14), which reports no number in the text", 12, 17, R)
    # ---------------------------------------------------------------- their view of the incumbents
    card(s, 40, 430, 590, 220, PURPLE, tint=0.05)
    label(s, 62, 458, "THEIR VIEW OF LMCACHE AND MOONCAKE", PURPLE, right=618)
    y = quote_block(s, 62, 484, Q[9], 72, 12, 17, 616, INK, lead="Both offload to DRAM, but ")
    y = quote_block(s, 62, y + 6, Q[10], 72, 12, 17, 616, INK, lead="and where they can recompute, ")
    para(s, 62, y + 14, wrap("Independent, peer-reviewed confirmation of the gap the 09-03 deck showed in LMCache's own words: "
                             "the incumbents ship no rule that declines a hit.", 62, 616, 11, True), 11, 14, 616, INK, "bold")
    # ---------------------------------------------------------------- their own ablation
    card(s, 650, 430, 590, 220, IO_C, tint=0.05)
    label(s, 672, 458, "THEIR ABLATION, AND ITS LIMIT", IO_C, right=1228)
    fit(s, 672, 480, "match ratio α of the requests, from 0 to 1 (Fig. 14, LLaMA-2 7B) — boundaries illustrative", 10, right=1228, fill=MUTED)
    segs = [(0.0, 0.22, RED, "recompute"), (0.22, 0.78, GREEN, "load"), (0.78, 1.0, RED, "recompute again")]
    for a, b, col, name in segs:
        rrect(s, 672 + a * 546, 488, (b - a) * 546 - 2, 20, _blend(col, 0.25), rx=3)
        centered(s, 672 + (a + b) / 2 * 546, 502, name, 10, 672 + a * 546 - 6, 672 + b * 546 + 6, col, "bold")
    y = quote_block(s, 672, 530, Q[11], 74, 12, 17, 1228, INK)
    y = quote_block(s, 672, y + 6, Q[12], 74, 12, 17, 1228, INK, lead="and the limit: ")
    footer(s, 692, "The decision is real and it wins — on the DRAM hop of a four-GPU edge box, with its own value never separated from the hit rate it rides on.", 14)
    write(s, out)


# ============================================================== 05c  MTDS: where we differ
MT_AXES = [   # heading, MTDS, ours
    ("the hop", "DRAM → GPU over PCIe; the SSD never enters the cost model",
     "the SSD → GPU path, the hop where fetching loses more often"),
    ("the signal", "this request's bytes over nominal PCIe bandwidth, then its recorded load time",
     "what the drive is doing now: bytes in flight on the disk path, its read rate"),
    ("what it is worth", "25–31% credited to hit rate; the loader's own value never separated",
     "priced against a clairvoyant gate in the same run"),
    ("the drive", "an eviction sink behind DRAM on a four-GPU edge box",
     "a consumer NVMe at a working footprint, reads contending with the store stream"),
    ("code", "none (datasets only); its Eq. 9 rule is a few lines — runnable as an arm beside ours",
     "on LMCache's public code"),
]


def fig_mtds_vs_ours(out):
    Q = QUOTES[MT]
    s = Svg("Where we differ from MTDS: the same decision, priced on a different hop from a different signal — a "
            "measurement of the drive at this moment instead of a per-request estimate — and priced against a bound")
    deck_head(s, "mtds", 3, 3,
              "MTDS and us: the same decision, a different hop, a different signal",
              "The nearest neighbour on the decision axis. We do not claim the decision; we claim where it looks, "
              "which hop it prices, and what it is worth.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · the same decision
    card(s, 40, top, 390, hgt, GREEN, tint=0.05)
    label(s, 62, top + 28, "THE SAME DECISION", GREEN, right=418)
    y = top + 52
    y = bullet(s, 62, y, "MTDS's Full / Partial / No Load is our report-the-hit / report-a-miss: per request, lossless, "
                         "on vLLM, the KV left where it is when the GPU recomputes", 12, 17, 414) + 8
    y = bullet(s, 62, y, "Its motivation is ours — " + q(*Q[2]), 12, 17, 414) + 8
    y = bullet(s, 62, y, "It is peer-reviewed and it reports a win, so the decision is no longer a hypothesis", 12, 17, 414) + 8
    label(s, 62, y + 22, "A SENTENCE WE RETIRED", RED, right=418)
    y = para(s, 62, y + 44, wrap("‘No one decides whether a hit is worth taking.’ MTDS does. We never say it.", 62, 414, 12, True),
             12, 17, 414, RED, "bold")
    label(s, 62, y + 22, "WHAT WE SAY INSTEAD", INK, right=418)
    flow(s, 62, y + 44, "The decision exists as a bandwidth-model heuristic on the DRAM hop. We ask it on the SSD hop, "
                        "from a measurement of the drive at this moment, and we price it against a clairvoyant bound.",
         12, 17, 414, INK, "bold")
    # ---------------------------------------------------------------- middle · the same hit, two moments
    MX0, MX1 = 460, 820
    card(s, MX0, top, 360, hgt, OURS_C, tint=0.05)
    label(s, MX0 + 20, top + 28, "THE SAME HIT, TWO MOMENTS", OURS_C, right=MX1 - 10)
    fit(s, MX0 + 176, top + 60, "MTDS says", 11, right=MX0 + 260, fill=GPU_C, weight="bold")
    fit(s, MX0 + 268, top + 60, "ours says", 11, right=MX1 - 10, fill=OURS_C, weight="bold")
    rows = [("quiet drive", "nothing else in flight", "load", "load", GREEN),
            ("busy drive", "other reads in flight, the store stream writing", "load", "recompute", RED)]
    for i, (when, why, mtds, ours, ocol) in enumerate(rows):
        y = top + 84 + i * 96
        rrect(s, MX0 + 20, y, 140, 72, _blend(IO_C, 0.08), stroke=IO_C, sw=1.5, rx=8)
        centered(s, MX0 + 90, y + 22, when, 12, MX0 + 20, MX0 + 160, IO_C, "bold")
        para(s, MX0 + 28, y + 40, wrap(why, MX0 + 28, MX0 + 154, 10), 10, 13, MX0 + 154, INK)
        rrect(s, MX0 + 176, y + 20, 76, 30, _blend(GREEN, 0.12), stroke=GREEN, sw=1.5, rx=6)
        centered(s, MX0 + 214, y + 39, mtds, 11, MX0 + 176, MX0 + 252, GREEN, "bold")
        rrect(s, MX0 + 268, y + 20, 80, 30, _blend(ocol, 0.12), stroke=ocol, sw=1.5, rx=6)
        centered(s, MX0 + 308, y + 39, ours, 11, MX0 + 268, MX0 + 348, ocol, "bold")
    y = top + 290
    y = para(s, MX0 + 20, y, wrap("MTDS: a per-request estimate — bytes over nominal PCIe bandwidth at cold start, that request's "
                                  "recorded load time later. Neither is the state of the path at this moment.", MX0 + 20, MX1 - 12, 11),
             11, 14, MX1 - 12, INK)
    y = para(s, MX0 + 20, y + 8, wrap("Ours: bytes already in flight on the disk path and the drive's read rate now — the state "
                                      "of the path at this moment.", MX0 + 20, MX1 - 12, 11), 11, 14, MX1 - 12, INK)
    para(s, MX0 + 20, y + 14, wrap("So the same hit can get a different answer at a different moment. That is the whole "
                                   "difference in signal — and it is checkable.", MX0 + 20, MX1 - 12, 12, True), 12, 17, MX1 - 12, INK, "bold")
    # ---------------------------------------------------------------- right · axis by axis
    pairs_card(s, 850, top, 390, hgt, "MTDS AND OURS, AXIS BY AXIS", OURS_C, MT_AXES, "MTDS", GPU_C)
    footer(s, 692, "MTDS showed the decision pays, on the DRAM hop. We ask it on the SSD hop, from a measurement, and say how much of the possible gain it captures.", 15)
    write(s, out)


# ============================================================== 06  IMPRESS
IM = "impress-fast25.pdf"
P99 = [   # §6.2, RTE / OPT-30B: system, what it does, printed p99 (a registered fact), colour
    ("ReComp", "never reuses", "3.9 s", GPU_C),
    ("AS-like", "reuses from disk", "9.3 s", RED),
    ("AS+H2O+LRU", "reuses less", "6.6 s", AMBER),
    ("AS+H2O+LFU", "reuses less", "5.9 s", AMBER),
    ("IMPRESS", "", "2.95 s", GREEN),
]


def p99_tail_ratio():
    """Reuse-from-disk p99 over never-reuse p99, from the registered cells — computed, not typed."""
    v = {name: float(val.split()[0]) for name, _, val, _ in P99}
    return v["AS-like"] / v["ReComp"]


def fig_impress_idea(out):
    Q = QUOTES[IM]
    s = Svg("IMPRESS in one picture: the effect it publishes (loading a prefix KV from the SSD can take longer than "
            "recomputing it) and its answer (identify the important tokens cheaply, store their KV together, load only "
            "those and drop the rest from the context)")
    deck_head(s, "impress", 1, 3,
              "IMPRESS: the SSD hit can lose to recompute, so load only what matters",
              "A prefix-KV store over GPU, CPU memory and disk. It publishes our effect, then answers it with a diet: "
              "load the important tokens' KV, drop the rest.",
              "Prefixes are the long shared contexts in front of a query: few-shot examples, retrieved documents, history. "
              "Their KV is saved and reused across requests.")
    # ---------------------------------------------------------------- left · the effect
    X0, X1 = 40, 640
    label(s, X0, 140, "THE EFFECT THEY PUBLISH — THEIR FIG. 3", INK, right=X1)
    base = 398
    bars = [("recompute", "everything", 100, GPU_C), ("load from GPU", "", 45, GREEN),
            ("load from CPU", "memory", 70, GREEN), ("load from SSD", "", 150, RED)]
    s.line(70, base, 610, base, INK, 1.5)
    fit(s, 70, 172, "TTFT", 10, right=200, fill=MUTED)
    for i, (name, sub, h, col) in enumerate(bars):
        x = 90 + i * 130
        hh = h * 1.5
        rrect(s, x, base - hh, 90, hh, col, rx=4)
        if name == "load from SSD":
            rrect(s, x + 6, base - hh + 8, 78, hh * 0.62, _blend("#ffffff", 0.0), rx=3)
            rrect(s, x + 6, base - hh + 8, 78, hh * 0.62, _blend(RED, 0.55), rx=3)
            centered(s, x + 45, base - hh + 8 + hh * 0.31 - 6, "I/O that", 10, x, x + 90, "#ffffff", "bold")
            centered(s, x + 45, base - hh + 8 + hh * 0.31 + 8, "cannot hide", 10, x, x + 90, "#ffffff", "bold")
        centered(s, x + 45, base + 18, name, 11, x - 20, x + 110, INK, "bold")
        if sub:
            centered(s, x + 45, base + 32, sub, 10, x - 20, x + 110, MUTED)
    fit(s, X1, 172, "schematic of their figure: the ordering, not their numbers", 10, left=300, anchor="end", fill=MUTED)
    y = quote_block(s, X0, 456, Q[0], 96, 11, 14, X1, MUTED, lead="Abstract: ")
    y = quote_block(s, X0, y + 4, Q[1], 96, 11, 14, X1, MUTED, lead="§2.2: ", tail=" — the SSD-to-GPU I/O")
    y = quote_block(s, X0, y, Q[2], 96, 11, 14, X1, MUTED)
    y = quote_block(s, X0, y + 4, Q[3], 96, 11, 14, X1, MUTED, lead="§6.2, on the reuse baselines: I/O times ")
    para(s, X0, y + 12, wrap(f"The effect is theirs, at a top storage venue, on a {fact(IM, '5 GB/s')} SSD. We co-cite it; we do not claim it.",
                             X0, X1, 12, True), 12, 17, X1, INK, "bold")
    # ---------------------------------------------------------------- right · their answer
    BX0, BX1 = 680, 1240
    label(s, BX0, 140, "THEIR ANSWER: LOAD ONLY THE IMPORTANT TOKENS", INK, right=BX1)
    steps = [
        ("Find the important tokens cheaply", GPU_C,
         "Importance is how much attention a token gets (H2O's score). Their insight: " + q(*Q[4]) +
         " — so a few probe heads' keys are loaded to pick the token set for all heads."),
        ("Store the KV so the important tokens come out together", PURPLE,
         "KV reordering inside each prefix chunk, so one read fetches mostly important tokens (less read amplification); "
         "a score-based policy decides which chunks sit in the GPU cache, the CPU cache, or on disk."),
        ("Load only those tokens' KV, and drop the rest from the context", RED,
         q(*Q[6]) + f" Retention {fact(IM, '25%')} of the prefix tokens ({fact(IM, '50%')} on one dataset); "
         f"accuracy drop under {fact(IM, '0.2%')}."),
    ]
    for i, (title, col, body) in enumerate(steps):
        y = 156 + i * 106
        rrect(s, BX0, y, 560, 96, _blend(col, 0.07), stroke=col, sw=1.5, rx=8)
        badge(s, BX0 + 22, y + 24, i + 1, col, r=11)
        fit(s, BX0 + 42, y + 28, title, 13, right=BX1 - 10, fill=col, weight="bold")
        para(s, BX0 + 16, y + 48, wrap(body, BX0 + 16, BX1 - 12, 11), 11, 14, BX1 - 12, INK)
    y = para(s, BX0, 494, wrap("Lossy by design: the model reads a different, shorter prefix, and the paper measures that the "
                               "answer usually survives.", BX0, BX1, 12, True), 12, 17, BX1, INK, "bold")
    para(s, BX0, y + 6, wrap("It always loads. Recomputing is a baseline in the paper (ReComp), never a choice the system "
                             "makes at run time.", BX0, BX1, 12), 12, 17, BX1, INK)
    footer(s, 692, "IMPRESS answers a slow tier with a diet: load less. It never asks whether to load at all — and what it drops changes what the model reads.", 15)
    write(s, out)


# ============================================================== 06b  IMPRESS: what it built, showed
def fig_impress_evidence(out):
    Q = QUOTES[IM]
    s = Svg("IMPRESS: what was built (on FlexGen, one A100, a 5 GB/s SSD), how it was measured (pre-warmed, single-stream, "
            "a synthetic reuse pattern, AttentionStore rebuilt with its prefetch off), the headline, and the p99 tail it reports")
    deck_head(s, "impress", 2, 3,
              "IMPRESS: what was built, how it was measured, the tail it reports",
              "Every number is the paper's own: setup §6.1 · headline abstract and §1 · the tail §6.2 · the caveat on "
              "load §2.2.")
    top, hgt, cw = 104, 300, 380
    cols = [(40, GPU_C, "WHAT THEY BUILT"), (450, IO_C, "HOW IT WAS MEASURED"), (860, GREEN, "THE HEADLINE")]
    for x, col, title in cols:
        card(s, x, top, cw, hgt, col, tint=0.05)
        label(s, x + 22, top + 28, title, col, right=x + cw - 12)
    x, R = 62, 40 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "On a research runtime, not a serving engine: " + q(*Q[7]), 12, 17, R) + 6
    y = bullet(s, x, y, f"One server: one {fact(IM, 'A100')} 80 GB, {fact(IM, '128 GB DRAM')}, and " + q(*Q[11]), 12, 17, R) + 6
    y = bullet(s, x, y, f"Models: OPT-6.7B / 13B / 30B, plus Llama2-7B / 13B · prefixes of {fact(IM, '4.8k to 5.7k')} tokens on four LM-Eval datasets", 12, 17, R) + 6
    y = bullet(s, x, y, f"Caches for prefix KV: {fact(IM, '10 GB')} on the GPU, {fact(IM, '32 GB')} in CPU memory; the rest lives on the SSD", 12, 17, R) + 6
    y = bullet(s, x, y, "Peer-reviewed: USENIX FAST 2025", 12, 17, R) + 6
    bullet(s, x, y, "Code: not released (AttentionStore rebuilt from its paper)", 12, 17, R, RED)
    x, R = 472, 450 + cw - 16
    y = top + 52
    y = bullet(s, x, y, q(*Q[8]) + " — single-stream: no arrival process, no queue, no store stream", 12, 17, R) + 6
    y = bullet(s, x, y, "The reuse pattern is synthetic: few-shot prompts as prefixes, " + q(*Q[12]), 12, 17, R) + 6
    y = bullet(s, x, y, "The disk baseline is AttentionStore rebuilt with its prefetch off: " + q(*Q[9]), 12, 17, R) + 6
    bullet(s, x, y, f"Retention: {fact(IM, '25%')} of the prefix tokens kept ({fact(IM, '50%')} on COPA)", 12, 17, R)
    x, R = 882, 860 + cw - 16
    fit(s, x, top + 84, fact(IM, "2.8×"), 34, right=x + 90, fill=GREEN, weight="bold")
    para(s, x + 92, top + 70, ["lower TTFT than the best", "existing system, at most (abstract)"], 12, lh=16, right=R, fill=INK)
    y = top + 112
    y = bullet(s, x, y, f"{fact(IM, '3.8×')} less I/O time; accuracy drop under {fact(IM, '0.2%')}", 12, 17, R) + 6
    y = bullet(s, x, y, f"{fact(IM, '1.7×–2.7×')} on Llama2-7B and 13B — not an OPT artefact", 12, 17, R) + 6
    y = bullet(s, x, y, "Three parts — identification, reordering, caching — whose shares of the gain vary widely by model and dataset", 12, 17, R) + 6
    bullet(s, x, y, "Continuous batching noted: " + q(*Q[15]), 12, 17, R)
    # ---------------------------------------------------------------- the tail
    label(s, 40, 440, "THE P99 TAIL THEY REPORT (RTE, OPT-30B, §6.2)", INK, right=640)
    base, scale, bw = 626, 14, 56
    s.line(60, base, 640, base, INK, 1.5)
    for i, (name, what, val, col) in enumerate(P99):
        x = 80 + i * 112
        h = float(val.split()[0]) * scale
        rrect(s, x, base - h, bw, h, col, rx=3)
        centered(s, x + bw / 2, base - h - 6, val, 11, x - 14, x + bw + 14, col, "bold")
        centered(s, x + bw / 2, base + 16, name, 10, x - 28, x + bw + 28, INK, "bold")
        if what:
            centered(s, x + bw / 2, base + 28, what, 9, x - 28, x + bw + 28, MUTED)
    ratio = p99_tail_ratio()
    rrect(s, 250, 470, 380, 22, _blend(RED, 0.10), stroke=RED, sw=1.5, rx=6)
    centered(s, 440, 485, f"reuse from disk: {ratio:.1f}× the tail of never reusing", 11, 250, 630, RED, "bold")
    card(s, 660, 458, 580, 192, IO_C, tint=0.05)
    label(s, 682, 482, "IN THEIR WORDS", IO_C, right=1230)
    y = quote_block(s, 682, 506, Q[14], 66, 12, 17, 1228)
    y = quote_block(s, 682, y + 6, Q[10], 66, 12, 17, 1228, lead="On the disk tier (§2.2): reuse ")
    quote_block(s, 682, y + 6, Q[13], 66, 12, 17, 1228, lead="On every prior reuse system: they ")
    footer(s, 692, f"At {fact(IM, '5 GB/s')}, single-stream, the SSD hit loses to recompute, and reuse from disk makes the tail {ratio:.1f}× worse than never reusing. What load adds is not measured.", 14)
    write(s, out)


# ============================================================== 06c  IMPRESS: where we differ
IM_AXES = [   # heading, IMPRESS, ours
    ("lossless", "no: tokens leave the context; the paper measures the accuracy cost",
     "yes: the same KV in the GPU either way"),
    ("decides per hit", "no: always loads, just less of it",
     "yes: load it or recompute it, per hit"),
    ("the regime", "single-stream on pre-warmed caches; no queue, no store stream",
     "under load: a queue, the store stream writing, the drive shared"),
    ("the substrate", "FlexGen, a white-box research runtime; AttentionStore rebuilt from its paper",
     "vLLM + LMCache, the production stack"),
    ("a bound", "none", "a clairvoyant gate in the same run"),
    ("code", "not released", "on LMCache's public code"),
]


def fig_impress_vs_ours(out):
    Q = QUOTES[IM]
    s = Svg("Where we differ from IMPRESS: it published the effect and answers it by loading less of every hit, lossily; "
            "we answer by sometimes not loading at all, losslessly, from a measurement under load, against a bound")
    deck_head(s, "impress", 3, 3,
              "IMPRESS and us: a diet, or a decision",
              "IMPRESS published the effect our rule acts on. Its answer: load less of every hit. Ours: sometimes do "
              "not load at all, every token kept.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · what we owe it
    card(s, 40, top, 390, hgt, GREEN, tint=0.05)
    label(s, 62, top + 28, "WHAT WE OWE IT", GREEN, right=418)
    y = top + 52
    y = bullet(s, 62, y, f"The effect: an SSD hit can cost more than recomputing — theirs, at FAST'25, on a {fact(IM, '5 GB/s')} SSD. "
                         "We co-cite it; we never claim it.", 12, 17, 414) + 8
    y = bullet(s, 62, y, f"The tail: reuse from disk made p99 {p99_tail_ratio():.1f}× worse than never reusing "
                         f"({fact(IM, '9.3 s')} against {fact(IM, '3.9 s')})", 12, 17, 414) + 8
    y = bullet(s, 62, y, "The regime: reuse from disk " + q(*Q[10]) + " — load is where they say tier reuse breaks, and where our rule fires", 12, 17, 414) + 8
    label(s, 62, y + 18, "A SENTENCE WE RETIRED", RED, right=418)
    y = para(s, 62, y + 40, wrap("‘No one has observed that an SSD hit can be worse than recompute.’ IMPRESS did.", 62, 414, 12, True),
             12, 17, 414, RED, "bold")
    label(s, 62, y + 18, "WHAT WE SAY INSTEAD", INK, right=418)
    flow(s, 62, y + 40, "IMPRESS observes the effect single-stream and pays for it in dropped tokens. We measure what load "
                        "adds to it, keep every token, and decide per hit.", 12, 17, 414, INK, "bold")
    # ---------------------------------------------------------------- middle · a diet, or a decision
    MX0, MX1 = 460, 820
    card(s, MX0, top, 360, hgt, OURS_C, tint=0.05)
    label(s, MX0 + 20, top + 28, "A DIET, OR A DECISION", OURS_C, right=MX1 - 10)
    fit(s, MX0 + 20, top + 60, "IMPRESS, on every hit", 12, right=MX1 - 10, fill=RED, weight="bold")
    n, cw, gap = 10, 28, 4
    for i in range(n):
        x = MX0 + 20 + i * (cw + gap)
        if i in (0, 3, 7):
            rrect(s, x, top + 72, cw, 22, RED, rx=3)
        else:
            rrect(s, x, top + 72, cw, 22, _blend(SLATE, 0.10), stroke=SLATE, sw=1, rx=3)
    fit(s, MX0 + 20, top + 112, "ten prefix tokens: three loaded, seven leave the context", 10, right=MX1 - 10, fill=INK)
    para(s, MX0 + 20, top + 132, ["always loads · lossy · the bytes shrink on every hit"], 11, lh=14, right=MX1 - 10, fill=RED, weight="bold")
    fit(s, MX0 + 20, top + 176, "ours, per hit", 12, right=MX1 - 10, fill=OURS_C, weight="bold")
    rrect(s, MX0 + 20, top + 190, 110, 48, _blend(IO_C, 0.08), stroke=IO_C, sw=1.5, rx=6)
    centered(s, MX0 + 75, top + 210, "the saved KV", 11, MX0 + 20, MX0 + 130, IO_C, "bold")
    centered(s, MX0 + 75, top + 226, "every token", 10, MX0 + 20, MX0 + 130, INK)
    arrow_h(s, MX0 + 136, MX0 + 166, top + 204, GREEN, 2, 6)
    arrow_h(s, MX0 + 136, MX0 + 166, top + 226, RED, 2, 6)
    rrect(s, MX0 + 172, top + 190, 168, 22, _blend(GREEN, 0.10), stroke=GREEN, sw=1.5, rx=5)
    centered(s, MX0 + 256, top + 205, "load all of it", 10, MX0 + 172, MX0 + 340, GREEN, "bold")
    rrect(s, MX0 + 172, top + 216, 168, 22, _blend(RED, 0.10), stroke=RED, sw=1.5, rx=5)
    centered(s, MX0 + 256, top + 231, "recompute all of it", 10, MX0 + 172, MX0 + 340, RED, "bold")
    para(s, MX0 + 20, top + 262, ["sometimes does not load · lossless · the bytes", "vanish on the hits that would lose"],
         11, lh=14, right=MX1 - 10, fill=OURS_C, weight="bold")
    y = para(s, MX0 + 20, top + 310, wrap("Both cut the bytes on the disk path. IMPRESS cuts them on every hit by shrinking "
                                          "the hit; ours cuts them on the hits that would lose, by skipping them.",
                                          MX0 + 20, MX1 - 12, 12, True), 12, 17, MX1 - 12, INK, "bold")
    para(s, MX0 + 20, y + 8, wrap("The two could stack: a lossless gate in front of a lossy loader. We do not, because "
                                  "our setting has no quality knob to spend.", MX0 + 20, MX1 - 12, 11), 11, 14, MX1 - 12, MUTED)
    # ---------------------------------------------------------------- right · axis by axis
    pairs_card(s, 850, top, 390, hgt, "AXIS BY AXIS", OURS_C, IM_AXES, "IMPRESS", RED)
    footer(s, 692, "IMPRESS measured the floor of the effect and paid for it in tokens. We measure what load adds, keep every token, and decide per hit.", 15)
    write(s, out)


# ============================================================== 07  LMCache
LM = "lmcache-2510.09665.pdf"
LM_TIERS = [   # tier, colour, measured?, note
    ("GPU", GPU_C, "measured", "the engine's own prefix cache"),
    ("CPU memory (DRAM)", PURPLE, "measured", "the headline: 500 GB of it"),
    ("remote store", SLATE, "measured once", "§8.4: one link at 15 Gbps ≈ 1.9 GB/s, SSD-class"),
    ("local SSD", RED, "not measured", "no SSD arm anywhere in the paper"),
]


def lm_bandwidth_ratio():
    """LMCache's loading bandwidth over vLLM's own CPU offloading, from Table 5's two cells."""
    return 400 / 88


def fig_lmcache_idea(out):
    Q = QUOTES[LM]
    s = Svg("LMCache in one picture: the layer between the engine and the storage tiers — connector, cache engine in "
            "256-token chunks, storage backends, control API — and the three things that make its loading fast")
    deck_head(s, "lmcache", 1, 3,
              "LMCache: the layer that keeps the KV outside the GPU and brings it back fast",
              "Open source, from Tensormesh and the University of Chicago: the incumbent KV-cache layer under vLLM and "
              "SGLang, and the system we build inside.",
              "Two uses: context caching — the same context's KV reused across queries — and prefill–decode "
              "disaggregation, the KV handed from one engine to another.")
    # ---------------------------------------------------------------- left · where it sits
    X0, X1 = 40, 640
    label(s, X0, 140, "WHERE IT SITS — THREE LAYERS", INK, right=X1)
    box(s, 60, 156, 560, 64, GPU_C, tint=0.08)
    fit(s, 76, 180, "vLLM (or SGLang)", 14, right=600, fill=GPU_C, weight="bold")
    fit(s, 76, 202, f"the scheduler · GPU pages of {fact(LM, '16 tokens')} · a prefix cache in GPU memory only", 11, right=600, fill=INK)
    arrow_v(s, 300, 222, 246, INK, 2, 6)
    arrow_v(s, 340, 246, 222, INK, 2, 6)
    fit(s, 352, 238, "load up · store down", 10, right=600, fill=MUTED)
    box(s, 60, 250, 560, 118, OURS_C, tint=0.08)
    fit(s, 76, 274, "LMCache", 14, right=600, fill=OURS_C, weight="bold")
    chips = [("connector", "the engine talks to it"), ("cache engine", f"{fact(LM, '256 tokens')} per chunk, keyed by a hash of the tokens"),
             ("storage backends", "one per tier"), ("control API", "for operators")]
    for i, (name, what) in enumerate(chips):
        x = 76 + i * 136
        rrect(s, x, 286, 128, 66, _blend(OURS_C, 0.10), stroke=OURS_C, sw=1.2, rx=6)
        centered(s, x + 64, 306, name, 11, x, x + 128, OURS_C, "bold")
        para(s, x + 6, 322, wrap(what, x + 6, x + 122, 9), 9, 11, x + 122, INK)
    arrow_v(s, 300, 370, 394, INK, 2, 6)
    arrow_v(s, 340, 394, 370, INK, 2, 6)
    box(s, 60, 398, 560, 64, SLATE, tint=0.06)
    fit(s, 76, 420, "the tiers below the GPU", 12, right=600, fill=SLATE, weight="bold")
    for i, (name, col) in enumerate([("CPU memory (DRAM)", PURPLE), ("local disk (SSD)", RED), ("remote: Redis, Mooncake, S3 …", SLATE)]):
        x = 76 + i * 180
        rrect(s, x, 430, 170, 22, _blend(col, 0.12), stroke=col, sw=1.2, rx=5)
        centered(s, x + 85, 445, name, 10, x, x + 170, col, "bold")
    y = quote_block(s, X0, 486, Q[1], 96, 11, 14, X1, MUTED, lead="It ")
    para(s, X0, y + 6, ["The engine never touches a tier itself: everything goes through the connector's seven",
                        "functions (their Table 2). That is also why our change, on figure 5c, is small."], 11, lh=14, right=X1, fill=INK)
    # ---------------------------------------------------------------- right · what makes it fast
    BX0, BX1 = 680, 1240
    label(s, BX0, 140, "WHAT MAKES IT FAST — THREE CONTRIBUTIONS", INK, right=BX1)
    r = lm_bandwidth_ratio()
    cards = [
        ("Batched movement", GPU_C,
         f"vLLM's own offloading moves one {fact(LM, '16 tokens')}-of-one-layer page per copy — in their words, " + q(*Q[2]) +
         f". LMCache gathers a {fact(LM, '256 tokens')} chunk across layers first. Their Table 5, loading from CPU memory: "
         f"{fact(LM, '400 Gbps')} against {fact(LM, '88 Gbps')}, {r:.1f}×."),
        ("Compute and I/O overlap", GREEN,
         "Load layer i+1 under the compute of layer i, and prefetch a queued request's KV during its wait in the queue. "
         "Query asynchronisation " + q(*Q[13]) + "."),
        ("A standard connector", PURPLE,
         "Seven functions are the whole contract with the engine, so vLLM can change under it without touching the cache; "
         "a control API lets operators look up, move and manage the KV from outside."),
    ]
    for i, (title, col, body) in enumerate(cards):
        y = 156 + i * 118
        rrect(s, BX0, y, 560, 108, _blend(col, 0.07), stroke=col, sw=1.5, rx=8)
        badge(s, BX0 + 22, y + 24, i + 1, col, r=11)
        fit(s, BX0 + 42, y + 28, title, 13, right=BX1 - 10, fill=col, weight="bold")
        para(s, BX0 + 16, y + 48, wrap(body, BX0 + 16, BX1 - 12, 11), 11, 14, BX1 - 12, INK)
    para(s, BX0, 528, wrap("All three make loading faster, and we keep all three. None of them asks whether to load.",
                           BX0, BX1, 12, True), 12, 17, BX1, INK, "bold")
    footer(s, 692, "All three make loading faster. Whether to load is not one of the three — the next figure is where their own paper says so.", 15)
    write(s, out)


# ============================================================== 07b  LMCache: what it measures, and the tier it does not
def fig_lmcache_evidence(out):
    Q = QUOTES[LM]
    s = Svg("LMCache: what the paper measures (v0.3.6 on 8 H100s with 500 GB of DRAM), the tiers one by one (the local SSD "
            "never), the headline, the production lessons, and its own sensitivity study with the crossover")
    deck_head(s, "lmcache", 2, 3,
              "LMCache: what the paper measures, and the tier it does not",
              "Every number is the paper's own: setup §8.1 · headline Figure 8 · the remote arm §8.4 · production "
              "lessons §9 · the sensitivity study §8.7, Figure 15.")
    top, hgt, cw = 104, 300, 380
    cols = [(40, GPU_C, "WHAT THEY MEASURED"), (450, IO_C, "THE TIERS, ONE BY ONE"), (860, GREEN, "THE HEADLINE")]
    for x, col, title in cols:
        card(s, x, top, cw, hgt, col, tint=0.05)
        label(s, x + 22, top + 28, title, col, right=x + cw - 12)
    x, R = 62, 40 + cw - 16
    y = top + 52
    y = bullet(s, x, y, f"The paper evaluates LMCache {fact(LM, 'v0.3.6')} on vLLM (and SGLang once), on an {fact(LM, '8× H100')} server "
                        f"with up to {fact(LM, '500 GB')} of CPU memory for KV", 12, 17, R) + 6
    y = bullet(s, x, y, "Baselines: basic vLLM (GPU-only prefix cache), vLLM's own CPU offloading, two commercial endpoints", 12, 17, R) + 6
    y = bullet(s, x, y, "Workloads: multi-round QA, document analysis, real traces from their users · models from Llama-3.1-8B to Qwen3-Coder-480B", 12, 17, R) + 6
    y = bullet(s, x, y, "A preprint (arXiv, Oct 2025) with production deployments behind it", 12, 17, R) + 6
    bullet(s, x, y, "Code: public — the only work in the ten with public code, and the one we build on", 12, 17, R, GREEN)
    x, R = 472, 450 + cw - 16
    y = top + 50
    for name, col, status, note in LM_TIERS:
        rrect(s, x, y, 120, 22, _blend(col, 0.12), stroke=col, sw=1.2, rx=5)
        centered(s, x + 60, y + 15, name, 10, x, x + 120, col, "bold")
        scol = GREEN if status == "measured" else AMBER if status == "measured once" else RED
        fit(s, x + 130, y + 15, status, 11, right=R, fill=scol, weight="bold")
        para(s, x, y + 38, wrap(note, x, R, 11), 11, 14, R, INK)
        y += 52
    quote_block(s, x, y + 6, Q[7], 50, 11, 14, R, MUTED, lead="§8.4, the one slow link: ")
    x, R = 882, 860 + cw - 16
    fit(s, x, top + 84, fact(LM, "1.9–8.1×"), 30, right=x + 130, fill=GREEN, weight="bold")
    para(s, x + 134, top + 70, ["smaller TTFT at QPS 1", "vs the baselines (Figure 8)"], 12, lh=16, right=R, fill=INK)
    y = top + 112
    y = bullet(s, x, y, f"{fact(LM, '2.3–14×')} higher query rate at the same TTFT; {fact(LM, '15×')} throughput at most (abstract)", 12, 17, R) + 6
    y = bullet(s, x, y, "From production (§9), the other way round: loading from a ~1 GB/s object store gave " + q(*Q[8]), 12, 17, R) + 6
    bullet(s, x, y, "And context truncation, standard practice, halves the hits: " + q(*Q[9]), 12, 17, R)
    # ---------------------------------------------------------------- their own sensitivity study
    label(s, 40, 440, "THEIR OWN SENSITIVITY STUDY — §8.7, FIGURE 15", INK, right=640)
    quote_block(s, 40, 456, Q[14], 130, 9, 11, 640, MUTED, lead="at 32 Gbps, loading ")
    ox, oy, tx, ty = 90, 632, 560, 466
    span = tx - ox

    def P(t):                                       # prefill on B200: grows faster than linearly
        return oy - 150 * t ** 1.8

    lines = [(86, IO_C, "32 Gbps"), (43, AMBER, "64 Gbps"), (21, GREEN, "128 Gbps")]
    steps = 30
    shade = [(ox + (i / steps) * 0.5 * span, P((i / steps) * 0.5)) for i in range(steps + 1)]
    shade += [(ox + (i / steps) * 0.5 * span, oy - 86 * (i / steps) * 0.5) for i in range(steps, -1, -1)]
    poly(s, shade, _blend(IO_C, 0.10))
    s.line(ox, oy, tx + 6, oy, INK, 1.5)
    s.line(ox, oy, ox, ty - 4, INK, 1.5)
    polyline(s, [(ox + (i / steps) * span, P(i / steps)) for i in range(steps + 1)], GPU_C, 3)
    for slope, col, name in lines:
        s.line(ox, oy, tx, oy - slope, col, 2.5)
        fit(s, tx + 8, oy - slope + 4, name, 10, right=640, fill=col, weight="bold")
    fit(s, tx + 8, P(1) + 4, "prefill", 10, right=640, fill=GPU_C, weight="bold")
    s.circle(ox + 0.5 * span, P(0.5), 5, INK)
    fit(s, ox + 0.5 * span - 10, P(0.5) - 12, f"crossover: {fact(LM, '256K')} tokens at {fact(LM, '32 Gbps')}", 10, left=ox, anchor="end", fill=INK, weight="bold")
    for t, name in [(0.5, "256K"), (1.0, "512K")]:
        centered(s, ox + t * span, oy + 14, name, 9, ox + t * span - 20, ox + t * span + 20, MUTED)
    fit(s, ox, ty + 4, "delay", 9, right=200, fill=MUTED)
    fit(s, 440, oy + 26, "context length →", 9, right=560, fill=MUTED)
    fit(s, 40, 660, "shaded: loading slower than prefill · schematic of their figure, not their data points", 9, right=640, fill=MUTED)
    card(s, 660, 458, 580, 192, GPU_C, tint=0.05)
    label(s, 682, 482, "IN THEIR WORDS (§8.4, §8.7)", GPU_C, right=1230)
    y = quote_block(s, 682, 506, Q[10], 68, 12, 16, 1228)
    y = quote_block(s, 682, y + 2, Q[11], 68, 12, 16, 1228, lead="… ")
    quote_block(s, 682, y + 8, Q[12], 68, 12, 16, 1228, lead="§8.7: ")
    footer(s, 692, "Where the tier is slow, their own paper stops saying ‘always load’ — and measures where it flips. The local SSD, our tier, is never measured.", 14)
    write(s, out)


# ============================================================== 07c  LMCache and us
LM_AXES = [   # heading, LMCache, ours
    ("decides?", "no: every hit is loaded; the connector can defer a request, never decline a hit",
     "yes: per hit, on the disk tier"),
    ("the tier it prices", "DRAM measured; one remote link at 15 Gbps, once; the local SSD never",
     "the local SSD under load, inside their own disk backend"),
    ("the signal", "none: loading is always on", "bytes in flight on the disk path, the drive's read rate now"),
    ("a bound", "none", "a clairvoyant gate in the same run"),
    ("code", "public: the fastest open-source layer, and the one we build on",
     "on it: one branch in its disk lookup, nothing else touched"),
    ("relationship", "the substrate, and the baseline every arm is measured against",
     "an addition, kept only if it beats always-load"),
]
PATH_STEPS = [   # the request path in miniature, with the new branch
    ("the scheduler asks the connector: how many of these tokens do you already have?", GPU_C),
    ("LMCache looks the chunks up, tier by tier: DRAM → disk → remote", OURS_C),
    ("NEW · on a disk hit: is loading cheaper than recomputing, right now?", RED),
]


def fig_lmcache_vs_ours(out):
    Q = QUOTES[LM]
    s = Svg("LMCache and us: the adaptive rule its own paper asks for, in its words; what it built for it (nothing yet); "
            "where our branch sits in the request path; and the two side by side")
    deck_head(s, "lmcache", 3, 3,
              "LMCache and us: the rule its paper asks for, built inside its disk backend",
              "We do not compete with LMCache; we build inside it. Its paper names the decision, measures where it "
              "flips, and leaves it unbuilt.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · the rule they ask for
    card(s, 40, top, 390, hgt, GPU_C, tint=0.05)
    label(s, 62, top + 28, "THE RULE THEY ASK FOR", GPU_C, right=418)
    fit(s, 62, top + 54, "§8.4, on the slow remote link:", 11, right=414, fill=MUTED)
    y = quote_block(s, 62, top + 72, Q[10], 50, 12, 17, 414)
    y = quote_block(s, 62, y + 2, Q[11], 50, 12, 17, 414, lead="… ")
    fit(s, 62, y + 16, "§8.7, after the sensitivity study:", 11, right=414, fill=MUTED)
    y = quote_block(s, 62, y + 34, Q[12], 50, 12, 17, 414)
    label(s, 62, y + 26, "BUILT FOR IT SO FAR: NOTHING", RED, right=418)
    y = para(s, 62, y + 48, wrap("The connector can say ‘not now’: " + q(*Q[3]) + " It cannot say ‘never mind, prefill it’.",
                                 62, 414, 11), 11, 14, 414, INK)
    para(s, 62, y + 6, wrap("Release v0.5.5rc3 (checked 2026-09-02): no adaptive loading, no way to decline a hit.",
                            62, 414, 11, True), 11, 14, 414, RED, "bold")
    # ---------------------------------------------------------------- middle · where our change sits
    MX0, MX1 = 460, 820
    card(s, MX0, top, 360, hgt, OURS_C, tint=0.05)
    label(s, MX0 + 20, top + 28, "WHERE OUR CHANGE SITS", OURS_C, right=MX1 - 10)
    y = top + 48
    for i, (txt, col) in enumerate(PATH_STEPS):
        h = 58
        rrect(s, MX0 + 20, y, 320, h, _blend(col, 0.08), stroke=col, sw=1.5, rx=8)
        badge(s, MX0 + 38, y + h / 2, i + 1, col, r=10)
        para(s, MX0 + 56, y + 22, wrap(txt, MX0 + 56, MX1 - 26, 11, col == RED), 11, 14, MX1 - 26, col if col == RED else INK,
             "bold" if col == RED else "normal")
        if i < len(PATH_STEPS) - 1:
            arrow_v(s, MX0 + 180, y + h, y + h + 14, INK, 2, 5)
        y += h + 14
    by = y + 4
    arrow_v(s, MX0 + 95, by - 18, by, GREEN, 2, 5)
    arrow_v(s, MX0 + 259, by - 18, by, RED, 2, 5)
    rrect(s, MX0 + 20, by, 150, 74, _blend(GREEN, 0.10), stroke=GREEN, sw=1.5, rx=8)
    centered(s, MX0 + 95, by + 22, "yes: report the hit", 11, MX0 + 20, MX0 + 170, GREEN, "bold")
    para(s, MX0 + 28, by + 40, ["LMCache loads it, as today;", "vLLM skips those tokens"], 10, lh=13, right=MX0 + 166, fill=INK)
    rrect(s, MX0 + 178, by, 162, 74, _blend(RED, 0.10), stroke=RED, sw=1.5, rx=8)
    centered(s, MX0 + 259, by + 22, "no: report a miss, for now", 11, MX0 + 178, MX0 + 340, RED, "bold")
    para(s, MX0 + 186, by + 40, ["vLLM prefills those tokens;", "the KV stays on disk"], 10, lh=13, right=MX0 + 338, fill=INK)
    y = para(s, MX0 + 20, by + 100, wrap("One branch in the disk backend's lookup. No change to the scheduler, the GPU workers, "
                                         "or the KV data. A DRAM hit is never in question — it is fast.", MX0 + 20, MX1 - 12, 11),
             11, 14, MX1 - 12, INK)
    para(s, MX0 + 20, y + 8, wrap("Three versions, in order: a fixed cap, an adaptive cap that follows the measured drive, "
                                  "a learner on top of the rule — kept only if it beats the rule alone.", MX0 + 20, MX1 - 12, 11, True),
         11, 14, MX1 - 12, OURS_C, "bold")
    # ---------------------------------------------------------------- right · axis by axis
    pairs_card(s, 850, top, 390, hgt, "AXIS BY AXIS", OURS_C, LM_AXES, "LMCache", GPU_C)
    footer(s, 692, "The system we build on names the decision, measures where it flips, and leaves it unbuilt. Our opening is inside it, not beside it.", 15)
    write(s, out)


# ============================================================== 08  Cache-Craft
CC = "cache-craft-2502.15734.pdf"
CC_WAITS = [   # §3.5 and §5.3.1: what the queue offers to hide the load in (printed form, a registered fact)
    ("queue wait, typical (Sys-X)", "0.32 s"), ("queue wait, medium load", "2.15 s"), ("queue wait, high load", "7.15 s"),
]
CC_LOAD = "0.59 s"                                   # five chunk-caches from the SSD
DECLINE_WAYS = [   # system, when it declines a load, what it costs — the three works before this one, and ours
    ("MTDS", "before the bytes: a per-request cost model", "nothing spent", GREEN),
    ("IMPRESS", "never: it loads a subset of every hit", "quality", AMBER),
    ("Cache-Craft", "after the bytes: the preload missed its deadline, so prefill from scratch", "the transfer and the recompute", RED),
    ("ours", "before the bytes: per hit, from a measurement of the drive", "nothing spent", OURS_C),
]


def cc_load_over_queue():
    """Load time over each queue wait, from the registered cells — the masking claim as a ratio."""
    load = float(CC_LOAD.split()[0])
    return [(name, load / float(val.split()[0])) for name, val in CC_WAITS]


def fig_cachecraft_idea(out):
    Q = QUOTES[CC]
    s = Svg("Cache-Craft in one picture: RAG chunks recur at different positions where prefix caching cannot follow; "
            "reuse a chunk's KV out of position and fix it with a little recompute; store by frequency across GPU, CPU "
            "and SSD; hide the load behind the queue wait and the layers")
    deck_head(s, "cachecraft", 1, 3,
              "Cache-Craft: reuse a retrieved chunk's KV wherever it lands, and hide the load",
              "RAG prompts reuse the same chunks in different positions, where prefix caching cannot follow. Cache-Craft "
              "caches per chunk and masks the load.",
              "Adobe Research, SIGMOD 2025, on real production RAG systems. Lossy by design: a fraction of tokens is "
              "recomputed to repair the reused KV.")
    # ---------------------------------------------------------------- left · the problem
    X0, X1 = 40, 640
    label(s, X0, 140, "THE PROBLEM — CHUNKS MOVE, PREFIXES DO NOT", INK, right=X1)
    rows = [("request 1", ["query", "c3", "c7", "c1"]), ("request 2", ["query", "c7", "c2"])]
    for i, (name, chips) in enumerate(rows):
        y = 160 + i * 52
        fit(s, X0 + 20, y + 22, name, 12, right=X0 + 110, fill=INK, weight="bold")
        for j, c in enumerate(chips):
            x = X0 + 120 + j * 92
            hot = c == "c7"
            col = OURS_C if hot else SLATE if c != "query" else GPU_C
            rrect(s, x, y, 84, 32, _blend(col, 0.16 if hot else 0.10), stroke=col, sw=1.5, rx=6)
            centered(s, x + 42, y + 21, c, 12, x, x + 84, col, "bold")
    s.dashed(X0 + 120 + 2 * 92 + 42, 196, X0 + 120 + 92 + 42, 212, OURS_C, 1.5, 4, 3)
    fit(s, X0 + 20, 282, "the same chunk c7 at a different position: no shared prefix, so prefix caching recomputes it all.", 11, right=X1, fill=INK)
    fit(s, X0 + 20, 300, "Cache-Craft keeps c7's KV, reuses it where it lands, and recomputes the few tokens the context distorts.", 11, right=X1, fill=INK)
    y = quote_block(s, X0, 334, Q[0], 96, 11, 14, X1, MUTED, lead="In their production workloads, ")
    y = quote_block(s, X0, y + 6, Q[1], 96, 11, 14, X1, MUTED, lead="And their problem statement is ours — the load ")
    para(s, X0, y + 12, wrap("Prefixes here are the retrieved chunks themselves: 60–98% of the prompt's tokens come from the "
                             "knowledge base, so a chunk's KV is worth keeping — if bringing it back costs less than "
                             "recomputing it.", X0, X1, 12), 12, 16, X1, INK)
    # ---------------------------------------------------------------- right · their answer
    BX0, BX1 = 680, 1240
    label(s, BX0, 140, "THEIR ANSWER — THREE PARTS", INK, right=BX1)
    ratio_line = (f"Five chunk-caches from the SSD: {fact(CC, CC_LOAD)} of load → {fact(CC, '0.27 s')} once the queue wait "
                  f"overlaps it → {fact(CC, '0.12 s')} with the first {fact(CC, '24 of 32')} layers preloaded.")
    parts = [
        ("Reuse out of position, then fix", PURPLE,
         "A chunk's KV is reused wherever the chunk lands; the tokens most distorted by the new context are recomputed — "
         + q(*Q[13]) + f". At the headline point {fact(CC, '30%')} of tokens are recomputed and {fact(CC, '90%')} of the "
         "base ROUGE F1 is kept."),
        ("Store by frequency: hot → GPU, warm → CPU, cold → SSD", SLATE,
         q(*Q[5]) + "; a CPU-side hash table of chunk-caches replaces the engine's whole-prefix hashing, so a chunk is "
         "found whatever came before it."),
        ("Mask the load: preload while queued, layer by layer", GPU_C,
         "Loading starts while the request still waits in the queue, and " + q(*Q[6]) + ": the next layer's chunk-caches "
         "stream in under this layer's compute. " + ratio_line),
    ]
    for i, (title, col, body) in enumerate(parts):
        y = 156 + i * 120
        rrect(s, BX0, y, 560, 110, _blend(col, 0.07), stroke=col, sw=1.5, rx=8)
        badge(s, BX0 + 22, y + 24, i + 1, col, r=11)
        fit(s, BX0 + 42, y + 28, title, 13, right=BX1 - 10, fill=col, weight="bold")
        para(s, BX0 + 16, y + 48, wrap(body, BX0 + 16, BX1 - 12, 11), 11, 14, BX1 - 12, INK)
    quote_block(s, BX0, 532, Q[3], 92, 11, 14, BX1, MUTED, lead="If the preload has not landed when the request is dispatched: ")
    footer(s, 692, "They state our problem and engineer it away: hide the load behind the queue and the layers. They never ask whether to load, and a missed preload pays twice.", 14)
    write(s, out)


# ============================================================== 08b  Cache-Craft: what it built, showed
def fig_cachecraft_evidence(out):
    Q = QUOTES[CC]
    s = Svg("Cache-Craft: what was built (in vLLM, on 8 A100s with a 16 GB/s NVMe, two production RAG systems), the drive "
            "and the hot set, the headline with its quality price, and the masking claim as a ratio of load to queue wait")
    deck_head(s, "cachecraft", 2, 3,
              "Cache-Craft: what was built, the drive it ran on, what it reports",
              "Every number is the paper's own: setup §5.1 · loading §3.5 and §5.3.2 · headline abstract and §1 · queue "
              "waits §5.3.1 · the hot set §3.5.")
    top, hgt, cw = 104, 300, 380
    cols = [(40, GPU_C, "WHAT THEY BUILT"), (450, IO_C, "THE DRIVE, AND THE HOT SET"), (860, GREEN, "THE HEADLINE")]
    for x, col, title in cols:
        card(s, x, top, cw, hgt, col, tint=0.05)
        label(s, x + 22, top + 28, title, col, right=x + cw - 12)
    x, R = 62, 40 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "In vLLM, with a CPU-side hash table of chunk-caches (their Metadata Store)", 12, 17, R) + 6
    y = bullet(s, x, y, f"8× A100 80 GB on one cloud instance with {fact(CC, '1152 GB')} of host memory; LLaMA-3-8B and "
                        "LLaMA-3-70B (TP=4); continuous batching via ORCA", 12, 17, R) + 6
    y = bullet(s, x, y, "Workloads: two real Adobe production RAG systems (Sys-X, Sys-Y), LMSys and six datasets, plus a "
                        "human evaluation", 12, 17, R) + 6
    y = bullet(s, x, y, "Peer-reviewed: SIGMOD 2025 (Proc. ACM Manag. Data)", 12, 17, R) + 6
    bullet(s, x, y, "Code: not released — the paper says it " + q(*Q[10]) + "; nothing public as of 2026-09-02", 12, 17, R, RED)
    x, R = 472, 450 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "The SSD is " + q(*Q[7]) + ", behind PCIe 4.0 ×16", 12, 17, R) + 6
    y = bullet(s, x, y, f"Five chunk-caches load from it in {fact(CC, CC_LOAD)}; a typical Sys-X queue wait is {fact(CC, '0.32 s')}", 12, 17, R) + 6
    y = bullet(s, x, y, "Their hot set fits the GPU: " + q(*Q[8]) + f", and those {fact(CC, '119 GB')} of chunk-caches for LLaMA-3-70B "
                        + q(*Q[9]), 12, 17, R) + 6
    bullet(s, x, y, "So the SSD holds the cold tail of a workload whose working set is GPU-resident", 12, 17, R, INK)
    x, R = 882, 860 + cw - 16
    fit(s, x, top + 84, fact(CC, "51%"), 34, right=x + 90, fill=GREEN, weight="bold")
    para(s, x + 92, top + 70, ["less redundant computation than", "the best prefix caching;", f"{fact(CC, '75%')} less than full recompute"],
         12, lh=15, right=R, fill=INK)
    y = top + 130
    y = bullet(s, x, y, f"{fact(CC, '1.6×')} throughput and {fact(CC, '2×')} lower end-to-end latency on Sys-X with continuous batching", 12, 17, R) + 6
    y = bullet(s, x, y, q(*Q[12]) + " over prefix caching", 12, 17, R) + 6
    bullet(s, x, y, "The quality price: " + q(*Q[11]), 12, 17, R)
    # ---------------------------------------------------------------- the masking claim as a ratio
    label(s, 40, 440, "THE MASKING CLAIM, AS A RATIO (§3.5, §5.3.1)", INK, right=640)
    scale = 48                                         # px per second
    ox = 250
    rows = [("SSD load, five chunk-caches", CC_LOAD, RED)] + [(n, v, SLATE) for n, v in CC_WAITS]
    for i, (name, val, col) in enumerate(rows):
        y = 466 + i * 34
        fit(s, ox - 8, y + 16, name, 10, left=40, anchor="end", fill=INK, weight="bold" if col == RED else "normal")
        w = float(fact(CC, val).split()[0]) * scale
        rrect(s, ox, y + 4, max(w, 3), 18, col if col == RED else _blend(col, 0.35), rx=3)
        fit(s, ox + max(w, 3) + 8, y + 17, val, 10, right=700, fill=col if col == RED else INK, weight="bold")
    ratios = cc_load_over_queue()
    fit(s, 40, 612, "load ÷ queue wait:  " + "  ·  ".join(f"{r:.0%} {n.split(', ')[1]}" for n, r in ratios), 11, right=640, fill=INK, weight="bold")
    fit(s, 40, 632, "computed from the four numbers above; the claim holds when the ratio is small", 10, right=640, fill=MUTED)
    card(s, 660, 458, 580, 192, IO_C, tint=0.05)
    label(s, 682, 482, "IN THEIR WORDS (§3.5, §5.3.2)", IO_C, right=1230)
    y = quote_block(s, 682, 506, Q[2], 66, 12, 16, 1228)
    y = quote_block(s, 682, y + 6, Q[4], 66, 12, 16, 1228, lead="Without preloading: ")
    quote_block(s, 682, y + 6, Q[3], 66, 12, 16, 1228, lead="And when a preload misses its deadline: ")
    hi = ratios[-1][1]
    footer(s, 692, f"Masking is a ratio of load to queue: {hi:.0%} at high load on a 16 GB/s drive. The claim holds when the ratio is small, and their device keeps it small.", 14)
    write(s, out)


# ============================================================== 08c  Cache-Craft and us
CC_AXES = [   # heading, Cache-Craft, ours
    ("decides?", "only on a missed deadline, after the bytes are spent", "before the bytes, per hit"),
    ("lossless", "no: 30% of tokens recomputed, 90% of the base ROUGE F1 kept", "yes: the same KV either way"),
    ("the drive", "an 8 TB NVMe at 16 GB/s; load ÷ queue 8% at high load", "a consumer NVMe under our own load, which we saturate"),
    ("the working set", "the hot set fits the GPU; the SSD holds the cold tail", "far larger than the GPU; the tier binds on every request"),
    ("what masks the load", "queue time and layer overlap — which we keep", "the same, with a decision on top"),
    ("code", "not released", "on LMCache's public code"),
]


def fig_cachecraft_vs_ours(out):
    Q = QUOTES[CC]
    s = Svg("Cache-Craft and us: the strongest published form of pipeline-it-don't-decide; the objection and our three "
            "answers; four ways to decline a load, theirs after the bytes; axis by axis")
    deck_head(s, "cachecraft", 3, 3,
              "Cache-Craft and us: pipeline it, or decide it",
              "The strongest published form of ‘pipeline it, don't decide’. We keep the pipelining and add the question "
              "it never asks.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · the objection and our answers
    card(s, 40, top, 390, hgt, GPU_C, tint=0.05)
    label(s, 62, top + 28, "THE OBJECTION, OUR ANSWERS", GPU_C, right=418)
    y = para(s, 62, top + 52, wrap("A reviewer will say: SIGMOD'25 showed SSD reuse beats recompute once the load is preloaded "
                                   "layer by layer — and " + q(*Q[2]), 62, 414, 11), 11, 14, 414, INK)
    answers = [
        "We keep the pipelining. LMCache already preloads during the queue wait and overlaps the layers; the decision "
        "sits on top of it, not instead of it.",
        f"Masking is a ratio of load to queue: {cc_load_over_queue()[-1][1]:.0%} at their high load on a 16 GB/s drive. "
        "On a consumer NVMe under load the same bytes take many times longer, and the preloads of queued requests "
        "compete for the drive with the requests already running. The ratio decides, not the queue.",
        f"Their hot set fits the GPU ({fact(CC, '119 GB')} in a {fact(CC, '135 GB')} budget), so the tier decision never "
        "binds for them. Our working set is far larger than the GPU: it binds on every request.",
    ]
    for i, txt in enumerate(answers):
        badge(s, 74, y + 22, i + 1, GPU_C, r=10)
        y = para(s, 92, y + 26, wrap(txt, 92, 414, 11), 11, 14, 414, INK) + 6
    para(s, 62, y + 8, wrap("And they are lossy; we are not. Their speed is bought with measurable quality.", 62, 414, 11, True),
         11, 14, 414, INK, "bold")
    # ---------------------------------------------------------------- middle · four ways to decline a load
    MX0, MX1 = 460, 820
    card(s, MX0, top, 360, hgt, OURS_C, tint=0.05)
    label(s, MX0 + 20, top + 28, "FOUR WAYS TO DECLINE", OURS_C, right=MX1 - 10)
    y = top + 52
    for name, when, cost, col in DECLINE_WAYS:
        fit(s, MX0 + 20, y, name, 12, right=MX0 + 120, fill=col, weight="bold")
        y = para(s, MX0 + 20, y + 16, wrap(when, MX0 + 20, MX1 - 12, 11), 11, 14, MX1 - 12, INK)
        fit(s, MX0 + 20, y + 2, "cost of declining: " + cost, 10, right=MX1 - 12, fill=col, weight="bold")
        y += 24
    label(s, MX0 + 20, y + 10, "THEIRS, ON A TIMELINE", RED, right=MX1 - 10)
    ty = y + 30
    steps = [("preload starts", SLATE), ("dispatch: not landed", RED), ("prefill from scratch", RED)]
    for i, (name, col) in enumerate(steps):
        x = MX0 + 20 + i * 112
        rrect(s, x, ty, 100, 34, _blend(col, 0.12), stroke=col, sw=1.5, rx=6)
        para(s, x + 6, ty + 15, wrap(name, x + 6, x + 96, 9, True), 9, 11, x + 96, col, "bold")
        if i < len(steps) - 1:
            arrow_h(s, x + 102, x + 110, ty + 17, INK, 1.5, 4)
    para(s, MX0 + 20, ty + 56, wrap("The bytes were spent and the recompute is paid too. A deadline is a fallback, not a "
                                    "choice: it never declines to start a load.", MX0 + 20, MX1 - 12, 11), 11, 14, MX1 - 12, INK)
    # ---------------------------------------------------------------- right · axis by axis
    pairs_card(s, 850, top, 390, hgt, "AXIS BY AXIS", OURS_C, CC_AXES, "Cache-Craft", GPU_C)
    footer(s, 692, "We keep their pipelining and add the question they never ask. Where the queue hides the load, our rule says load; where it cannot, theirs has paid twice.", 14)
    write(s, out)


# ============================================================== 09  IMNS'26 — SSD offloading in LMCache, characterized
IN = "kvcache-ssd-offload-lmcache-imns26.pdf"
IMNS_SETS = [   # Table I / Table II: set, pattern (context / prompt), tokens, warm TTFT on the current stack (ms)
    ("A", "same / same", "~94", "93.1 ms"),
    ("B", "same / different", "~318", "49.5 ms"),
    ("C", "different / same", "150–220", "40.1 ms"),
    ("D", "different / different", "350–450", "59.2 ms"),
]
IMNS_LEGACY_A = "27 ms"                      # Set A warm TTFT on the legacy stack, page cache warm


def fig_imns_idea(out):
    Q = QUOTES[IN]
    s = Svg("IMNS'26 in one picture: LMCache's SSD path traced at the block layer on two deployment snapshots and four "
            "short workloads; three findings, the third being that a partial-chunk load can cost more than recomputing "
            "the tail it saves")
    deck_head(s, "imns", 1, 3,
              "LMCache's SSD path at the block layer: a load can cost more than the recompute",
              "An independent, peer-reviewed characterisation of the exact system we build inside: two deployment "
              "snapshots, four workloads, block-device traces.",
              "Their claim is a trade-off, not a winner: buffered I/O hides the read cost behind the page cache; direct "
              "I/O makes it explicit and stable.")
    # ---------------------------------------------------------------- left · snapshots and workloads
    X0, X1 = 40, 640
    label(s, X0, 140, "TWO SNAPSHOTS, FOUR WORKLOADS", INK, right=X1)
    snaps = [
        ("legacy: LMCache " + fact(IN, "0.3.0"), SLATE, 60,
         [f"{fact(IN, 'vLLM 0.9.0')} · buffered I/O + the kernel page cache", f"{fact(IN, 'Samsung 980')} SSD · {fact(IN, 'September 2025')}"]),
        ("current: LMCache " + fact(IN, "0.3.16"), OURS_C, 360,
         [f"{fact(IN, 'vLLM 0.11.0')} · prefix-aware dedup + O_DIRECT", f"{fact(IN, 'RTX 5090')}, {fact(IN, 'Crucial P310')} · {fact(IN, 'March–April 2026')}"]),
    ]
    for title, col, x, lines in snaps:
        rrect(s, x, 156, 280, 74, _blend(col, 0.08), stroke=col, sw=1.5, rx=8)
        fit(s, x + 12, 180, title, 13, right=x + 268, fill=col, weight="bold")
        para(s, x + 12, 200, lines, 10, lh=14, right=x + 268, fill=INK)
    # the 2x2 matrix
    gx, gy, cw, ch = 200, 262, 200, 54
    fit(s, gx + cw / 2, 254, "same prompt", 10, right=gx + cw, anchor="middle", fill=MUTED, weight="bold")
    fit(s, gx + cw + 10 + cw / 2, 254, "different prompt", 10, right=gx + 2 * cw + 10, anchor="middle", fill=MUTED, weight="bold")
    fit(s, gx - 8, gy + ch / 2 + 4, "same context", 10, left=X0, anchor="end", fill=MUTED, weight="bold")
    fit(s, gx - 8, gy + ch + 10 + ch / 2 + 4, "different context", 10, left=X0, anchor="end", fill=MUTED, weight="bold")
    cells = [("A", "exact repeat", 0, 0, RED), ("B", "fixed context, new query", 0, 1, SLATE),
             ("C", "fixed question, new snippets", 1, 0, SLATE), ("D", "unconstrained", 1, 1, SLATE)]
    toks = {name: t for name, _, t, _ in IMNS_SETS}
    for name, what, r, c, col in cells:
        x, y = gx + c * (cw + 10), gy + r * (ch + 10)
        rrect(s, x, y, cw, ch, _blend(col, 0.12), stroke=col, sw=1.5, rx=6)
        fit(s, x + 10, y + 22, f"Set {name} · {fact(IN, toks[name])} tokens", 11, right=x + cw - 6, fill=col, weight="bold")
        fit(s, x + 10, y + 40, what, 10, right=x + cw - 6, fill=INK)
    y = para(s, X0, 410, wrap(f"{fact(IN, '100 requests')} per set, stateless, one after another. All four are short: under two "
                              f"{fact(IN, '256-token')} LMCache chunks, so they stress the partial tail rather than long prefixes.",
                              X0, X1, 11), 11, 14, X1, INK)
    y = quote_block(s, X0, y + 8, Q[4], 96, 11, 14, X1, MUTED, lead="Their own caveat: ", tail=" — version, I/O mode and drive change together.")
    quote_block(s, X0, y + 8, Q[11], 96, 11, 14, X1, MUTED, lead="Where they place it: ", tail=" (their [36] is Cake).")
    # ---------------------------------------------------------------- right · three findings
    BX0, BX1 = 680, 1240
    label(s, BX0, 140, "THREE FINDINGS", INK, right=BX1)
    finds = [
        ("The legacy stack only looks read-free", PURPLE, q(*Q[5]) + " — until the page cache is flushed: " + q(*Q[6]) + "."),
        ("Dedup helps only the exact repeat", GREEN, q(*Q[7]) + "; the other three sets still write 2–5 GB."),
        ("Direct I/O makes the read cost explicit, and it can exceed the recompute", RED, q(*Q[8]) + ": " + q(*Q[9]) + "."),
    ]
    for i, (title, col, body) in enumerate(finds):
        y = 156 + i * 112
        rrect(s, BX0, y, 560, 102, _blend(col, 0.07), stroke=col, sw=1.5, rx=8)
        badge(s, BX0 + 22, y + 24, i + 1, col, r=11)
        fit(s, BX0 + 42, y + 28, title, 13, right=BX1 - 10, fill=col, weight="bold")
        para(s, BX0 + 16, y + 48, wrap(body, BX0 + 16, BX1 - 12, 11), 11, 14, BX1 - 12, INK)
    y = quote_block(s, BX0, 506, Q[10], 92, 11, 14, BX1, MUTED, lead="The conclusion is not that newer is better, but ")
    para(s, BX0, y + 8, wrap(f"Why Set A: about 94 tokens, of which 80 fill five {fact(IN, '16-token')} GPU prefix blocks; the "
                             f"14-token tail lives in one {fact(IN, '256-token')} LMCache chunk file, and every warm request re-reads "
                             "the whole ~12 MB file to get it.", BX0, BX1, 11), 11, 14, BX1, INK)
    footer(s, 692, "The exact system we build on, measured at the block layer by an independent group: the reads are real, and a load can cost more than the recompute it replaces.", 14)
    write(s, out)


# ============================================================== 09b  IMNS'26: what was measured, per workload
def fig_imns_evidence(out):
    Q = QUOTES[IN]
    s = Svg("IMNS'26: what was measured (block traces, two snapshots, four short stateless workloads on a consumer NVMe), "
            "the caveats the authors state, the headline, and the warm TTFT per workload from Table II")
    deck_head(s, "imns", 2, 3,
              "IMNS'26: what was measured, what it found per workload, what it says about loading",
              "Every number is the paper's own: setup §III · the legacy stack §IV · the current stack §V, Table II · "
              "implications §VI.")
    top, hgt, cw = 104, 300, 380
    cols = [(40, GPU_C, "WHAT THEY MEASURED"), (450, IO_C, "THE CAVEATS THEY STATE"), (860, GREEN, "THE HEADLINE")]
    for x, col, title in cols:
        card(s, x, top, cw, hgt, col, tint=0.05)
        label(s, x + 22, top + 28, title, col, right=x + cw - 12)
    x, R = 62, 40 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "Block-device traces of LMCache's storage path on two deployment snapshots, legacy and current", 12, 17, R) + 6
    y = bullet(s, x, y, f"Four sets × {fact(IN, '100 requests')}, stateless, ~94–450 tokens; a workstation GPU ({fact(IN, 'RTX 5090')}) "
                        f"with a consumer NVMe ({fact(IN, 'Crucial P310')}) — the same class of drive as ours", 12, 17, R) + 6
    y = bullet(s, x, y, "Peer-reviewed: IEEE IMNS 2026 · code: not stated", 12, 17, R) + 6
    bullet(s, x, y, "Its own scope, in its words: " + q(*Q[0]), 12, 17, R, INK)
    x, R = 472, 450 + cw - 16
    y = top + 52
    y = bullet(s, x, y, q(*Q[4]) + ": version, I/O mode and drive change together, so no single number is a direct-I/O effect", 12, 17, R) + 6
    y = bullet(s, x, y, "Short contexts, under two chunks: the partial-tail regime, not long prefixes", 12, 17, R) + 6
    y = bullet(s, x, y, "One stateless request after another: no queue, no concurrency, nothing else on the drive", 12, 17, R) + 6
    bullet(s, x, y, "The current version's buffered-I/O path crashed in their environment, so it is not in the comparison", 12, 17, R)
    x, R = 882, 860 + cw - 16
    fit(s, x, top + 84, f"{fact(IN, IMNS_LEGACY_A)} → {fact(IN, '93.1 ms')}", 26, right=x + 220, fill=GREEN, weight="bold")
    para(s, x + 224, top + 70, ["Set A warm TTFT,", "legacy → current"], 12, lh=16, right=R, fill=INK)
    y = top + 112
    y = bullet(s, x, y, "Because " + q(*Q[15]), 12, 17, R) + 6
    y = bullet(s, x, y, f"Writes on the exact repeat: {fact(IN, '1.62 GB')} → {fact(IN, '11.75 MB')} with dedup", 12, 17, R) + 6
    bullet(s, x, y, f"Hidden reads: about {fact(IN, '1 GB')} in {fact(IN, '683 ms')} once the page cache is flushed", 12, 17, R)
    # ---------------------------------------------------------------- warm TTFT per set
    label(s, 40, 440, "WARM TTFT PER SET, CURRENT STACK (TABLE II)", INK, right=640)
    base, scale, bw = 616, 1.4, 56
    s.line(60, base, 640, base, INK, 1.5)
    ref = float(fact(IN, IMNS_LEGACY_A).split()[0]) * scale
    s.dashed(60, base - ref, 556, base - ref, SLATE, 1.5, 6, 4)
    fit(s, 562, base - ref - 2, "legacy Set A", 9, right=640, fill=SLATE, weight="bold")
    fit(s, 562, base - ref + 10, IMNS_LEGACY_A, 9, right=640, fill=SLATE, weight="bold")
    for i, (name, pattern, toks, val) in enumerate(IMNS_SETS):
        x = 90 + i * 130
        v = float(fact(IN, val).split()[0])
        h = v * scale
        col = RED if name == "A" else SLATE
        rrect(s, x, base - h, bw, h, col, rx=3)
        centered(s, x + bw / 2, base - h - 6, val, 11, x - 20, x + bw + 20, col, "bold")
        centered(s, x + bw / 2, base + 16, f"Set {name}", 10, x - 20, x + bw + 20, INK, "bold")
        centered(s, x + bw / 2, base + 28, f"{toks} tokens", 9, x - 24, x + bw + 24, MUTED)
    fit(s, 60, 662, "the shortest prompt is the slowest: Set A re-reads a ~12 MB partial chunk on every warm request", 10, right=640, fill=RED, weight="bold")
    card(s, 660, 458, 580, 192, IO_C, tint=0.05)
    label(s, 682, 482, "IN THEIR WORDS (§V, §VI)", IO_C, right=1230)
    y = quote_block(s, 682, 506, Q[14], 72, 11, 14, 1228)
    y = quote_block(s, 682, y + 6, Q[1], 72, 11, 14, 1228, lead="In short-context, partial-chunk regimes, ")
    quote_block(s, 682, y + 6, Q[3], 72, 11, 14, 1228)
    footer(s, 692, "Independent, peer-reviewed, on LMCache itself: once the reads are explicit, a partial-chunk load loses to recomputing the tail — on a consumer NVMe like ours.", 14)
    write(s, out)


# ============================================================== 09c  IMNS'26 and us
IN_AXES = [   # heading, IMNS'26, ours
    ("what it is", "a characterisation: traces and findings, no new mechanism", "a decision, and a bound on what it is worth"),
    ("the regime", "~94–450-token stateless requests, one at a time; the partial-chunk tail",
     "long RAG prompts under load: a queue, and a store stream"),
    ("the remedy", "layout: persist the tail on its own, lay chunks out by prefix", "policy: load or recompute, per hit, from a measurement"),
    ("the drive", "a Samsung 980, then a Crucial P310 — consumer NVMe, like ours", "a consumer NVMe under our own load, which we saturate"),
    ("what it cannot see", "what load and concurrency add: nothing ever waits on the drive", "the state of the drive at this moment"),
    ("code", "not stated", "on LMCache's public code"),
]


def fig_imns_vs_ours(out):
    Q = QUOTES[IN]
    s = Svg("IMNS'26 and us: an ally — block-level evidence for our premise on our exact system; their remedy is layout, "
            "ours is policy, and they leave the policy explicitly unclaimed")
    deck_head(s, "imns", 3, 3,
              "IMNS'26 and us: they measured the reads; we decide on them",
              "An ally, not a competitor: block-level evidence for our premise on our exact system, with the policy left "
              "explicitly unclaimed.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · what it gives us
    card(s, 40, top, 390, hgt, GREEN, tint=0.05)
    label(s, 62, top + 28, "WHAT IT GIVES US", GREEN, right=418)
    y = top + 52
    y = bullet(s, 62, y, "Our premise, on LMCache itself, from an independent group: " + q(*Q[1]), 12, 17, 414) + 8
    y = bullet(s, 62, y, "The assumption it refines — work on context reuse " + q(*Q[2]) + ". " + q(*Q[3]), 12, 17, 414) + 8
    y = bullet(s, 62, y, "The line to Cake, in their related work: " + q(*Q[12]) + " " + q(*Q[13]), 12, 17, 414) + 8
    para(s, 62, y + 6, wrap("And a warning for anyone measuring LMCache's disk path: with buffered I/O the warm reads vanish "
                            "into the page cache and the SSD looks idle, so the backend a run used has to be checked before trusting it.",
                            62, 414, 11, True), 11, 14, 414, INK, "bold")
    # ---------------------------------------------------------------- middle · layout, or policy
    MX0, MX1 = 460, 820
    card(s, MX0, top, 360, hgt, OURS_C, tint=0.05)
    label(s, MX0 + 20, top + 28, "LAYOUT, OR POLICY", OURS_C, right=MX1 - 10)
    rrect(s, MX0 + 20, top + 46, 320, 46, _blend(RED, 0.10), stroke=RED, sw=1.5, rx=8)
    centered(s, MX0 + 180, top + 66, "a partial-chunk load costs more", 12, MX0 + 20, MX0 + 340, RED, "bold")
    centered(s, MX0 + 180, top + 82, "than the tail it saves", 12, MX0 + 20, MX0 + 340, RED, "bold")
    arrow_v(s, MX0 + 100, top + 94, top + 118, SLATE, 2, 6)
    arrow_v(s, MX0 + 260, top + 94, top + 118, OURS_C, 2, 6)
    rrect(s, MX0 + 20, top + 120, 152, 150, _blend(SLATE, 0.08), stroke=SLATE, sw=1.5, rx=8)
    fit(s, MX0 + 30, top + 142, "their remedy: layout", 11, right=MX0 + 168, fill=SLATE, weight="bold")
    para(s, MX0 + 30, top + 162, wrap("Finer-grained persistence for partial tails; chunk-aware dedup and layout", MX0 + 30, MX0 + 166, 10),
         10, 13, MX0 + 166, INK)
    fit(s, MX0 + 30, top + 236, "make the load cheaper", 10, right=MX0 + 168, fill=SLATE, weight="bold")
    fit(s, MX0 + 30, top + 252, "the crossover moves", 10, right=MX0 + 168, fill=MUTED)
    rrect(s, MX0 + 188, top + 120, 152, 150, _blend(OURS_C, 0.10), stroke=OURS_C, sw=1.5, rx=8)
    fit(s, MX0 + 198, top + 142, "ours: policy", 11, right=MX0 + 336, fill=OURS_C, weight="bold")
    para(s, MX0 + 198, top + 162, wrap("Decide, per hit, whether to load at all, from what the drive is doing now", MX0 + 198, MX0 + 334, 10),
         10, 13, MX0 + 334, INK)
    fit(s, MX0 + 198, top + 236, "skip the loads that lose", 10, right=MX0 + 336, fill=OURS_C, weight="bold")
    fit(s, MX0 + 198, top + 252, "wherever the crossover is", 10, right=MX0 + 336, fill=MUTED)
    y = quote_block(s, MX0 + 20, top + 298, Q[0], 52, 11, 14, MX1 - 12, MUTED, lead="They leave the policy explicitly: ")
    y = para(s, MX0 + 20, y + 10, wrap("The two compose: a cheaper load moves the crossover; a decision finds it wherever it is.",
                                       MX0 + 20, MX1 - 12, 12, True), 12, 17, MX1 - 12, INK, "bold")
    para(s, MX0 + 20, y + 8, wrap("Same class of drive as ours, and the effect appears with one request at a time. What load "
                                  "adds to it — the queue, the store stream, the drive shared — is what our rule reads.",
                                  MX0 + 20, MX1 - 12, 11), 11, 14, MX1 - 12, INK)
    # ---------------------------------------------------------------- right · axis by axis
    pairs_card(s, 850, top, 390, hgt, "AXIS BY AXIS", OURS_C, IN_AXES, "IMNS'26", GPU_C)
    footer(s, 692, "They measured the reads; we decide on them. Their remedy is layout, ours is policy, and they leave the policy explicitly unclaimed.", 15)
    write(s, out)


# ============================================================== 10  CachedAttention / AttentionStore
CA = "cachedattention-2403.19708.pdf"


def ca_disk_load_floor():
    """The same 5 GB of KV off a disk of 'less than 5 GB/s' — their own two cells, divided. A floor,
    not an estimate: the bandwidth is stated as an upper bound, so the time is a lower bound."""
    return 5.0 / 5.0                                        # GB / (GB/s) = seconds


def ca_disk_over_prefill():
    """That floor against the 360 ms of prefill it would have saved."""
    return ca_disk_load_floor() * 1000 / 360


CA_HITS = [   # policy, overall hit rate, DRAM hits as the paper states them, colour (§4.3.3, 128 GB / 10 TB)
    ("CachedAttention", "86%", None, "99.6%", GREEN),       # a share of the hits
    ("LRU", "58%", "0.6%", None, SLATE),                    # an absolute hit rate
    ("FIFO", "48%", "0.5%", None, SLATE),
]


def ca_hit_split(total, dram_abs, dram_share):
    """A policy's hit rate split into the tier that served it, from the cells the paper prints."""
    t = float(total.rstrip("%"))
    dram = t * float(dram_share.rstrip("%")) / 100 if dram_share else float(dram_abs.rstrip("%"))
    return dram, t - dram


def fig_cachedattention_idea(out):
    Q = QUOTES[CA]
    s = Svg("CachedAttention / AttentionStore in one picture: three tiers with a real 10 TB SSD, the compute-versus-load "
            "asymmetry in the paper's own numbers, and the job queue used as an oracle so that the disk is never on the "
            "critical path")
    deck_head(s, "cachedattention", 1, 3,
              "Predict what the queue will need, and the disk is never on the critical path",
              "USENIX ATC'24, from Huawei Cloud: the ancestor of prefetch-on-arrival, with three tiers and a real "
              "10 TB SSD under the DRAM.",
              "It states the compute-versus-load asymmetry in numbers, then answers it with placement: on a hit the KV is "
              "always loaded, and recomputation is only the baseline.")
    # ---------------------------------------------------------------- left · the tiers and the two hops
    X0, X1 = 40, 640
    label(s, X0, 140, "THREE TIERS, AND WHAT EACH HOP COSTS", INK, right=X1)
    tiers = [
        ("HBM", "the GPUs", GPU_C, 158, f"{fact(CA, '4× A100')}, {fact(CA, '80 GB HBM')} each"),
        ("DRAM", "host memory", PURPLE, 240, f"{fact(CA, '128 GB')} — where a hit has to be already, by the time it is needed"),
        ("SSD", "the capacity tier", RED, 322, f"{fact(CA, '10 TB')} — " + q(*Q[17]) + ", and the tier the hit rate comes from"),
    ]
    for name, what, col, y, note in tiers:
        box(s, X0, y, 200, 58, col, tint=0.10)
        centered(s, X0 + 100, y + 28, name, 17, X0, X0 + 200, col, "bold")
        centered(s, X0 + 100, y + 46, what, 10, X0, X0 + 200, MUTED)
        para(s, 256, y + 18, wrap(note, 256, X1, 11), 11, 15, X1, INK)
    for gy, txt in ((220, f"PCIe Gen 4 · {fact(CA, '26 GB/s')}"), (302, f"the disks: less than {fact(CA, '5 GB/s')}")):
        arrow_v(s, 96, gy, gy + 18, INK, 1.8, 5)
        arrow_v(s, 136, gy + 18, gy, INK, 1.8, 5)
        fit(s, 256, gy + 16, txt, 11, right=X1, fill=MUTED, weight="bold")
    # ---------------------------------------------------------------- left · recompute or load
    label(s, X0, 398, "RECOMPUTE, OR LOAD? THEIR OWN NUMBERS (§2.4)", INK, right=X1)
    BAR, SC = 236, 0.26                                     # bar origin, px per ms
    rows = [
        ("recompute on the GPU", f"prefill 2K tokens", 360, fact(CA, "360 ms"), GPU_C),
        ("load from DRAM", f"the same {fact(CA, '5 GB')} over PCIe", 192, fact(CA, "192 ms"), PURPLE),
        ("load from the SSD", "the same 5 GB, at best", 1000, f"more than {ca_disk_load_floor() * 1000:,.0f} ms", RED),
    ]
    for i, (name, sub, ms, printed, col) in enumerate(rows):
        y = 418 + i * 44
        fit(s, X0, y + 12, name, 11, right=BAR - 10, fill=col, weight="bold")
        fit(s, X0, y + 25, sub, 10, right=BAR - 10, fill=MUTED)
        w = ms * SC
        rrect(s, BAR, y, w, 26, col, rx=3)
        fit(s, BAR + w + 8, y + 18, printed, 11, right=X1, fill=col, weight="bold")
    y = para(s, X0, 556, wrap("They print the first two. The third is their own arithmetic — " + q(*Q[3]) +
                              f" — so the same 5 GB is at least {ca_disk_load_floor():.0f} s off the disk, "
                              f"{ca_disk_over_prefill():.1f}× the recompute it would have saved.", X0, X1, 11), 11, 14, X1, INK)
    quote_block(s, X0, y + 6, Q[4], 96, 11, 14, X1, MUTED, lead="The conclusion they draw is placement, not decision: ")
    # ---------------------------------------------------------------- right · the queue as an oracle
    BX0, BX1 = 680, 1240
    label(s, BX0, 140, "THE JOB QUEUE IS THE ORACLE", INK, right=BX1)
    rrect(s, BX0, 178, 64, 44, _blend(GPU_C, 0.16), stroke=GPU_C, sw=1.5, rx=6)
    centered(s, BX0 + 32, 198, "Job 1", 11, BX0, BX0 + 64, GPU_C, "bold")
    centered(s, BX0 + 32, 212, "running", 9, BX0, BX0 + 64, MUTED)
    qx, qw, gap = 756, 52, 5
    for i in range(8):
        x = qx + i * (qw + gap)
        col = OURS_C if i < 2 else SLATE if i < 6 else MUTED
        rrect(s, x, 178, qw, 44, _blend(col, 0.14), stroke=col, sw=1.4, rx=5)
        centered(s, x + qw / 2, 198, f"Job {i + 2}", 11, x, x + qw, col, "bold")
        centered(s, x + qw / 2, 212, "waiting", 9, x, x + qw, MUTED)
    for above, n, col, txt in ((True, 2, OURS_C, "look-ahead prefetching window, size 2  ·  L_pw = C_mem / S_kv"),
                               (False, 6, SLATE, "look-ahead eviction window, size 6  ·  (C_mem + C_disk) / S_kv")):
        right = qx + n * (qw + gap) - gap
        edge, tick = (170, 176) if above else (230, 224)
        s.line(qx - 2, edge, right + 2, edge, col, 1.6)
        s.line(qx - 2, edge, qx - 2, tick, col, 1.6)
        s.line(right + 2, edge, right + 2, tick, col, 1.6)
        fit(s, qx, edge - 8 if above else edge + 16, txt, 10, right=BX1, fill=col, weight="bold")
    y = quote_block(s, BX0, 268, Q[5], 92, 11, 14, BX1, MUTED, lead="Why it can: ")
    quote_block(s, BX0, y + 4, Q[6], 92, 11, 14, BX1, INK, lead="What it does with it: ")
    label(s, BX0, 340, "FIVE MECHANISMS, AND NOT ONE OF THEM A CHOICE", INK, right=BX1)
    mechs = [
        ("Layer-wise pre-loading", GPU_C, "Copy layer i+1 from DRAM under the prefill of layer i; a read buffer "
                                          "sized B(T_load·L_hist − T_pref·L_new) for when " + q(*Q[9]) + "."),
        ("Asynchronous saving", GREEN, "Write the KV back on a separate stream under the decode, so saving never blocks "
                                       "the request that produced it."),
        ("Scheduler-aware fetching", OURS_C, "The prefetching window above: on a disk hit for a job that is still waiting, "
                                             "pull it up to DRAM before that job runs."),
        ("Scheduler-aware eviction", OURS_C, "Belady over the queue it can see — " + q(*Q[7]) + ", and the tail of the "
                                             "window is evicted first."),
        ("Decoupled positional encoding", PURPLE, "Position is applied after the load, so context-window truncation no "
                                                  "longer invalidates a saved session."),
    ]
    y = 354
    for i, (name, col, body) in enumerate(mechs):
        badge(s, BX0 + 12, y + 10, i + 1, col, r=10)
        fit(s, BX0 + 32, y + 14, name, 12, right=BX1, fill=col, weight="bold")
        y = para(s, BX0 + 32, y + 30, wrap(body, BX0 + 32, BX1, 10), 10, 12, BX1, INK) + 8
    footer(s, 692, "Every mechanism makes the load land earlier or cost less. Not one of them asks whether the load is worth "
                   "making: on a hit, the KV is always loaded.", 15)
    write(s, out)


# ============================================================== 10b  CachedAttention: what it built and showed
def fig_cachedattention_evidence(out):
    Q = QUOTES[CA]
    s = Svg("CachedAttention: what was built and measured (their own PyTorch engine on four A100s with 128 GB of DRAM and "
            "a 10 TB SSD, ShareGPT multi-turn sessions), the headline against recomputation, and where the hits actually "
            "landed — over 99.6 per cent of them in DRAM")
    deck_head(s, "cachedattention", 2, 3,
              "CachedAttention: what it built, what it showed, and where the hits landed",
              "Every number is the paper's own: setup §4.1 · end-to-end §4.2 · eviction §4.3.3 · storage mediums §4.3.7 · "
              "arrival rates §4.3.8.")
    top, hgt, cw = 104, 300, 380
    cols = [(40, GPU_C, "WHAT THEY BUILT AND RAN"), (450, IO_C, "THE SCOPE THEY STATE"), (860, GREEN, "THE HEADLINE")]
    for x, col, title in cols:
        card(s, x, top, cw, hgt, col, tint=0.05)
        label(s, x + 22, top + 28, title, col, right=x + cw - 12)
    x, R = 62, 40 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "Their own engine, not vLLM and not LMCache: PyTorch and Transformers, continuous batching, "
                        + q(*Q[19]), 12, 17, R) + 6
    y = bullet(s, x, y, f"{fact(CA, '4× A100')} with {fact(CA, '80 GB HBM')} each, {fact(CA, '128 GB')} of DRAM and "
                        f"{fact(CA, '10 TB')} of SSD over {fact(CA, 'PCIe Gen 4')}", 12, 17, R) + 6
    y = bullet(s, x, y, f"ShareGPT: {fact(CA, '9K')} sessions, {fact(CA, '5.75')} turns each on average, about "
                        f"{fact(CA, '52K')} turns; warm up on {fact(CA, '10K')}, measure the next {fact(CA, '42K')}", 12, 17, R) + 6
    bullet(s, x, y, "The baseline is recomputation: " + q(*Q[12]) + ". Peer-reviewed at USENIX ATC 2024.", 12, 17, R)
    x, R = 472, 450 + cw - 16
    y = top + 52
    y = bullet(s, x, y, "An item is a whole conversation, not a prefix: " + q(*Q[13]), 12, 17, R) + 6
    y = bullet(s, x, y, f"Arrivals are synthetic — Poisson, {fact(CA, 'λ = 1.0')} sessions per second — the dataset carries "
                        "no timestamps", 12, 17, R) + 6
    y = bullet(s, x, y, "The load sweep never leaves the DRAM-hit regime: " + q(*Q[18]) + f", TTFT {fact(CA, '0.122 s')} to "
                        f"{fact(CA, '0.154 s')}", 12, 17, R) + 6
    bullet(s, x, y, "Code: not published; IMPRESS had to reimplement it — " + q(*QUOTES[IM][16]), 12, 17, R)
    x, R = 882, 860 + cw - 16
    fit(s, x, top + 84, f"−{fact(CA, '87%')}", 30, right=x + 110, fill=GREEN, weight="bold")
    para(s, x + 116, top + 70, ["TTFT at best, against", "recomputing every turn"], 12, lh=16, right=R, fill=INK)
    y = top + 112
    y = bullet(s, x, y, f"TTFT down {fact(CA, '85%')} / {fact(CA, '61%')} / 87% / {fact(CA, '86%')} on LLaMA-13B, 65B, 70B "
                        "and Falcon-40B", 12, 17, R) + 6
    y = bullet(s, x, y, f"Prefill throughput {fact(CA, '6.8×')} / {fact(CA, '2.6×')} / {fact(CA, '7.8×')} / "
                        f"{fact(CA, '7.2×')}; GPU time {fact(CA, '4.0×')} / 1.9× / 3.3× / 3.4×", 12, 17, R) + 6
    bullet(s, x, y, f"Hit rates 86% / {fact(CA, '71%')} / {fact(CA, '89%')} / {fact(CA, '90%')}, and end-to-end cost down "
                    f"by up to {fact(CA, '70%')}", 12, 17, R)
    # ---------------------------------------------------------------- where the hits landed
    label(s, 40, 442, "WHERE THE HITS LANDED (§4.3.3)", INK, right=640)
    BAR, SC = 200, 3.4                                      # bar origin, px per point of hit rate
    for i, (name, total, dram_abs, dram_share, col) in enumerate(CA_HITS):
        y = 462 + i * 40
        dram, disk = ca_hit_split(fact(CA, total), fact(CA, dram_abs) if dram_abs else None,
                                  fact(CA, dram_share) if dram_share else None)
        fit(s, 40, y + 12, name, 12, right=BAR - 10, fill=col, weight="bold")
        fit(s, 40, y + 25, f"{dram_share} of hits in DRAM" if dram_share else f"{dram_abs} in DRAM", 10,
            right=BAR - 10, fill=MUTED)
        dw, kw = max(3.0, dram * SC), max(3.0, disk * SC)
        rrect(s, BAR, y, dw, 26, PURPLE, rx=3)
        rrect(s, BAR + dw + 1, y, kw, 26, RED, rx=3)
        fit(s, BAR + dw + kw + 13, y + 18, f"{total} hit rate", 11, right=640, fill=INK, weight="bold")
    for j, (nm, col) in enumerate((("served from DRAM", PURPLE), ("served from the SSD", RED))):
        rrect(s, BAR + j * 190, 580, 14, 14, col, rx=3)
        fit(s, BAR + j * 190 + 20, 592, nm, 11, right=640, fill=col, weight="bold")
    para(s, 40, 612, wrap("Same sessions, same drive: what changes is which tier answers. The look-ahead window moved "
                          "CachedAttention's hits into DRAM before the job ran.", 40, 640, 11), 11, 14, 640, INK)
    # ---------------------------------------------------------------- the sentence that matters to us
    card(s, 660, 430, 580, 226, IO_C, tint=0.05)
    label(s, 682, 454, "THE SENTENCE THAT MATTERS TO US", IO_C, right=1230)
    y = quote_block(s, 682, 478, Q[10], 72, 12, 16, 1228, INK, lead="CA reaches a hit rate of 86%, ")
    y = quote_block(s, 682, y + 6, Q[11], 72, 12, 16, 1228, MUTED, lead="And why the others do not: ")
    para(s, 682, y + 8, wrap("So the SSD is where the capacity comes from — " + q(*Q[15]) + f", and HBM with DRAM reaches "
                             f"only {fact(CA, '1.7%')} to {fact(CA, '19.1%')} — and yet almost nothing is read from it "
                             "while a request is waiting. The disk buys the hit rate; the queue keeps it off the clock.",
                             682, 1228, 12), 12, 16, 1228, INK)
    footer(s, 692, "The strongest published form of: prefetch from the queue and the SSD disappears — on a real 10 TB "
                   "tier nothing else was reading.", 15)
    write(s, out)


# ============================================================== 10c  CachedAttention and us
CA_ASSUMES = [   # the assumption under the 99.6 %, what it needs to hold, and what we do about it
    ("The queue is an oracle",
     "the KV a request needs is known while the request is still waiting",
     "we do not dispute it: where the queue sees far enough, prefetching wins"),
    ("The wait is long enough to move it",
     "a session's KV is gigabytes, and their own numbers put 5 GB above a second off the disk",
     "the shorter the wait, the more of that second lands on the clock"),
    ("Nothing else is using the drive",
     "no other request is reading or writing the same tier at the same moment",
     "under saturation the fetch lengthens the queue it was hiding in"),
]

CA_AXES = [   # heading, CachedAttention, ours
    ("what it decides", "nothing: on a hit the KV is always loaded; recomputation is the baseline",
     "load or recompute, per hit"),
    ("how it knows the future", "the job queue's look-ahead window", "no oracle: it reads the tier at the moment of the hit"),
    ("the unit", "a whole conversation session, all of it or none", "a chunk of a shared prefix"),
    ("the substrate", "their own PyTorch engine, 4× A100, a 10 TB SSD", "vLLM with LMCache, on a consumer NVMe"),
    ("the load studied", "0.5 to 2.0 sessions/s, never out of the DRAM-hit regime",
     "up to tier saturation, where the fetch competes with the store stream"),
    ("code", "not published; IMPRESS reimplemented it", "on LMCache's public code"),
]


def fig_cachedattention_vs_ours(out):
    Q = QUOTES[CA]
    s = Svg("CachedAttention and us: it predicts which KV the near future needs and moves it early; it never asks whether "
            "moving it is worth more than recomputing it. The three conditions its DRAM-hit result stands on, and an "
            "axis-by-axis comparison")
    deck_head(s, "cachedattention", 3, 3,
              "CachedAttention and us: it predicts the queue, we price the load",
              "The oldest and strongest form of: prefetch from the queue and the SSD disappears — and it holds, under "
              "three conditions this setup satisfies.")
    top, hgt = 104, 550
    # ---------------------------------------------------------------- left · what it gives us
    card(s, 40, top, 390, hgt, GREEN, tint=0.05)
    label(s, 62, top + 28, "WHAT IT GIVES US", GREEN, right=418)
    y = top + 52
    y = bullet(s, 62, y, "Their own framing: " + q(*Q[12]) + " — recomputation is the thing to beat, never a runtime "
                         "option.", 12, 17, 414) + 8
    y = bullet(s, 62, y, "The asymmetry, in numbers and before the rest of this deck: " + q(*Q[1]) + ", while " +
                         q(*Q[2]) + ".", 12, 17, 414) + 8
    y = bullet(s, 62, y, "And the conclusion they draw from it — " + q(*Q[4]) + " — which is a placement rule, not a "
                         "decision rule.", 12, 17, 414) + 8
    y = bullet(s, 62, y, "The origin of the family we sit in: prefetch on arrival into the queue, from 2024, with a real "
                         "10 TB tier. This is the paper to cite for it.", 12, 17, 414) + 8
    y = bullet(s, 62, y, "And their own finding about load, which we quote rather than argue with: " + q(*Q[14]) +
                         f" — over the {fact(CA, '0.5 to 2.0')} sessions/s they sweep.", 12, 17, 414) + 8
    para(s, 62, y + 4, wrap("So we never call queue-driven prefetching new, and we never claim it does not work. It does.",
                            62, 414, 12, True), 12, 17, 414, INK, "bold")
    # ---------------------------------------------------------------- middle · what the DRAM-hit result assumes
    MX0, MX1 = 460, 820
    card(s, MX0, top, 360, hgt, OURS_C, tint=0.05)
    label(s, MX0 + 20, top + 28, "WHAT THE 99.6% ASSUMES", OURS_C, right=MX1 - 10)
    for i, (name, needs, ours) in enumerate(CA_ASSUMES):
        y = top + 46 + i * 146
        rrect(s, MX0 + 20, y, 320, 134, _blend(SLATE, 0.07), stroke=SLATE, sw=1.4, rx=8)
        badge(s, MX0 + 38, y + 22, i + 1, SLATE, r=10)
        fit(s, MX0 + 58, y + 26, name, 12, right=MX0 + 332, fill=INK, weight="bold")
        yy = _pair(s, MX0 + 30, y + 50, "needs", needs, SLATE, MX0 + 330)
        _pair(s, MX0 + 30, yy + 4, "ours", ours, OURS_C, MX0 + 330)
    para(s, MX0 + 20, top + 486, wrap("Their DRAM-hit result is the outcome of an unsaturated tier under a queue that "
                                      "could be read far enough ahead. We take it as a boundary condition, and we measure "
                                      "where it ends.", MX0 + 20, MX1 - 12, 12, True), 12, 17, MX1 - 12, INK, "bold")
    # ---------------------------------------------------------------- right · axis by axis
    pairs_card(s, 850, top, 390, hgt, "AXIS BY AXIS", OURS_C, CA_AXES, "CA", PURPLE)
    footer(s, 692, "It predicts which KV the near future needs and moves it early; it never prices that move against the "
                   "recompute, or against the queue behind it.", 14)
    write(s, out)


# ============================================================== the deck
FIGURES = [
    ("01a_pykv_idea.svg",     fig_pykv_idea),
    ("01b_pykv_evidence.svg", fig_pykv_evidence),
    ("01c_pykv_vs_ours.svg",  fig_pykv_vs_ours),
    ("02a_cake_idea.svg", fig_cake_idea),
    ("02b_cake_evidence.svg", fig_cake_evidence),
    ("02c_cake_vs_ours.svg", fig_cake_vs_ours),
    ("03a_hicache_idea.svg", fig_hicache_idea),
    ("03b_hicache_evidence.svg", fig_hicache_evidence),
    ("03c_hicache_vs_ours.svg", fig_hicache_vs_ours),
    ("04a_cacheflow_idea.svg", fig_cacheflow_idea),
    ("04b_cacheflow_evidence.svg", fig_cacheflow_evidence),
    ("04c_cacheflow_vs_ours.svg", fig_cacheflow_vs_ours),
    ("05a_mtds_idea.svg", fig_mtds_idea),
    ("05b_mtds_evidence.svg", fig_mtds_evidence),
    ("05c_mtds_vs_ours.svg", fig_mtds_vs_ours),
    ("06a_impress_idea.svg", fig_impress_idea),
    ("06b_impress_evidence.svg", fig_impress_evidence),
    ("06c_impress_vs_ours.svg", fig_impress_vs_ours),
    ("07a_lmcache_idea.svg", fig_lmcache_idea),
    ("07b_lmcache_evidence.svg", fig_lmcache_evidence),
    ("07c_lmcache_vs_ours.svg", fig_lmcache_vs_ours),
    ("08a_cachecraft_idea.svg", fig_cachecraft_idea),
    ("08b_cachecraft_evidence.svg", fig_cachecraft_evidence),
    ("08c_cachecraft_vs_ours.svg", fig_cachecraft_vs_ours),
    ("09a_imns_idea.svg", fig_imns_idea),
    ("09b_imns_evidence.svg", fig_imns_evidence),
    ("09c_imns_vs_ours.svg", fig_imns_vs_ours),
    ("10a_cachedattention_idea.svg", fig_cachedattention_idea),
    ("10b_cachedattention_evidence.svg", fig_cachedattention_evidence),
    ("10c_cachedattention_vs_ours.svg", fig_cachedattention_vs_ours),
]


def main(argv):
    root = argv[0] if argv else DECK
    out_dir = os.path.join(root, "svg")
    os.makedirs(out_dir, exist_ok=True)
    for name, fn in FIGURES:
        fn(os.path.join(out_dir, name))
        print("wrote", os.path.join("svg", name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
