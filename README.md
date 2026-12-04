# Load or Recompute? A Per-Hit Rule from Measured Tier State

> **Checking the results?** Start with [`validation/ttft_under_changing_load/README.md`](validation/ttft_under_changing_load/README.md):
> one command rebuilds the published table (105 cells) from the per-request result files in this repository, and the run
> logs and per-request decisions behind it are in the release [`ttft-under-changing-load`](https://github.com/alishsuper/load_OR_recompute_KV/releases/tag/ttft-under-changing-load).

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

The slides named below are in the group's meeting decks, which are not in this repository. Each current experiment has a folder in `experiments/` named by what it tests; its README names the task ID, the slide, the
runner and launcher, the sessions, and where the registration, reader and result are. `docs/NAMES.md` maps every descriptive
name to its task ID.

| what was tested | folder | task | shown on |
|---|---|---|---|
| TTFT of seven policies while another job loads the SSD, the CPU or both, changing every 200 requests; Llama-3.1-8B, Qwen3-8B, Mistral-7B | `experiments/ttft_under_changing_load/` (check it: `validation/ttft_under_changing_load/`) | T262, T265, T266, T269 | slide 56 of the 11-23 deck, presented 11-30 |
| the same comparison on Kimi's Mooncake traces: multi-turn chat and agents | `experiments/mooncake_traces_chat_and_agents/` | T275 (step 23) | deck of 11-30, slide 26 |
| the CPU tier's load rate measured live and fed to decision 1 | `experiments/cpu_tier_rate_live/` | T276 (step 21) | deck of 11-30, slides 25 and 30 (running) |

Seven policies run side by side in every session (two sessions per model, in opposite orders):

| arm | policy | settings |
|---|---|---|
| s | **decision 1 + decision 2** (the full system) | `config/decision1.env` + `config/decision2.env` |
| x | **decision 1** | `config/decision1.env` |
| q | decision 1 + a plain preload | x + `RLKV_PREFETCH_AT_ARRIVAL=1` (every hit, no check) |
| n | always recompute | `baselines/README.md` (LMCache's own threshold above every hit) |
| h | always load + preload (after CachedAttention) | `baselines/README.md` |
| e | offline estimate (after Mooncake's Algorithm 1) | `baselines/README.md` |
| a | always load (LMCache as shipped) | `baselines/README.md` |

Every arm's full environment, per model: `config/arms_ttft_under_changing_load.md`. The earlier experiments (the heavy writer,
the busy CPU, a second SSD, rate sweeps, mixed hit sizes) are under `outdated/` with their notes; the deck's appendix cites them.
`data/task_queue.json` is the task register (status, bars, runner of every task, under the task IDs).

## Repository layout

| path | what it holds |
|---|---|
| `lmcache_hook/` | **the rule itself**: decision 1 (`rlkv_sched_rule.py`), decision 2 (`rlkv_prefetch.py`), the copy fix for LMCache 0.5.4 into vLLM 0.27.1's fused KV layout (`rlkv_fused_copy.py`), attached at start-up by `sitecustomize.py` |
| `config/` | how decision 1 and decision 2 are set (`decision1.env`, `decision2.env`) and every arm's full environment |
| `baselines/` | the four policies we compare against (always load, always recompute, offline estimate, load + preload): settings and papers |
| `vllm/` | the serving stack: pinned versions (`requirements-*.txt`, `requirements-lock-*.txt`), the `vllm serve` command, how the hook attaches |
| `experiments/` | one folder per current experiment: its README, runner (`run_*.sh`) and launcher (`launch_*.sh`) |
| `validation/` | one folder per published result: a script that rebuilds the published numbers from the per-request data and compares them, and where the run logs are |
| `results/` | per-arm result files (`prefetch_ceiling/`, decoded in `results/README.md`) and result notes (`notes/`) |
| `data/` | workloads (`workload/`), arrival schedules (`sched/`), the public traces (`traces/`), the task register; `data/README.md` |
| `docs/` | registrations written before each run (`notes/`), meetings, the proposal, related work, `NAMES.md` |
| `tools/` | readers (`analyze_*.py`), the run infrastructure (gates, cool-down, drive probe, status, keepers), workload builders, the slide drawing library; indexed by role in `tools/README.md` |
| `scripts/` | the boot-time guards and keepers (`guards_up.sh`, `keepers_up.sh` and what they start) and T237's held launcher |
| `tests/` | the unittest suite (the hook, the gates, the runners, the readers, the validation) |
| `bench_client.py`, `rag_workload.py`, `hw_etiquette.py` | the load generator (replays a workload on an arrival schedule, records each request's TTFT), the RAG workload builder, the shared-machine pre-run check |
| `logs/`, `slides/`, `models/` | gitignored: run logs, rendered decks, model weights |
| `outdated/` | earlier work kept for its history, under its original paths (see the end) |

Every experiment follows one chain: registration `docs/notes/<what>_<date>.md` -> runner `experiments/<what>/run_*.sh` (+ launcher
`launch_*.sh`) -> arm files `results/prefetch_ceiling/lm_*.json` and logs `logs/` -> reader `tools/analyze_<what>.py` -> result
`results/notes/<what>_result_<date>.md` -> slide. A runner is a copy of an earlier runner except the lines its test names
(`tests/test_run_<what>.py` diffs the two), so a design's lineage can be followed back, into `outdated/` where it began.

The runners and launchers live in `experiments/`, and the machine's guards recognise a running experiment by its command line,
`bash experiments/<what>/run_*.sh` (and the older `bash scripts/t<N>_*.sh`): the pre-commit guard, the drive probe, the chain
watchdog, every launcher's quiet check and the status snapshot. Start a runner from the repository root by that path.

## Setup

One machine: 2 x NVIDIA RTX 3090 (24 GB), 48 cores, 188 GB RAM, Ubuntu with Python 3.12, kernel 7.0.0-42-generic with NVIDIA
driver 595.99.02 (arms banked before 11-10 ran on 7.0.0-31 / 595.84; every arm file stamps both), and a Crucial P5 NVMe SSD at
`/mnt/tier` as the cache's disk tier. The runners check the tier drive by serial (`tools/tier_ident.sh`) and refuse another drive.
After every boot: `sudo nvidia-smi -pm 1` (persistence) and `sudo nvidia-smi -lgc 1800,1800` (the GPU clock lock every run since
11-22 assumes; `tools/clock_lock_check.py` checks it under load).

```bash
git clone https://github.com/alishsuper/load_OR_recompute_KV.git && cd load_OR_recompute_KV

# two environments: tools / analysis / tests, and serving (vLLM 0.27.1 + LMCache 0.5.4)
python3 -m venv .venv          && .venv/bin/pip install -r vllm/requirements-tools.txt
python3 -m venv .venv_lmcache  && .venv_lmcache/bin/pip install -r vllm/requirements-serving.txt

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
tools/chain_gate.sh experiments/ttft_under_changing_load/run_changing_load_three_models.sh

# 2. one session of the run whose load changes on Qwen3-8B (seven arms, ~13 h); the session name must be unused
bash experiments/ttft_under_changing_load/run_changing_load_three_models.sh qwen3 dn9 forward

# 3. read it (the registered bars first), and check slide 56's table
.venv/bin/python3 tools/analyze_changing_load.py --model qwen3
python3 validation/ttft_under_changing_load/rebuild_table.py
tail -f logs/t262_dynamic_dn9qwen3_chain.log               # the session's own log while it runs (logs keep the task IDs)
```

A launcher (`experiments/<what>/launch_*.sh`) chains sessions: it waits for its trigger, the quiet point and the gate, then runs
the registered sessions and the reader. `logs/T<N>_HOLD` holds it; nothing starts without `logs/T<N>_GO` (`docs/NAMES.md` gives
each launcher's task ID).

## Serve with the rule by hand

The runners assemble each arm's environment from named pieces; the full system (arm s) of
`experiments/ttft_under_changing_load/run_changing_load_three_models.sh` is the reference. On Llama-3.1-8B it amounts to:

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
(`tools/analyze_*.py --json`) and render with `tools/render_deck.sh <deck folder> <slide name>` (svg to png + pptx). The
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

The 12-03 revision (the user: only what is needed in the main tree, everything named by what was tested): the current
experiments' runners and launchers moved to `experiments/<what>/`, the current readers, tests and notes got descriptive names
(`docs/NAMES.md`), and the finished tasks' files still in the main tree moved here (62 scripts and tools in the first pass,
then T239, T241, T242 and the T215-T274 readers, tests and notes nothing current reaches). T237's held launcher, its runner,
reader and registration keep their numbered names and paths because the launcher watchdog starts them by path.
