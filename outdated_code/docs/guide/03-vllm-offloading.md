# 3. The vLLM offloading subsystem, in depth

This is the part of vLLM this project lives inside. It is new in 0.26, sparsely
documented, and it is where all of our integration effort went. Take your time here.

Source lives in two places:

```
vllm/distributed/kv_transfer/kv_connector/v1/offloading/   ← the "connector" (glue to the scheduler)
vllm/v1/kv_offload/                                        ← the storage managers and tiers
```

---

## 3.1 The layer cake

```mermaid
flowchart TB
    S["Scheduler<br/><i>v1/core/sched/scheduler.py</i>"]
    CS["OffloadingConnectorScheduler<br/><i>offloading/scheduler.py</i><br/>per-request bookkeeping, builds transfer jobs"]
    M["TieringOffloadingManager<br/><i>kv_offload/tiering/manager.py</i><br/>routes lookups, owns promotion/cascade"]
    P["CPUPrimaryTierOffloadingManager (DRAM)<br/>block pool + ref counts + <b>CachePolicy</b>"]
    T1["SecondaryTierManager: fs / rlkv_fs (SSD)"]
    T2["SecondaryTierManager: p2p, obj, …"]
    CW["OffloadingConnectorWorker<br/><i>offloading/worker.py</i><br/>runs in the GPU worker process"]

    S -->|"per step"| CS
    CS --> M
    M --> P
    M --> T1
    M --> T2
    CS -.->|"job metadata via SchedulerOutput"| CW
    CW -.->|"finished job ids"| CS
```

Read the layers as answering four different questions:

| layer | question it answers |
|---|---|
| `OffloadingConnectorScheduler` | *For this request, how many prompt tokens can we skip, and which blocks should we write down?* |
| `TieringOffloadingManager` | *Which tier holds this block, and how do I move it between tiers?* |
| primary tier (DRAM) | *Do I have room, and if not, what do I evict?* ← **our `CachePolicy` plugs in here** |
| secondary tier (SSD) | *Read/write these bytes to my medium.* ← **our `BoundedFileSystemTierManager` plugs in here** |

The **primary tier is special**: it is the only tier with direct GPU access. SSD never
talks to the GPU. Every byte going GPU→SSD passes through DRAM, and every byte coming
back does too. That "inclusive cascade" shape is why our `TierTracker` models residency
as a *set* of tiers per block rather than a single location — a block can legitimately be
in DRAM and SSD at once.

## 3.2 Chunks

The connector groups blocks into **chunks** — `blocks_per_chunk` blocks, offloaded as a
unit. We do not set `blocks_per_chunk` or `block_size` in our config, so it defaults to
**1**: one chunk = one block = 16 tokens. If you ever see chunk arithmetic in the source
(`storable_chunks`, `next_stored_chunk_idx`, `tokens_per_chunk`), you can mentally
substitute "block" in our configuration — but the code is written for the general case,
and one of the bugs we hit ([guard 2 / the clamp](04-our-engine-extension.md#guard-2--the-storable_chunks-clamp-the-important-one))
is precisely about chunk↔block index arithmetic going out of sync.

## 3.3 A request's life, end to end

```mermaid
sequenceDiagram
    participant Sch as Scheduler
    participant Conn as ConnectorScheduler
    participant Mgr as TieringManager
    participant DRAM as primary (DRAM)
    participant SSD as secondary (SSD)
    participant W as Worker (GPU)

    Sch->>Conn: on_new_request(request)
    Note over Conn: create RequestOffloadState

    rect rgb(240,248,255)
    Note over Sch,SSD: ADMISSION — every scheduler step until the request runs
    Sch->>Conn: get_num_new_matched_tokens(req, num_computed)
    Conn->>Mgr: lookup(key) for each prompt block
    Mgr->>DRAM: lookup(key)
    alt HIT in DRAM
        DRAM-->>Mgr: HIT
    else miss
        Mgr->>SSD: lookup(key)
        SSD-->>Mgr: HIT
        Mgr->>Mgr: _initiate_promotion(SSD→DRAM), returns RETRY
    end
    Conn-->>Sch: num_hit_tokens, or None = "ask me again later"
    end

    Sch->>Conn: update_state_after_alloc(req, blocks, n_external)
    Note over Conn: builds LOAD jobs (DRAM→GPU)
    Sch->>Conn: build_connector_meta(scheduler_output)
    Note over Conn: builds STORE jobs (GPU→DRAM) via _build_store_jobs
    Conn->>Mgr: on_schedule_end(...)  ← flushes pending promotions
    Conn->>W: (job metadata rides along with SchedulerOutput)
    W->>W: actually move the bytes
    W-->>Conn: update_connector_output(completed job ids)
    Conn->>Mgr: complete_store / complete_load
    Mgr->>SSD: cascade newly stored blocks downward
```

### Admission — where TTFT is decided

`get_num_new_matched_tokens` (`offloading/scheduler.py:720`) is called by the scheduler
for a waiting request. Its return value is a tuple, and the **first element can be
`None`**, which means *"I cannot answer yet, ask me again next step."* The scheduler then
defers the request.

That deferral mechanism is the single most important thing to understand about this
subsystem's failure behaviour, because there are three separate ways to end up deferred
forever:

```python
# branch A — offloading/scheduler.py:746
if req_status.transfer_jobs:
    return None, False           # "still has in-flight transfers"

# branch B — the lookup itself was asynchronous and hasn't resolved
num_hit_tokens = self._lookup(req_status)
if num_hit_tokens is None: ...   # deferred lookup

# branch C — offloading/scheduler.py:690
if any(key in self._chunks_being_loaded for key in offload_keys):
    return None                  # "my blocks are mid-load for someone else"
```

If a transfer job never completes, branch A defers the *owning* request forever. If a
load job never clears `_chunks_being_loaded`, branch C defers every *other* request that
wanted those blocks. In our runs those manifested as requests sitting in `Deferred` with
the engine at `Running: 0` until the client's 600-second timeout reaped them. Guards #3,
#4 and #4b in `rlkv_engine_ext.py` exist for exactly these three branches.

Also note line 744: **`group_state.block_ids.clear()` runs on every call**, before
anything else. Repeated re-queries therefore repeatedly wipe the block-id list while
token counts keep advancing. That desync is the root cause of the `_build_store_jobs`
assertion our clamp fixes.

### The store path (GPU → DRAM → SSD)

Once a request has computed tokens, they should be written down.

1. `build_connector_meta` → `_build_store_jobs` (`offloading/scheduler.py:926`) works
   out which chunks are newly storable, per KV group:

   ```python
   num_chunks = req_status.storable_chunks(group_config, num_offloadable_tokens)
   offload_keys     = group_state.offload_keys[start:num_chunks]
   offload_block_ids = group_state.block_ids[start*bpc + bpc-1 : num_chunks*bpc : bpc]
   assert len(offload_keys) == len(offload_block_ids)     # ← this assert killed engines
   ```

2. `manager.prepare_store(keys, ctx)` asks the primary tier for slots. The DRAM manager
   allocates blocks, **evicting if necessary** — this is where `CachePolicy.evict()` is
   called, and therefore where our policy actually makes its decision.

3. The job goes to the worker, which copies GPU→DRAM.

4. On completion, `complete_store` marks the blocks readable and **cascades** them down
   to every secondary tier — that is the DRAM→SSD write.

> **`OffloadPolicy.BLOCK_LEVEL` is the default** (`v1/kv_offload/base.py:63`): *"offload
> only newly-computed blocks; prefix-hit blocks are skipped."* So on a cache-warm request
> the store batch is only the prompt's **tail**. A request whose first 400 of 420 blocks
> were prefix hits stores 20 keys. This is why `queue_inspector.BlockProvenance` exists
> — computing a block's prompt position from `enumerate(store_keys)` would rescale a
> tail suffix onto [0,1] and report blocks that are 95–100% through a prompt as spanning
> the whole of it. It would look fine in a cold smoke test and be silently inverted in
> every warm run.

### The load path (SSD → DRAM → GPU)

Loads are **reactive by default**. `TieringOffloadingManager.lookup`
(`tiering/manager.py:280`) does:

1. poll finished jobs,
2. ask the primary tier — return `HIT` / `HIT_PENDING` immediately if found,
3. otherwise walk secondary tiers; on the first hit call `_initiate_promotion(tier, key)`
   and return `RETRY`.

`_initiate_promotion` does **not** submit the load. It allocates a DRAM slot (with
`ref_cnt = -1`, "not ready") and queues the promotion. All promotions queued during a
step are submitted as one batched job by `_flush_pending_promotions()`, which runs from
`on_schedule_end()` at the end of the step.

The four `LookupResult` states (`v1/kv_offload/base.py:54`):

| state | meaning |
|---|---|
| `HIT` | in the primary tier and readable now |
| `HIT_PENDING` | in the primary tier but a write is still in flight |
| `RETRY` | a promotion just started, or a tier is busy — ask again |
| `MISS` | nowhere, or the primary tier is full and cannot accept a promotion |

**The consequence that shaped this whole project:** because promotion only happens
*after* a request misses on a block, promotion is purely reactive. There is no built-in
prefetching. PCR's queue-based prefetching and the Bayesian predictor's proactive
promotion were therefore both **inert** when we first implemented them — a PCR-vs-LRU
comparison measured about a third of PCR's real behaviour. Our third hook
(`_Prefetcher`) exists to close that gap.

### Async lookups

Secondary tiers may answer lookups asynchronously via `AsyncLookupManager`
(`tiering/async_lookup.py`). A background worker thread runs `batch_lookup()` on batches
of keys; results are cached in `_lookup_state[key]`.

Two properties bite:

- **`_lookup_state` is a cache that is never re-queried.** Once a key's answer is
  recorded it sticks for the key's lifetime. Our prefetcher asks about blocks *before*
  they exist on SSD, so calling `tier.lookup()` speculatively would poison the entry with
  a permanent "absent" — and because the cache is shared with the engine, the engine's
  own later lookups would then skip promotions they should have made. A live probe of
  the broken version showed 5,908 distinct keys asked, 0 hits, 0 prefetches. The fix is
  `_Prefetcher._tier_holds`, which uses `os.path.exists` on the mapped path instead —
  the same predicate vLLM's own worker uses, with no shared state.
- **`_lookup_state` is also a pin.** It is exactly the set of keys some unfinished
  request still references. Deleting a file behind a cached `True` is a stale-hit bug, so
  our bounded SSD tier reads that dict to decide what it may not evict.

### Failures are not survivable

`offloading/worker.py:341`:

```python
# we currently do not support job failures
assert transfer_result.success
```

There is **no** "let the load fail and recompute" fallback. A failed transfer takes down
EngineCore. This is why `bounded_fs_tier.py` has a formal pinning contract rather than
best-effort locking, and why it will exceed its capacity target rather than delete a file
that any live request could still act on.

## 3.4 The primary tier and `CachePolicy`

`v1/kv_offload/cpu/manager.py` owns the DRAM block pool, ref counting, and event
emission, and delegates *organisation and replacement* to a `CachePolicy`:

```python
_CACHE_POLICIES: dict[str, type[CachePolicy]] = {
    "lru": LRUCachePolicy,
    "arc": ARCCachePolicy,
}
```

That dict is a plain module-level mutable — inserting `"rlkv"` into it is our policy
injection point, selected with `"eviction_policy": "rlkv"` in the connector config.

The interface (`v1/kv_offload/cpu/policies/base.py`):

| method | contract |
|---|---|
| `get(key)` | look up a `BlockStatus`, or `None` |
| `insert(key, block)` | record a newly allocated block |
| `remove(key)` | drop a block (e.g. after a failed store) |
| `touch(keys, req_context)` | mark as recently used |
| `evict(n, protected)` | **evict exactly `n`, or return `None`. Atomic.** |
| `clear()` | drop everything |
| `mark_evictable(key)` / `mark_non_evictable(key)` | called when `ref_cnt` crosses 0 |

`BlockStatus.ref_cnt` is `-1` while a block is not yet readable, `0` when idle and
evictable, and positive while transfers are reading it.

The atomicity rule on `evict` is not decorative: returning a partial list corrupts the
manager's accounting. Our implementation returns `None` and increments an `evict_short`
counter rather than under-delivering.

## 3.5 Secondary tiers

`SecondaryTierManager` (`tiering/base.py`) is the interface; `FileSystemTierManager`
(`tiering/fs/manager.py`) is the stock SSD implementation. It maps each `OffloadKey` to a
file path, writes to a temp file and atomically replaces (so a partially written block is
never visible), and answers lookups with `os.path.exists`.

**It has no capacity and no eviction.** Grep for `capacity|max_bytes|evict` in that file
and you get nothing. One 100-request run of our workload left 23 GB / 26,183 files on
disk against a 26,203-block unique working set — the SSD ended up holding 99.9% of
everything the workload ever touched.

That single fact invalidated all of Phase 1's policy comparisons, and it is worth
understanding why:

> If the SSD is effectively infinite, **a DRAM eviction never causes a recompute.** It
> only demotes a hit from DRAM speed to SSD speed. Every policy comparison was then
> contesting hit *latency*, not hit *rate* — which is why LRU, PCR and Bayesian all
> landed within 0.003 s of each other. `tools/sim_tier_bound.py` prices it exactly: at
> ≥16.8 GB of total tier capacity, LRU and clairvoyant Belady score **identically** on
> this workload.

`bounded_fs_tier.py` is our replacement, registered as tier type `"rlkv_fs"`. It is
covered in [`05-policies-and-tiers.md`](05-policies-and-tiers.md#54-the-bounded-ssd-tier-bounded_fs_tierpy).

## 3.6 Summary — the five places we hook in

| # | vLLM surface | our code | purpose |
|---|---|---|---|
| 1 | `Scheduler.schedule` | `queue_inspector.INSPECTOR.install()` | read the waiting queue for look-ahead |
| 2 | `_CACHE_POLICIES["rlkv"]` | `PolicyBackedCachePolicy` | our DRAM eviction decision |
| 3 | `SecondaryTierFactory` `"rlkv_fs"` | `BoundedFileSystemTierManager` | a *bounded* SSD tier |
| 4 | `TieringOffloadingManager.on_schedule_end` | `_Prefetcher` | proactive SSD→DRAM promotion |
| 5 | `Scheduler.add_request` / `_free_request` | `belady_oracle.ARRIVALS` | record/replay the future for the oracle |

Plus six defensive patches around vLLM 0.26 bugs. All of it is in one file, and the next
chapter walks through it.

---

**Next:** [`04-our-engine-extension.md`](04-our-engine-extension.md)
