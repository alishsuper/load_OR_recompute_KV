# System Architecture

**The measurement platform behind every result in this project.** Presentation-ready
reference; numbers current as of 2026-08-20.

## 1. The stack at a glance

```mermaid
flowchart TB
    subgraph CLIENT["bench_client.py — closed-loop client (the only component we control in deployment terms)"]
        W["8 workers<br/>closed-loop issue"]
        SCH["schedule engine<br/>stoch json: segments, pauses, regimes"]
        WARMER["warmer task<br/>timing policy (warm_policy.py)<br/>+ target source: file OR online selector"]
        CKPT["checkpoints<br/>every 200 reqs, atomic"]
    end

    subgraph SERVER["vLLM 0.26 server (stock OpenAI API, priority scheduling)"]
        API["APIServer :8055<br/>/v1/completions"]
        SCHED["EngineCore scheduler<br/>MAX_NUM_SEQS=4"]
        GPU["GPU KV cache<br/>16 GiB = 65,536 tokens<br/>(2× RTX 3090, TP=2)"]
        OC["OffloadingConnector (kv_both)"]
    end

    subgraph EXT["rlkv_engine_ext.py — RLKVTieringSpec (loaded via spec_module_path)"]
        CLAMP["storable_chunks CLAMP + guards #4/#4b<br/>(store-path assertion; owner-/victim-side<br/>stalls — belt-and-braces since v4)"]
        GUARDS["survival guards<br/>prepare_store · store-jobs · lookup-timeout"]
        POL["PolicyBackedCachePolicy<br/>eviction: standard_lru / pcr_lookahead / belady_oracle …"]
        QI["queue_inspector<br/>(cross-checked vs native telemetry)"]
    end

    subgraph TIERS["memory hierarchy"]
        DRAM["DRAM tier — 65 GiB<br/>/dev/shm mmap staging"]
        SSD["SSD tier — 400 GiB bounded<br/>BoundedFileSystemTierManager (v4):<br/>SYNCHRONOUS in-memory lookup (no async RETRY)<br/>store BACKPRESSURE (bounded write queue)<br/>RLKV_TIER_READ_BYPASS hook"]
    end

    W -->|"real requests"| API
    WARMER -->|"warm = same prompt, max_tokens=1, priority −1"| API
    SCH --> W
    API --> SCHED --> GPU
    SCHED <--> OC
    OC <--> EXT
    OC <--> DRAM
    DRAM <--> SSD
    EXT --- TIERS
```

## 2. What a request pays (the cost model our results price)

**This flow is stock vLLM + OffloadingConnector behavior — we did not build it.** Our
contributions are interventions on it: warming moves a request onto the top branch by
paying the prefill early; read-bypass forces the recompute branch over the fetch branch;
the tier-mediation finding shows warming's value travels through the fetch branch.

```mermaid
flowchart LR
    R["request arrives"] --> H{"prefix in<br/>GPU cache?"}
    H -->|yes| FAST["TTFT ≈ decode only"]
    H -->|no| L{"in DRAM/SSD tier?<br/>(lookup)"}
    L -->|"hit → fetch"| X["transfer bytes up<br/>~3.2 GB per 6.5k-token prefix at MHA"]
    L -->|"miss → recompute"| P["prefill ~2.1 s<br/>(O(n²) compute)"]
    X --> FAST2["TTFT ≈ transfer time"]
    P --> FAST3["TTFT ≈ prefill time"]
```

The project's central economics: at MHA byte rates on the stock path, the **fetch** branch
costs more than the **recompute** branch (claim 1); **warming** moves the prefill to an
idle moment so the real request takes the top branch (claim 2); warming's benefit flows
**through the DRAM tier** (tier-mediation, from the combined arm).

## 3. The five decision lanes, mapped to components

| lane | decision | lives in | best measured policy |
|---|---|---|---|
| 1 eviction | which blocks keep a seat | `PolicyBackedCachePolicy` | LRU (oracle worth ≤0.27 s on Qwen; Llama live ceiling in flight) |
| 2 selection | whose blocks to warm | warmer target source | any — random ties oracle (conservation law) |
| 3 timing | **when** to warm | `warm_policy.py` zoo | **trough: `in_pause or inflight==0` → 48.4%** |
| 4 placement | fetch vs recompute | `RLKV_TIER_READ_BYPASS` | recompute, on an unwarmed tier (22.9%) |
| 5 store admission | what to write down | (simulated: `tools/sim_write_bound.py`) | `touch>=3` → 85.4% of the write-cut oracle |

## 4. Warming — the deployable mechanism

Client-side only. A warm is **a normal API request**: the same prompt, `max_tokens=1`,
priority −1 (vLLM serves *smaller* priority values first, so warms jump the waiting queue
— see `request_queue.py:136`; running requests are unaffected, preemption only triggers
under KV-memory pressure, dormant at our occupancy). No engine modification anywhere.

- **WHEN** (the result): fire only when the client is idle — `in_pause or inflight == 0`.
  Beats blanket, thresholds, and *both* clairvoyant variants.
- **WHAT** (two sources): offline target file (measurement arms — identical targets across
  arms isolates the timing variable), or the **online selector** (`RLKV_WARM_ONLINE=1`):
  frequency/recency table of already-seen prefixes, most-frequent-outside-cooldown,
  no foreknowledge anywhere.

## 5. Measurement discipline (why the numbers are trustworthy)

| layer | mechanism |
|---|---|
| before every engine start | `hw_etiquette.py` preflight: GPU clear, DRAM budget, disk, /dev/shm (caught a live NVIDIA driver upgrade mid-queue) |
| per arm | progress watchdog (3×5 min zero-progress → kill client), atomic checkpoints every 200 reqs, salvage-not-resume on death |
| pairing | same schedule + seed; paired per-index deltas; **never across engine or driver builds, never across sub-run windows**; every pair must pass `tools/check_pairing.py` (alignment, error rates, stall census, **traversal divergence**) |
| instruments | cross-checked against vLLM-native telemetry (this audit caught a 480× q_busy error and two stale constants) |
| provenance | every arm in `docs/notes/experiment_ledger.md` with bank time, engine build, outcome |

## 6. File map

| path | role |
|---|---|
| `rlkv_engine_ext.py` | engine extension: tiering spec, clamp, guards, eviction policies |
| `bounded_fs_tier.py` | bounded SSD tier, in-memory lookups, read-bypass hook |
| `bench_client.py` | closed-loop client, schedule engine, warmer, online selector, checkpoints |
| `warm_policy.py` | timing-policy zoo (never/blanket/trough/qthresh/rate/clair/clairv2/learned) |
| `run_baseline.sh` + `serve_env.sh` | one-arm harness: fresh server, cold tiers, full workload |
| `hw_etiquette.py` | shared-hardware preflight |
| `scripts/` | experiment runners (+ `legacy/` for earlier eras) |
| `tools/` | offline analysis, simulators, trainers |
| `results/prefetch_ceiling/` | banked evidence, one json per arm |
