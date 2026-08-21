# 9. Glossary and quick reference

A lookup table, not a read-through.

---

## 9.1 Terms

**Arm** — one experimental configuration, run end to end, producing one JSON in
`results/`. Arms are compared pairwise by request index.

**Belady / MIN** — the clairvoyant eviction policy: evict the block used furthest in the
future. Optimal for a *single* cache under demand paging; **not** proven optimal for our
two-tier inclusive hierarchy. Here it is a measuring instrument, never a baseline.

**Block** — vLLM's unit of KV cache allocation: 16 tokens. ~8 MiB on Llama-2-7B, ~0.9 MiB
on Qwen2.5-7B.

**Block hash** — identity of a block, chained so that it identifies the *entire prefix up
to and including* that block. Requires `PYTHONHASHSEED` to reproduce across processes.

**Cascade** — the DRAM→SSD write that follows a completed GPU→DRAM store. Makes the
hierarchy *inclusive*: a block can be in both tiers at once.

**Chunk** — the connector's offload unit, `blocks_per_chunk` blocks. Defaults to 1 in our
config, so chunk = block.

**Clairvoyant** — any policy allowed to read the future (the schedule file, or a recorded
trace). Defines the regret denominator; never deployable.

**Closed-loop** — N workers each issuing the next request as soon as the previous
finishes. Fixes request *order*, so per-index pairing is valid.

**Deferral** — the scheduler re-queueing a request because the connector returned `None`
from `get_num_new_matched_tokens`. Three branches; all three can wedge. See
[§3.3](03-vllm-offloading.md#admission--where-ttft-is-decided).

**E2EL** — end-to-end latency. TTFT plus decode.

**EngineCore** — the vLLM subprocess holding the scheduler. The only place our policies can
run.

**GQA / MHA** — grouped-query vs multi-head attention. GQA shares K/V across query heads,
so its KV cache is much smaller per token (56 KiB vs 512 KiB in our two models). **Our
fetch-vs-recompute claim reverses between them.**

**Inclusive hierarchy** — a block may be resident in several tiers simultaneously. Why
`TierTracker` models residency as a set.

**Open-loop** — Poisson arrivals issued on schedule regardless of completions. Better for
capacity characterisation, too noisy for policy comparison.

**PCR** — arXiv:2603.23049, the nearest prior work. Three techniques; we reproduce two.
Never call our arm "PCR" — see
[§5.2](05-policies-and-tiers.md#pcrlookaheadlru--the-primary-baseline).

**Prefill / decode** — the two phases of serving. Prefill processes the whole prompt at
once (O(n²)); decode generates one token at a time.

**Prefix caching** — reusing KV cache across requests that share a leading token sequence.
Prefix-only: a reordered prompt shares nothing.

**Primary tier** — DRAM. The only tier with direct GPU access; everything passes through
it.

**Promotion** — moving a block toward the GPU (SSD→DRAM). Reactive by default in vLLM;
our `_Prefetcher` makes it proactive.

**Regret / regret rate** — a block this policy evicted from DRAM was inserted again, i.e.
the eviction was a mistake. The only DRAM-vs-SSD discriminating metric available at the
`CachePolicy` interface.

**Salvage** — reconstructing a summary from a dead run's `.partial.json`. Marked
`SALVAGED` in provenance. Deliberately not "resume", which would carry cold-start bias.

**Secondary tier** — SSD (or p2p / object store). Cannot touch the GPU.

**Traversal divergence** — two arms walking the same indices at different wall-clock
speeds, so per-index pairing compares different engine states. Gated by
`tools/check_pairing.py`.

**Trough** — a moment when the client is idle: `in_pause or inflight == 0`. The winning
warming rule.

**TTFT** — time to first token. Essentially prefill plus queueing. The metric this project
optimises.

**Warm / warming** — issuing a duplicate of a future prompt with `max_tokens=1` and
priority −1, so its prefill is paid early and off the real request's critical path.

## 9.2 Log markers to grep for

| marker | emitted by | tells you |
|---|---|---|
| `RLKV-STATS` | `PolicyBackedCachePolicy._emit_stats`, every 30 s | policy counters, `regret_rate`, `q_busy`, `pf_*`, `prov_cov`, GPU clocks |
| `RLKV-SSD` | `BoundedFileSystemTierManager.stats_line` | residency, pins, stores, loads, evictions, `evict_short` |
| `RLKV-ORACLE` / `RLKV-ARRIVALS` | `belady_oracle` | trace coverage — **the oracle's validity check** |
| `RLKV-FATAL` | `check_trace_alignment` failure | the arm is invalid; `run_baseline.sh` quarantines it |
| `PF-KEYDIAG` | `_Prefetcher`, first 3 scans | actual key bytes on both sides — key-space mismatch diagnosis |
| `transfer-stuck guard` | guard 4 | a store job was abandoned after the threshold |
| `chunk-load-stuck guard` | guard 4b | stale keys purged from `_chunks_being_loaded` |
| `storable_chunks clamped` | guard 2 | the clamp fired (chunk deferred, not dropped) |
| `async-lookup timeout` | guard 3 | a handful = rescued stragglers; an avalanche = degraded tier behaviour |
| `cache policy .* active` | policy construction | confirms which policy the engine actually loaded |

## 9.3 Tuning constants and where they live

| constant | default | file | effect |
|---|---|---|---|
| `_EVICT_WINDOW` | 256 | `rlkv_engine_ext.py`, `bounded_fs_tier.py` | ranking window; **headroom knob** — 28.8% of Belady gain reachable at 256, 80.1% at 2048 |
| `_PREFETCH_PER_STEP` | 32 | `rlkv_engine_ext.py` | promotions per step; above ~11.5 the budget never binds and rankings stop mattering |
| `_PREFETCH_LOOKAHEAD_REQS` | 4 | `rlkv_engine_ext.py` | queued requests scanned per step |
| `_PREFETCH_RANK_LIMIT` | 128 | `rlkv_engine_ext.py` | residency checks per step |
| `_STATS_INTERVAL_S` | 30 | `rlkv_engine_ext.py` | stats cadence (timer thread, off the hot path) |
| lookup timeout | 180 s | `_install_lookup_timeout_guard` | 60 s produced 11.7k false MISSes on a healthy tier |
| `RLKV_TRANSFER_STUCK_S` | 60 s | guards 4/4b | store jobs normally complete in seconds |
| `DRAM_SAFETY_MARGIN_BYTES` | 20 GiB | `config/hw_scope.py` | shared-machine etiquette; **not negotiable** |
| `MAX_BLOCKS` / `MAX_REQUESTS` | 600k / 20k | `queue_inspector.BlockProvenance` | bounded so a long run cannot grow them without limit |

## 9.4 File map

### Runs inside the engine

| file | role |
|---|---|
| `rlkv_engine_ext.py` | the integration: hooks, guards, `RLKVTieringSpec` |
| `queue_inspector.py` | reads `Scheduler.waiting`; block provenance |
| `bounded_fs_tier.py` | bounded SSD tier, in-memory lookups, read-bypass hook |
| `tier_tracker.py` | logical block-location map + per-block features |
| `baselines.py` | LRU / PCR / Bayesian policies |
| `belady_oracle.py` | clairvoyant instrument, trace record/replay |
| `learned_policy.py`, `fast_score.py` | the trained scorer, live |

### Runs outside the engine

| file | role |
|---|---|
| `bench_client.py` | closed-loop client, schedule engine, warmer, checkpoints |
| `warm_policy.py` | the WHEN-to-warm zoo |
| `rag_workload.py` | builds the RAG prompts |
| `hw_etiquette.py`, `config/hw_scope.py` | shared-hardware preflight |
| `run_baseline.sh`, `serve_env.sh` | one arm, end to end |
| `scripts/` | multi-arm chained runners (`legacy/` for earlier eras) |

### Offline

| file | role |
|---|---|
| `rl_env.py`, `tools/rl_env2.py` | trace-driven cache environments |
| `tools/stage*_train.py`, `tools/rl_train*.py` | trainers |
| `tools/train_warm_policy.py` | behaviour-cloning for the `learned` warm policy |
| `sim_tier_bound.py`, `sim_bayesian_ties.py`, `tools/sim_write_bound.py` | simulators that price headroom |
| `tools/check_pairing.py` | **the pairing-validity gate** |
| `tools/analyze_*.py` | per-experiment analysis |
| `tests/` | the unit suite, including monkeypatch contract tests |

## 9.5 Where to look for what

| question | document |
|---|---|
| What are the current numbers? | `docs/meetings/meeting_2026-08-31.md` — **the authoritative numbers document** |
| What do we claim, and what is the evidence? | `docs/analysis/CONTRIBUTION_OPTIONS.md` |
| Why did RL not work out? | `docs/analysis/RL_DIRECTIONS.md` |
| What has been tried, when, and how did it end? | `docs/notes/experiment_ledger.md` |
| What do the neighbouring papers actually claim? | `docs/analysis/RELATED_WORK.md` |
| The measurement platform, presentation-ready | `docs/paper/ARCHITECTURE.md` |
| The original project spec | `docs/paper/rl-kv-cache-tiering-spec.md` |
| **How the code works** | you are here |
