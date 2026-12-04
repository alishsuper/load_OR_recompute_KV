#!/usr/bin/env bash
# The first sweep in this project run in a regime where PCR's mechanism is
# actually live AND the result is measurable.
#
# WHY THIS CONFIG. Every earlier PCR comparison was void for one of two
# reasons. Unloaded (rate 0.10) the scheduler queue was empty on 96% of steps,
# so `PCRLookAheadLRU.rank_eviction` returned its input unchanged --
# byte-identical to StandardLRU, making the tie a tautology. Loaded with
# open-loop bursts the queue existed but paired SE was ~0.55s, which could not
# even resolve tiering-vs-no-tiering (+1.11s, known real).
#
# Closed-loop at concurrency 8 against --max-num-seqs 4 fixes both, and was
# CALIBRATED before being used (run_calibrate.sh): two identical LRU runs gave
# q_mean=2.26, q_max=6, paired SE=0.0590s, t=-1.35 (no drift). That resolves a
# 0.118s effect at n=100 and ~0.083s at n=200 -- hence short200.
#
# THE ORACLE IS IN THE SWEEP ON PURPOSE. It measures how much headroom exists
# in THIS regime, so each baseline's capture fraction is measured rather than
# extrapolated from the unloaded runs. It costs one extra arm, and its
# recording pass doubles as the LRU arm.
#
# Expected: ~7 min/arm (200 requests at ~0.78 req/s plus startup/teardown).
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export CONCURRENCY="${CONCURRENCY:-8}"
export MAX_NUM_SEQS="${MAX_NUM_SEQS:-4}"
export SSD_BYTES="${SSD_BYTES:-4294967296}"            # 4GiB = 4,681 blocks
export DRAM_BYTES="${DRAM_BYTES:-2147483648}"          # 2GiB = 2,340 blocks
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"  # 1.5GB = 28,080 tokens

WORKLOAD="${WORKLOAD:-$PROJ/data/workload/short200/requests.jsonl}"
PORT="${PORT:-8054}"
OUT_DIR="$PROJ/results/loaded200"
TRACE="$PROJ/data/traces/loaded200.jsonl"
TAG="l200"
mkdir -p "$OUT_DIR" "$PROJ/data/traces"

run_arm() {   # policy, extra-env-name, extra-env-value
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

# LRU first: it records the future the oracle replays, so the oracle's
# knowledge describes exactly the arm it is compared against.
if [ ! -s "$TRACE" ] || [ ! -f "$OUT_DIR/${TAG}_standard_lru.json" ]; then
  rm -f "$TRACE"
fi
run_arm standard_lru RLKV_TRACE_OUT "$TRACE" || exit 1

if [ ! -s "$TRACE" ]; then
  echo "!!! no trace recorded -- aborting before the oracle pass, which would"
  echo "!!! otherwise run as plain LRU and look like a null."
  exit 1
fi
echo "### trace: $(wc -l < "$TRACE") requests"

run_arm belady_oracle RLKV_TRACE_IN "$TRACE" || exit 1
run_arm pcr_lookahead_lru || exit 1
run_arm bayesian_reuse || exit 1

echo "############ LOADED SWEEP DONE ############"
echo "### queue occupancy per arm (PCR is void if q_mean ~ 0) ###"
for p in standard_lru belady_oracle pcr_lookahead_lru bayesian_reuse; do
  printf '%-22s %s\n' "$p" \
    "$(grep -ohE 'q_busy=[0-9.]+ q_mean=[0-9.]+ q_max=[0-9]+' \
       "$PROJ/logs/serve_${p}_${TAG}.log" 2>/dev/null | tail -1)"
done
echo
echo "### oracle alignment: recognition ~100% and underrun_rate ~0% ###"
grep -ohE "RLKV-ORACLE reqs.*" "$PROJ/logs/serve_belady_oracle_${TAG}.log" \
  2>/dev/null | tail -1
echo
.venv/bin/python3 analyze_paired.py \
  "$OUT_DIR/${TAG}_belady_oracle.json" \
  "$OUT_DIR/${TAG}_standard_lru.json" \
  "$OUT_DIR/${TAG}_pcr_lookahead_lru.json" \
  "$OUT_DIR/${TAG}_bayesian_reuse.json"
