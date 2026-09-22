# SGLang HiCache — the hierarchical KV cache in `sgl-project/sglang`

**No paper.** A shipped subsystem of the SGLang inference engine (Apache-2.0) · docs
`docs/docs/advanced_features/hicache{,_design,_best_practices}.mdx` · announcement blog
[lmsys.org/blog/2025-09-10-sglang-hicache](https://lmsys.org/blog/2025-09-10-sglang-hicache/) (2025-09-10) ·
**[read: full source of `hiradix_cache.py` (2,035 lines), `cache_controller.py` (1,357), `hicache_storage.py` (749),
the scheduler's prefetch integration, `hicache_design.mdx` and `hicache_best_practices.mdx` end to end, 2026-09-22;
every quotation below grepped in the fetched text before it was written down]** ·
fetched from `raw.githubusercontent.com/sgl-project/sglang/main`, **repo head `c79510cc` (2026-09-22T14:06:06Z)** ·
found by the 09-22 prior-art sweep

> ### THE ONLY SHIPPED SYSTEM THAT STOPS A STORAGE READ ON ENGINE STATE. It is a RACE, not a comparison: nothing
> in the stop decision reads the drive's speed or the recompute cost. It does measure the L3 read bandwidth per
> operation — and sends it to a Prometheus histogram that no policy reads back. Wrong engine (SGLang, not
> vLLM/LMCache), no bound, and `best_effort` — the one policy that consults the GPU — is neither the default
> (`timeout` is) nor the policy used in any published benchmark or registered test.

## What it is

| axis | answer |
|---|---|
| what it is | SGLang's three-tier KV cache. `HiRadixCache` extends `RadixCache`; each node records which tiers hold its span. **L1 = GPU HBM, L2 = host DRAM, L3 = a storage backend.** Docs: *"the L1 and L2 KV caches are private to each inference instance, whereas the L3 KV cache is shared among all inference instances within the cluster"* |
| L3 backends | `file`, `sim`, `mooncake`, `npu_memcache`, `hf3fs`, `nixl`, `aibrix`, `dynamic`, `eic`, `simm`, `mori`, `shm`, `tensorcast` (`arg_groups/fields/memory.py:157-172`). `HiCacheFile` is POSIX files under `/tmp/hicache` with an `LRUFileEvictor` doing disk-space accounting — docs call it *"A simple file-based storage backend for demonstration purposes."* NIXL reaches POSIX / GDS / GDS_MT / 3FS with `O_DIRECT`, plus S3-style OBJ plugins (`storage/nixl/hicache_nixl.py:141-142`) |
| **a real SSD is reachable** | yes — `file` on any mount, or NIXL POSIX/GDS `O_DIRECT`. But **no published or in-repo evaluation uses a single local drive**; the numbers are 3FS and Mooncake-over-RDMA clusters |
| L3 metadata | not tracked in the tree: *"HiRadixTree does not store or continuously synchronize metadata for L3 KV cache. Instead, when accessing L3 data, it queries the backend in real time"* — every L3 lookup is a live `batch_exists` round trip |
| write side | `--hicache-write-policy {write_back, write_through, write_through_selective}`, default **`write_through`**. Selective = a hit-count gate: `write_through_threshold = 1 if ... == "write_through" else 2` (`hiradix_cache.py:208-210`), carrying `# todo: dynamically adjust the threshold` (207) |
| eviction | GPU leaves by an eviction-strategy heap (`_evict_write_through` / `_evict_write_back`); host leaves by `evict_host`; L3 by the backend's own evictor (`LRUFileEvictor` for `file`) |
| composes with vLLM/LMCache? | **no.** It is SGLang's own scheduler + radix tree. SGLang ships an LMCache backend as an *alternative* (`--enable-lmcache`), which is a different code path; HiCache's decision cannot be run as an arm in our harness without porting |

## The decision, and exactly where in the request lifecycle

Two decisions, both crude, at two different points.

**1. Whether to look at all — a static length gate, twice.** At enqueue, `Scheduler._add_request_to_queue`
calls `self._prefetch_kvcache(req)` (`managers/scheduler.py:3263`, and `:3268` on the PREFILL disagg path), which
reaches `HiRadixCache.prefetch_from_storage` (`hiradix_cache.py:1774`). That returns immediately if
`prefetch_length < self.prefetch_threshold` or `self.cache_controller.prefetch_rate_limited()` (1797-1802).
The threshold is a constant, **256 tokens by default**:

```python
prefetch_threshold = extra_config.pop("prefetch_threshold", 256)  # tokens   # hiradix_cache.py:744
```

Docs: *"If the length of hit cache in L3 exceeds a threshold (default: 256 tokens, configurable), a prefetch
operation is triggered."* The same constant is applied a second time after the existence query returns, in
`_drain_and_alloc_storage_hit` (`hiradix_cache.py:622-628`):

```python
if operation.storage_hit_count < self.prefetch_threshold:
    # not to prefetch if not enough benefits
    self._revoke_pending_prefetch(req_id)
```

**This is LMCache's `min_retrieve_tokens` in another engine** — the professors' token-size condition, shipped,
and the controller's own `# todo: threshold policy for prefetching` (`cache_controller.py:570`) says they know it.

**2. Whether to stop an in-flight read — inside the prefill batch-formation loop.** `_get_new_batch_prefill_raw`
(`scheduler.py:3817`) walks the waiting queue at `:3940` and, per request, at `:3966-3972`:

```python
if self.enable_hicache_storage:
    prefetch_done = self.tree_cache.check_prefetch_progress(
        req.cache_request_handle
    )
    if not prefetch_done:
        # skip staging requests that are ongoing prefetch
        continue
```

`check_prefetch_progress` (`hiradix_cache.py:1638`) consults `can_terminate_prefetch`, TP/PP-agrees the verdict by
`all_reduce(MAX)`, and on a yes calls `cache_controller.terminate_prefetch(operation)`.

**The ordering is the whole mechanism.** The loop breaks on `if running_batch.batch_is_full:` at `:3960` — *before*
the prefetch check at `:3966`. So the "GPU signal" that terminates a read is exactly: *the scheduler got this far
down the queue on this pass and there is a free slot.* It is a **binary readiness edge, not a quantity**. No GPU
utilisation, no queue depth, no prefill-time estimate, no bytes-remaining estimate enters it.

## The three stop policies, quoted

`--hicache-storage-prefetch-policy {best_effort, wait_complete, timeout}`, **default `timeout`**
(`arg_groups/fields/memory.py:174-180`). The whole decision is fifteen lines (`hiradix_cache.py:1613-1622`, and
identically at `unified_radix_cache.py:2099-2117` for the unified tree):

```python
def can_terminate_prefetch(self, operation: PrefetchOperation) -> bool:
    if self.prefetch_stop_policy == "best_effort":
        return True
    if self.prefetch_stop_policy == "wait_complete":
        return False
    elif self.prefetch_stop_policy == "timeout":
        return self.is_prefetch_timeout(operation)
    else:
        # unknown prefetch stop policy, just return True
        return True
```

The docs' own words (`hicache_design.mdx:99-101`):

- *"**best_effort**: Terminates immediately when GPU can execute prefill computation, with no waiting time, suitable for scenarios extremely sensitive to latency."*
- *"**wait_complete**: Must wait for all prefetch operations to complete, suitable for scenarios requiring high cache hit rates."*
- *"**timeout**: Terminates after specified time or when complete, balancing latency and cache hit rate needs."*

And the blog's (2025-09-10): the strategy *"can operate in best-effort mode, terminate in-flight prefetching if a
request becomes due for scheduling to minimize TTFT, or stage requests more aggressively to improve cache reuse and
potentially raise overall throughput."*

**The `timeout` budget is a configured linear function of TOKEN COUNT — a nominal, not a measurement**
(`hiradix_cache.py:1606-1611`, the only implementation, flagged `# TODO: support more timeout check functions` at 142):

```python
# Timeout is linearly increasing with the number of pages
def _prefetch_timeout_check_linear_func(self, operation: PrefetchOperation):
    cfg = self.prefetch_timeout_config
    num_tokens = len(operation.hash_value) * self.page_size
    timeout = min(cfg.max, cfg.base + cfg.per_ki_token * num_tokens / 1024)
    return time.monotonic() - operation.start_time > timeout
```

with defaults in `hicache_storage.py:51-57`: `base: float = 2.0  # seconds, fixed overhead unrelated to token count`,
`per_ki_token: float = 0.1`, `max: float = 30.0`. **0.1 s per 1,024 tokens is a hard-coded allowance that does not
know the device.** On our 0.5 MB/token model that budget implies ~5 GB/s; on the Crucial under a store stream it
is met by nothing. The only in-run quantity in the timeout is `time.monotonic() - start_time` — an elapsed clock
against a constant, i.e. a stopwatch, not a rate.

## What happens to partially fetched data

Nothing is discarded that already landed, and the remainder is recomputed — losslessly.
`check_prefetch_progress` (`hiradix_cache.py:1662-1671`):

```python
# Terminate in-flight prefetch.
self.cache_controller.terminate_prefetch(operation)
if operation.host_indices is None:
    # Stopping before host memory was committed (best_effort, timeout, or
    # still mid-query): signal the worker to stop, then release the request.
    self._revoke_pending_prefetch(req_id)
else:
    # Handle partial or full completion.
    self._handle_prefetch_result(operation)
```

`_handle_prefetch_result` (1673) clamps to a page-aligned usable prefix via `_clamp_prefetch_result` (1704 — the
minimum across the KV pool and any KV-derived sidecar such as the DSA indexer), inserts that prefix into the host
radix tree with `_insert_helper_host`, frees the host pages that duplicated an existing match, and records
`loaded_from_storage = min_completed_tokens - matched_length`. The scheduler then reads it at `:3975-3983` and sets
`req.storage_hit_length`; everything past the cut is prefilled normally. Docs: *"After prefetching stops, the data
already fetched is used together with the local data for the prefill computation."*

Termination is **cooperative and batch-granular, not instant**: `terminate_prefetch` only sets a flag
(`operation.mark_terminate()`), and the I/O thread checks it between batches of `STORAGE_BATCH_SIZE = 128` pages
(`cache_controller.py:1092`, `if all_success and operation.is_terminated():`). Pages that land after the scheduler
already called `_handle_prefetch_result` are freed as `tail` in `_drain_ack_prefetch` (`hiradix_cache.py:674-675`) —
**bytes paid for and thrown away.** `release_aborted_request` (2014) does the same for an abort.

## Does HiCache measure or estimate ANYTHING? — read this before writing a novelty sentence

**In the decision: no rate, no queue, no recompute cost. It is a race.** But three findings cut close, and two of
them WEAKEN a careless version of our claim.

1. **It DOES measure achieved L3 bandwidth, per operation, in-run — and no policy reads it.** `hf3fs`
   (`storage_hf3fs.py:417, 489, 763, 833`) and `mooncake` (`mooncake_store.py:1115, 1170, 1238, 1289`) time every
   batch and append `len(keys) / (end_time - start_time) * self.gb_per_page` to `prefetch_bandwidth` /
   `backup_bandwidth`; NIXL logs an *"effective bandwidth"* line (`hicache_nixl.py:815`). These drain through
   `get_stats()` into `storage_metrics_collector.log_storage_metrics(...)` (`hiradix_cache.py:1574-1577`) and end
   in a Prometheus histogram: *"Histogram of per-op L3 prefetch wire bandwidth in GB/s: transferred bytes
   (compressed size when KV compression is on) over the op's IO wall time"* (`metrics_collector.py:2032-2039`),
   whose list is `.clear()`-ed on every read. **Nothing feeds it back.** So the honest sentence is *no shipped
   system uses a measured tier rate IN THE DECISION* — never *"HiCache measures nothing"*, which is false and a
   reviewer with `grep` will find it in a minute.
2. **`prefetch_rate_limited()` is not a rate.** Despite the name and the docstring — *"Rate limit the prefetching
   operations to avoid overwhelming the storage backend."* — it is a host-DRAM occupancy cap
   (`cache_controller.py:1184-1202`): `prefetch_tokens_occupied >= prefetch_capacity_limit`, where the limit is
   `int(0.5 * self.mem_pool_host.size)` (*"Budget speculative prefetch at half the host pool, leaving the rest for
   the write-back staging path"*, :580-581) or `0.9 *` the pool in `buffer_only` mode. Its own comment is
   `# cancel prefetch if too much memory is occupied` (:1198), and the next line is the gift:

   ```python
   # todo: more sophisticated rate limiting based on storage backend performance
   ```

   **This is a measured in-run resource state that gates admission — but it is host memory capacity, not the drive
   and not the GPU.** It is the closest HiCache gets to our mechanism, and it is admitted as a placeholder.
3. **No recompute model exists anywhere in the path.** Grepping the prefetch path for `bandwidth|GB/s|MB/s|
   throughput|estimat|slo|deadline|prefill_time|recompute` across `hiradix_cache.py`, `cache_controller.py`,
   `unified_radix_cache.py` and `buffer_mode/pipeline.py` returns nothing in any decision — only the metric
   plumbing of (1) and `hicache_auto_size.py`'s `_estimate_hicache_bytes`, a *startup capacity-sizing* helper for
   the host pool. Nothing prices prefill. Nothing prices the GPU's load. The GPU enters only as the binary
   readiness edge of §2.

**Verdict: a race between a live read and the scheduler's arrival, plus a token-length gate and a nominal
per-token clock.** Neither side of the fetch-vs-recompute trade is quantified at the decision point.

## How it is configured

```bash
--enable-hierarchical-cache                        # required
--hicache-ratio 2 | --hicache-size 100             # L2 size (per rank); host-memory-fraction 0.8 caps it
--hicache-host-memory-mode {cache,buffer_only}     # L2 as a tier, or as transient staging for L3
--hicache-write-policy {write_back,write_through,write_through_selective}   # default write_through
--hicache-io-backend {direct,kernel,kernel_ascend} # default kernel
--hicache-mem-layout {layer_first,page_first,page_first_direct,page_first_kv_split,page_head}
--hicache-storage-backend {file,sim,mooncake,npu_memcache,hf3fs,nixl,aibrix,dynamic,eic,simm,mori,shm,tensorcast}
--hicache-storage-prefetch-policy {best_effort,wait_complete,timeout}       # DEFAULT: timeout
--hicache-storage-backend-extra-config '{"prefetch_threshold":512,"prefetch_timeout_base":0.5,
                                         "prefetch_timeout_per_ki_token":0.25}'   # or "@config.toml"
--hicache-storage-prefetch-retry-poll-interval 8   # scheduling passes before an L3 re-lookup
--hicache-storage-prefetch-retry-max-attempts 8    # then "admitted with whatever the device holds"
```

The backend can also be attached/detached at runtime over HTTP admin endpoints, policies included
(`attach_storage_backend`, `hiradix_cache.py:359-475`; `hicache_storage_runtime_attach_detach.mdx`).

## Evaluation evidence

There is no paper and no controlled study of the stop policies. What exists:

- **The blog (2025-09-10).** *"In our measurements, HiCache achieved up to 6× throughput improvement and up to 80%
  reduction in TTFT"* (8×H20-3e + 3FS; 8×H800 + 8×mlx5 RDMA + Mooncake). Two partner testimonials: Qwen3-Coder-480B
  coding-agent sessions where *"inference throughput doubled, and the cache hit rate jumped from 40% to 80%"* with
  *"average TTFT dropped by 56%"*; and DeepSeek-R1-671B PD-disaggregated QA where *"cache hits achieved an 84%
  reduction in TTFT compared to full re-computation."* All are **hit-rate and capacity** results: the counterfactual
  is a smaller cache, never a different stop policy.
- **The reproduction configs in that blog use `wait_complete` (3FS) and `timeout` (Mooncake).** `best_effort` — the
  only policy that consults the GPU — appears in neither.
- **`benchmark/hicache/`**: `bench_multiturn.py`, `bench_serving.py` (sharegpt / ultrachat / loogle / nextqa),
  `bench_long_context.py`, `bench_mix.py`, `bench_warm_cache.py`, `perf.py`. The README's arms are
  `--disable-radix-cache` / `fcfs` / default / `--enable-hierarchical-cache`; **no prefetch-policy arm.**
- **Registered tests**: `test/registered/hicache/*`. The file backend test pins
  `"--hicache-storage-prefetch-policy": "wait_complete"` (`test_hicache_storage_file_backend.py:88`) to make hits
  deterministic; the attach/detach test uses `wait_complete` and `"timeout"`. The string `best_effort` appears in
  **none** of the five test/bench files fetched.

So: the mechanism that makes HiCache prior art for us is **shipped, documented, un-benchmarked and off by default.**

## Score against the four criteria (the registry's rule)

| # | criterion | score | one-line justification |
|---|---|---|---|
| 1 | makes the fetch-vs-recompute decision | **YES, partially** | It never declines a hit on cost, but `best_effort`/`timeout` truncate a live L3 read per request and let the remainder be prefilled — a lossless, in-run fetch-vs-recompute split; plus a 256-token static gate that declines the lookup outright |
| 2 | real SSD / storage tier | **YES as a tier, NO as evidence** | `file` on any mount and NIXL POSIX/GDS with `O_DIRECT` reach a real drive, but every published number is a 3FS or Mooncake-over-RDMA cluster; `HiCacheFile` is *"for demonstration purposes"* |
| 3 | composes with LMCache / vLLM | **NO** | SGLang's own scheduler and radix tree; the decision lives at `scheduler.py:3967`, not in vLLM. (Precedent: rank 10 CachedAttention is also "own engine") |
| 4 | bounds the decision | **NO** | No cost model, no oracle, no ceiling — the stop is a race against the scheduler's arrival or a configured stopwatch; the one performance-aware knob is a `# todo` |

## Our delta (3-6 sentences, paste-ready for table 5)

HiCache is the only **shipped** system that stops a storage read using engine state, which is why it is the closest
thing to our gate that anyone can `pip install` — but the state it uses is a binary edge, not a quantity: with
`--hicache-storage-prefetch-policy best_effort`, `can_terminate_prefetch` returns `True` unconditionally, so the read
is cut the moment the prefill loop reaches that request with a free slot (`scheduler.py:3967`, inside the
batch-formation loop and *after* the `batch_is_full` break). Nothing in the stop decision prices either side: the
`timeout` budget is a hard-coded `2.0 s + 0.1 s per 1,024 tokens` that never learns the device, the admission gate is
a 256-token constant (LMCache's `min_retrieve_tokens` in another engine), and `prefetch_rate_limited()` — despite the
name — caps host-DRAM occupancy at half the pool, carrying the comment *"todo: more sophisticated rate limiting based
on storage backend performance."* It **does** measure achieved L3 bandwidth per operation and export it as a
Prometheus histogram, so our sentence must be *"nobody uses a measured tier rate in the decision"*, never *"nobody
measures the tier."* Ours prices both resources in-run at the decision point — an EMA of the finished-load rate
against the GPU's measured state — bounds the result against a same-session oracle, and runs inside LMCache/vLLM,
where HiCache's mechanism cannot go. And HiCache's own evidence does not defend the race: `best_effort` is not the
default (`timeout` is), appears in no published benchmark config, and in no registered test.

## Must be re-verified (the repo moves; head was `c79510cc`, 2026-09-22)

1. **`can_terminate_prefetch` body and line number** (`mem_cache/hiradix_cache.py:1613-1622`) — and the twin at
   `mem_cache/unified_radix_cache.py:2099-2117`, which SGLang appears to be migrating toward. If the unified tree
   becomes the default, re-read *its* policy: today it is identical, including `best_effort → return True`.
2. **The scheduler call site** (`managers/scheduler.py:3966-3972`, inside `_get_new_batch_prefill_raw` at `:3817`)
   and the `batch_is_full` break at `:3960` that precedes it — the ordering is the argument; if it flips, the
   "GPU signal" changes meaning.
3. **The default policy.** `arg_groups/fields/memory.py:180` is `"timeout"` today. Our delta leans on `best_effort`
   being opt-in; if the default changes, say so.
4. **`prefetch_rate_limited()`** (`managers/cache_controller.py:1184-1202`) and its
   `# todo: more sophisticated rate limiting based on storage backend performance`. **The day that TODO lands,
   HiCache becomes a live competitor on the drive side.** Re-check before every novelty sentence.
5. **The timeout defaults** `PrefetchTimeoutConfig(base=2.0, per_ki_token=0.1, max=30.0)`
   (`mem_cache/hicache_storage.py:51-57`) and the `# TODO: support more timeout check functions` at
   `hiradix_cache.py:141-142` — a second timeout function is where a measured rate would first appear.
6. **The bandwidth histograms** (`observability/metrics_collector.py:2032-2049`) — confirm they are still
   export-only and still `.clear()`-ed, i.e. that no controller reads `StorageMetrics.prefetch_bandwidth`.
7. **`prefetch_threshold = 256`** (`hiradix_cache.py:744`) and the `# todo: threshold policy for prefetching`
   (`cache_controller.py:570`) — if this becomes adaptive it collides directly with the 09-21 novelty.
8. **Evaluation**: whether any benchmark or registered test ever sweeps the three policies, and whether a local-NVMe
   configuration is ever published. Both are absent as of `c79510cc`.
