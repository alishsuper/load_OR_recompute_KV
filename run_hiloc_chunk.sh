#!/usr/bin/env bash
# THE DECISIVE EXPERIMENT: does contiguity-preserving eviction beat LRU?
#
# m_single beat LRU on hit rate (29.4% vs a 28.8% anchor mean) and LOST 109ms
# of TTFT, because per-block scoring shatters prefixes: +23.7% load operations
# for +2.3% bytes. LRU avoids that by accident -- it evicts in age order, and
# blocks of one document share an age, so it removes whole prefixes and leaves
# survivors contiguous.
#
# chunk_belady_oracle keeps Belady's clairvoyance and changes ONLY the action
# granularity: it evicts contiguous RUNS, scored by their soonest-needed block.
# Same information, same workload, same window -- so any difference against the
# block oracle's measured 268ms is attributable to granularity alone.
#
# WHY THIS BEFORE ANY MORE RL WORK. A clairvoyant contiguity-preserving policy
# is the BEST CASE for the whole chunk-action direction. If it cannot beat LRU,
# no learned policy over that action space will either, and we learn it from one
# sweep instead of a quarter. If it beats the block oracle's 268ms, then Belady
# is not TTFT-optimal, the true ceiling is higher than measured, and chunk
# actions become the right thing for RL to search over.
#
# Reuses the trace recorded by the ceiling sweep rather than re-recording it:
# hashes reproduce across processes (PYTHONHASHSEED is pinned, verified in #27),
# and the ceiling run's recognition=1.000 proves this exact pairing works.
#
# Config is IDENTICAL to run_hiloc_ceiling.sh so b_chunk is directly comparable
# to that sweep's 268ms. Equilibrium protocol: warm-up arm discarded, anchors
# either side, per the non-linear drift finding.
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export CONCURRENCY="${CONCURRENCY:-8}"
export MAX_NUM_SEQS="${MAX_NUM_SEQS:-4}"
export TENSOR_PARALLEL=1
export SSD_BYTES="${SSD_BYTES:-9573236736}"    # 10,434 blocks = 8.8% of workingset
export DRAM_BYTES="${DRAM_BYTES:-4786618368}"  # 5,217 blocks
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"

WORKLOAD="${WORKLOAD:-$PROJ/data/workload/hiloc1200/requests.jsonl}"
TRACE="$PROJ/data/traces/hiloc1200.jsonl"
PORT="${PORT:-8055}"
OUT_DIR="$PROJ/results/hiloc_chunk"
mkdir -p "$OUT_DIR"

if [ ! -s "$TRACE" ]; then
  echo "!!! no trace at $TRACE -- the oracle arm would run as plain LRU"; exit 1
fi
echo "### reusing trace: $(wc -l < "$TRACE") requests"

run() {   # tag policy [envname envval]
  local tag="$1" pol="$2" en="${3:-}" ev="${4:-}"
  local out="$OUT_DIR/${tag}.json"
  if [ -f "$out" ]; then echo "### skipping $tag (exists)"; return 0; fi
  echo "############ $tag ($pol) ############"
  if [ -n "$en" ]; then
    env "$en=$ev" RUN_TAG="$tag" bash run_baseline.sh "$pol" "$PORT" "$WORKLOAD" "$out"
  else
    RUN_TAG="$tag" bash run_baseline.sh "$pol" "$PORT" "$WORKLOAD" "$out"
  fi
}

run cwarm   standard_lru || exit 1
run c1_lru  standard_lru || exit 1
run b_chunk chunk_belady_oracle RLKV_TRACE_IN "$TRACE" || exit 1
run c2_lru  standard_lru || exit 1

echo
echo "############ CHUNK-GRANULAR ORACLE ############"
echo "### equilibrium + oracle validity"
for s in cwarm:standard_lru c1_lru:standard_lru b_chunk:chunk_belady_oracle c2_lru:standard_lru; do
  t="${s%%:*}"; p="${s##*:}"
  printf '%-9s ' "$t"
  grep -ohE "RLKV-STATS.*" "$PROJ/logs/serve_${p}_${t}.log" 2>/dev/null | tail -1 \
    | tr ' ' '\n' | grep -E "^gpu_sm_mhz=|^q_busy=|^evict_calls=" | tr '\n' ' '
  grep -ohE "External prefix cache hit rate: [0-9.]+%" \
    "$PROJ/logs/serve_${p}_${t}.log" 2>/dev/null | tail -1
done
echo
grep -ohE "RLKV-ORACLE reqs.*" "$PROJ/logs/serve_chunk_belady_oracle_b_chunk.log" 2>/dev/null | tail -1
echo
echo "### paired TTFT"
.venv/bin/python3 analyze_paired.py \
  "$OUT_DIR/c1_lru.json" "$OUT_DIR/b_chunk.json" "$OUT_DIR/c2_lru.json"
echo
echo "  c1-c2 is residual drift; should be ~0 at equilibrium."
echo "  BLOCK-granular Belady on this exact config measured -268ms vs LRU."
echo "  > 268ms  -> granularity matters, Belady is NOT TTFT-optimal, and the"
echo "             true ceiling is higher than anything measured so far."
echo "  ~ 268ms  -> contiguity is a small lever; chunk actions still worth it"
echo "             for the ~45x cut in evict_calls (41.5ms tax -> ~1ms)."
echo "  < LRU    -> the whole chunk-action direction is closed."
