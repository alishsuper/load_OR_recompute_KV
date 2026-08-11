#!/usr/bin/env bash
# THE EXPERIMENT THE PROJECT HAS BEEN BUILDING TOWARD: does offline capture
# translate to a live TTFT win?
#
# This is a test of the SIMULATOR as much as of the policy. Offline capture has
# been checked against live behaviour exactly once -- on loaded1200, where 12%
# offline capture produced a live hit rate of 10.2% against LRU's 10.3%, i.e.
# slightly WORSE. Every plan in this project rests on capture numbers from a
# model that has been optimistic on the only occasion it was tested.
#
# WHAT IS DIFFERENT NOW
#   * workload: hiloc1200, ceiling 268ms measured (loaded1200 was 98.2ms)
#   * measurement: equilibrium protocol, drift down to 15.6ms ns
#   * policy: 85.7us/ranking, down from 195.7us
#   * features: provenance wired live (#36), prov_cov=1.000 confirmed
#
# TWO MODELS, BOTH HELD OUT with respect to hiloc1200. Seed 2 of three, which
# is the MEDIAN seed for both arms -- not the best -- so this is not cherry-picked.
#
#   single_short100   trained on short100@18% ONLY       offline 54.7% (sd 4.0)
#   loo_hiloc1200     trained on the other 4 workloads   offline 37.9% (sd 3.4)
#
# Training on MORE workloads transfers WORSE, which is worth confirming live:
# short100's median reuse distance is 13 and hiloc1200's is 38, while the LOO
# pool averages in loaded1200 at 150 and dilutes the signal.
#
# PREDICTED, stated before the run so it cannot be rationalised after:
#   arm              gross            - tax      net     vs 62-86ms threshold
#   single_short100  0.547 x 268 =147  41.5     105ms    clears
#   loo_hiloc1200    0.379 x 268 =102  41.5      60ms    just below
#
# THE VETO: cache metrics decide. A TTFT difference with no matching change in
# hit rate or regret is an artifact -- this project has produced three and
# retracted all three. If hit rate does not move, the latency number is noise
# regardless of its t-statistic.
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
PORT="${PORT:-8055}"
OUT_DIR="$PROJ/results/hiloc_learned"
M_SINGLE="$PROJ/models/hiloc_capture/s2/single_short100.json"
M_LOO="$PROJ/models/hiloc_capture/s2/loo_hiloc1200.json"
mkdir -p "$OUT_DIR"

for m in "$M_SINGLE" "$M_LOO"; do
  [ -f "$m" ] || { echo "!!! missing checkpoint $m"; exit 1; }
done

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

# Warm-up arm brings the GPU to thermal equilibrium and is DISCARDED. The
# five-arm sweep showed drift is non-linear, so detrending between anchors is
# unsafe; measuring in the flat region removes the confound by construction.
run warmup  standard_lru || exit 1
run a1_lru  standard_lru || exit 1
run m_single learned_eviction RLKV_MODEL "$M_SINGLE" || exit 1
run m_loo    learned_eviction RLKV_MODEL "$M_LOO"    || exit 1
run a2_lru  standard_lru || exit 1

echo
echo "############ LIVE LEARNED-POLICY RESULT ############"
echo "### equilibrium check -- clocks flat across measured arms?"
for s in warmup:standard_lru a1_lru:standard_lru m_single:learned_eviction \
         m_loo:learned_eviction a2_lru:standard_lru; do
  t="${s%%:*}"; p="${s##*:}"
  printf '%-10s ' "$t"
  grep -ohE "RLKV-STATS.*" "$PROJ/logs/serve_${p}_${t}.log" 2>/dev/null | tail -1 \
    | tr ' ' '\n' | grep -E "^gpu_sm_mhz=|^gpu_temp=|^q_busy=" | tr '\n' ' '
  echo
done
echo
echo "### THE VETO -- cache metrics. No movement here means no result."
for s in a1_lru:standard_lru m_single:learned_eviction m_loo:learned_eviction \
         a2_lru:standard_lru; do
  t="${s%%:*}"; p="${s##*:}"
  printf '%-10s ' "$t"
  grep -ohE "External prefix cache hit rate: [0-9.]+%" \
    "$PROJ/logs/serve_${p}_${t}.log" 2>/dev/null | tail -1 | tr -d '\n'
  printf '  '
  grep -ohE "RLKV-STATS.*" "$PROJ/logs/serve_${p}_${t}.log" 2>/dev/null | tail -1 \
    | tr ' ' '\n' | grep -E "^regret_rate=|^evict_calls=|^prov_cov=" | tr '\n' ' '
  echo
done
echo
echo "### paired TTFT"
.venv/bin/python3 analyze_paired.py \
  "$OUT_DIR/a1_lru.json" "$OUT_DIR/m_single.json" \
  "$OUT_DIR/m_loo.json" "$OUT_DIR/a2_lru.json"
echo
echo "  Read a1-a2 FIRST: residual drift, should be ~0 at equilibrium."
echo "  Then each model against the mean of the two anchors."
echo "  Offline predicted: single 105ms net, loo 60ms net. Belady got 268ms."
echo "  A live/offline ratio well below 1 means the SIMULATOR is the problem,"
echo "  which invalidates the capture-based reasoning used throughout."
