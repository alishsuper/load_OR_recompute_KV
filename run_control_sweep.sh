#!/usr/bin/env bash
# SAME-SESSION CONTROL for the learned arm's unexplained 71.6ms (task #38).
#
# On 2026-08-10 the learned arm came out -71.6ms vs LRU at t=-3.53, against a
# pre-registered expectation of no effect (offline capture 12.0-12.9% vs a
# 35-47% gate). Three things argued it was not a policy win: cache metrics
# identical to LRU's (461,636 vs 461,170 evicted; regret 0.356 both; hit rate
# 10.3% both), a gain that did not reach E2EL (71.6ms TTFT -> 12.7ms E2EL, so
# decode got ~59ms WORSE), and baselines recorded two days earlier.
#
# This sweep removes the third explanation and measures the second.
#
# PRE-SPECIFIED CONTRASTS -- written down BEFORE the run so nothing here is
# post-hoc. With 5 arms in the final table there are 10 pairs; only these four
# are being tested, the rest are context.
#
#   1. DRIFT       r2_standard_lru      vs  s1200_standard_lru   (2 days apart,
#                  same policy, same config -- ANY difference is run-level
#                  drift, and its size is the confound's magnitude)
#   2. POLICY      r2_learned_eviction  vs  r2_standard_lru      (same session)
#   3. REPEAT      r2_learned_eviction  vs  s1200_learned_eviction
#                  (no run-to-run variance estimate exists for this arm)
#   4. GAP         r2_bayesian_reuse    vs  r2_standard_lru      (the Bayesian
#                  arm has only ever run at n=200)
#
# DECISION RULE, also pre-specified:
#   - if (1) is comparable in size to 71.6ms  -> the original result was drift,
#     retract it.
#   - if (1) ~ 0 and (2) reproduces ~-70ms    -> the effect is real; hunt the
#     mechanism, starting with the TTFT/E2EL split.
#   - if (2) ~ 0                              -> the original was drift
#     regardless of what (1) shows.
#
# ORDER MATTERS. standard_lru runs FIRST and learned_eviction SECOND so the two
# arms of contrast (2) are ~31 minutes apart -- as tight as this rig allows.
# bayesian_reuse is last because it is the add-on, not the decisive arm.
#
# The 2026-08-08 results are the drift reference and MUST survive: this writes
# under a fresh s1200r2 tag and never touches them.
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export CONCURRENCY="${CONCURRENCY:-8}"
export MAX_NUM_SEQS="${MAX_NUM_SEQS:-4}"
export SSD_BYTES="${SSD_BYTES:-24772608000}"           # 27,000 blocks
export DRAM_BYTES="${DRAM_BYTES:-12386304000}"         # 13,500 blocks
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"  # 1.5GB
export RLKV_MODEL="${RLKV_MODEL:-$PROJ/models/stage1_v2/loo_loaded1200.json}"

WORKLOAD="${WORKLOAD:-$PROJ/data/workload/loaded1200/requests.jsonl}"
PORT="${PORT:-8055}"
OUT_DIR="$PROJ/results/settle1200"
TAG="s1200r2"

for f in standard_lru learned_eviction; do
  if [ ! -f "$OUT_DIR/s1200_${f}.json" ]; then
    echo "!!! missing $f from the original sweep -- it is the reference for"
    echo "!!! contrasts 1 and 3. Aborting before touching the GPU."
    exit 1
  fi
done

run_arm() {
  local policy="$1"
  local out="$OUT_DIR/${TAG}_${policy}.json"
  if [ -f "$out" ]; then
    echo "### skipping $policy (result exists at $out)"
    return 0
  fi
  echo "############ $policy [$TAG] ############"
  RUN_TAG="$TAG" bash run_baseline.sh "$policy" "$PORT" "$WORKLOAD" "$out"
}

run_arm standard_lru     || exit 1
run_arm learned_eviction || exit 1
run_arm bayesian_reuse   || exit 1

echo
echo "############ CONTROL SWEEP DONE ############"
echo "### run validity per arm ###"
for p in standard_lru learned_eviction bayesian_reuse; do
  printf '%-18s %s\n' "$p" \
    "$(grep -ohE 'q_busy=[0-9.]+ q_mean=[0-9.]+ q_max=[0-9]+' \
       "$PROJ/logs/serve_${p}_${TAG}.log" 2>/dev/null | tail -1)"
done
echo
echo "### cache metrics -- a real policy effect MUST show up here ###"
for p in standard_lru learned_eviction bayesian_reuse; do
  printf '%-18s ' "$p"
  grep -ohE "RLKV-STATS.*" "$PROJ/logs/serve_${p}_${TAG}.log" 2>/dev/null \
    | tail -1 | tr ' ' '\n' | grep -E "^evicted=|^regret_rate=|^prov_cov=" | tr '\n' ' '
  grep -ohE "External prefix cache hit rate: [0-9.]+%" \
    "$PROJ/logs/serve_${p}_${TAG}.log" 2>/dev/null | tail -1
done
echo
echo "### paired TTFT -- read contrasts 1-4 from the header, ignore the rest ###"
.venv/bin/python3 analyze_paired.py \
  "$OUT_DIR/${TAG}_standard_lru.json" \
  "$OUT_DIR/${TAG}_learned_eviction.json" \
  "$OUT_DIR/${TAG}_bayesian_reuse.json" \
  "$OUT_DIR/s1200_standard_lru.json" \
  "$OUT_DIR/s1200_learned_eviction.json"
