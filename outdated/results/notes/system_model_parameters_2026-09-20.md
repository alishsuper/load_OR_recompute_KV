# System-model parameters, as read on 2026-09-20 (for the proposal's §3 and the 09-21 deck's model slide)

The professors' board of 09-14 (`slides/09142026/S__20324355.jpg`) wrote vLLM's scheduler in four letters — **B** batch size,
**L** length of prefill, **S** tokens per step, **G** GPU memory allocated to inference — and asked for a formal model, its
assumptions and its trade-offs. Each value below is read from a run's own log or from the installed source, never recalled.

| symbol | value in our runs | where it was read |
|---|---|---|
| B | **4** running requests (`--max-num-seqs 4`); the client keeps up to 8 outstanding (`--concurrency 8`), so a waiting queue forms | `scripts/t102_gated_admission.sh` (the engine's command line) |
| L | **6,770** tokens on average in the Llama-2 workload (6,770,457 prompt tokens over 1,000 requests), at most 8,192 (`--max-model-len 8192`) | arm verdict of `lm_g1l_cpuonly`, `logs/t102_gated_admission_chain.log` |
| S | **2,048** tokens per step, chunked prefill on (`enable_chunked_prefill=True`) | vLLM 0.27.1 `engine/arg_utils.py`: the default for an API server on a GPU under 70 GB; we do not set it and the log does not print it — **read from source, not observed** |
| G | **65,536 tokens** of GPU KV cache on both models (`--kv-cache-memory-bytes` chosen per model so the token capacity is equal) | `GPU KV cache size: 65,536 tokens` in `logs/serve_lmcache_lm_g1l_gated.log` and `…lm_g1q_disk.log` |
| c | **256** tokens per chunk; trailing partial chunk not stored; decode KV not stored; loads synchronous | the run's `Creating LMCacheEngine with config: {'chunk_size': 256, … 'save_unfull_chunk': False, 'save_decode_cache': False, 'enable_async_loading': False}` line |
| k | 0.5 MB/token (Llama-2-7B), 56 KB/token (Qwen2.5-7B) | model configs; the binding note `mtds_eq9_binding_2026-09-10.md` |

**Scheduling order** (vLLM 0.27.1 `v1/core/sched/scheduler.py`): "First, schedule the RUNNING requests", then "Next, schedule the
WAITING requests", within `token_budget = max_num_scheduled_tokens` and `max_num_running_reqs = max_num_seqs`.

**The directory** (LMCache 0.5.4): each level's index is an in-memory dictionary (`LocalDiskBackend.dict`: chunk key → file
metadata; the SSD holds only the bytes). `StorageManager.batched_contains` walks the levels in order, each returning how many
LEADING chunks it holds (prefix match). Under tensor parallelism the scheduler's lookup client asks every worker and takes
`min(results)`.

**Checking time** — `tools/directory_check_bench.py` (LMCache's own `contains()`, index of 200,000 chunks, 2,000 lookups each,
2026-09-20, no engine, no I/O):

| hit | probes | median | p99 |
|---|---|---|---|
| one document, 3,328 tokens | 13 | 5.6 µs | 7.2 µs |
| two documents, 6,656 tokens | 26 | 11.2 µs | 23.4 µs |
| a full 8,192-token prompt | 32 | 13.6 µs | 26.3 µs |

One chunk's recompute at the measured Llama-2 prefill cost is 256 × 300 µs = 77 ms, so a full-prompt check is about 1/5,000 of ONE
chunk's recompute. NOT included: the inter-process round trip between the scheduler and each worker's lookup server — the number is
the directory's own cost, a lower bound on a lookup's.

**The rate is not a constant of the drive** (`lm_g1l_gated`, rank 0's `wait_svc_mbps`): 4,653 MB/s at 14:29:45 → 3,315 (14:30:29) →
1,648 (14:31:45) → 882 (14:33:45): five-fold in four minutes as the store stream built up.

**The rule as an adaptive token threshold — a worked example from the formula, NOT a measurement.** The implemented rule declines iff
`(Q + h·k) / R > p·h`. Solved for the hit length: load iff `h > h* = Q / (R·p − k)` when `R·p > k`, and never when `R·p ≤ k`. With
Llama-2-7B's `k` = 32 layers × 2 × 4,096 × 2 bytes = 524,288 bytes per token and the measured `p` = 300 µs per token:

| delivered rate R | queued ahead Q | R·p (bytes/token) | threshold h* |
|---|---|---|---|
| 3 GB/s | 1 GB | 900,000 | **2,662 tokens** (about 2,700) |
| 3 GB/s | 3 GB | 900,000 | **7,985 tokens** (about 8,000) |
| 0.88 GB/s | any | 264,000 < k | **no length wins** |

So the professors' token-size condition is inside the rule; what the rule adds is that the threshold is computed per hit from the
measured state of the drive. It is consistent with T104: a two-document hit beats recompute more often than a one-document hit.
