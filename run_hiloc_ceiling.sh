#!/usr/bin/env bash
# STEP 2: the eviction ceiling in the HIGH-LOCALITY regime.
#
# WHY A NEW WORKLOAD. Every powered live experiment so far ran on loaded1200 --
# median reuse distance 150 requests, against PCR's 2-16 look-ahead horizon.
# That is the workload with the LEAST policy headroom, chosen for statistical
# power and not for signal. hiloc1200 keeps n=1200 but has median distance 38
# with 29.8% of reuses inside a 16-request horizon (loaded1200: 2.5% inside 8).
#
#   requests 1,200   touches 506,552   unique 118,579   reuse 0.766
#   working set 101.3 GB   tier at 8.8% = 10,434 blocks = 8.9 GB
#
# The tier is sized at 8.8% of the working set because sim_tier_bound.py shows
# the LRU->Belady gap PEAKS near 10-20% and collapses past ~50%: too small and
# everything misses regardless of policy, too large and eviction never binds.
# 8.9GB here is NOT a scaled-down version of loaded1200's 24.2GB -- it is the
# same RATIO applied to a smaller working set, which is what matters.
#
# EQUILIBRIUM PROTOCOL, replacing detrending. The five-arm sweep showed drift
# is NON-LINEAR (segments +114.2ms then -29.8ms, difference t=-4.28), so
# interpolating a baseline between anchors is unsafe. Instead: burn one arm to
# bring the GPU to thermal equilibrium, discard it, and measure in the flat
# region. The warm-up arm doubles as the trace recorder for the oracle, so it
# costs nothing extra.
#
#   warmup   standard_lru   DISCARDED; records the trace
#   A1       standard_lru   anchor
#   B        belady_oracle  the ceiling
#   A2       standard_lru   anchor
#
# READ IN THIS ORDER:
#   1. gpu_sm_mhz per arm -- clocks must be flat, or the warm-up was too short.
#   2. A2 - A1 -- residual drift. Should be ~0. If it is large the equilibrium
#      assumption failed and nothing below is interpretable.
#   3. Belady vs the anchors -- the ceiling.
#   4. Cache metrics -- a real effect MUST move hit rate or regret.
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export CONCURRENCY="${CONCURRENCY:-8}"
export MAX_NUM_SEQS="${MAX_NUM_SEQS:-4}"
export TENSOR_PARALLEL=1        # TP=2 rejected: 1.15x throughput, no NVLink
export SSD_BYTES="${SSD_BYTES:-9573236736}"    # 10,434 blocks = 8.8% of workingset
export DRAM_BYTES="${DRAM_BYTES:-4786618368}"  # 5,217 blocks, half the tier
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"   # 1.5GB, unchanged

WORKLOAD="${WORKLOAD:-$PROJ/data/workload/hiloc1200/requests.jsonl}"
TRACE="$PROJ/data/traces/hiloc1200.jsonl"
PORT="${PORT:-8055}"
OUT_DIR="$PROJ/results/hiloc_ceiling"
mkdir -p "$OUT_DIR" "$PROJ/data/traces"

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

# Only clear the trace when the arm that records it will actually run, or a
# resume deletes it and then skips the recorder (learned in the TP=2 script).
if [ ! -f "$OUT_DIR/warmup.json" ]; then rm -f "$TRACE"; fi

run warmup standard_lru RLKV_TRACE_OUT "$TRACE" || exit 1
if [ ! -s "$TRACE" ]; then
  echo "!!! no trace recorded -- the oracle arm would run as plain LRU"; exit 1
fi
echo "### trace: $(wc -l < "$TRACE") requests"
run a1_lru standard_lru      || exit 1
run b_oracle belady_oracle RLKV_TRACE_IN "$TRACE" || exit 1
run a2_lru standard_lru      || exit 1

echo
echo "############ HILOC CEILING ############"
echo "### 1. equilibrium check -- clocks must be flat across measured arms"
for s in warmup:standard_lru a1_lru:standard_lru b_oracle:belady_oracle a2_lru:standard_lru; do
  t="${s%%:*}"; p="${s##*:}"
  printf '%-10s ' "$t"
  grep -ohE "RLKV-STATS.*" "$PROJ/logs/serve_${p}_${t}.log" 2>/dev/null | tail -1 \
    | tr ' ' '\n' | grep -E "^gpu_temp=|^gpu_sm_mhz=|^gpu_watt=|^q_busy=" | tr '\n' ' '
  echo
done
echo
echo "### 4. cache metrics -- the veto"
for s in a1_lru:standard_lru b_oracle:belady_oracle a2_lru:standard_lru; do
  t="${s%%:*}"; p="${s##*:}"
  printf '%-10s ' "$t"
  grep -ohE "External prefix cache hit rate: [0-9.]+%" "$PROJ/logs/serve_${p}_${t}.log" \
    2>/dev/null | tail -1 | tr -d '\n'
  printf '  '
  grep -ohE "RLKV-STATS.*" "$PROJ/logs/serve_${p}_${t}.log" 2>/dev/null | tail -1 \
    | tr ' ' '\n' | grep -E "^regret_rate=|^evicted=" | tr '\n' ' '
  echo
done
echo
grep -ohE "RLKV-ORACLE reqs.*" "$PROJ/logs/serve_belady_oracle_b_oracle.log" 2>/dev/null | tail -1
echo
echo "### 2 & 3. residual drift, then the ceiling"
.venv/bin/python3 analyze_paired.py \
  "$OUT_DIR/a1_lru.json" "$OUT_DIR/b_oracle.json" "$OUT_DIR/a2_lru.json"
echo
echo "  A2-A1 is residual drift; it should be ~0 at equilibrium."
echo "  Belady vs the anchors is the ceiling. loaded1200 gave 98.2ms."
echo "  A materially larger ceiling here means the regime lever is real and"
echo "  the capture gate drops from 48-81% toward 24-40%."
