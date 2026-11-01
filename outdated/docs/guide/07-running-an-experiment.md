# 7. Running an experiment

---

## 7.1 Before anything: the preflight is mandatory

This machine is **shared**. `hw_etiquette.py` runs before every engine start and is
non-negotiable:

```bash
.venv/bin/python3 hw_etiquette.py || { echo "PREFLIGHT FAILED"; exit 1; }
```

It checks GPU occupancy, DRAM budget, CPU load, root-filesystem free space, and
`/dev/shm`. It is stdlib-only by design (no `psutil`, no `torch`) so it can run before the
venv even has vLLM installed, and so it stays cheap to call repeatedly during long runs.
Constants live in `config/hw_scope.py` — notably `DRAM_SAFETY_MARGIN_BYTES = 20 GiB`,
which protects the other users on this box and was **not** relaxed when the overall DRAM
cap was lifted.

It has already earned its keep: it caught a live NVIDIA driver upgrade mid-queue, which
would otherwise have silently invalidated every arm measured after it.

> A note from `hw_scope.py` worth repeating, because it is counter-intuitive: **do not
> grow the tier just because memory is free.** At ≥16.8 GB of total tier capacity, LRU and
> Belady score identically on this workload. Headroom peaks when the tier is 10–20% of the
> working set. *Grow the working set, not the tier.*

## 7.2 The unit tests

Fast, no GPU, run them constantly:

```bash
./scripts/run_tests.sh
# equivalently: PYTHONPATH=.:tools .venv/bin/python -m unittest discover -s tests -p 'test_*.py'
```

The suite includes contract tests for the monkeypatches — `tests/test_guards.py` and
`tests/test_engine_adapter.py` assert that our patches still bind to the vLLM attributes
they expect. **When vLLM is upgraded, those tests are the early-warning system**; without
them a renamed private attribute degrades silently into a wrong result rather than an
error.

Project rule: every feature or bugfix ships with a durable test in the same commit.

## 7.3 One arm, end to end: `run_baseline.sh`

```bash
./run_baseline.sh <policy> <port> <workload.jsonl> <out.json>
```

Everything else is configured by environment variable. Here is what the script does, in
order, and why each step exists.

### 1. Cold start

```bash
rm -rf "$PROJ"/data/ssd_tier/*
```

Every baseline **must** start from identical cold state, with a fresh engine process. A
policy that inherits a warm SSD tier from the previous run gets free cache hits it never
earned.

### 2. Build the connector config

```bash
KVCFG='{"kv_connector":"OffloadingConnector","kv_role":"kv_both",
        "kv_connector_extra_config":{
          "spec_name":"RLKVTieringSpec","spec_module_path":"rlkv_engine_ext",
          "cpu_bytes_to_use":'$DRAM_BYTES',"eviction_policy":"rlkv",
          "secondary_tiers":['$TIER_JSON']}}'
```

`TIER_JSON` selects our bounded tier (`"rlkv_fs"` with `capacity_bytes`) when `SSD_BYTES`
is set, and vLLM's stock unbounded `"fs"` tier otherwise.

### 3. Launch and wait

```bash
nohup .venv/bin/vllm serve "$MODEL_ID" --port "$PORT" --max-model-len 8192 \
  --gpu-memory-utilization 0.90 $SEQ_ARG $KVMEM_ARG $TP_ARG $SCHED_ARG \
  --kv-transfer-config "$KVCFG" > "$LOG" 2>&1 &
trap 'kill -TERM $SRV 2>/dev/null' EXIT
until curl -s "http://localhost:$PORT/health" >/dev/null; do ... done
```

The `trap` is not decorative. Without it a runner that dies mid-script leaves the engine
serving an empty queue for an hour — which happened.

### 4. Run the workload, then check validity

After `bench_client.py` finishes, the script greps the serve log for scheduler queue
occupancy, the `RLKV-STATS` counters, and oracle trace health.

The oracle check is a **hard gate**, not a diagnostic:

```bash
if grep -q "RLKV-FATAL" "$LOG"; then
  mv -f "$OUT" "${OUT%.json}.INVALID_ORACLE_BLIND.json"
  exit 1
fi
```

A blind oracle does not crash — it silently ranks by LRU and writes a result file that
looks entirely normal. That failure mode produced three of this project's nulls. The file
is **quarantined rather than deleted**: the numbers are wrong, but the run is evidence
about *why*, and a sweep that silently skips a missing file is easier to misread than one
that trips over a named corpse.

### 5. Graceful shutdown

**Must be SIGTERM, never SIGKILL.** vLLM allocates an 8.6 GB `SharedOffloadRegion` in
`/dev/shm` per run and only unlinks it on clean shutdown. Repeated `kill -9` leaked 17 of
these and filled `/dev/shm` to 95 GB/95 GB, after which every new engine died at startup
with `OSError: [Errno 14] Bad address` in `mmap.madvise` — on a shared machine, consuming
half of total RAM as tmpfs.

The teardown gives 30 × 2 s of grace, then escalates, then reaps any leaked mmap file only
once no compute process remains.

## 7.4 Environment variable reference

### Engine / server shape

| variable | meaning |
|---|---|
| `RLKV_MODEL` | model id or local path (default `Qwen/Qwen2.5-7B-Instruct`) |
| `TENSOR_PARALLEL` | `2` uses both 3090s. **Opt-in** — TP=2 roughly halves prefill time, which halves the value of a cache hit and therefore the eviction headroom we are measuring |
| `MAX_NUM_SEQS` | caps admission to Running. **Unset, `Scheduler.waiting` stays empty and every queue-aware policy is inert.** Our runs use 4 |
| `KV_CACHE_BYTES` | caps the GPU KV cache — the lever on policy headroom. The GPU prefix cache absorbs the hot set before our tiers see it |
| `DRAM_BYTES` | primary tier size (`cpu_bytes_to_use`) |
| `SSD_BYTES` | set → our bounded `rlkv_fs` tier; unset → vLLM's unbounded `fs` tier |
| `RLKV_SCHED_POLICY` | `priority` enables per-request priority, required for priority −1 warms |
| `NO_TIERING=1` | drops `--kv-transfer-config` entirely: GPU prefix cache only, none of our hooks load |
| `RLKV_VLLM_EXTRA` | verbatim extra `vllm serve` flags |
| `RLKV_ROPE` | `--hf-overrides` JSON (Llama-2's native 4k context needs linear ×2 for our 6.8k prompts) |
| `RUN_TAG` | suffixes the engine log name, so a sweep's arms do not overwrite each other's `RLKV-STATS` |

### Policy

| variable | meaning |
|---|---|
| `RLKV_POLICY` | `standard_lru` \| `pcr_lookahead_lru` \| `bayesian_reuse` \| `belady_oracle` \| `chunk_belady_oracle` \| `learned_eviction` \| `none` |
| `RLKV_EVICT_WINDOW` | how many coldest candidates a policy may rank (default 256, both tiers) |
| `RLKV_PREFETCH_PER_STEP` | promotions issued per scheduler step (default 32) |
| `RLKV_TIER_READ_BYPASS=1` | all tier lookups report MISS → recompute instead of fetch |
| `RLKV_TRACE_OUT` / `RLKV_TRACE_IN` | record / replay the Belady future trace. **Mutually exclusive** |
| `RLKV_DECISION_LOG` | JSONL of what the SSD evictor saw and chose |

### Guards

| variable | meaning |
|---|---|
| `RLKV_TRANSFER_STUCK_S` | guard #4/#4b threshold (default 60 s) |

### Client

| variable | meaning |
|---|---|
| `CONCURRENCY` | closed-loop worker count (0 = open-loop Poisson) |
| `RATE`, `BURST` | open-loop arrival rate and burst size |
| `RLKV_LIMIT` | cap request count, for smoke runs |
| `RLKV_SCHED_FILE` | aperiodic index-locked schedule JSON |
| `RLKV_PHASES` / `RLKV_IPHASES` + `RLKV_PAUSE_S` | older wall-clock / index-locked phase specs |
| `RLKV_CHECKPOINT_EVERY` | atomic checkpoint interval (200) |

### Warming

| variable | meaning |
|---|---|
| `RLKV_WARM_POLICY` | `none` \| `blanket` \| `trough` \| `qthresh:N` \| `rate:X` \| `clair:<sched>:<late_s>` \| `clairv2:…` \| `learned:<weights>` |
| `RLKV_WARM_INDICES` | JSON list of request indices to warm |
| `RLKV_WARM_ONLINE=1` | online frequency/recency selector; **exclusive** with `RLKV_WARM_INDICES` |
| `RLKV_WARM_ONLINE_COOLDOWN_S` / `_GAP_S` | per-key cooldown (300 s) and global inter-warm gap (10 s) |
| `RLKV_WARM_LEAD` | how many indices ahead of the cursor to warm (12) |
| `RLKV_WARM_PRIORITY` | request priority for warms (−1) |
| `RLKV_WARM_SIDECAR` | JSON of every warm fired |
| `RLKV_WARM_OBSLOG` | JSONL of every policy evaluation, holds included |

### Set by `serve_env.sh`, do not skip

| variable | why |
|---|---|
| `PYTHONHASHSEED=0` | **stable block hashes across processes.** Without it the Belady oracle silently becomes LRU |
| `CUDA_VISIBLE_DEVICES` | `0` for TP=1, `0,1` for TP=2 |
| `CUDA_HOME`, `PATH` | no system CUDA toolkit exists here; nvcc and ninja live in the venv |
| `VLLM_USE_FLASHINFER_SAMPLER=0` | flashinfer/nvcc header mismatch |

## 7.5 Multi-arm runs

`scripts/` holds the chained runners. `scripts/v3_core.sh` is the current template and
shows the full discipline:

- **`settle()` between arms** — wait for every `vllm serve` to exit, wait for both GPUs to
  drop below 200 MB, then sleep 90 s more.
- **preflight before each arm**.
- **a per-arm watchdog** — three consecutive 5-minute windows with no new `200 OK` in the
  serve log kills the client.
- **salvage on death** — reconstruct a summary from the `.partial.json`.
- **a verdict block at the end** — paired per-index deltas with standard errors and
  t-statistics, plus wall-clock duration per arm.

The paired analysis is always by **request index**:

```python
common = sorted(set(baseline) & set(arm))
deltas = [baseline[i] - arm[i] for i in common]
t = mean(deltas) / (stdev(deltas) / sqrt(len(deltas)))
```

## 7.6 Before you quote a number

Run the pairing gate:

```bash
PYTHONPATH=. .venv/bin/python tools/check_pairing.py A.json B.json [--max-div-min 30]
# exit 0 = PASS/WARN, exit 2 = FAIL
```

It checks four things:

1. **index/prefix alignment** — pairing is by index, so the keys must match;
2. **error rates per arm** — errors are both excluded rows *and* stall events;
3. **stall census** — inter-issue gaps over 60 s, and total stall time;
4. **traversal divergence** — wall-time gap at matched quantile indices.

Check 4 is the one born from experience. Two arms that walk the same indices at different
wall-clock speeds are comparing **different engine states**, and heavy-tailed stalls drive
exactly that. Every paired analysis passes this gate before its delta is quoted.

Other rules, all learned the expensive way:

- **Never pair across engine builds, driver builds, or sub-run windows.**
- **Record provenance.** Every arm goes in `docs/notes/experiment_ledger.md` with bank
  time, engine build, and outcome. The `summary` block of each result JSON records
  `SALVAGED` markers.
- **Cross-check instruments against vLLM-native telemetry.** That audit caught a 480×
  error in our own `q_busy` counter and two stale constants.

---

**Next:** [`08-failure-modes.md`](08-failure-modes.md) — read it before you trust
anything you produced.
