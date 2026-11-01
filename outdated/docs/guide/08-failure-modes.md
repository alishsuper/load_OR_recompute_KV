# 8. Failure modes — how this system lies to you

Almost every trap in this project shares one shape:

> **Nothing raises. The run completes. The result file looks entirely normal. The number
> is wrong.**

That is worth stating up front because it inverts normal debugging instinct. A crash is
the *good* outcome — it is loud and it costs you an afternoon. These cost weeks. This
chapter is the catalogue.

---

## 8.1 Silent-degradation failures (the engine is fine, the experiment is not)

### The key-space mismatch

Our policies work in `Request.block_hashes` space; the offloading layer works in
`OffloadKey` space (`block_hash + 4-byte group index`). Hash the whole `OffloadKey` and
the two spaces are **disjoint** — every look-ahead match fails, and PCR degenerates into
plain LRU.

- **Symptom:** a queue-aware policy scores exactly like LRU.
- **Detector:** `pf_indram` / intersect counts in the `PF-KEYDIAG` line, and
  `prov_cov` in `RLKV-STATS`.
- **Fix:** `PolicyBackedCachePolicy._k` strips the last 4 bytes.

### The blind oracle

`PYTHONHASHSEED` unset → vLLM seeds its hash chain from `os.urandom(32)` → the recording
pass and the replay pass land in different key spaces → the oracle sees only unknown keys
and **ranks by LRU while calling itself an oracle**.

- **Symptom:** "clairvoyant Belady ties LRU". Which is also a legitimate scientific
  result, which is what makes this dangerous.
- **Detector:** `belady_oracle.check_trace_alignment()` → `RLKV-FATAL ORACLE-BLIND` in the
  serve log → `run_baseline.sh` quarantines the result as
  `*.INVALID_ORACLE_BLIND.json`.
- **Cost before it was caught:** three null results.

### The unbounded SSD tier

vLLM's stock `fs` tier has no capacity and no eviction. With an effectively infinite
bottom tier, a DRAM eviction never causes a recompute — it only demotes a hit from DRAM
speed to SSD speed.

- **Symptom:** every policy lands within 0.003 s of every other. Reads as "policy does not
  matter."
- **Truth:** the experiment had no headroom to measure. `tools/sim_tier_bound.py` shows
  LRU and Belady score *identically* at ≥16.8 GB total capacity.
- **Fix:** `bounded_fs_tier.py`, selected with `SSD_BYTES`.

### The empty queue

Without `--max-num-seqs`, vLLM admits requests until GPU KV memory runs out, so
`Scheduler.waiting` stays empty. Every queue-aware policy — PCR's look-ahead, the RL
agent's queue features — has nothing to read.

- **Symptom:** `Waiting: 0` repeated in the serve log; queue-aware policies ≡ LRU.
- **Detector:** `q_busy` in `RLKV-STATS`, printed by `run_baseline.sh` as a run-validity
  check. **A queue-aware comparison where `q_busy ≈ 0` is invalid regardless of what the
  latency numbers say.**
- **Note:** bursty arrivals alone do **not** produce a queue. Capping admission does.

### The hot-path stall

The first version of `evict()` ranked every evictable key, ~40,000 allocations per
eviction, on the scheduler thread.

- **Symptom:** every policy fails *identically* — 32/100 requests OK, 1.7% external hit
  rate — including `standard_lru`, whose ranking is a no-op reorder. Reads as "no policy
  helps."
- **The tell:** `RLKV_POLICY=none`, which skips the block entirely, matched stock vLLM
  exactly (100/100, 4062.7 MB loaded). **The cost was the plumbing, not any policy.**
- **Fix:** the bounded `_EVICT_WINDOW`, version-gated `observe_queue`, and the vectorised
  feature mirror.

### The poisoned lookup cache

Calling `tier.lookup()` speculatively caches an "absent" answer in
`AsyncLookupManager._lookup_state` **forever**, and registers the speculative request id
in `_req_keys` where refcounted cleanup never reaches it.

- **Symptom:** 5,908 distinct keys asked, 0 hits, 70 scans, 0 prefetches — and the
  *engine's* own later lookups for those keys also return the stale miss.
- **Fix:** `_Prefetcher._tier_holds` uses `os.path.exists`, sharing no state.

### The tail-suffix feature inversion

Under `OffloadPolicy.BLOCK_LEVEL`, a warm request's store batch is only its prompt's
tail. Deriving a block's prompt position from `enumerate(store_keys)` rescales a tail
suffix onto [0,1].

- **Symptom:** blocks 95–100% through a prompt report as spanning the whole of it —
  **inverted exactly where it matters most, and only on warm requests**, so a cold smoke
  test looks fine.
- **Fix:** `queue_inspector.BlockProvenance` reads `Request.block_hashes` instead.

### The tautological posterior

The Bayesian predictor scored the *post*-event class, so the class being updated already
reflected the event.

- **Symptom:** bucket 0 recorded 34,143 failures and zero successes; every ever-hit bucket
  pinned near 1.0. The posterior encoded one bit, discarded recency, and ranked middle
  buckets by sample-size noise — inverted, so it evicted the hottest blocks first.
- **Fix:** update the class held *before* the event.

### The `modulo-1` warm

`warm_every == 1` with the test `t % warm_every == 1` is **never true** — so the
"warm everything" arm warmed nothing and ran as an unwarmed control.

- **Detector:** the warm sidecar's count. Also why `warm_policy.from_env` **raises** on an
  unknown spec rather than defaulting: a silently-defaulted policy arm is a lost run.

## 8.2 Engine-death failures (vLLM 0.26 bugs)

These are loud, but they bias results before they kill anything — see the differential
firing note below.

| failure | trigger | our patch |
|---|---|---|
| `KeyError` in `prepare_store` | CPU-pool exhaustion drops request state while store batches are still being built | guard 1: decline the store |
| `AssertionError` in `_build_store_jobs` | `block_ids` cleared on re-query while token counts advance | guard 2: the `storable_chunks` clamp |
| requests deferred forever, `Running: 0` | wedged async lookup | guard 3: resolve as MISS after 180 s |
| owner request defers 600 s | store job never completes | guard 4 |
| *other* requests defer 600 s | load job never clears `_chunks_being_loaded` | guard 4b |
| engine dies at startup, `Errno 14` in `mmap.madvise` | leaked `/dev/shm` regions from `kill -9` | SIGTERM teardown |

> **Why a crash bug is also a measurement bug.** The `_build_store_jobs` assertion fired
> **differentially by policy**: 90 assertions in the no-warm arm, 117 in trough, 196 in
> clairv2. Arms that warm into a busy engine create more concurrent requests → more
> deferred lookups → more re-queries → more clears → more assertions. A defect whose rate
> correlates with the treatment biases the comparison even when the engine survives.

## 8.3 Statistical and methodological traps

### Traversal divergence (the newest and worst)

Two arms walk the same request indices at different **wall-clock** speeds. Per-index
pairing then compares different engine states — different cache warmth, different thermal
state, different queue history.

Heavy-tailed stalls drive it: one arm accumulated **267 minutes** of 600 s deferral stalls
against 67 for its pair. The damage runs **in both directions** — it inflated one warming
result (+48.4%) and manufactured a different arm's apparent failure (−914 ms).

**Gate:** `tools/check_pairing.py`, mandatory before quoting any delta.

### The accumulating-defect trap

A defect that worsens over the course of a run **masquerades as a property of run
position**. This is what claim 3 ("~89–97% of the benefit is transient, ~0 at steady
state") fell to: re-running on a clean engine moved it to ~65%/35%, and the claim was
demoted to evaluation methodology.

If you find an effect that depends on where you are in a run, suspect the substrate before
you believe the phenomenon.

### The hit-rate trap

vLLM reports a single **"External prefix cache hit rate"** covering DRAM and SSD together.
An evicted-then-reloaded block still counts as a hit, so **every policy reports the same
number by construction**. A 26.9 pp gap in that metric was worth ~0.19 s of actual
latency.

Use `regret_rate` from `RLKV-STATS` instead — the fraction of a policy's evictions that
had to be undone.

### The min-of-two-runs trap

Taking the better of two runs as "the" result manufactured a 40% "oracle" that was pure
noise.

### The broken-instrument trap

Our own `q_busy` counter was wrong by ~480×. It was caught by cross-checking against
vLLM-native telemetry, which also surfaced two stale constants. **Audit your instruments
against an independent source before you trust a surprising result.**

### The GPU power-capping drift

Mean TTFT rises ~114 ms over a session's first hour, then plateaus. Not thermal
throttling — power capping: at 83 °C the card sits at 349.4 W against a 350 W limit with SM
clocks at 1740 of 2100 MHz.

That drift is **larger than every policy effect this project chases**, and it is
non-linear, so it cannot be corrected for by interpolating between anchor arms. Hence GPU
clocks in every stats line, and hence `settle()` between arms.

### The confounded control

An arm banked as `4a_none_deadssd` was 2.163 s faster than its baseline — but two unrelated
commits landed between the two runs. The finding was real; the comparison was not. The
response was to build `RLKV_TIER_READ_BYPASS` so the same condition could be produced
**deliberately**, against a baseline on identical code.

## 8.4 Environment and hardware

| symptom | cause | response |
|---|---|---|
| ~25% of TP=2 engine starts hang at init | vLLM 0.26 `shm_broadcast` lost-wakeup race during cudagraph capture (rank 0 captures, rank 1 never sees the command) | retry on hang, watching for the `server ready` marker. **Never** switch to eager mode — engine config must be byte-identical across arms |
| `OSError: [Errno 14] Bad address` at startup | `/dev/shm` full of leaked `SharedOffloadRegion` mmaps | SIGTERM teardown; reap `/dev/shm/vllm_offload_*.mmap` when no compute process remains |
| queueing collapse, 152/200 timeouts | GPU KV cache shrunk to force eviction (2 GB ≈ 5.5 requests) | **eviction does not need a tiny cache — it needs a working set larger than the cache.** Grow the workload |
| results shift after a system update | driver upgrade mid-queue | preflight catches it; never pair across driver builds |

## 8.5 The checklist

Before you believe a result:

- [ ] `hw_etiquette.py` passed before the engine started.
- [ ] No `RLKV-FATAL` in the serve log.
- [ ] `q_busy` is non-trivial, if the arm involves a queue-aware policy.
- [ ] `prov_cov` is high, if the arm involves `block_pos`.
- [ ] Oracle `coverage` is high, if the arm is an oracle.
- [ ] Assertion count is comparable across the paired arms.
- [ ] `tools/check_pairing.py` returns PASS.
- [ ] Both arms ran on the **same engine build, same driver, same session**.
- [ ] Wall-clock durations of the two arms are comparable.
- [ ] GPU clocks show both arms measured at equilibrium.
- [ ] The result is recorded in `docs/notes/experiment_ledger.md`.

---

**Next:** [`09-glossary.md`](09-glossary.md)
