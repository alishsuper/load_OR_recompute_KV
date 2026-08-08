#!/usr/bin/env bash
# The decisive Phase 1a experiment: is the simulated eviction headroom
# reachable inside the live engine?
#
# sim_tier_bound.py prices perfect play at 162ms/request over LRU at a
# 4,681-block tier (46.9ms once the live 256-block ranking window is applied).
# The bounded-tier sweep instead measured LRU ahead of both PCR and Bayesian.
# Either our policies are weak (RL has room) or the headroom cannot be reached
# in a two-tier inclusive hierarchy (no policy pays). A clairvoyant policy
# playing inside the real engine is the only thing that separates those.
#
# Two passes over the SAME workload, in this order:
#   1. standard_lru + RLKV_TRACE_OUT -- the comparison arm AND the recording.
#      Doing both in one run means the oracle's future describes exactly the
#      arm it is compared against.
#   2. belady_oracle + RLKV_TRACE_IN -- perfect knowledge, same everything else.
#
# Config is copied from run_bounded_sweep.sh verbatim. It must be, or the
# comparison measures the config difference. Cross-run block-hash stability
# comes from PYTHONHASHSEED in serve_env.sh; without it vLLM seeds NONE_HASH
# from os.urandom (kv_cache_utils.py:112) and the oracle goes blind. The
# `coverage` field printed at the end is the check on that -- read it before
# reading any TTFT number.
#
# Usage:  bash run_oracle_pair.sh              # full 100-request comparison
#         PROBE=1 bash run_oracle_pair.sh      # 32-request validation first
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

export SSD_BYTES="${SSD_BYTES:-4294967296}"            # 4GiB = 4,681 blocks
export DRAM_BYTES="${DRAM_BYTES:-2147483648}"          # 2GiB = 2,340 blocks
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"  # 1.5GB = 28,080 tokens

if [ "${PROBE:-0}" = "1" ]; then
  # Cheap end-to-end validation of the key space before committing ~40min.
  # A blind oracle is indistinguishable from a policy null in the TTFT numbers,
  # so this gate exists to fail loudly and early instead.
  WORKLOAD="${WORKLOAD:-$PROJ/data/workload/_probe32.jsonl}"
  export RATE="${RATE:-0.20}"
  OUT_DIR="$PROJ/results/oracle_probe"
  TAG="probe"
else
  WORKLOAD="${WORKLOAD:-$PROJ/data/workload/short100/requests.jsonl}"
  export RATE="${RATE:-0.10}"
  OUT_DIR="$PROJ/results/oracle"
  TAG="oracle"
fi

PORT="${PORT:-8052}"
TRACE_DIR="$PROJ/data/traces"
TRACE="$TRACE_DIR/${TAG}.jsonl"
mkdir -p "$OUT_DIR" "$TRACE_DIR"

# ---- pass 1: LRU, recording the future -------------------------------------
OUT_LRU="$OUT_DIR/${TAG}_standard_lru.json"
if [ -f "$OUT_LRU" ] && [ -s "$TRACE" ]; then
  echo "### skipping record pass (result + trace exist)"
else
  echo "############ pass 1/2: standard_lru (recording -> $TRACE) ############"
  rm -f "$TRACE"
  RUN_TAG="${TAG}_rec" RLKV_TRACE_OUT="$TRACE" \
    bash run_baseline.sh standard_lru "$PORT" "$WORKLOAD" "$OUT_LRU" || exit 1
fi

if [ ! -s "$TRACE" ]; then
  echo "!!! no trace recorded -- the arrival hook never fired. Aborting before"
  echo "!!! the oracle pass, which would silently run as plain LRU."
  exit 1
fi
echo "### trace: $(wc -l < "$TRACE") requests, $(du -h "$TRACE" | cut -f1)"

# ---- pass 2: the oracle, replaying it --------------------------------------
OUT_ORACLE="$OUT_DIR/${TAG}_belady_oracle.json"
if [ -f "$OUT_ORACLE" ]; then
  echo "### skipping oracle pass (result exists)"
else
  echo "############ pass 2/2: belady_oracle (replaying $TRACE) ############"
  RUN_TAG="${TAG}_rep" RLKV_TRACE_IN="$TRACE" \
    bash run_baseline.sh belady_oracle "$PORT" "$WORKLOAD" "$OUT_ORACLE" || exit 1
fi

echo "############ ORACLE PAIR DONE ############"
# `recognition` is the alignment metric: it must be ~100%, and `underrun_rate`
# ~0%. `informed` just tracks the workload's reuse rate -- a low value there is
# normal (most blocks are touched once) and says nothing about correctness.
echo "### trace health: recognition ~100% and underrun_rate ~0% or the ###"
echo "### comparison is invalid. informed= is NOT a health metric.     ###"
grep -ohE "RLKV-(ORACLE|ARRIVALS).*" \
  "$PROJ/logs/serve_belady_oracle_${TAG}_rep.log" 2>/dev/null | tail -3
echo
.venv/bin/python3 analyze_paired.py "$OUT_LRU" "$OUT_ORACLE"
