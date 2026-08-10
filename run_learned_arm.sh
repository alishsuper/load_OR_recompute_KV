#!/usr/bin/env bash
# THE FIRST LIVE RUN OF A LEARNED POLICY IN THE ENGINE.
#
# Everything this project has reported about learned policies came from
# simulation. This is one arm -- `learned_eviction` -- run under EXACTLY the
# settle1200 configuration, so it pairs against the three arms already in
# results/settle1200/ (standard_lru, belady_oracle, pcr_lookahead_lru) without
# re-running them. Config drift here would silently invalidate the comparison,
# so the tier/DRAM/KV byte counts below are copied from run_settle_sweep.sh and
# must stay copied.
#
# MODEL: models/stage1_v2/loo_loaded1200.json -- trained LEAVE-ONE-OUT, i.e.
# without loaded1200. This is a genuine held-out test, not a fit.
#
# WHAT TO EXPECT, stated before the run so it cannot be rationalised after.
# That model's offline capture on loaded1200 is 12.0-12.9% (5 seeds, sd ~2pp).
# The derived gate for a statistically detectable TTFT win at n=1200 is 35-47%.
# SO THIS ARM IS NOT EXPECTED TO BEAT LRU. It is run to (a) prove the live path
# end to end, (b) measure whether live behaviour matches the simulator, which
# no experiment has ever checked, and (c) get prov_cov on a real workload.
# A null here is an informative null; a WIN would be surprising and should be
# treated as a bug until explained.
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export CONCURRENCY="${CONCURRENCY:-8}"
export MAX_NUM_SEQS="${MAX_NUM_SEQS:-4}"
export SSD_BYTES="${SSD_BYTES:-24772608000}"           # 27,000 blocks = 24.2GB
export DRAM_BYTES="${DRAM_BYTES:-12386304000}"         # 13,500 blocks = 12.1GB
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"  # 1.5GB

export RLKV_MODEL="${RLKV_MODEL:-$PROJ/models/stage1_v2/loo_loaded1200.json}"

WORKLOAD="${WORKLOAD:-$PROJ/data/workload/loaded1200/requests.jsonl}"
PORT="${PORT:-8055}"
OUT_DIR="$PROJ/results/settle1200"
TAG="s1200"
POLICY=learned_eviction
OUT="$OUT_DIR/${TAG}_${POLICY}.json"

if [ ! -f "$RLKV_MODEL" ]; then
  echo "!!! no checkpoint at $RLKV_MODEL -- aborting before touching the GPU"
  exit 1
fi
for f in standard_lru belady_oracle pcr_lookahead_lru; do
  if [ ! -f "$OUT_DIR/${TAG}_${f}.json" ]; then
    echo "!!! missing baseline arm $f -- this run would have nothing to pair"
    echo "!!! against. Run run_settle_sweep.sh first."
    exit 1
  fi
done
if [ -f "$OUT" ]; then
  echo "### result exists at $OUT -- skipping the run, analysing only"
else
  echo "############ $POLICY (model: $RLKV_MODEL) ############"
  RUN_TAG="$TAG" bash run_baseline.sh "$POLICY" "$PORT" "$WORKLOAD" "$OUT" || exit 1
fi

LOG="$PROJ/logs/serve_${POLICY}_${TAG}.log"
echo
echo "### run validity -- check these BEFORE reading any latency number ###"
printf 'queue      %s\n' \
  "$(grep -ohE 'q_busy=[0-9.]+ q_mean=[0-9.]+ q_max=[0-9]+' "$LOG" 2>/dev/null | tail -1)"
printf 'provenance %s\n' \
  "$(grep -ohE 'prov_blocks=[0-9]+ prov_hits=[0-9]+ prov_misses=[0-9]+ prov_cov=[0-9.]+ prov_nolen=[0-9]+' "$LOG" 2>/dev/null | tail -1)"
printf 'cache      %s  %s\n' \
  "$(grep -ohE 'External prefix cache hit rate: [0-9.]+%' "$LOG" 2>/dev/null | tail -1)" \
  "$(grep -oE 'regret_rate=[0-9.]+' "$LOG" 2>/dev/null | tail -1)"
echo
echo "### paired TTFT vs the three settle1200 arms ###"
.venv/bin/python3 analyze_paired.py \
  "$OUT" \
  "$OUT_DIR/${TAG}_belady_oracle.json" \
  "$OUT_DIR/${TAG}_pcr_lookahead_lru.json" \
  "$OUT_DIR/${TAG}_standard_lru.json"
