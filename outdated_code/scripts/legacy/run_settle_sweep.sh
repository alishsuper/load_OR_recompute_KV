#!/usr/bin/env bash
# Settle the dissociation: does a clairvoyant MISS-minimiser actually beat a
# queue-aware heuristic on TTFT under load?
#
# At n=200 the corrected oracle had strictly better cache metrics than PCR
# (hit rate 13.6% vs 10.7%, regret 0.310 vs 0.348) and a WORSE mean TTFT
# (7.408s vs 7.345s) -- but oracle-vs-pcr was t=0.84, statistically tied. This
# run is powered to resolve it.
#
# SIZING, from the power analysis in the spec. Two identical LRU runs give the
# pure noise term (SE=0.0417 at n=200); oracle-vs-PCR is 0.0748, so per-request
# effect heterogeneity is 0.0621 and DOMINATES. Heterogeneity falls only as
# 1/sqrt(DISTINCT requests) -- repeating the same 200 requests six times would
# reach SE=0.0644, useless. 1,200 distinct requests gives SE~0.0305, resolving
# ~61ms at |t|=2.
#
# THE TIER SCALES WITH THE WORKLOAD, or the effect shrinks as the power rises.
# `sim_tier_bound.py --requests data/workload/loaded1200/requests.jsonl`:
#   307,758 unique blocks = 275.7GB working set
#   headroom peaks at cap 27,000 (171.9 ms/req), i.e. 8.8% of the working set
# short200 ran at 9.2%, so this holds the ratio and hence the effect size.
# Workload character is preserved too: reuse 0.393 vs short200's 0.395,
# repetition 0.118 vs 0.145, identical mean input tokens.
#
# Expected ~31 min/arm (1,200 requests at ~0.7 req/s plus startup/teardown).
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export CONCURRENCY="${CONCURRENCY:-8}"
export MAX_NUM_SEQS="${MAX_NUM_SEQS:-4}"
# 27,000 and 13,500 blocks at 917,504 B/block. SSD stays a strict superset of
# DRAM: caching is inclusive, so equal sizes make the SSD a mirror and its
# lookups never fire (learned the hard way -- loads=0 on the first smoke run).
export SSD_BYTES="${SSD_BYTES:-24772608000}"           # 27,000 blocks = 24.2GB
export DRAM_BYTES="${DRAM_BYTES:-12386304000}"         # 13,500 blocks = 12.1GB
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"  # 1.5GB, unchanged

WORKLOAD="${WORKLOAD:-$PROJ/data/workload/loaded1200/requests.jsonl}"
PORT="${PORT:-8055}"
OUT_DIR="$PROJ/results/settle1200"
TRACE="$PROJ/data/traces/settle1200.jsonl"
TAG="s1200"
mkdir -p "$OUT_DIR" "$PROJ/data/traces"

run_arm() {   # policy [env-name env-value]
  local policy="$1" envname="${2:-}" envval="${3:-}"
  local out="$OUT_DIR/${TAG}_${policy}.json"
  if [ -f "$out" ]; then
    echo "### skipping $policy (result exists)"
    return 0
  fi
  echo "############ $policy ############"
  if [ -n "$envname" ]; then
    env "$envname=$envval" RUN_TAG="${TAG}" \
      bash run_baseline.sh "$policy" "$PORT" "$WORKLOAD" "$out"
  else
    RUN_TAG="${TAG}" bash run_baseline.sh "$policy" "$PORT" "$WORKLOAD" "$out"
  fi
}

if [ ! -s "$TRACE" ] || [ ! -f "$OUT_DIR/${TAG}_standard_lru.json" ]; then
  rm -f "$TRACE"
fi
run_arm standard_lru RLKV_TRACE_OUT "$TRACE" || exit 1

if [ ! -s "$TRACE" ]; then
  echo "!!! no trace recorded -- aborting before the oracle pass, which would"
  echo "!!! otherwise run as plain LRU and look like a null."
  exit 1
fi
echo "### trace: $(wc -l < "$TRACE") requests, $(du -h "$TRACE" | cut -f1)"

run_arm belady_oracle RLKV_TRACE_IN "$TRACE" || exit 1
run_arm pcr_lookahead_lru || exit 1

echo "############ SETTLE SWEEP DONE ############"
echo "### queue occupancy per arm ###"
for p in standard_lru belady_oracle pcr_lookahead_lru; do
  printf '%-22s %s\n' "$p" \
    "$(grep -ohE 'q_busy=[0-9.]+ q_mean=[0-9.]+ q_max=[0-9]+' \
       "$PROJ/logs/serve_${p}_${TAG}.log" 2>/dev/null | tail -1)"
done
echo
echo "### cache metrics -- the dissociation lives here ###"
for p in standard_lru belady_oracle pcr_lookahead_lru; do
  printf '%-22s ' "$p"
  grep -ohE "External prefix cache hit rate: [0-9.]+%" \
    "$PROJ/logs/serve_${p}_${TAG}.log" 2>/dev/null | tail -1 | tr -d '\n'
  printf '  '
  grep -oE "regret_rate=[0-9.]+" "$PROJ/logs/serve_${p}_${TAG}.log" \
    2>/dev/null | tail -1 | tr -d '\n'
  printf '  '
  grep -oE "pf_issued=[0-9]+" "$PROJ/logs/serve_${p}_${TAG}.log" \
    2>/dev/null | tail -1
done
echo
echo "### oracle alignment: recognition ~100%, underrun_rate ~0% ###"
grep -ohE "RLKV-ORACLE reqs.*" "$PROJ/logs/serve_belady_oracle_${TAG}.log" \
  2>/dev/null | tail -1
echo
.venv/bin/python3 analyze_paired.py \
  "$OUT_DIR/${TAG}_belady_oracle.json" \
  "$OUT_DIR/${TAG}_pcr_lookahead_lru.json" \
  "$OUT_DIR/${TAG}_standard_lru.json"
