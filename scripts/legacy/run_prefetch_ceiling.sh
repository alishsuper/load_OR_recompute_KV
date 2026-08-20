#!/usr/bin/env bash
# STEP 2 of the Route-1 kill-test (#45): interventional measurement of parked
# time's removability -- the ceiling of ANY prefetch policy.
#
# Screening regression (14 arms): ttft = 1.51 + 4.69*miss_rate + 0.53*parked_s,
# R^2=0.93 -- half of each parked second reads as removable. But that fit is
# identified on +/-0.15s of natural spread; this sweep MOVES parking by
# construction and measures what comes back.
#
# THE INTERVENTION: raise the GPU KV cache 1.5GB -> 4GB. Critically 4GB
# (~4,680 blocks) is still SMALLER than the tier (10,672), so any reuse the
# bigger GPU cache captures is one the tier already served: hits migrate from
# tier-hit-WITH-parking to GPU-hit-WITHOUT-parking while recompute stays
# ~unchanged. dTTFT / dparked = true marginal removability, interpolable to
# full removal. Perfect prefetch == making the small GPU cache behave like
# this for imminent blocks, so this arm IS the clairvoyant-prefetch ceiling
# without building a prefetcher.
#
# VERIFY BEFORE READING TTFT: miss work ~constant across arms (external hit
# rate may DROP in p_big -- that is the migration, not a regression; the veto
# metric here is total recompute, i.e. misses).
set -u
PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=1
export SSD_BYTES=9573236736 DRAM_BYTES=4786618368
WORKLOAD="$PROJ/data/workload/hiloc1200/requests.jsonl"
PORT=8055
OUT="$PROJ/results/prefetch_ceiling"
mkdir -p "$OUT"

run() {  # tag kvbytes
  local tag="$1"
  local kv="$2"
  local out="$OUT/${tag}.json"
  if [ -f "$out" ]; then echo "### skip $tag"; return 0; fi
  echo "############ $tag (gpu_kv=$kv) ############"
  env KV_CACHE_BYTES="$kv" RUN_TAG="$tag" \
    bash run_baseline.sh standard_lru "$PORT" "$WORKLOAD" "$out"
}

run pwarm  1610612736 || exit 1     # equilibrium warm-up, discarded
run p1_lru 1610612736 || exit 1     # anchor, 1.5GB
run p_big  4294967296 || exit 1     # THE ARM, 4GB
run p2_lru 1610612736 || exit 1     # anchor

echo "############ PREFETCH CEILING ############"
for t in pwarm p1_lru p_big p2_lru; do
  L="$PROJ/logs/serve_standard_lru_${t}.log"
  printf '%-8s ' "$t"
  grep -ohE "GPU KV cache size: [0-9,]+ tokens" "$L" | tail -1 | tr -d '\n'
  printf '  '
  grep -ohE "External prefix cache hit rate: [0-9.]+%" "$L" | tail -1 | tr -d '\n'
  printf '  parked_sum='
  grep -ohE "kv_offload_tiering_lookup_async_delay_seconds_sum=[0-9.e+-]+" "$L" \
    | cut -d= -f2 | paste -sd+ | bc 2>/dev/null | tr -d '\n'
  printf '  '
  grep -ohE "RLKV-STATS.*" "$L" | tail -1 | tr ' ' '\n' \
    | grep -E "^gpu_sm_mhz=|^q_busy=" | tr '\n' ' '
  echo
done
.venv/bin/python3 analyze_paired.py "$OUT/p1_lru.json" "$OUT/p_big.json" "$OUT/p2_lru.json"
echo "  p1-p2 = residual drift. p_big vs anchor mean = the prize from the"
echo "  parking actually removed; scale by the migrated fraction for the"
echo "  full-prefetch ceiling. Route-1 gate: scaled ceiling comfortably >100ms."
