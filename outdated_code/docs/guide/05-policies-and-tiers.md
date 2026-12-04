# 5. The policy layer

Everything in this chapter is **pure logic**: no vLLM imports, no GPU, no I/O. That
separation is deliberate. It keeps the policies unit-testable at speed, and it keeps the
*decision* separable from the engine plumbing so alternatives can be compared
apples-to-apples.

```mermaid
flowchart LR
    ENG["rlkv_engine_ext.py<br/>(engine adapter)"] -->|events| TT["tier_tracker.py<br/>TierTracker"]
    ENG -->|"rank_eviction / rank_prefetch"| POL["TieringPolicy"]
    POL --> TT
    subgraph impls["implementations"]
        LRU["StandardLRU"]
        PCR["PCRLookAheadLRU"]
        BAY["BayesianReusePredictor"]
        BEL["BeladyOracle<br/>(instrument)"]
        LRN["LearnedEvictionPolicy"]
    end
    POL -.-> impls
```

---

## 5.1 `TierTracker` — where does each block live

`tier_tracker.py` is our own logical map of block locations. It does not move data and
does not talk to vLLM; it consumes tier-transition events.

```
on_store(hash, tier, size)     block landed in `tier`
on_evict(hash, tier)           block dropped from `tier`
on_promote(hash, src, dst)     copied toward GPU
on_demote(hash, src, dst)      copied away from GPU
lookup(hash) -> Tier | None    fastest tier holding it
occupancy(tier) -> TierStats
lru_candidates(tier)           iterator, coldest first
```

Two design decisions grounded in what the real event stream looks like:

**Residency is a set, not a scalar.** vLLM stores GPU→DRAM and then cascades DRAM→SSD,
and a promotion *copies* rather than moves. Modelling location as a single value was the
first thing that broke when reconciling against real events.

**Occupancy is tracked in blocks and bytes.** Tier capacities are configured in bytes
(`cpu_bytes_to_use`); eviction policies operate on block counts; RL features need ratios.

### Per-block features

`BlockInfo` carries more than recency, and the extra fields have a specific origin. A
feature-collapse diagnostic found **five of eight features constant across the 256
candidates of a single decision** — leaving only LRU order to rank on. If every candidate
looks identical, no policy can beat LRU regardless of how clever it is.

The four fields added to break those ties:

| field | what it captures | why recency cannot express it |
|---|---|---|
| `prev_interval` | gap between the last two accesses **by different requests** | "how long this block usually waits between users" vs "how long since it last ran"; not a monotone function of LRU position |
| `block_idx` | position within the request that first stored it | in a RAG prompt the shared prefix sits at low indices, the per-query tail at high ones |
| `req_blocks` | that request's block count | normaliser for `block_idx` |
| `n_requests` | distinct requests that have touched it | a block hit 3× by one request ≠ one hit once by three; `hits` conflates them |

The binding constraint on all four is that they must be computable **inside the live
engine at eviction time**. `submit_store` gets an ordered key list (position and length)
and `touch` carries a `req_context` (identity), so all four are available live. A feature
that cannot be computed live is not allowed in the offline environment either — see
[§5.5](#55-the-learned-policy).

`prev_interval` is measured per **request**, not per access, because one logical access
produces several tier events (store to DRAM, cascade to SSD), so an access-to-access gap
would read 1 almost everywhere and carry no information.

### The vectorised mirror

`TierTracker` keeps a write-through `float32` array mirroring the four hot features.
Reason: `extract_features_np` was 149.8 µs of a 170.6 µs hot path, and at ~30,300
rankings per run that is 40 ms/request of added TTFT — against a 98.2 ms Belady ceiling.
The policy would have been unable to win even playing perfectly. Mirroring cut it to
42.8 µs.

`BlockInfo` remains the single source of truth; the array is updated by `_sync_row` from
the only three mutating methods. `test_raw_mirror_matches_blockinfo` replays a randomised
workload and asserts the two agree, because a second source of truth is exactly how two
earlier bugs happened.

## 5.2 The baselines (`baselines.py`)

All implement `TieringPolicy`:

```python
class TieringPolicy(ABC):
    def observe_queue(self, pending) -> None: ...
    def rank_eviction(self, tier, candidates=None) -> list[str]: ...   # best-to-evict FIRST
    def rank_prefetch(self, candidates, max_blocks) -> list[str]: ...  # most valuable first
    def on_hit / on_miss / on_evicted(...)                             # feedback hooks
```

### `StandardLRU`

Pure recency. `rank_eviction` returns the caller's order unchanged (it is already
coldest-first) and `rank_prefetch` returns nothing. The weakest reference point, and the
one that keeps winning.

### `PCRLookAheadLRU` — the primary baseline

Reimplements two of PCR's three techniques (arXiv:2603.23049):

1. **Look-ahead LRU** — blocks that queued requests will need are *protected*. Evict
   unneeded blocks first by recency; fall back to needed ones only when nothing else is
   available, and among those evict the latest-needed first.
2. **Queue-based prefetching** — promote blocks queued requests need, soonest first.

Both use the same score: a block's **earliest** `(queue_position, block_index)` across
the current queue. PCR does not specify the tie-break and released no code; that choice
is ours and is documented as an assumption.

> **Scope discipline — never call this arm "PCR".** PCR's technique 2 is layer-wise
> overlapping of KV transfer against prefill compute — CUDA-stream pipelining, not a
> policy, not implementable behind this interface, and not implemented anywhere in this
> project. It is the largest single contributor PCR ablates (17.74% vs 20.86% for
> prefetching), and PCR never ablates its eviction policy separately at all. So this
> class is "PCR's look-ahead eviction", never "PCR".

### `BayesianReusePredictor` — the secondary baseline

Beta-conjugate reuse prediction (arXiv:2604.26968). Each block belongs to a **class** —
`(current fastest tier, bucketed access count)` — and each class owns a `Beta(α, β)`
posterior over "will a block in this class be reused?". A hit is a success for the class,
an eviction with no further hit is a failure. Blocks that behave alike share statistics,
so a never-seen block inherits a useful prior instead of starting blind.

Eviction ranks by ascending reuse probability; prefetch by descending. Same posterior,
opposite direction.

> **The predict-then-observe subtlety.** The class updated must be the one held **before**
> the event. The original code scored the *post*-event class, which made the update
> tautological: `TierTracker.lookup()` increments `hits` before the caller reports
> `on_hit()`, so a block hit for the first time already read `hits=1` and credited bucket
> 1. Bucket 0 could then never receive a positive update — over a 100-request replay it
> took 34,143 failures and zero successes, pinning it at mean 0.0000 while every ever-hit
> bucket pinned near 1.0. The posterior encoded "blocks that have been hit have been hit"
> (one bit of information), discarded recency whenever it reordered, and ranked the
> middle buckets by sample-size noise — which came out **inverted**, evicting the hottest
> blocks first. It lost to plain LRU.

### A design asymmetry we deliberately did not fix

Both papers treat "bring data in" and "push data out" as separate pipelines, so
`rank_eviction` and `rank_prefetch` are independent calls here **on purpose** — faithfully
reproducing the baselines' structure. The RL controller was meant to decide both jointly
under one shared PCIe budget; that is the thing being measured against. Do not "clean up"
this asymmetry in `baselines.py`.

## 5.3 The Belady oracle — a measuring instrument, not a baseline

It is deliberately **not** in the `POLICIES` dict. It reads the future off a recorded
trace, so it can never ship. What it does is **price how much any policy could win**.

The question it answers is sharp. Simulation said a perfect policy is worth 162
ms/request over LRU (46.9 ms with the live 256-block window). The live sweep measured LRU
*beating* both PCR and Bayesian. Two explanations fit, demanding opposite responses:

- **(a)** the headroom is real, our policies are just not good enough → build the learner;
- **(b)** the headroom is unreachable in the live system — the simulation models a single
  flat cache, the real thing is a two-tier inclusive hierarchy with pinning, batching and
  a bounded ranking window → no policy can win.

**A simulation cannot distinguish these.** Only a policy that plays perfectly *inside the
real engine* can.

### How the future is obtained

Two passes over an identical workload:

```bash
# pass 1 — record; doubles as the LRU comparison arm, so the trace costs nothing extra
RLKV_TRACE_OUT=trace.jsonl RLKV_POLICY=standard_lru  ./run_baseline.sh ...
# pass 2 — replay
RLKV_TRACE_IN=trace.jsonl  RLKV_POLICY=belady_oracle ./run_baseline.sh ...
```

Pass 1 hooks `Scheduler.add_request` and appends each request's prefix-ordered block
hashes in arrival order.

### Three subtleties that each invalidated something

**Block hashes must reproduce across processes.** They only do because `serve_env.sh`
sets `PYTHONHASHSEED`. Without it vLLM seeds `NONE_HASH` from `os.urandom(32)` and the
two passes land in disjoint key spaces. **This does not raise** — the oracle sees unknown
keys and silently degenerates to LRU. Hence the `unknown` counter, `check_trace_alignment()`,
the `RLKV-FATAL ORACLE-BLIND` marker, and `run_baseline.sh` quarantining the result file
rather than banking it.

**Per-key deques, not a global cursor.** The obvious design tracks "how far through the
trace are we". It breaks the moment arrival order shifts between passes, which
concurrency makes likely. Instead each key owns a deque of its remaining future
positions, so order drift costs accuracy on a few blocks rather than desynchronising
everything.

**Future positions are consumed on `_free_request`, not `add_request`.** Consuming at
arrival looks natural and is badly wrong under concurrency: a block's deque entry *is*
the "I am needed right now" signal, so popping it the instant a request arrives makes
that request's blocks read as "not needed until much later" for the whole time it queues
and prefills. At concurrency 1 the window is negligible; at concurrency 8 requests wait
~6 s, and the oracle spent that window evicting blocks the in-flight requests were about
to demand. It came out level with LRU (t = −0.20) and lost to PCR. Holding the position
until the request frees keeps in-flight blocks maximally protected.

### Fidelity limits — read before quoting it as "the optimum"

- Belady is optimal for **a single cache under demand paging**. This is a two-tier
  **inclusive** hierarchy, so no single-cache optimality proof carries over. Treat it as
  a strong policy with perfect information, not a proven ceiling.
- Its clock is coarse by up to the in-flight window.
- It still only ranks the window the engine offers it, exactly like every other policy.
  That is the point: it isolates *policy quality* from *plumbing*.

`ChunkBeladyOracle` is the same clairvoyance at a different action granularity — it evicts
runs rather than individual blocks. It exists because per-block scoring shattered prefixes
live (+23.7% load operations for +2.3% bytes) and cost 109 ms despite a *better* hit rate.

## 5.4 The bounded SSD tier (`bounded_fs_tier.py`)

Subclasses vLLM's `FileSystemTierManager` to add a byte capacity and an eviction policy,
registered as tier type `"rlkv_fs"`. Why it exists is covered in
[§3.5](03-vllm-offloading.md#35-secondary-tiers): without a bound, a DRAM eviction never
causes a recompute, and every policy comparison collapses.

### The safety contract

Read this before changing anything about eviction. `offloading/worker.py:341` asserts
transfer success, so **"let the load fail and recompute" is not available** — it takes
down EngineCore. A file may only be deleted when no live request could still act on it.
Three pin sources, all enforced in `_pinned()`:

1. in-flight **store** jobs — the file is mid-write;
2. in-flight **load** jobs — it is being read right now;
3. keys in `AsyncLookupManager._lookup_state` — vLLM caches lookup answers there for as
   long as some live request references the key. Deleting behind a cached `True` is
   exactly the stale-hit bug.

Capacity is enforced **best-effort**: if everything over the limit is pinned we go over
rather than break the contract, and count it in `evict_short`. A persistently high
`evict_short` means concurrency has outgrown the configured capacity — lower
`--max-num-seqs`, do not relax the pinning.

Source 3 reaches into a private vLLM attribute deliberately: that dict is exactly "keys
referenced by at least one unfinished request", and replicating the bookkeeping would
duplicate logic that can silently drift. It is guarded so a vLLM upgrade that renames it
degrades to "pin nothing extra", and `test_bounded_fs_tier.py` catches the rename rather
than production doing so.

### In-memory lookups

The tier replaces `batch_lookup` with a membership test against its own `_resident`
`OrderedDict`:

```python
def _batch_lookup_resident(keys, req_context):
    res = tier._resident
    return [False] * len(keys) if read_bypass else [k in res for k in keys]
```

The stock implementation does per-key `os.path.exists` against a disk this tier is
simultaneously hammering with ~1.4 GB/s of writes and unlinks. Under that contention each
`stat` costs milliseconds, the worker thread's service rate falls below the scheduler's
batch arrival rate, and the backlog grows without bound — requests then sit in `deferred`
admission forever. Nothing raises; the lookup thread just drowns. `_resident` already
*is* the answer: complete, maintained on store-complete and evict, and correctly excluding
in-flight stores.

### `RLKV_TIER_READ_BYPASS` — the placement experiment

Setting it to `1` makes every membership answer `False`, so a block that **is** resident
is reported missing and the engine recomputes it instead of loading it. Stores,
evictions and byte traffic are untouched — only the read side is disabled.

This is how "recompute beats fetching" (claim 1, +22.9% TTFT) is measured as a
**deliberate control** rather than inferred. The finding was first noticed as a confound:
an older arm was 2.163 s *faster* than the post-fix baseline, and it turned out to have
been accidentally recomputing because of an unrelated timeout avalanche. The flag turns
that accident into an experiment against a baseline on identical code.

### The decision log

`RLKV_DECISION_LOG=path` records what the evictor actually **saw** and **chose** — one
compact JSON line per evict call (`need`, `scanned`, `pinned`, `victims`), plus the full
candidate window every 50th call.

It exists because offline capture of 38–55% became ~11% live and the simulator predicted
the wrong **sign** for both learned arms. The policies demonstrably decide differently in
the engine, and aggregate counters cannot say where. `pinned` in particular is a quantity
the simulator cannot see at all — pinned blocks are removed from the window *before* the
policy ranks it, and the simulated environment has no concept of pinning.

## 5.5 The learned policy

Two files: `rl_env.py` (the offline environment and feature extraction) and
`learned_policy.py` (the trained scorer running live).

**Eight features**, all bounded to [0,1] by construction so a long run cannot drift the
model off-distribution:

```python
FEATURE_NAMES = ("lru_rank", "reuses", "reuses_rel", "interval_rel",
                 "block_pos", "req_len_rel", "queued", "queue_pos")
```

Four earlier features were **removed after measurement**, not intuition. The clearest
case: `in_dram` was `0.0` on all 512,000 candidate rows, and structurally so — candidates
are the coldest 256 of the tier, DRAM holds the hottest 13,500, so a candidate is never
DRAM-resident. Evidence lives in `data/results/stage1/feature_collapse.json`.

**Train/serve consistency is the design constraint.** `extract_features` is shared
*verbatim* between the offline environment and the live policy — there is no separate
serving path to drift out of sync. `Scorer.load` refuses weights whose feature list
differs from the current build, which is why `in_dram`-class drift cannot recur silently.

Two ordering contracts that a well-meaning refactor would break:

- `candidates` must arrive **coldest-first**, because feature 0 (`lru_rank`) is literally
  the position in that list. A caller that sorts first silently feeds the model a
  constant.
- **Higher score = evict sooner**, ranked descending with a *stable* sort so ties fall
  back to coldest-first — matching `np.argmax`, which returns the first maximum.

**Prefetch is deliberately inert** for this arm. The scorer was trained on eviction
decisions only. Giving it a prefetcher would make it differ from LRU on two axes at once,
and the project has already been burned by exactly that (a prefetch sweep that could not
separate prefetch *presence* from prefetch *policy*).

### Why simulation was trusted at all

`rl_env.CacheEnv` replays engine traces. Its structural block model reproduced the
engine's recorded stream **exactly** three times, block for block:

| trace | touches | unique blocks |
|---|---|---|
| short100 | 42,208 | 26,183 |
| short200 | 84,416 | 51,107 |
| loaded1200 | 506,554 | 307,758 |

And the objective was validated rather than assumed: an n=200 run hinted a clairvoyant
miss-minimiser did *not* win on TTFT, which would have meant training on misses was
training on the wrong thing. Powered up to n=1200 that was refuted — the oracle beat PCR
by 131 ms and LRU by 143 ms, both |t| > 4. So minimising misses **is** minimising TTFT on
this workload.

---

**Next:** [`06-client-and-warming.md`](06-client-and-warming.md) — the client side, which
is where the actual result came from.
