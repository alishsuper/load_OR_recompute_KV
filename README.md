# Load or Recompute? A Per-Hit Rule from Measured Tier State

When a request's prompt prefix is already in the KV cache, the server can **load** the cached KV (from GPU, CPU memory or an
SSD tier) or **recompute** it on the GPU. Which is faster changes with the state of the machine: how busy the SSD is (our own
loads, or another job writing to it), how loaded the GPU is, how many bytes the model's KV takes per token. Serving systems today
decide this once, by a fixed policy. This repository implements and measures a **rule that decides per hit, from the state
measured at that moment**, on vLLM 0.27.1 with LMCache 0.5.4:

* **Decision 1, at admission** (`lmcache_hook/rlkv_sched_rule.py`): price each cut (load nothing / the CPU part / everything
  cached) as load time + recompute time from the measured rates and waits, and load exactly the cheapest cut.
* **Decision 2, at arrival** (`lmcache_hook/rlkv_prefetch.py`): while the request waits in the queue, start reading its SSD
  chunks into CPU memory -- only if the read is predicted to finish before admission, and only while recent reads did.

The numbering follows the 11-02 talk (decision 1 = load or recompute, decision 2 = the preload); the 11-02 deck's own slides 5 and 6
(`tools/fig_1019.py`) still carry the earlier, reversed numbering. The 11-09 folder (`tools/fig_1109.py`) uses the talk's.

Every comparison keeps **three baselines** in the same session (the user, 11-03): LMCache **always-recompute** (loading off,
`LMCACHE_MIN_RETRIEVE_TOKENS=8192`), LMCache **always-load** (as shipped), and an **offline-estimate rule after Mooncake's
Algorithm 1** (`RLKV_SCHED_OFFLINE=1`: the same cuts priced from constants fitted before the run, nothing read at the hit). The
plan and each task's status are on slide 30 of the 11-09 folder, which reads `data/task_queue.json` at every render.

## Repository layout

| path | what it holds |
|---|---|
| `lmcache_hook/` | **the rule itself**: Python modules loaded into vLLM/LMCache through `sitecustomize.py` when the folder is on `PYTHONPATH` (off unless the `RLKV_*` variables below are set) |
| `bench_client.py` | the load generator: replays a workload against the server on an arrival schedule, records time to first token per request |
| `hw_etiquette.py` | the pre-run check of a shared machine (GPU memory, other users' jobs) |
| `rag_workload.py` | builds the retrieval workloads (`hiloc4800*`) from a Wikipedia corpus |
| `scripts/` | one runner per experiment (`t<N>_<name>.sh`) and its launcher (`gated_t<N>_launch.sh`); the always-on keepers and watchdogs |
| `tools/` | per-experiment analysis (`t<N>_analysis.py`), the run infrastructure (gates, cool-down, drive probe, status), workload builders, the deck (`fig_1019.py`, `render_deck.sh`, `svg2pptx.py`) |
| `tests/` | the unittest suite (`test_t<N>_*.py` per experiment; the hook, the gates, the deck) |
| `docs/notes/` | experiment **registrations** -- design, bars and expectation, written before the run (`t<N>_<name>_<date>.md`) |
| `results/notes/` | experiment **results** (`t<N>_result_<date>.md`) |
| `results/prefetch_ceiling/` | per-arm summaries (`lm_<session><model><arm>_<load>.json`, e.g. `lm_n7tw_s8b4.json`: session n7, Llama-3 (t), the gated choice (w), the busy load at batch 4) |
| `data/` | arrival schedules (`data/sched/`), workload manifests (`data/workload/<name>/manifest.json`), the task queue (`data/task_queue.json`) |
| `logs/`, `slides/`, `models/` | gitignored: run logs, rendered decks, model weights |
| `docs/meetings/`, `docs/proposal/`, `docs/analysis/` | advisor meetings, the proposal, related-work notes |
| `config/requirements-*.txt` | the exact Python environments (tools / serving) |
| `outdated/` | earlier work, kept for history (see the end of this file) |

Every experiment `T<N>` follows the same chain: registration `docs/notes/t<N>_*.md` -> runner `scripts/t<N>_*.sh` (+ launcher
`scripts/gated_t<N>_launch.sh`) -> arm files `results/prefetch_ceiling/lm_*.json` and logs `logs/` -> reader `tools/t<N>_analysis.py`
-> result `results/notes/t<N>_result_*.md` -> slide. A runner is a copy of an earlier runner except the lines its test names
(`tests/test_t<N>_*.py` diffs it), so a design's lineage can be followed back.

## Setup

The runs here used one machine: 2 x NVIDIA RTX 3090 (24 GB), 48 cores, 188 GB RAM, Ubuntu with Python 3.12, and an NVMe SSD
mounted at `/mnt/tier` as the cache's disk tier. The runners check the tier drive's identity (`tools/tier_ident.sh`, by serial)
and refuse another drive; edit the identity check there if your tier drive differs.
Every arm banked up to 11-10 ran on kernel 7.0.0-31-generic with NVIDIA driver 595.84; from the 11-10 reboot on, the box runs
kernel 7.0.0-42-generic with driver 595.99.02 (an unattended upgrade had installed the kernel without its NVIDIA module). Each
arm file stamps both (`summary.provenance.kernel`, `.nvidia_driver`), and `tools/post_reboot_check.sh` refuses a box with no
NVIDIA module loaded.

```bash
git clone https://github.com/alishsuper/load_OR_recompute_KV.git && cd load_OR_recompute_KV

# two environments: tools/analysis/tests, and serving (vLLM 0.27.1 + LMCache 0.5.4)
python3 -m venv .venv          && .venv/bin/pip install -r config/requirements-tools.txt
python3 -m venv .venv_lmcache  && .venv_lmcache/bin/pip install -r config/requirements-serving.txt

# models (gitignored): Llama-2-7B and Llama-3-8B as local Hugging Face folders; Qwen2.5-7B-Instruct comes from the Hub
#   models/llama-2-7b-hf/   models/llama-3-8b-hf/

# git hooks (the pre-commit test gate), the run-log folder (gitignored)
bash tools/hooks/install.sh
mkdir -p logs

# the background guards and keepers the runners expect: a memory guard and watchdogs; drive, GPU, power-profile and trim keepers;
# the temperature and host samplers. Idempotent (each starts only if it is not running); safe from an @reboot cron entry
bash scripts/guards_up.sh && bash scripts/keepers_up.sh
```

Workloads are generated, not stored (`requests.jsonl` is gitignored; the manifests are tracked):

```bash
# the retrieval workload (200 Wikipedia documents, two per request, 4,800 requests), once per tokenizer
.venv/bin/python3 rag_workload.py --name hiloc4800  --corpus-size 200 --n-requests 4800 --target-repetition-ratio 0.4 \
    --target-input-tokens 6800 --tokenizer Qwen/Qwen2.5-7B-Instruct          # Qwen2.5
.venv/bin/python3 rag_workload.py --name hiloc4800L --corpus-size 200 --n-requests 4800 --target-repetition-ratio 0.4 \
    --target-input-tokens 6800 --tokenizer models/llama-2-7b-hf               # Llama-2
# Llama-3: the same request sequence as hiloc4800L, each document cut in Llama-3's tokens
.venv/bin/python3 tools/ctx_workloads.py hiloc4800T3L 6800 --tokenizer models/llama-3-8b-hf
.venv/bin/python3 tools/ctx_workloads.py --verify hiloc4800T3L             # same sequence as hiloc4800L, token stats
# the Mooncake conversation trace's structure with our text (needs the trace file, kvcache-ai/Mooncake FAST25-release)
.venv/bin/python3 tools/trace_workload.py mcconv1500t --trace conversation_trace.jsonl --start 1000 --n 1500 \
    --max-tokens 8000 --tokenizer models/llama-3-8b-hf
```

Each manifest records the parameters it was built with (the corpus, the seed, the measured lengths and reuse); compare a
rebuilt workload's manifest with the tracked one before using it.

## Check that everything works

```bash
.venv/bin/python3 -m unittest discover -s tests          # the full suite, about 25 minutes, no GPU needed
bash tools/status_snapshot.sh                            # what runs, what banked, the drive's health
```

## Run an experiment

Run everything from the repository root. Every runner does its own checks (the drive, free space, an idle GPU, a 5-minute quiet
period, a cool-down) and verifies each arm while it runs (`tools/effect_gate.py`: the treatment's counters must move, or the arm
is stopped).

```bash
# 1. the launch gate: the full test suite, a drive probe if due, an idle GPU
tools/chain_gate.sh scripts/t208_gain_timing.sh

# 2. one session: the rule alone beside the gated timing choice on Llama-3, at up to 8 and 16 requests offered
bash scripts/t208_gain_timing.sh llama3 x1 forward       # session suffix x1 (unused names only); reverse runs the cells backwards
#    a smoke test runs one cell only:
RLKV_T167_CELLS="tz_s8b4" bash scripts/t208_gain_timing.sh llama3 x2 forward

# 3. read it (the registered bars are printed first)
.venv/bin/python3 tools/t208_analysis.py lm_x1
tail -f logs/t208_gain_timing_x1t_chain.log               # the session's own log while it runs
```

A launcher (`scripts/gated_t<N>_launch.sh`) chains sessions: it waits for the previous task's FINISHED marker, the quiet point
and the gate, then runs the registered sessions and the reader. `logs/T<N>_HOLD` pauses it.

## Serve with the rule by hand

```bash
# the server: LMCache with a CPU tier (16 GB) and the SSD tier, the rule on (decision 1 with its probe), the copy fix on
env PYTHONHASHSEED=0 PYTHONPATH=$PWD/lmcache_hook VLLM_USE_FLASHINFER_SAMPLER=0 \
    LMCACHE_LOCAL_CPU=True LMCACHE_MAX_LOCAL_CPU_SIZE=16 \
    LMCACHE_LOCAL_DISK=file:///mnt/tier/lmcache_disk/ LMCACHE_MAX_LOCAL_DISK_SIZE=200 \
    RLKV_SCHED_KEY=demo RLKV_TERM_TIMERS=1 RLKV_FUSED_COPY_FIX=1 \
    RLKV_LMCACHE_GATE_BYTES=268435456 RLKV_LMCACHE_GATE_MODE=measure RLKV_LMCACHE_PREFILL_US_PER_TOKEN=300 RLKV_LMCACHE_WAIT_FINISHED=1 \
    RLKV_SCHED_RULE=1 RLKV_SCHED_TIE_FRAC=0.10 RLKV_SCHED_STALE_S=60 RLKV_SCHED_PROBE_S=15 \
  .venv_lmcache/bin/vllm serve $PWD/models/llama-3-8b-hf --port 8056 --max-model-len 8192 --gpu-memory-utilization 0.90 \
    --max-num-seqs 4 --kv-cache-memory-bytes 4294967296 --tensor-parallel-size 2 --scheduling-policy priority \
    --kv-transfer-config '{"kv_connector":"LMCacheConnectorV1","kv_role":"kv_both"}'

# the client: 1,000 requests on the busy arrival schedule; time to first token per request in the feed and the summary json
env RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json RLKV_TTFT_FEED=$PWD/logs/ttft_feed_demo.jsonl RLKV_SCHED_KEY=demo \
    RLKV_SSD_DIR=/mnt/tier/lmcache_disk RLKV_CHECKPOINT_EVERY=200 \
    MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 CONCURRENCY=64 \
  .venv/bin/python3 bench_client.py --requests data/workload/hiloc4800T3L/requests.jsonl --base http://localhost:8056 \
    --model $PWD/models/llama-3-8b-hf --rate 0.10 --burst 1 --concurrency 64 --label lmcache --limit 1000 \
    --out results/prefetch_ceiling/demo.json
```

The rule's decisions are in the server log, one `RLKV-DEC` line per hit (the cut, the measured rates and waits, the prices).
Common switches (unset = off; the runners set exactly the ones their registration names):

| variable | what it turns on |
|---|---|
| `RLKV_SCHED_RULE=1` | decision 1: load or recompute each hit at admission, from the measured state |
| `RLKV_SCHED_PROBE_S=15` | a one-chunk SSD read when the drive's rate is older than 15 s, so the rate stays measured |
| `RLKV_SCHED_CPU_BEYOND_GPU=1`, `RLKV_SCHED_READ_AFFINE=1` | price the CPU part past the GPU's prefix; price a read as a fixed cost plus bytes |
| `RLKV_PREFETCH_AT_ARRIVAL=1` (+ `RLKV_PREFETCH_PIN_FRAC`, `_TTL_S`, `_MIN_AHEAD`) | the plain preload at arrival (every hit, no check) |
| `RLKV_PREFETCH_LEVERS=1 RLKV_PREFETCH_RATE=full RLKV_PREFETCH_WHOLE=1 RLKV_PREFETCH_OUTCOME=0.8 ...` | decision 2: the gated preload (see `scripts/t208_gain_timing.sh` for the full set) |
| `RLKV_TERM_TIMERS=1` | accounting only: times every term (lookup, CPU and SSD reads, recompute) in any arm, controls included |
| `RLKV_FUSED_COPY_FIX=1` | the fix for LMCache 0.5.4's copy into vLLM 0.27.1's fused KV layout (without it loaded hits return wrong KV) |
| `LMCACHE_MIN_RETRIEVE_TOKENS=8192` | LMCache's own threshold above every hit: the never-load (always-recompute) baseline |
| `RLKV_SCHED_OFFLINE=1` (+ `_P_US`, `_RS_MBPS`, `_WS_MS`, `_T0_MS`, `_RC_MBPS`) | the offline-estimate baseline after Mooncake: decision 1's cuts priced from constants, the measured terms logged beside each decision but never used |
| `RLKV_PREFETCH_CPU_ROOM=1` (+ `_HOLD_S`, default 30) | with decision 2: no preload within HOLD_S seconds of the CPU tier's store path waiting for room (T212; T221 runs it on Llama-3 as P') |
| `RLKV_PREFETCH_DRIVE_MS=500` | with decision 2: no preload while decision 1's measured drive wait W_S exceeds the limit; a queued preload not yet started is dropped at dequeue (T224, E; H's arm d) |
| `RLKV_PREFETCH_DRIVE_RECENT_N=3` (+ `RLKV_PREFETCH_ABANDON=1`, `RLKV_PREFETCH_INFLIGHT_MB=512`) | the drive gate v2 (E2, T233; arm f): the gate judges the max of the last N finished-load waits instead of the slow average, a promotion in flight stops at its next batch once the gate closes, and no new preload starts while more than INFLIGHT_MB are in flight |
| `RLKV_SCHED_FAST_SPLIT=1` (+ `_FAST_KEEP` 32, `_FAST_LIST_S` 5) | the CPU fix (A), T260: the workers publish their last 32 lookups, the scheduler keeps the rank-file listing; same decisions, a fraction of the hook's own cost (T256: 21-25 ms a decision on a busy CPU) |
| `RLKV_SCHED_DEVQ=1 RLKV_SCHED_DEVQ_DEV=nvme1n1` (+ `_LAT_MS` 5, `_RS_MBPS` 2198, `_WS_MS` 50, `_N` 3) | the CPU fix (B), T260: while the drive's own read latency stays below 5 ms a read, decision 1 prices the SSD part no worse than the quiet drive -- a busy CPU is not priced as a busy SSD |
| `RLKV_PREFETCH_RR_DEVQ=1` (with the rate rule and `RLKV_SCHED_DEVQ`) | T261: decision 2's pay test with the scheduler's drive flag quiet prices a preload at the quiet drive's rate; fit and headroom keep the measured rate; the busy SSD unchanged |

## Build the slides

```bash
# the 11-16 meeting (moved from 11-09 on 11-06): the slides as presented on 11-02 with their companions (14_1, 16_1, 16_2, 17_1, 20_1), decision_1_G, decision_2_P, the plan (30), the papers Prof. Du shared (40-44), SLO attainment and tail beside the tables (16_3, decision_2_P_1)
bash slides/11162026/render.sh                            # the breakdowns from the banked arms, svg/, png/, pptx/, deck.pptx

# the 11-02 deck
.venv/bin/python3 tools/fig_1019.py slides/11022026      # svg/ for every slide; slides/ is gitignored
bash tools/render_deck.sh slides/11022026                 # png/, editable pptx/ and deck.pptx (needs ImageMagick)
```

Every number on a slide is checked against the result notes or the arms it cites (`tests/test_fig_1019.py`, `tests/test_fig_1109.py`).

## The tier drive

The SSD tier is a consumer drive spent on purpose. `tools/drive_case.py` generates a one-page case from the logs -- the drive's own
counters (archived every 6 h in `logs/nvme_smart/`), the 400 GB working-footprint read test since installation, and the stop rule
agreed in advance -- for the decision to replace it. The latest page: `docs/notes/drive_case_2026-11-03.md`.
`tools/writer_slowdown.py` measures what a preload gets from this drive, quiet and while the co-tenant writes (the hook's own counters
split at the co-tenant's phases; slide decision_2_P.4): about 30x slower while it writes, on every model. The kernel's read-time counter
(`rd_ticks` in /proc/diskstats) is not monotonic on this drive and is not used.

## `outdated/`

Work that the current rule no longer uses, kept with its history and its original paths under `outdated/`: the reinforcement-
learning policies and simulators (`rl_env.py`, `rl_agent.py`, `learned_policy.py`, ...), our own vLLM tier before LMCache
(`bounded_fs_tier.py`, `pcie_hook/`), the experiments before T108 (their runners, readers, tests and notes) and their result
files, older decks and guides. No current runner uses it: the code outside `outdated/` does not import from it, except two
optional paths kept for the old arms (`bench_client.py`'s warm-policy option and `tools/treatment_preflight.py` without
`--lmcache`), which need `outdated/` on `PYTHONPATH`. Its tests are not part of the suite.

Since 11-10 this is a habit: when a task is done and nothing current reaches its runner, launcher, reader or tests -- no live task,
deck builder, keeper, hook, ops job or the launcher watchdog's list -- they move here with `git mv` at a quiet point, with the full
suite run and this README and `tools/README.md` (the index of the active tools, kept complete by `tests/test_tools_index.py`)
updated in the same commit. The 11-10 clean-up moved the finished tasks of the T99-T218 era: 61 tools, 137 scripts and 94 tests.
