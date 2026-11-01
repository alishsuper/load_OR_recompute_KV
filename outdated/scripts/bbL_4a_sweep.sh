#!/bin/bash
# 4A step-3 adaptivity-gap sweep, v2 with init-hang self-recovery.
# Six arms on Llama TP=2, one seed (stoch_a), identical selection/budget --
# only fire/hold policy varies. The Llama TP=2 engine start hangs ~25% of
# the time (TP0 spins in NCCL init, TP1 never joins; twice observed within
# minutes of a previous engine's teardown). Mitigations: (a) 5-min settle
# between engines (every clean start had a >=5min gap); (b) per-arm nanny --
# if the serve log shows no KV-cache line 20 min after launch, kill the
# engine (run_baseline sees the death and exits) and retry the arm once.
set -u
cd "$(dirname "$0")/.."

settle() {
  V='vllm '
  while pgrep -f "${V}serve" > /dev/null 2>&1; do sleep 10; done
  for i in $(seq 1 60); do
    M0=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 0)
    M1=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 1)
    [ "$M0" -lt 200 ] && [ "$M1" -lt 200 ] && break
    sleep 10
  done
  sleep 120
}

(
  : > logs/4a_sweep_sampler.log
  V='vllm '
  for i in $(seq 1 2880); do
    if pgrep -f "${V}serve" > /dev/null 2>&1; then
      B=$(du -sm data/ssd_tier 2>/dev/null | cut -f1)
      P=$(nvidia-smi dmon -s t -c 1 2>/dev/null | tail -2 | awk '{printf "gpu%s_rx=%s tx=%s ", $1, $2, $3}')
      echo "$(date +%H:%M:%S) fs_MB=${B:-0} $P" >> logs/4a_sweep_sampler.log
    fi
    sleep 30
  done
) &
SAMPLER=$!
(
  V='vllm '; B='bench_cl'; STRIKES=0
  for i in $(seq 1 2880); do
    sleep 30
    CPID=$(pgrep -f "${B}ient.py" | head -1)
    if [ -n "$CPID" ] && ! pgrep -f "${V}serve" > /dev/null 2>&1; then
      STRIKES=$((STRIKES+1))
      if [ "$STRIKES" -ge 2 ]; then
        echo "$(date +%H:%M:%S) WATCHDOG: engine dead, killing client $CPID" \
          >> logs/4a_sweep_sampler.log
        kill -TERM "$CPID" 2>/dev/null; STRIKES=0
      fi
    else
      STRIKES=0
    fi
  done
) &
WATCHDOG=$!
(
  V='vllm '; B='bench_cl'; LAST=-1; STRIKES=0
  for i in $(seq 1 2880); do
    sleep 300
    SLOG=$(ls -t logs/serve_standard_lru_4a_*.log 2>/dev/null | head -1)
    [ -z "$SLOG" ] && continue
    N=$(grep -c "200 OK" "$SLOG" 2>/dev/null || echo 0)
    if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
       && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
      STRIKES=$((STRIKES+1))
      if [ "$STRIKES" -ge 3 ]; then
        echo "$(date +%H:%M:%S) PROGRESS-WATCHDOG: $SLOG stuck at $N for 15min, killing arm" \
          >> logs/4a_sweep_sampler.log
        pkill -TERM -f "${B}ient.py" 2>/dev/null
        sleep 5
        pkill -9 -f "${V}serve" 2>/dev/null; K='VLLM'; pkill -9 -f "${K}::" 2>/dev/null
        STRIKES=0
      fi
    else
      STRIKES=0
    fi
    LAST=$N
  done
) &
PROGWD=$!
trap 'kill $SAMPLER $WATCHDOG $PROGWD 2>/dev/null' EXIT

COMMON="CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
RLKV_MODEL=$PWD/models/llama-2-7b-hf \
SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
RLKV_SCHED_POLICY=priority \
RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
RLKV_CHECKPOINT_EVERY=200"
WL="$PWD/data/workload/hiloc4800L/requests.jsonl"
WARM="RLKV_WARM_INDICES=$PWD/logs/warm_sel_4a_stoch_a.json \
RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12"

run_arm() {  # $1 = arm tag, $2 = policy spec ("" = no warming)
  ARM=$1; POL=$2
  SLOG="logs/serve_standard_lru_4a_${ARM}.log"
  for ATTEMPT in 1 2 3 4; do
    settle
    tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
    .venv/bin/python hw_etiquette.py || { echo "PREFLIGHT FAILED ($ARM)"; exit 1; }
    echo "=== 4A ARM: $ARM attempt $ATTEMPT ($(date +%H:%M:%S)) ==="
    if [ -z "$POL" ]; then
      env $COMMON RUN_TAG="4a_$ARM" \
        bash run_baseline.sh standard_lru 8055 "$WL" \
        "$PWD/results/prefetch_ceiling/4a_${ARM}.json" \
        > "logs/4a_${ARM}.out" 2>&1 &
    else
      env $COMMON $WARM RUN_TAG="4a_$ARM" RLKV_WARM_POLICY="$POL" \
        RLKV_WARM_SIDECAR="$PWD/logs/warm_4a_${ARM}.json" \
        bash run_baseline.sh standard_lru 8055 "$WL" \
        "$PWD/results/prefetch_ceiling/4a_${ARM}.json" \
        > "logs/4a_${ARM}.out" 2>&1 &
    fi
    RB=$!
    T0=$(date +%s)
    KILLED=0
    while kill -0 $RB 2>/dev/null; do
      sleep 60
      # "server ready" (run_baseline prints it once /health answers) is the
      # only init marker a hang cannot fake -- the 01:19 hang printed the KV
      # line and wedged in cudagraph capture AFTER it, so the KV line is
      # NOT proof of life.
      if [ "$KILLED" = 0 ] && ! grep -q "server ready" "logs/4a_${ARM}.out" 2>/dev/null; then
        AGE=$(( $(date +%s) - T0 ))
        if [ "$AGE" -gt 900 ]; then
          echo "=== $ARM attempt $ATTEMPT: INIT HANG at ${AGE}s, killing engine ==="
          K='VLLM'; pkill -9 -f "${K}::" 2>/dev/null
          V='vllm '; pkill -9 -f "${V}serve" 2>/dev/null
          KILLED=1
        fi
      fi
    done
    wait $RB 2>/dev/null
    if [ -s "results/prefetch_ceiling/4a_${ARM}.json" ]; then
      echo "=== ARM $ARM OK (attempt $ATTEMPT, $(date +%H:%M:%S)) ==="
      grep -c "store-state corruption" "$SLOG" 2>/dev/null || echo "guard 0x"
      return 0
    fi
    echo "=== ARM $ARM attempt $ATTEMPT FAILED ==="
    rm -f /dev/shm/vllm_offload_*.mmap /dev/shm/psm_* 2>/dev/null
  done
  echo "$ARM FAILED 4x -- aborting sweep"; exit 1
}

run_arm none      ""
RLKV_WARM_OBSLOG=$PWD/logs/obslog_4a_clair.jsonl \
run_arm clair     "clair:$PWD/data/sched/stoch_a.json:12"
unset RLKV_WARM_OBSLOG
run_arm trough    "trough"
run_arm qthresh1  "qthresh:1"

echo "=== 4A SWEEP COMPLETE: adaptivity-gap analysis ==="
PYTHONPATH=. .venv/bin/python tools/analyze_4a.py \
  results/prefetch_ceiling/4a_none.json \
  results/prefetch_ceiling/4a_clair.json \
  results/prefetch_ceiling/4a_trough.json \
  results/prefetch_ceiling/4a_qthresh1.json \
  --truth data/sched/stoch_a_truth.json
