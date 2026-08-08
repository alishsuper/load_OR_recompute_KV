#!/usr/bin/env bash
# Does shrinking the GPU KV cache open up POLICY HEADROOM?
#
# WHY. Config A measured: total tiering benefit 0.170s, spread across all three
# policies 0.003s, our adapter overhead 0.026s. The RL agent would compete for
# a 0.003s slice while carrying ~9x that in overhead -- it cannot win. The
# cause is that the GPU prefix cache (123,008 tokens, ~29% of the working set)
# absorbs the hot set before the DRAM/SSD tiers see it, leaving them a cold
# tail where eviction order barely matters (external hit rate 14.5%).
#
# This sweep runs ONE policy across GPU cache sizes to answer the cheap
# question first -- does external hit rate rise? -- before spending a 3-policy
# sweep on a size that may not help. Non-bursty config so TTFT is readable
# rather than queue-dominated; 8GB DRAM tier as in Config A, so the ONLY
# variable is GPU cache size.
set -u
PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1
W="$PROJ/data/workload/short100/requests.jsonl"
POLICY="${POLICY:-standard_lru}"

# default(~6.6GB) is already measured; 3GB ~= 56k tokens; 1.5GB ~= 28k tokens.
for GB in 3 1.5; do
  BYTES=$(.venv/bin/python3 -c "print(int($GB*1024**3))")
  TAG="kv${GB}g"
  OUT="$PROJ/results/kv_sweep/${TAG}_${POLICY}.json"
  [ -f "$OUT" ] && { echo "### SKIP $TAG"; continue; }
  echo; echo "############ GPU KV CACHE ${GB}GB ($BYTES bytes) ############"
  DRAM_BYTES=8589934592 KV_CACHE_BYTES="$BYTES" RUN_TAG="$TAG" RATE=0.10 BURST=1 \
    ./run_baseline.sh "$POLICY" 8031 "$W" "$OUT"
  sleep 20
done
echo "############ KV CACHE SWEEP DONE ############"
