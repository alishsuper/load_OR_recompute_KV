#!/usr/bin/env bash
# DRAM-tier sweep: find the configuration where eviction ORDER actually
# changes outcomes, which is the precondition for any policy comparison.
#
# WHY THIS EXISTS. The Phase 1 runs at 8GB DRAM reported an identical 14.5%
# "External prefix cache hit rate" for every policy. That is NOT because
# eviction never bound -- 8GB holds 9,362 blocks against a 26,203-block unique
# working set (35.7%), so it bound constantly. It is because vLLM's external
# hit rate SUMS the DRAM and SSD tiers: a block this policy evicts cascades to
# SSD and is still found there next time. Policies differ in WHICH TIER serves
# the hit, and the aggregate metric is blind to that by construction.
#
# So the sweep is gated on `regret_rate` from the adapter's RLKV-STATS line
# (fraction of this policy's evictions that had to be undone), not on vLLM's
# hit rate. Sizes go BELOW the reused working set so ordering has consequences:
#   8GB -> 9,362 blocks (35.7% of unique set)   <- Phase 1, no divergence
#   2GB -> 2,340 blocks ( 8.9%)                 <- sweep
#   1GB -> 1,170 blocks ( 4.5%)                 <- sweep
#
# Usage: run_dram_sweep.sh            (all sizes x all policies, ~2h)
#        DRAM_LIST=2 run_dram_sweep.sh
set -u
PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

WORKLOAD="$PROJ/data/workload/short100/requests.jsonl"
PORT=8011
POLICIES="${POLICIES:-standard_lru pcr_lookahead_lru bayesian_reuse}"
DRAM_LIST="${DRAM_LIST:-2 1}"   # GB
export RATE="${RATE:-0.10}"

mkdir -p results/dram_sweep

for GB in $DRAM_LIST; do
  for POL in $POLICIES; do
    TAG="dram${GB}g${TAG_SUFFIX:-}"
    OUT="$PROJ/results/dram_sweep/${TAG}_${POL}.json"
    if [ -f "$OUT" ]; then
      echo "### SKIP $TAG/$POL (already have $OUT)"
      continue
    fi
    echo
    echo "############################################################"
    echo "### SWEEP $TAG / $POL   $(date +%H:%M:%S)"
    echo "############################################################"
    # MAX_NUM_SEQS/BURST pass through from the environment: capping admission
    # is what puts requests in `Scheduler.waiting`, which is the only thing a
    # queue-aware policy can read. Identical for every policy in a sweep.
    DRAM_BYTES=$((GB * 1024 * 1024 * 1024)) RUN_TAG="$TAG" \
    MAX_NUM_SEQS="${MAX_NUM_SEQS:-}" BURST="${BURST:-1}" \
      ./run_baseline.sh "$POL" "$PORT" "$WORKLOAD" "$OUT"
    # Cool-down: the previous engine's teardown must fully release GPU memory
    # and unlink its /dev/shm region before the next one allocates 8.6GB.
    sleep 20
  done
done

echo
echo "=== SWEEP COMPLETE -- final RLKV-STATS per run ==="
SCRATCH=/tmp/claude-1004/-home-alisher-RL-KV/d96eea55-75ff-43b6-b237-51a2374861c6/scratchpad
for f in "$SCRATCH"/serve_*_dram*.log; do
  [ -f "$f" ] || continue
  echo "--- $(basename "$f")"
  grep -oE "RLKV-STATS.*" "$f" | tail -1
done
