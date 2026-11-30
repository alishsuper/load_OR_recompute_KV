# Load or Recompute? A Per-Hit Rule from Measured Tier State

When a request's prompt prefix is already in the KV cache, the server can **load** the cached KV (from CPU memory or an SSD tier)
or **recompute** it on the GPU. Which is faster changes with the state of the machine: how busy the SSD is (another job writing
to it), how busy the CPU is, how many bytes the model's KV takes per token. Serving systems decide this once, by a fixed policy.
This repository implements and measures a **rule that decides per hit, from the state measured at that moment**, on vLLM 0.27.1
with LMCache 0.5.4, two RTX 3090 GPUs (tensor parallel 2) and an NVMe SSD tier, on three models: Llama-3.1-8B, Qwen3-8B and
Mistral-7B.

## The two decisions

Both live in `lmcache_hook/`, loaded into vLLM / LMCache through `sitecustomize.py` when the folder is on `PYTHONPATH`; every
behaviour is off unless its `RLKV_*` variable is set.

* **Decision 1, at admission** (`rlkv_sched_rule.py`): for a hit of n cached tokens, recompute costs `T_rec = n x p` (p: the GPU's
  measured time per token) and loading costs `T_load = W_S + n x b / R` (b: KV bytes per token per GPU; R and W_S: the SSD's read
  rate and wait). The rule loads exactly the cheapest cut (nothing / the CPU part / everything cached); ties within 10 % go to
  loading less. With a short wait this is one threshold, **load iff R > R\* = b / p**. R comes from the drive's own read latency
  (`/proc/diskstats`, every second): while it reads quiet, the quiet drive's rate measured once per model; while it reads busy,
  the rate of the rule's own recent loads, and no test reads are sent into the busy drive.
* **Decision 2, while the request waits** (`rlkv_prefetch.py`): start copying the hit's SSD chunks into CPU memory if the copy
  **pays** (its drive time is under 0.9 x the recompute time it saves) and **fits** (the drive's wait plus the preloads queued
  ahead plus this copy finish within 80 % of the predicted queue wait), without pushing an earlier preload past its deadline. At
  admission the hit then loads from CPU memory (~16 ms for a 3,328-token hit).

**The current implementation** is decision 1 with the cheaper side channel (T260), quiet-drive pricing (T260) and no test reads on
a busy drive (T267), plus decision 2's rate variant (T239/T240) with the quiet-drive pay test (T261). The switches are in the
table at the end; the runners set exactly the ones their registration names.

## The experiments behind the current results

| result | registration (`docs/notes/`) | runner (`scripts/`) | reader (`tools/`) | result note (`results/notes/`) |
|---|---|---|---|---|
| one run whose load changes, Llama-3.1-8B: 2,000 requests, ten phases of quiet / SSD busy / CPU busy / both; the decision-1 arms with the fix (T269) beside T266's other arms | `t269_dynamic_with_fix_2026-11-18.md`, `t266_dynamic_whole_phase_2026-11-17.md` | `t269_dynamic_with_fix_llama31.sh` | `t269_analysis.py` | `t269_result_2026-11-19.md`, `t266_result_2026-11-18.md` |
| the same run on Qwen3-8B (T262) and Mistral-7B (T265) | `t262_dynamic_per_model_2026-11-17.md` | `t262_dynamic_three_models.sh` | `t262_analysis.py` | `t262_qwen3_result_2026-11-21.md`, `t265_mistral_result_2026-11-22.md` |
| the fix: no test reads on a busy drive | `t267_no_probe_busy_2026-11-18.md` | `t267_no_probe_llama31.sh` | `t267_analysis.py` | `t267_result_2026-11-19.md` |
| requests at a fixed rate (open loop), Llama-3.1-8B | `t270_rate_sweep_current_2026-11-19.md` | `t270_rate_sweep_current_llama31.sh` | `t270_analysis.py` | `t270_result_2026-11-22.md` |
| the same on Qwen3-8B (a first look, one session a rate) | `t271_rate_sweep_qwen3_2026-11-22.md` | `t271_rate_sweep_qwen3.sh` | `t271_analysis.py` | `t271_result_2026-11-23.md` |
| a load sweep on a second SSD (the Kingston, the system disk), Llama-3.1-8B: no other writer against four writers | `t272_kingston_sweep_2026-11-25.md` | `t272_kingston_sweep_llama31.sh` | `t272_analysis.py` | `t272_result_2026-11-26.md` |
| the busy-onset fix (slide 59): the full system with and without it, beside always recompute, on T262's run -- Qwen3-8B only (not better, so the chain stopped before Llama-3.1-8B and Mistral-7B; `chain_t273.sh`) | `t273_abandon_qwen3_2026-11-26.md` | `t273_abandon_qwen3.sh` | `t273_analysis.py` | `t273_result_2026-11-28.md` |
| each rank's chunks (slide 62): the full system with decision 1 counting a chunk as in CPU memory only if every GPU holds it there and not counting the chunks the GPU prefix holds, beside the full system as shipped and always recompute, on T273's run -- Qwen3-8B (not better: G1 LEVEL, G2 HOLDS; Llama-3.1-8B and Mistral-7B only after the 11-30 meeting, on the user's word) | `t274_every_rank_qwen3_2026-11-28.md` | `t274_every_rank_qwen3.sh` | `t274_analysis.py` | `t274_result_2026-11-29.md` |
| step 23 (11-30): Kimi's Mooncake traces -- multi-turn chat (conversation) and tool-agent -- in the spread order inside a 32k window (16k if the pilot refuses 32k), slide 56's load; four arms s e a n, two sessions a trace (tc1 / tc2, tt1 / tt2), launcher `gated_t275_launch.sh` (logs/T275_GO) | `t275_traces_2026-11-30.md` | `t275_traces_llama31.sh` | `t275_analysis.py` | (queued) |

Seven policies run side by side in every session (two sessions per model, in opposite orders):

| arm | policy | how it is set |
|---|---|---|
| s | **decision 1 + decision 2** (the full system) | the current implementation |
| x | **decision 1** | the current implementation without decision 2 |
| q | decision 1 + a plain preload | x + `RLKV_PREFETCH_AT_ARRIVAL=1` (every hit, no check) |
| n | always recompute | `LMCACHE_MIN_RETRIEVE_TOKENS=8192` (LMCache's own threshold above every hit) |
| h | always load + preload (after CachedAttention) | every hit loaded (`RLKV_SCHED_COIN=1.0`) + the plain preload |
| e | offline estimate (after Mooncake's Algorithm 1) | `RLKV_SCHED_OFFLINE=1`: decision 1's cuts priced from constants fitted before the run |
| a | always load (LMCache as shipped) | no switch |

The earlier experiments (T239-T261: the heavy writer, the busy CPU, a second SSD, mixed hit sizes) are kept with their notes;
the deck's appendix cites them. `data/task_queue.json` is the task register (status, bars, runner of every task).

## Repository layout

| path | what it holds |
|---|---|
| `lmcache_hook/` | **the rule itself** (decision 1, decision 2, the copy fix for LMCache 0.5.4 into vLLM 0.27.1's fused KV layout) |
| `bench_client.py` | the load generator: replays a workload on an arrival schedule (closed or open loop), records the time to first token per request |
| `hw_etiquette.py` | the pre-run check of a shared machine (GPU memory, other users' jobs) |
| `rag_workload.py` | builds the retrieval workloads (`hiloc4800*`) from a Wikipedia corpus |
| `scripts/` | one runner per experiment (`t<N>_<name>.sh`) and its launcher (`gated_t<N>_launch.sh`); the boot-time guards and keepers (`guards_up.sh`, `keepers_up.sh`) |
| `tools/` | per-experiment readers (`t<N>_analysis.py`), the run infrastructure (gates, cool-down, drive probe, status), workload builders, the drawing library for the slides; indexed by role in `tools/README.md` |
| `tests/` | the unittest suite (`test_t<N>_*.py` per experiment; the hook, the gates, the readers, the slides) |
| `docs/notes/` | experiment **registrations**: design, bars and expectations, written before the run (`t<N>_<name>_<date>.md`) |
| `results/notes/` | experiment **results** (`t<N>_result_<date>.md`) |
| `results/prefetch_ceiling/` | per-arm summaries, `lm_<session><model letter><arm>_<load>.json` (e.g. `lm_dx1vs_s16b4.json`: session dx1, Llama-3.1 (v), the full system (s), 16 clients at batch 4; models: v Llama-3.1, w Qwen3, m Mistral) |
| `data/` | the task register (`task_queue.json`), arrival schedules (`sched/`), workload manifests (`workload/<name>/manifest.json`) |
| `docs/meetings/`, `docs/proposal/`, `docs/analysis/` | advisor meetings, the proposal, related work |
| `config/requirements-*.txt` | the exact Python environments (tools / serving) |
| `logs/`, `slides/`, `models/` | gitignored: run logs, rendered decks, model weights |
| `outdated/` | earlier work kept for its history, under its original paths (see the end) |

Every experiment `T<N>` follows one chain: registration `docs/notes/t<N>_*.md` -> runner `scripts/t<N>_*.sh` (+ launcher
`scripts/gated_t<N>_launch.sh`) -> arm files `results/prefetch_ceiling/lm_*.json` and logs `logs/` -> reader `tools/t<N>_analysis.py`
-> result `results/notes/t<N>_result_*.md` -> slide. A runner is a copy of an earlier runner except the lines its test names
(`tests/test_t<N>_*.py` diffs the two), so a design's lineage can be followed back, into `outdated/` where it began.

## Setup

One machine: 2 x NVIDIA RTX 3090 (24 GB), 48 cores, 188 GB RAM, Ubuntu with Python 3.12, kernel 7.0.0-42-generic with NVIDIA
driver 595.99.02 (arms banked before 11-10 ran on 7.0.0-31 / 595.84; every arm file stamps both), and a Crucial P5 NVMe SSD at
`/mnt/tier` as the cache's disk tier. The runners check the tier drive by serial (`tools/tier_ident.sh`) and refuse another drive.
After every boot: `sudo nvidia-smi -pm 1` (persistence) and `sudo nvidia-smi -lgc 1800,1800` (the GPU clock lock every run since
11-22 assumes; `tools/clock_lock_check.py` checks it under load).

```bash
git clone https://github.com/alishsuper/load_OR_recompute_KV.git && cd load_OR_recompute_KV

# two environments: tools / analysis / tests, and serving (vLLM 0.27.1 + LMCache 0.5.4)
python3 -m venv .venv          && .venv/bin/pip install -r config/requirements-tools.txt
python3 -m venv .venv_lmcache  && .venv_lmcache/bin/pip install -r config/requirements-serving.txt

# models come from the Hugging Face Hub: unsloth/Llama-3.1-8B-Instruct, Qwen/Qwen3-8B, mistralai/Mistral-7B-Instruct-v0.3;
# the Llama tokenizers used to cut the workloads are local folders (gitignored): models/llama-2-7b-hf/, models/llama-3-8b-hf/

bash tools/hooks/install.sh        # the pre-commit test gate
mkdir -p logs                      # run logs (gitignored)
bash scripts/guards_up.sh && bash scripts/keepers_up.sh   # memory guard, watchdogs, drive / GPU / profile / trim keepers, samplers
```

Workloads are generated, not stored (`requests.jsonl` is gitignored; the manifests are tracked). The three current ones share one
request sequence (200 Wikipedia documents, two per request, 4,800 requests, ~6,800 tokens a prompt), cut in each model's tokens:

```bash
.venv/bin/python3 rag_workload.py --name hiloc4800  --corpus-size 200 --n-requests 4800 --target-repetition-ratio 0.4 \
    --target-input-tokens 6800 --tokenizer Qwen/Qwen2.5-7B-Instruct          # Qwen3-8B (the same tokenizer family)
.venv/bin/python3 rag_workload.py --name hiloc4800L --corpus-size 200 --n-requests 4800 --target-repetition-ratio 0.4 \
    --target-input-tokens 6800 --tokenizer models/llama-2-7b-hf               # the sequence the next two are cut from
.venv/bin/python3 tools/ctx_workloads.py hiloc4800T3L 6800 --tokenizer models/llama-3-8b-hf               # Llama-3.1-8B
.venv/bin/python3 tools/ctx_workloads.py hiloc4800MiL 6800 --tokenizer mistralai/Mistral-7B-Instruct-v0.3  # Mistral-7B
.venv/bin/python3 tools/ctx_workloads.py --verify hiloc4800T3L                # same sequence, token stats
```

Each manifest records how it was built (the corpus, the seed, the measured lengths and reuse); compare a rebuilt workload's
manifest with the tracked one before using it.

## Check that everything works

```bash
.venv/bin/python3 -m unittest discover -s tests          # the full suite, about 25 minutes, no GPU needed
bash tools/status_snapshot.sh                            # what runs, what banked, the drive's health
```

## Run an experiment

Run everything from the repository root. Every runner does its own checks (the drive, free space, an idle GPU, a quiet period,
a cool-down) and verifies each arm while it runs (`tools/effect_gate.py`: the treatment's counters must move, or the arm stops).

```bash
# 1. the launch gate: the full suite, a drive probe if due, an idle GPU, the clock lock
tools/chain_gate.sh scripts/t262_dynamic_three_models.sh

# 2. one session of the run whose load changes on Qwen3-8B (seven arms, ~13 h); the suffix must be unused
bash scripts/t262_dynamic_three_models.sh qwen3 dn9 forward
#    one session of the rate sweep on Qwen3-8B at 0.32 requests/s (five arms, ~5 h)
bash scripts/t271_rate_sweep_qwen3.sh qwen3 qr7 forward 0.32

# 3. read it (the registered bars first)
.venv/bin/python3 tools/t262_analysis.py --model qwen3
.venv/bin/python3 tools/t271_analysis.py
tail -f logs/t262_dynamic_dn9qwen3_chain.log               # the session's own log while it runs
```

A launcher (`scripts/gated_t<N>_launch.sh`) chains sessions: it waits for its trigger, the quiet point and the gate, then runs the
registered sessions and the reader. `logs/T<N>_HOLD` holds it; nothing starts without `logs/T<N>_GO`.

## Serve with the rule by hand

The runners assemble each arm's environment from named pieces; the full system (arm s) of
`scripts/t262_dynamic_three_models.sh` is the reference. On Llama-3.1-8B it amounts to:

```bash
env PYTHONHASHSEED=0 PYTHONPATH=$PWD/lmcache_hook VLLM_USE_FLASHINFER_SAMPLER=0 \
    LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=4 \
    LMCACHE_LOCAL_DISK=file:///mnt/tier/lmcache_disk/ LMCACHE_MAX_LOCAL_DISK_SIZE=200 \
    RLKV_SCHED_KEY=demo RLKV_TERM_TIMERS=1 RLKV_FUSED_COPY_FIX=1 \
    RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300 RLKV_LMCACHE_WAIT_FINISHED=1 \
    RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60 RLKV_SCHED_PROBE_S=15 \
    RLKV_SCHED_RATE_NOW=1 RLKV_SCHED_PROBE_BUDGET_MS=150 RLKV_SCHED_FAST_SPLIT=1 \
    RLKV_SCHED_DEVQ=1 RLKV_SCHED_DEVQ_DEV=nvme1n1 RLKV_SCHED_DEVQ_LAT_MS=5 RLKV_SCHED_DEVQ_RS_MBPS=2198 RLKV_SCHED_DEVQ_WS_MS=50 \
    RLKV_SCHED_DEVQ_NOPROBE=1 \
    RLKV_PREFETCH_AT_ARRIVAL=1 RLKV_PREFETCH_PIN_FRAC=0.5 RLKV_PREFETCH_TTL_S=120 RLKV_PREFETCH_MIN_AHEAD=1 RLKV_PREFETCH_LEVERS=1 \
    RLKV_PREFETCH_FIT_FRAC=0.8 RLKV_PREFETCH_PARALLEL=2 RLKV_PREFETCH_RATE_WINDOW_S=60 RLKV_PREFETCH_RATE=full \
    RLKV_PREFETCH_REAL_MIN=4 RLKV_PREFETCH_REAL_BOOT=0.5 RLKV_PREFETCH_WHOLE=1 \
    RLKV_PREFETCH_RATE_RULE=1 RLKV_PREFETCH_READ_BATCH=4 RLKV_PREFETCH_RR_DEVQ=1 \
  .venv_lmcache/bin/vllm serve unsloth/Llama-3.1-8B-Instruct --port 8056 --max-model-len 8192 --gpu-memory-utilization 0.90 \
    --max-num-seqs 4 --kv-cache-memory-bytes 4294967296 --tensor-parallel-size 2 --scheduling-policy priority \
    --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}'
```

The quiet drive's rate (`RLKV_SCHED_DEVQ_RS_MBPS`) is measured once per model and drive: 2,198 MB/s for Llama-3.1-8B, 1,376 for
Qwen3-8B, 2,182 for Mistral-7B on this Crucial. The rule's decisions are in the server log, one `RLKV-DEC` line per hit (the cut,
the measured rates and waits, the prices); decision 2's preloads are the `RLKV-PF` lines.

| variable | what it turns on |
|---|---|
| `RLKV_SCHED_RULE=1` | decision 1: load or recompute each hit at admission, from the measured state |
| `RLKV_SCHED_RATE_NOW=1` (+ `_PROBE_BUDGET_MS`) | decision 1 at the drive's current rate (the rate of the rule's recent reads) (T239) |
| `RLKV_SCHED_FAST_SPLIT=1` | the cheaper side channel between the workers and the scheduler (T260 A) |
| `RLKV_SCHED_DEVQ=1` (+ `_DEV`, `_LAT_MS` 5, `_RS_MBPS`, `_WS_MS` 50) | while the drive's own read latency stays under 5 ms a read, the SSD part is priced as the quiet drive (T260 B) |
| `RLKV_SCHED_DEVQ_NOPROBE=1` | no test read while the drive reads busy (T267) |
| `RLKV_SCHED_PROBE_S=15` | a one-chunk test read when the drive's rate is older than 15 s (while it reads quiet) |
| `RLKV_PREFETCH_AT_ARRIVAL=1` (+ `_PIN_FRAC`, `_TTL_S`, `_MIN_AHEAD`) | the preload at arrival; alone, the plain preload (every hit, no check) |
| `RLKV_PREFETCH_LEVERS=1 RLKV_PREFETCH_RATE_RULE=1 ...` | decision 2: the pay, fit and headroom tests at the drive's current rate (T239, T240) |
| `RLKV_PREFETCH_RR_DEVQ=1` | decision 2's pay test at the quiet drive's rate while the drive reads quiet (T261) |
| `RLKV_SCHED_DEVQ_ONSET=1` (with `RLKV_SCHED_DEVQ_PERIOD_S=0.2`) | **under test (T273), not part of the current implementation:** while the drive flag reads busy and no SSD rate was measured since it turned busy, the SSD part is priced out |
| `RLKV_SCHED_CPU_BEYOND_GPU=1` | **built (T194), unset in every runner since T206; tested again in T274 (with the next switch; not better on Qwen3, 11-29), not part of the current implementation:** the chunks vLLM's GPU prefix already holds are not counted as the CPU part |
| `RLKV_SCHED_CPU_EVERY_RANK=1` | **tested in T274 (with the previous switch): not better on Qwen3 (11-29), not part of the current implementation:** a chunk counts as in CPU memory only if every tensor-parallel rank holds it there (the slower rank's split) |
| `RLKV_ABANDON=1` (+ `_RSTAR_MBPS`) | **not used:** stop a load from the SSD half-way when it runs below break-even AND the drive reads busy (T273's first design; vLLM 0.27.1 cannot recover the stopped load: two smoke-test crashes) |
| `RLKV_FUSED_COPY_FIX=1` | the fix for LMCache 0.5.4's copy into vLLM 0.27.1's fused KV layout (without it loaded hits return wrong KV); in every arm |
| `RLKV_TERM_TIMERS=1` | accounting only: times every term (lookup, CPU and SSD reads, recompute), in every arm |
| `LMCACHE_MIN_RETRIEVE_TOKENS=8192` | LMCache's own threshold above every hit: the always-recompute baseline |
| `RLKV_SCHED_COIN=1.0` | every hit loaded at admission (with the plain preload: the CachedAttention-style baseline) |
| `RLKV_SCHED_OFFLINE=1` (+ `_P_US`, `_RS_MBPS`, `_WS_MS`, `_T0_MS`, `_RC_MBPS`) | the offline-estimate baseline after Mooncake: decision 1's cuts priced from constants |

Older switches (the gated timing choice, the drive gates, the CPU-room check, the outcome gate) stay in the hook, off by default;
their tasks' notes under `outdated/` describe them.

## Slides

`slides/` is gitignored. The current deck (`slides/11232026`: png + editable pptx per slide + `deck.pptx`) is drawn by slide
scripts kept outside the repository, which import this repository's drawing library (`tools/fig_1109.py`) and readers
(`tools/t<N>_analysis.py --json`) and render with `tools/render_deck.sh <deck folder> <slide name>` (svg to png + pptx). The
earlier decks' builders are here: `tools/fig_1109.py` (11-09 / 11-16), `tools/fig_1019.py` (11-02).

## The tier drive

The SSD tier is a consumer drive spent on purpose (198 % of its rated writes on 11-23, no media errors). `tools/drive_case.py`
generates a one-page case from the logs -- the drive's own counters (archived every 6 h in `logs/nvme_smart/`), the working-
footprint read test, and the stop rule agreed in advance -- for the decision to replace it; the latest page is
`docs/notes/drive_case_2026-11-03.md`. The kernel's read-time counter (`rd_ticks` in /proc/diskstats) is not monotonic on this
drive and is not used; the busy flag reads the per-read latency instead. On the Kingston (the system disk, T272) the counter is monotonic (0 decreases in 5,946 samples over 20 runs); `logs/kingston_await_<arm>.csv` records it every 5 s.

## `outdated/`

Earlier work, kept with its history under its original paths: the reinforcement-learning policies and simulators, our own vLLM tier
before LMCache, the experiments before T108, and every finished or retired task that nothing current reaches -- their runners,
launchers, readers, tests, registrations and results. No current code imports from it; a few tests read an older runner there to
check a lineage diff, and `bench_client.py`'s warm-policy option and `tools/treatment_preflight.py` without `--lmcache` need it on
`PYTHONPATH`. Its tests are not part of the suite.

The habit since 11-10: when a task is done and nothing current reaches its files -- no live task, deck, keeper, hook, ops job or
the launcher watchdog's list -- they move here with `git mv` at a quiet point, with the full suite run and this README and
`tools/README.md` (kept complete by `tests/test_tools_index.py`) updated in the same commit. The 11-10 clean-up moved the T99-T218
era's finished tasks; the 11-24 revision moved the rest of the finished or retired tasks (T92-T264 era: 25 tools, 94 scripts,
33 tests, 248 notes) and the workload manifests, schedules and data nothing current uses (41 files).
