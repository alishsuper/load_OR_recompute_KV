#!/usr/bin/env bash
# Three-policy comparison with BOTH tiers bounded.
#
# This is the first run in the project where policy choice can affect hit RATE
# rather than only hit LATENCY. Phase 1 ran against vLLM's stock unbounded
# filesystem tier, which accumulated the entire working set (23GB / 26,183
# files), so a DRAM eviction only ever demoted a hit from DRAM speed to SSD
# speed -- and all three policies landed within 0.003s of each other.
#
# SIZING comes from sim_tier_bound.py. Because vLLM cascades every primary
# store to ALL secondary tiers (manager.py:12), caching is INCLUSIVE: the SSD
# holds a superset of DRAM, so SSD capacity IS the total effective capacity,
# not DRAM+SSD. 4,681 blocks is where the LRU-to-Belady gap peaks at 9,067
# blocks = 162ms/request. DRAM sits inside that as the fast subset.
#
# Verified on a 32-request probe before committing the hour: SSD loads=944
# (the 2GB+2GB sizing gave loads=0 because SSD mirrored DRAM exactly),
# evict_short=0, external hit rate 9.4% and still climbing.
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1
OUT_DIR="$PROJ/results/bounded"
mkdir -p "$OUT_DIR"

export SSD_BYTES="${SSD_BYTES:-4294967296}"     # 4GiB = 4,681 blocks
export DRAM_BYTES="${DRAM_BYTES:-2147483648}"   # 2GiB = 2,340 blocks
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"  # 1.5GB = 28,080 tokens
export RATE="${RATE:-0.10}"
export RUN_TAG="${RUN_TAG:-bounded}"

WORKLOAD="${WORKLOAD:-$PROJ/data/workload/short100/requests.jsonl}"
PORT="${PORT:-8051}"

for POLICY in standard_lru pcr_lookahead_lru bayesian_reuse; do
  OUT="$OUT_DIR/bounded_${POLICY}.json"
  if [ -f "$OUT" ]; then
    echo "### skipping $POLICY (result exists)"
    continue
  fi
  echo "############ $POLICY ############"
  RUN_TAG="${RUN_TAG}_${POLICY}" bash run_baseline.sh "$POLICY" "$PORT" "$WORKLOAD" "$OUT"
done

echo "############ BOUNDED SWEEP DONE ############"
