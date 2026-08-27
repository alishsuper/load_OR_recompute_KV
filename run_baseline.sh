#!/usr/bin/env bash
# Run one baseline policy end to end: fresh server, cold tiers, full workload.
#
# Every baseline MUST start from an identical cold state or the comparison is
# meaningless -- a policy that inherits a warm SSD tier from the previous run
# gets free cache hits it never earned. Hence the tier wipe and a fresh engine
# process per policy.
#
# Usage: run_baseline.sh <policy> <port> <workload> <out.json>
set -u

POLICY="${1:?policy}"
PORT="${2:?port}"
# RLKV_LIMIT caps the request count (bench_client --limit) for short
# bring-up/smoke runs that must not pay a full workload.
LIMIT_ARG=""
[ -n "${RLKV_LIMIT:-}" ] && LIMIT_ARG="--limit ${RLKV_LIMIT}"
WORKLOAD="${3:?workload jsonl}"
OUT="${4:?output json}"
PROJ=/home/alisher/RL_KV
# RUN_TAG keeps sweep runs from overwriting each other's engine logs -- the
# RLKV-STATS/RLKV-SSD/RLKV-ORACLE lines are only recoverable from here, so this
# lives in the project rather than a per-session tmpdir that gets reaped.
mkdir -p "$PROJ/logs"
LOG="$PROJ/logs/serve_${POLICY}${RUN_TAG:+_$RUN_TAG}.log"

cd "$PROJ" || exit 1
source ./serve_env.sh
# RLKV_PYTHONPATH_PREPEND lets an arm inject a sitecustomize hook into the ENGINE and
# its TP WORKERS (e.g. pcie_hook, which patches the CPU->GPU transfer path -- that
# code runs in the worker process, so a patch applied anywhere else is inert, which
# is trap #7 and has already voided three arms). Unset => behaviour unchanged.
export PYTHONPATH="${RLKV_PYTHONPATH_PREPEND:+$RLKV_PYTHONPATH_PREPEND:}$PROJ"
export RLKV_POLICY="$POLICY"
# Prefetch budget per scheduler step, read at import time inside EngineCore.
# Exported explicitly (not left to inheritance) so the value used is visible in
# this script and recorded in the run log. At 32 the budget never bound --
# ~11.5 candidates were available per scan, so PCR and Bayesian both prefetched
# EVERY available block and issued identical counts, making their rankings
# irrelevant. Below the availability rate the ranking finally selects.
export RLKV_PREFETCH_PER_STEP="${RLKV_PREFETCH_PER_STEP:-32}"

# Belady oracle plumbing (belady_oracle.py). Mutually exclusive:
#   RLKV_TRACE_OUT -- record every request's block hashes in arrival order.
#                     Costs one dict write per block per request; set it on the
#                     LRU arm so the comparison arm and the trace come from the
#                     same run.
#   RLKV_TRACE_IN  -- replay that trace as perfect future knowledge.
# Both depend on PYTHONHASHSEED (set in serve_env.sh) to make block hashes
# reproduce across processes; without it the passes land in disjoint key spaces
# and the oracle silently becomes LRU.
# Eviction ranking window, for BOTH tiers (rlkv_engine_ext._EVICT_WINDOW and
# bounded_fs_tier._EVICT_WINDOW read this). A headroom knob, not just a cost
# guard: at 256 only 28.8% of the Belady gain is reachable, 80.1% at 2048.
# Raising it costs hot-path time -- ranking every resident key is what stalled
# the engine in bug #1 -- so watch prompt throughput when sweeping it.
export RLKV_EVICT_WINDOW="${RLKV_EVICT_WINDOW:-256}"

export RLKV_TRACE_OUT="${RLKV_TRACE_OUT:-}"
export RLKV_TRACE_IN="${RLKV_TRACE_IN:-}"
[ -z "$RLKV_TRACE_OUT" ] && unset RLKV_TRACE_OUT
[ -z "$RLKV_TRACE_IN" ] && unset RLKV_TRACE_IN

echo "=== [$POLICY] preflight ==="
.venv/bin/python3 hw_etiquette.py || { echo "PREFLIGHT FAILED"; exit 1; }

# SSD tier location. Default is the project dir on the OS drive (Kingston SFYRD2000G), which
# on 08-27 turned out to throttle at 76/79 C composite under our ~10 TB/arm churn and to hold
# no TRIM between weekly fstrims. RLKV_SSD_DIR moves the tier to another filesystem (the
# Crucial P5 Plus at /mnt/tier, mounted with continuous discard) for an arm at a time, so
# drive-vs-drive can be tested inside ONE session. The path must be absolute and never a
# filesystem root, because it is cleared with rm -rf below.
SSD_DIR="${RLKV_SSD_DIR:-$PROJ/data/ssd_tier}"
case "$SSD_DIR" in /*/*) ;; *) echo "REFUSING: RLKV_SSD_DIR='$SSD_DIR' is not an absolute path below a mount"; exit 1;; esac
mkdir -p "$SSD_DIR" || { echo "cannot create $SSD_DIR"; exit 1; }
echo "=== [$POLICY] clearing SSD tier at $SSD_DIR (cold start) ==="
rm -rf "${SSD_DIR:?}"/* 2>/dev/null || true

# DRAM tier size. 8GB (the Phase 1 default) holds 9,362 blocks = 35.7% of the
# 26,203-block unique working set; the sweep shrinks this to put the tier below
# the REUSED working set so eviction ORDER decides which tier serves each hit.
DRAM_BYTES="${DRAM_BYTES:-8589934592}"

# SSD tier capacity. Unset = vLLM's stock unbounded "fs" tier, which has NO
# capacity and NO eviction -- it accumulated 23GB / 26,183 files (99.9% of the
# unique working set) in a single 100-request run. With the tier effectively
# infinite, a DRAM eviction costs a slower hit rather than a recompute, and
# every policy scores the same: sim_tier_bound.py shows LRU and clairvoyant
# Belady are IDENTICAL at >=16.8GB of total capacity. Set SSD_BYTES to select
# our bounded tier instead. Headroom peaks near 4GB TOTAL (DRAM + SSD), where
# the LRU-to-Belady gap is 9,067 blocks = 162ms/request.
SSD_BYTES="${SSD_BYTES:-}"
if [ -n "$SSD_BYTES" ]; then
  TIER_JSON="{\"type\":\"rlkv_fs\",\"root_dir\":\"$SSD_DIR\",\"capacity_bytes\":$SSD_BYTES}"
else
  TIER_JSON="{\"type\":\"fs\",\"root_dir\":\"$SSD_DIR\"}"
fi

# STOCK_TIER=1 runs vLLM's OWN shipped TieringOffloadingSpec instead of ours -- the
# out-of-the-box multi-tier stack, with its async lookup protocol, unbounded store queue and
# built-in LRU, and NONE of our hooks. It exists to answer the reviewer question our results
# invite: "is the 40% degradation a property of multi-tier KV caching, or of YOUR tier?"
# RLKVTieringSpec subclasses TieringOffloadingSpec, so this swaps only the spec.
if [ "${STOCK_TIER:-0}" = "1" ]; then
  # GPU+DRAM ONLY. The first version gave the stock spec vLLM's own "fs" tier, which has no
  # capacity and no eviction: on 08-28 04:01 stock_dram wrote the OS disk at 42 GB/min (870 GB
  # in 20 min) and was stopped 14 min before the root filesystem filled. Never hand an
  # unbounded tier to a 4,800-request arm.
  KVCFG="{\"kv_connector\":\"OffloadingConnector\",\"kv_role\":\"kv_both\",\"kv_connector_extra_config\":{\"spec_name\":\"TieringOffloadingSpec\",\"cpu_bytes_to_use\":$DRAM_BYTES}}"
  echo "=== [$POLICY] STOCK_TIER: vLLM's own TieringOffloadingSpec, no RLKV hooks ==="
else
  KVCFG="{\"kv_connector\":\"OffloadingConnector\",\"kv_role\":\"kv_both\",\"kv_connector_extra_config\":{\"spec_name\":\"RLKVTieringSpec\",\"spec_module_path\":\"rlkv_engine_ext\",\"cpu_bytes_to_use\":$DRAM_BYTES,\"eviction_policy\":\"rlkv\",\"secondary_tiers\":[$TIER_JSON]}}"
fi

echo "=== [$POLICY] starting server on :$PORT (dram=$DRAM_BYTES ssd=${SSD_BYTES:-unbounded} gpu_kv=${KV_CACHE_BYTES:-default} seqs=${MAX_NUM_SEQS:-unset} burst=${BURST:-1} conc=${CONCURRENCY:-0} pf_budget=$RLKV_PREFETCH_PER_STEP evict_window=$RLKV_EVICT_WINDOW) ==="
# NOTE ON KV CACHE SIZING -- do not shrink this to "force eviction".
# A first attempt used --kv-cache-memory-bytes 2GB (37,440 tokens ~= 5.5
# requests) to guarantee evictions. The server could not sustain 0.5 req/s of
# 6.8k-token requests: the queue grew without bound (Running 3 / Waiting 146),
# throughput hit 0 tok/s, and 152/200 requests timed out. Those latencies
# measure queueing collapse, not tiering.
# Eviction does not need a tiny cache -- it needs a working set larger than
# the cache. 200 requests x 6.8k tokens at ~40% reuse is ~800k+ unique tokens
# against ~122k tokens of GPU cache, so eviction is already guaranteed at the
# default size while the server stays stable.
# NO --enforce-eager. Every valid run in this project (stock control, the
# policy=none bisect, and the PCR run these are compared against) uses CUDA
# graphs. Engine config MUST be byte-identical across policies or the
# comparison measures the config difference, not the policy.
# MAX_NUM_SEQS caps how many requests the scheduler may admit to Running.
# Unset, vLLM admits until GPU KV cache runs out (~18 concurrent at 6.8k
# tokens), so `Scheduler.waiting` stays EMPTY and every queue-aware policy --
# PCR's look-ahead, and the RL agent's queue features -- has nothing to read.
# Capping admission is what actually produces a queue; bursty arrivals alone
# do not. See the 2GB sweep result in the spec ("Waiting: 0" x107).
SEQ_ARG=""
[ -n "${MAX_NUM_SEQS:-}" ] && SEQ_ARG="--max-num-seqs $MAX_NUM_SEQS"

# KV_CACHE_BYTES caps the GPU KV cache (default here is ~6.6GB = 123,008
# tokens). This is the lever on POLICY HEADROOM: the GPU prefix cache absorbs
# the hot set before the DRAM/SSD tiers ever see it, which is why external hit
# rate sits at 14.5% and all policies land within 0.003s of each other. Shrink
# it and more traffic flows through the tiers we actually manage.
# NOTE: vLLM needs enough KV cache for one max-len request (8192 tokens
# ~= 470MB), and a too-small cache caused queueing collapse at 0.5 req/s in an
# earlier attempt -- watch the saturation flag.
KVMEM_ARG=""
[ -n "${KV_CACHE_BYTES:-}" ] && KVMEM_ARG="--kv-cache-memory-bytes $KV_CACHE_BYTES"

# NO_TIERING=1 drops --kv-transfer-config entirely: no OffloadingConnector, no
# DRAM tier, no SSD tier, and none of our hooks load. This is the GPU-only
# native-vLLM baseline Phase 1a requires, and it is NOT the same as the
# existing "stock vLLM" control -- that one runs vLLM's own
# TieringOffloadingSpec with its built-in LRU, i.e. tiering is still on.
KV_ARG=(--kv-transfer-config "$KVCFG")
if [ "${NO_TIERING:-0}" = "1" ]; then
  KV_ARG=()
  echo "=== [$POLICY] NO_TIERING: native vLLM, GPU prefix cache only ==="
fi

# TENSOR_PARALLEL=2 uses both 3090s. Opt-in, because it is not a free win:
# it roughly halves prefill time, which also halves the value of a cache hit
# and therefore the eviction headroom the whole project is measuring. It buys
# PCR's request-rate regime at the cost of signal. See the TP=2 validation.
TP_ARG=""
if [ "${TENSOR_PARALLEL:-1}" != "1" ]; then
  TP_ARG="--tensor-parallel-size ${TENSOR_PARALLEL}"
  echo "=== [$POLICY] TENSOR PARALLEL ${TENSOR_PARALLEL} ==="
fi
# RLKV_SCHED_POLICY=priority enables per-request priority (the P0d warming
# variant: warms carry priority -1 and jump the waiting queue, shrinking the
# lead below the GPU cache's retention window). Preemption only triggers on
# KV-memory pressure, which is dormant at our occupancy.
SCHED_ARG=""
if [ -n "${RLKV_SCHED_POLICY:-}" ]; then
  SCHED_ARG="--scheduling-policy ${RLKV_SCHED_POLICY}"
  echo "=== [$POLICY] SCHEDULING POLICY ${RLKV_SCHED_POLICY} ==="
fi
# RLKV_MODEL overrides the served model (Llama phase); RLKV_ROPE passes a
# rope-scaling JSON (Llama-2 native 4096 context needs linear x2 for our
# 6.8k-token prompts).
MODEL_ID="${RLKV_MODEL:-Qwen/Qwen2.5-7B-Instruct}"
# vLLM 0.26 has no --rope-scaling CLI flag; rope scaling lives in the
# model's config.json (baked there for the Llama-2 dir). RLKV_ROPE now
# passes a generic --hf-overrides JSON for anything else.
ROPE_ARG=""
[ -n "${RLKV_ROPE:-}" ] && ROPE_ARG="--hf-overrides ${RLKV_ROPE}"
# RLKV_VLLM_EXTRA: verbatim extra vllm-serve flags. Added for
# --enforce-eager: vLLM 0.26's shm_broadcast has a lost-wakeup race that
# wedges TP=2 init during the cudagraph-capture command broadcast (rank 0
# captures, rank 1 never sees the command; py-spy'd 2026-08-15). Eager mode
# removes the capture phase and with it the only trigger we ever hit.
EXTRA_ARG="${RLKV_VLLM_EXTRA:-}"
# MAX_MODEL_LEN: 8192 for every banked arm. The context-length sweep (08-28) serves ~10k-token
# prompts and needs 12288; nothing else should set it.
MAX_MODEL_LEN="${MAX_MODEL_LEN:-8192}"
nohup .venv/bin/vllm serve "$MODEL_ID" $ROPE_ARG $EXTRA_ARG \
  --port "$PORT" --max-model-len "$MAX_MODEL_LEN" --gpu-memory-utilization 0.90 \
  $SEQ_ARG $KVMEM_ARG $TP_ARG $SCHED_ARG "${KV_ARG[@]}" > "$LOG" 2>&1 &
SRV=$!
# Teardown on ANY exit path. The deep3 run proved the straight-line teardown
# is reachable only on the happy path: the runner died mid-script and the
# engine served an empty queue for an hour. SIGTERM here is idempotent with
# the graceful teardown below (never -9: leaked SharedOffloadRegions once
# filled /dev/shm to 95GB).
trap 'kill -TERM $SRV 2>/dev/null' EXIT

until curl -s --max-time 2 "http://localhost:$PORT/health" >/dev/null 2>&1; do
  if ! kill -0 $SRV 2>/dev/null; then
    echo "[$POLICY] SERVER DIED"; grep -iE "error|RLKV" "$LOG" | grep -v 'File "' | tail -10
    exit 1
  fi
  sleep 5
done
echo "=== [$POLICY] server ready ==="
grep -E "cache policy .* active|GPU KV cache size" "$LOG" | tail -2

echo "=== [$POLICY] running workload ==="
.venv/bin/python3 bench_client.py \
  --requests "$WORKLOAD" --base "http://localhost:$PORT" \
  --model "$MODEL_ID" --rate "${RATE:-0.10}" $LIMIT_ARG \
  --burst "${BURST:-1}" --concurrency "${CONCURRENCY:-0}" \
  --label "$POLICY" --out "$OUT" 2>&1 \
  | grep -E "requests |TTFT|E2EL|KV offload|WARNING"

# Run-validity check: a queue-aware comparison is meaningless if nothing ever
# queued. Reported alongside the saturation flag, not buried.
echo "=== [$POLICY] scheduler queue occupancy ==="
grep -oE "Waiting: [0-9]+" "$LOG" | sort | uniq -c | sort -rn | head -5

echo "=== [$POLICY] policy counters from engine ==="
grep -oE "RLKV-STATS.*" "$LOG" | tail -3

# Oracle health. `coverage` near 0 means the trace missed this run's key space
# and the arm is LRU wearing an oracle's name -- the single failure mode that
# would make this whole comparison meaningless without raising anything.
if grep -q "RLKV-ORACLE\|RLKV-ARRIVALS" "$LOG"; then
  echo "=== [$POLICY] oracle trace health ==="
  grep -oE "RLKV-(ORACLE|ARRIVALS).*" "$LOG" | tail -4
fi

# HARD GATE, not a diagnostic. The block above has always PRINTED oracle
# health and then carried on, so a blind oracle wrote a result file that
# looked entirely normal -- the failure mode behind three of this project's
# nulls. The adapter now emits RLKV-FATAL when check_trace_alignment() fails;
# this refuses to keep the arm.
#
# The flag is set here but acted on AFTER the graceful shutdown below: exiting
# early would skip the SIGTERM path and leak an 8.6GB /dev/shm region, trading
# one silent failure for a louder one.
RLKV_FATAL=0
if grep -q "RLKV-FATAL" "$LOG"; then
  RLKV_FATAL=1
  echo "!!! [$POLICY] RLKV-FATAL detected -- this arm's result will be discarded"
  grep -oE "RLKV-FATAL.*" "$LOG" | tail -2
fi

echo "=== [$POLICY] shutting down (GRACEFUL) ==="
# MUST be SIGTERM, not SIGKILL. vLLM allocates an 8.6GB SharedOffloadRegion in
# /dev/shm per run and only unlinks it on a clean shutdown ("Removed mmap file
# ..."). Repeated kill -9 leaked 17 of these and filled /dev/shm to 95GB/95GB,
# after which every new engine died at startup with
# "OSError: [Errno 14] Bad address" in mmap.madvise -- on a SHARED machine,
# consuming half of total RAM as tmpfs.
kill -TERM $SRV 2>/dev/null
for _ in $(seq 1 30); do
  kill -0 $SRV 2>/dev/null || break
  sleep 2
done
kill -9 $SRV 2>/dev/null   # last resort only
sleep 3
EPID=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader | head -1)
if [ -n "$EPID" ]; then
  kill -TERM "$EPID" 2>/dev/null; sleep 8
  kill -9 "$EPID" 2>/dev/null
fi
sleep 4
# Belt and braces: reap anything that still leaked despite the grace period.
if ! nvidia-smi --query-compute-apps=pid --format=csv,noheader | grep -q .; then
  rm -f /dev/shm/vllm_offload_*.mmap 2>/dev/null
fi
echo "[$POLICY] /dev/shm: $(df -h /dev/shm | tail -1 | awk '{print $5" used"}')"
echo "[$POLICY] GPU now: $(nvidia-smi --query-gpu=memory.used --format=csv,noheader | head -1)"
if [ "${RLKV_FATAL:-0}" = "1" ]; then
  # Quarantine rather than delete: the numbers are wrong but the run is
  # evidence about WHY, and a sweep that silently skips a missing file is
  # easier to misread than one that trips over a named corpse.
  if [ -f "$OUT" ]; then
    mv -f "$OUT" "${OUT%.json}.INVALID_ORACLE_BLIND.json"
    echo "!!! [$POLICY] quarantined -> ${OUT%.json}.INVALID_ORACLE_BLIND.json"
  fi
  echo "=== [$POLICY] FAILED (oracle blind) ==="
  exit 1
fi

echo "=== [$POLICY] DONE ==="
