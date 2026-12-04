#!/bin/bash
# TIER-DIRECTORY A/B — is the degraded Llama-2 arm the ROOT FILESYSTEM / the Kingston, or the platform?
# (09-01 01:00, the last cheap experiment in the root-cause line.)
#
# Everything else is eliminated: the drive alone is fast (3.0-3.8 GB/s sustained, twice), raw GPU<->CPU copy
# bandwidth does not reproduce it, heat at onset does not (37 C cold starts collapse anyway), no memory/CPU
# cap, no stray tenant, no kernel fault, a warm reboot AND a cold power cycle both fail to clear it, the time
# of day does not explain it, and the serving-path code is exonerated (e610477 ran SLOWER than HEAD tonight).
# What has never changed across every degraded arm: the tier lives in data/ssd_tier on / -- ext4 on the
# KINGSTON, in the M.2 slot sandwiched between the GPUs, churned with tens of TB for weeks.
#
# This runs ONE no-gate Llama-2 arm with RLKV_SSD_DIR pointed at the CRUCIAL (/mnt/tier, a different
# filesystem on a different drive: 33 C cooler, 1% life used, freshly cleared and trimmed). Same code, same
# workload, same schedule, same geometry, same cool-down, same milestones -- one variable: where the tier lives.
#   FAST (waits flat 4-7, no monotonic climb) => the Kingston or its filesystem is the cause; the fix is a
#     drive swap / fresh filesystem, and the weekend's slow arms are a substrate artefact we can remove.
#   SLOW (the same climb past 12.8) => the drive is not the cause either; only the platform remains (T15/A100).
set -u
cd "$(dirname "$0")/.."
TIER=${1:-/mnt/tier/ssd_tier}; TAG=${2:-llama2_ab_crucial}; LIMIT=${3:-2400}
LOG=logs/tierdir_ab_${TAG}.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
case "$TIER" in /*/*) ;; *) say "REFUSING: TIER='$TIER' must be an absolute path below a mount"; exit 1;; esac
mountpoint -q "$(dirname "$TIER")" || { say "REFUSING: $(dirname "$TIER") is not a mount point"; exit 1; }
pgrep -f 'vll[m] serv[e]' > /dev/null && { say "REFUSING: an engine is running"; exit 1; }
mkdir -p "$TIER" || { say "cannot create $TIER"; exit 1; }
FREE=$(df -BG --output=avail "$TIER" | tail -1 | tr -dc '0-9')
[ "$FREE" -gt 250 ] || { say "REFUSING: only ${FREE} GB free on $TIER"; exit 1; }
say "=== TIER-DIRECTORY A/B: tier at $TIER ($(df -h --output=source "$TIER" | tail -1)), arm $TAG, $LIMIT requests, ${FREE} GB free ==="
tools/cool_down.sh 45 1200 "$LOG"
.venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
PORT=8055
wait_now() {
  curl -s -m 5 "localhost:$PORT/metrics" 2>/dev/null | awk '
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_sum\{/   {s=$2}
    $1 ~ /^vllm:kv_offload_lookup_async_delay_seconds_count\{/ {c=$2}
    END {if (c > 0) printf "%.2f", s/c}'
}
: > logs/tierdir_ab_waits_${TAG}.txt
( DONE=""; for i in $(seq 1 200); do sleep 60
    S=logs/serve_standard_lru_${TAG}.log; [ -f "$S" ] || continue
    N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
    for M in 600 1200 1800 2400; do
      case " $DONE " in *" $M "*) continue;; esac
      [ "$N" -ge "$M" ] || break
      DONE="$DONE $M"; W=$(wait_now); [ -n "$W" ] || continue
      echo "$M $W" >> logs/tierdir_ab_waits_${TAG}.txt; say "  $TAG wait at $M requests: $W s/lookup"
    done
  done ) & WD=$!
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 RLKV_LIMIT=$LIMIT \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf \
  RLKV_SSD_DIR="$TIER" \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_FETCH_GATE_BYTES=0 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=200 RUN_TAG="$TAG" \
  bash run_baseline.sh standard_lru $PORT \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/${TAG}.json" >> "logs/${TAG}.out" 2>&1
say "  $TAG exit $? — trajectory: $(tr '\n' ' ' < logs/tierdir_ab_waits_${TAG}.txt)"
kill $WD 2>/dev/null
echo "=== TIER-DIRECTORY A/B COMPLETE ($TAG at $TIER) ===" >> $LOG
