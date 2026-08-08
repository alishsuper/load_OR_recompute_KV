#!/usr/bin/env bash
# CALIBRATE THE INSTRUMENT BEFORE RUNNING THE EXPERIMENT.
#
# Run ONE policy TWICE at a candidate config and report the paired SE. That
# number is the smallest TTFT difference the config can resolve; if it is
# larger than the effect you are hunting, the sweep cannot succeed no matter
# what the policies do, and running it wastes hours.
#
# This project spent three sweeps in a regime it could not measure. The
# open-loop bursty config has a paired SE of 0.55s -- large enough that even
# tiering-vs-no-tiering (+1.11s, known real) came out non-significant. Ten
# minutes of calibration would have caught that.
#
# Reference points measured so far, all n=100:
#   unloaded open-loop, rate 0.10     paired SE 0.001-0.026s   <- usable
#   loaded open-loop, burst=16        paired SE 0.50-0.55s     <- unusable
#   two identical LRU runs, unloaded  diff 0.0013s, t=1.18     <- the floor
#
# Usage:  bash run_calibrate.sh [policy]
#         CONCURRENCY=8 MAX_NUM_SEQS=4 bash run_calibrate.sh
set -u

PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1

POLICY="${1:-standard_lru}"

# Load shape under test. Closed-loop is the point: open-loop bursts produce a
# queue whose DEPTH is random, and position within a burst is worth ~1.2s of
# TTFT, which is where the 0.55s SE comes from. With N workers pulling from one
# shared cursor, request i is always the i-th issued and its queue position is
# a property of the config rather than of a race.
#
# CONCURRENCY=8 against MAX_NUM_SEQS=4 targets a steady ~4 waiting requests --
# the depth at which analyze_policy_signal.py says PCR's look-ahead starts to
# pay (78.6% never-again vs LRU's 70.3%). At the depth our earlier runs
# actually had (q_max=1) it scores 73.8%, which is why PCR read as a null.
export CONCURRENCY="${CONCURRENCY:-8}"
export MAX_NUM_SEQS="${MAX_NUM_SEQS:-4}"

# Everything else is copied from the bounded sweep so the only difference
# against those results is the load shape.
export SSD_BYTES="${SSD_BYTES:-4294967296}"            # 4GiB = 4,681 blocks
export DRAM_BYTES="${DRAM_BYTES:-2147483648}"          # 2GiB = 2,340 blocks
export KV_CACHE_BYTES="${KV_CACHE_BYTES:-1610612736}"  # 1.5GB = 28,080 tokens

WORKLOAD="${WORKLOAD:-$PROJ/data/workload/short100/requests.jsonl}"
PORT="${PORT:-8053}"
OUT_DIR="$PROJ/results/calib"
TAG="${TAG:-c${CONCURRENCY}s${MAX_NUM_SEQS}}"
mkdir -p "$OUT_DIR"

for REP in a b; do
  OUT="$OUT_DIR/${TAG}_${POLICY}_${REP}.json"
  if [ -f "$OUT" ]; then
    echo "### skipping rep $REP (result exists)"
    continue
  fi
  echo "############ calibration rep $REP: $POLICY ############"
  RUN_TAG="calib_${TAG}_${REP}" \
    bash run_baseline.sh "$POLICY" "$PORT" "$WORKLOAD" "$OUT" || exit 1
done

echo "############ CALIBRATION DONE ############"
echo "### queue occupancy actually achieved (q_mean is the thing PCR reads) ###"
grep -ohE "q_busy=[0-9.]+ q_mean=[0-9.]+ q_max=[0-9]+" \
  "$PROJ"/logs/serve_${POLICY}_calib_${TAG}_*.log 2>/dev/null | tail -2
echo
echo "### paired SE between two IDENTICAL runs = this config's noise floor ###"
.venv/bin/python3 analyze_paired.py \
  "$OUT_DIR/${TAG}_${POLICY}_a.json" "$OUT_DIR/${TAG}_${POLICY}_b.json"
