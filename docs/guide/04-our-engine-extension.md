# 4. `rlkv_engine_ext.py` — our code inside the engine

One file, ~1,250 lines, imported by vLLM inside the EngineCore process. Everything it
does happens in one place:

```python
class RLKVTieringSpec(TieringOffloadingSpec):
    """TieringOffloadingSpec that installs our hooks on construction."""

    def __init__(self, *args, **kwargs):
        _register_cache_policy()          # hook 2
        _register_bounded_tier()          # hook 3
        queue_inspector.INSPECTOR.install()   # hook 1
        belady_oracle.ARRIVALS.install()      # hook 5
        PREFETCHER.install()                  # hook 4
        _install_prepare_store_guard()        # guard 1
        _install_storable_chunks_clamp()      # guard 2  (root-cause fix)
        _install_transfer_stuck_guard()       # guards 4 + 4b
        _install_store_jobs_guard()           # guard 2b (quarantine fallback)
        _install_lookup_timeout_guard()       # guard 3
        _install_thread_dump_handler()        # diagnostics
        super().__init__(*args, **kwargs)
```

Read that list as two groups: **five hooks that implement the research**, and **six
patches that keep vLLM 0.26 alive under our load**. This chapter covers both.

The policy is chosen by environment variable so one server command can run any arm:

```bash
RLKV_POLICY=standard_lru | pcr_lookahead_lru | bayesian_reuse | belady_oracle | learned_eviction | none
```

`RLKV_POLICY=none` is special: it skips our ranking entirely and lets vLLM's own LRU run.
It is the control arm that proves our *plumbing* costs nothing, separate from any
question about policies.

---

## 4.1 Hook 1 — reading the queue (`queue_inspector.py`)

Wraps `Scheduler.schedule` and captures `self.waiting` before delegating:

```python
def schedule_with_inspection(sched_self, *args, **kwargs):
    inspector._capture(getattr(sched_self, "waiting", None))
    inspector._capture_provenance(sched_self)
    return original(sched_self, *args, **kwargs)
```

It produces two things.

**A queue snapshot** — up to 32 pending requests as `QueuedRequest(req_id,
block_hashes)`, plus a `version` counter bumped on every capture. The version exists
because rebuilding a look-ahead view is expensive (up to 32 requests × ~420 blocks ≈ 13k
operations) and `schedule` runs constantly; consumers skip the rebuild when the version
has not changed.

**Block provenance** — `BlockProvenance` maps each block hash to *(its index within the
request that first stored it, that request's length)*. Read its docstring; it is the
clearest example in the codebase of a "correct-looking shortcut that silently inverts a
feature" (see [§3.3](03-vllm-offloading.md#the-store-path-gpu--dram--ssd) on
`BLOCK_LEVEL` offloading).

Note it captures provenance from **both** `waiting` and `running`, while the look-ahead
snapshot only reads `waiting`. If it only read `waiting`, a request that never queued
would have no recorded positions — so `block_pos` would be present or absent as a
function of queue depth. A feature whose meaning changes with load is worse than no
feature.

Both captures are wrapped in `try/except` that logs and continues. **Instrumentation
must never take down the engine** is a rule applied everywhere in this file.

## 4.2 Hook 2 — the eviction policy (`PolicyBackedCachePolicy`)

Registered into `_CACHE_POLICIES` as `"rlkv"`. It mirrors `LRUCachePolicy`'s data
structures exactly — an `OrderedDict` of evictable keys plus a key→`BlockStatus` map —
because that is what the surrounding manager assumes. **Only the ordering decision inside
`evict()` is ours.**

```python
def evict(self, n: int, protected: set):
    candidates = [k for k in self.evictable_blocks if k not in protected]
    if len(candidates) < n:
        return None                      # atomicity contract: no partial evictions

    window = candidates[:max(n * 8, _EVICT_WINDOW)]      # bounded!
    qver, qreqs = queue_inspector.INSPECTOR.current_versioned()
    _sync_policy_queue(self.policy, qver, qreqs)         # version-gated!
    ranked = self.policy.rank_eviction(Tier.DRAM, candidates=list(by_str))
    ...
```

Four design points, each of which is a scar:

**The bounded window (`_EVICT_WINDOW`, default 256).** The first version ranked *every*
evictable key, converting each to hex — about 40,000 allocations to choose ~5 victims, on
the scheduler's hot path. Every policy failed identically (32/100 requests OK, 1.7%
external hit rate) *including `standard_lru`, whose ranking is a no-op reorder*, while
`policy=none` matched stock vLLM exactly. **The cost was the plumbing, not any policy.**
Because `evictable_blocks` is already coldest-first, victims can only come from the
coldest slice anyway, so the window loses nothing for a sane policy.

It is also a **headroom knob**, not just a cost guard: `sim_tier_bound.py` shows a
256-block window leaves only 28.8% of the full Belady gain reachable, rising to 80.1% at
2048. `RLKV_EVICT_WINDOW` moves both tiers together.

**Version-gated queue sync.** `observe_queue()` overwrites the policy's needed-set, and
rebuilding it per *eviction* (rather than per scheduler step) starved the scheduler: GPU
dropped to 0% utilisation with 44 requests stuck in `Deferred`. `_sync_policy_queue` is
module-level, not a method, because eviction and prefetch are separate objects sharing
one policy and the refresh must happen at most once per step regardless of which gets
there first.

**Many-to-one key mapping.** `_k()` strips the 4-byte group suffix, so two `OffloadKey`s
in different KV groups map to one string. An early `str → key` dict dropped all but one,
and the rebuilt order then contained the same key `n` times — `evict()` deleted it once
and raised `KeyError` on the repeat, crashing the engine. The current code uses
`str → list[key]`. Qwen2.5-7B has a single group so this never fired in our runs; any
multi-group model would have hit it.

**Never drop candidates.** After ranking, anything the policy failed to return is
appended in LRU order. A ranking bug must not turn a satisfiable eviction into a failed
one.

### The metric that actually discriminates policies

`_emit_stats` writes an `RLKV-STATS` line every 30 s from a daemon thread. The key field
is **`regret_rate`**:

```
regret = a block this policy evicted from DRAM was inserted again
```

It exists because vLLM's own "External prefix cache hit rate" aggregates DRAM and SSD, so
an evicted-then-reloaded block still counts as a hit and **every policy reports the same
number by construction**. Regret is the only DRAM-vs-SSD signal visible at the
`CachePolicy` interface.

The stats line also carries queue occupancy (`q_busy`), prefetch stage counters
(`pf_*`), provenance coverage (`prov_cov`), oracle trace health, and GPU clocks. That
bundling is deliberate: a queue-aware comparison where `q_busy ≈ 0` is invalid regardless
of what the latency says, and separating the two invites reading one without the other.

> **Why GPU clocks are logged.** Mean TTFT on this box rises ~114 ms over the first hour
> of a session and then plateaus — measured three times. The cause is **power capping**,
> not thermal throttling: at 83 °C the card sits at 349.4 W against a 350 W limit with SM
> clocks at 1740 of 2100 MHz, because silicon leakage rises with temperature so a fixed
> power budget buys fewer MHz. That drift is **larger than every policy effect this
> project chases** (Belady's whole edge is ~98 ms) and it is non-linear, so it cannot be
> corrected after the fact. Recording clocks per stats line makes "was this arm measured
> at equilibrium?" a checkable property rather than an assumption.

## 4.3 Hook 3 — SSD eviction control

`_install_ssd_hooks()` hands the policy control of the SSD tier through two module-level
callbacks in `bounded_fs_tier`:

```python
bounded_fs_tier.set_victim_ranker(rank)              # who gets deleted
bounded_fs_tier.set_tier_observer(on_ssd_store, on_ssd_evict)   # keep the tracker informed
```

Why bother, when the DRAM policy is already wired up? Because of what each tier decides:

- The **DRAM** tier decides fast-hit vs slow-hit — worth a measured **0.003 s**.
- The **SSD** tier, once bounded, decides hit vs **recompute** — worth up to **162
  ms/request**.

Phase 1 wired policies only to DRAM, i.e. aimed them at the small prize.

The observers are equally load-bearing. `TierTracker.on_evict` *deletes* a block's
history once it is resident nowhere. Without the SSD observers, a block demoted DRAM→SSD
would lose its hit counts, every SSD eviction candidate would look brand new, and any
score-based policy would tie and silently fall back to LRU.

When `RLKV_POLICY=none`, both callbacks are set to `None` so the tier's own LRU runs
untouched — a no-op passthrough would still cost hot-path time and muddy the control.

## 4.4 Hook 4 — the prefetcher (`_Prefetcher`)

This is PCR's technique 3, and it exists because [vLLM promotes only
reactively](03-vllm-offloading.md#the-load-path-ssd--dram--gpu).

It wraps `TieringOffloadingManager.on_schedule_end` so prefetches ride the existing
per-step batching path rather than opening a second one:

```python
def on_schedule_end_with_prefetch(mgr_self, context):
    prefetcher._maybe_prefetch(mgr_self)      # queue promotions
    return original(mgr_self, context)        # ← original flushes them
```

`_maybe_prefetch` runs, per scheduler step:

1. **Skip if the queue has not changed** (version gate again).
2. **Collect candidates**: blocks in the next `_PREFETCH_LOOKAHEAD_REQS` (4) queued
   requests that are not already in DRAM. DRAM residency is read straight off the
   adapter's own `blocks` dict — it *is* the primary tier's cache policy, so membership
   is exact, and unlike `primary_tier.lookup()` it mutates nothing.
3. **Rank first, then check residency.** The policy scores on queue position and
   predicted reuse, neither of which needs to know where a block lives, so ranking is
   free of I/O. Only the top `_PREFETCH_RANK_LIMIT` (128) candidates get a filesystem
   check, bounding syscalls instead of paying them over the full ~1,700-block window.
4. **Issue up to `RLKV_PREFETCH_PER_STEP` (32) promotions**, stopping immediately if the
   primary tier is full — evicting a live block to make room for a speculative one is a
   bad trade.

Two details worth internalising:

- **`_tier_holds` must not call `tier.lookup()`.** See
  [§3.3](03-vllm-offloading.md#async-lookups) — that path poisons `AsyncLookupManager`'s
  permanent result cache with speculative misses and leaks request registrations for the
  whole run. It uses `os.path.exists` on the mapped path instead.
- **`StandardLRU.rank_prefetch` returns nothing**, and that is the point. Declining to
  prefetch is LRU's defining contrast against PCR, and it costs it zero residency checks.

The per-stage counters (`pf_scans`, `pf_qblocks`, `pf_in_dram`, `pf_ranked`,
`pf_candidates`, `pf_issued`, `pf_full`, `pf_unknown`) exist because a single "candidates"
count could not say *which* filter emptied the set. The first live run reported
`pf_cands=0` over 71 scans with no way to tell whether the queue blocks were already in
DRAM, absent from SSD, or awaiting an async lookup.

> **The prefetch budget is a real knob.** At 32 the budget never bound — about 11.5
> candidates were available per scan, so PCR and Bayesian both prefetched *every*
> available block and issued identical counts, making their rankings irrelevant. Only
> below the availability rate does ranking actually select.

## 4.5 The guards

Six patches. Each is documented in the source with the observed failure it fixes. They
share a design rule: **degrade the feature, never the engine.** A declined store is a
future cache miss; a crash is an outage.

| # | patches | failure it prevents |
|---|---|---|
| 1 | `TieringOffloadingManager.prepare_store` | `KeyError` under CPU-pool exhaustion kills EngineCore |
| 2 | `RequestOffloadState.storable_chunks` | **root-cause fix** for the `_build_store_jobs` assertion |
| 2b | `OffloadingConnectorScheduler._build_store_jobs` | quarantine fallback if 2 misses a case |
| 3 | `AsyncLookupManager.lookup` | wedged async lookups defer requests forever |
| 4 | `OffloadingConnectorScheduler.get_num_new_matched_tokens` | stuck store jobs → owner defers 600 s |
| 4b | same wrapper, `_chunks_being_loaded` | stuck load jobs → *victims* defer 600 s |

### Guard 2 — the `storable_chunks` clamp (the important one)

`storable_chunks()` derives `num_chunks` from the **token count alone** and never
consults `block_ids`. Meanwhile `get_num_new_matched_tokens()` **clears `block_ids` on
every scheduler evaluation** of the request, including the repeated re-queries that
happen whenever a lookup returns "needs more time". Token count and
`next_stored_chunk_idx` are not reset. So after a clear, `num_chunks` still implies N
chunks while `block_ids` is empty or partially refilled, the slice comes up short, and
the `assert len(offload_keys) == len(offload_block_ids)` fires — taking down the engine.

The clamp caps `num_chunks` at the chunks whose blocks are actually present. This is
**correct, not merely defensive**: a chunk whose blocks are absent has nothing to store,
and because `next_stored_chunk_idx` does not advance past it, it is reconsidered on a
later step once `block_ids` is repopulated.

Why this mattered so much:

> Arms that warm into a busy engine create more concurrent requests → more deferred
> lookups → more re-queries → more clears. Assertions per run: `4a_none` 90, `trough`
> 117, `clairv2` 196. **The defect fired differentially by policy**, which biased the
> exact comparisons the project rests on. Every pre-fix warm-arm magnitude had to be
> re-measured.

### Guards 4 and 4b — the 600-second stalls

Both live in one wrapper around `get_num_new_matched_tokens`.

**4 (owner side).** Track how long each request has deferred on the same job set. Past
`RLKV_TRANSFER_STUCK_S` (default 60 s), force-release: clear `transfer_jobs`, record the
job ids in `_rlkv_cleared_jobs`, and re-invoke the original so the request proceeds. The
store is treated as lost. A companion patch on `update_connector_output` tolerates a
cleared job completing later — bookkeeping-only removal, never `complete_store`.

**4b (victim side).** A stuck *load* job never removes its keys from
`_chunks_being_loaded`, so requests that merely *wanted* those blocks defer via branch C.
The guard ages the chunk set and purges any key continuously in flight for more than the
threshold.

Impact, and why it invalidated a batch of results:

> In a 1-worker schedule segment a 600 s deferral is a 10-minute whole-run stall. One arm
> accumulated **267 minutes** of such stalls against 67 for its pair. Two arms that walk
> the same request indices at different wall-clock speeds are comparing **different
> engine states**, so per-index pairing breaks *in both directions* — it inflated one
> warming result (+48.4%) and manufactured a different arm's apparent failure (−914 ms).
> `tools/check_pairing.py` is the mechanical gate that now catches this before any delta
> is quoted.

### Guard 3 — the lookup timeout

If an async lookup never resolves, resolve it as **MISS** after 180 s. The cost is a
recompute — lossless.

The threshold is 180 s and not 60 s for a measured reason: with in-memory lookups the
only >60 s pends are batches spanning the schedule's idle gaps, and a 60 s threshold
produced **11,700 false-MISS firings** with the tier perfectly healthy. The counter
separates the two worlds after the fact: a handful of firings means rescued stragglers;
an avalanche means the lookup thread died and that arm's tier behaviour is degraded.

### The diagnostics handler

`_install_thread_dump_handler` registers `faulthandler` on `SIGUSR1`. `kill -USR1 <pid>`
writes every thread's stack into the serve log without disturbing the process. It exists
because a deferral wedge could not be attributed to its micro-cause without `sudo py-spy`
at 1 AM.

## 4.6 Hook 5 — the oracle's trace

`belady_oracle.ARRIVALS.install()` wraps `Scheduler.add_request` (and `_free_request`) to
record or replay request arrivals. It runs **before** the policy is constructed, because
`install()` is what loads `RLKV_TRACE_IN` into `belady_oracle.TRACE`, and
`BeladyOracle.__init__` checks for it to tell an oracle run from an accidental LRU run.

Details are in [`05-policies-and-tiers.md`](05-policies-and-tiers.md#53-the-belady-oracle--a-measuring-instrument-not-a-baseline).

## 4.7 Import-time vs construction-time

The last line of the file is:

```python
_register_bounded_tier()
```

outside any class. `TieringOffloadingSpec.build_metric_definitions` is a **classmethod**
that calls `SecondaryTierFactory.get_tier_class()` on every configured tier, and it can
run before any spec instance exists. Registering only in `__init__` loses that race and
fails with `Unknown secondary tier type: 'rlkv_fs'`. The module is imported via
`spec_module_path` before either path runs, so import time is strictly safe.

---

**Next:** [`05-policies-and-tiers.md`](05-policies-and-tiers.md) — what the policies
actually decide.
