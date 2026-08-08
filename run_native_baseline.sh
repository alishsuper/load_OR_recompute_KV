#!/usr/bin/env bash
# Phase 1a's missing baseline: native vLLM, GPU prefix cache only, NO tiering.
#
# Two configs, because the project's runs span two regimes and the bound
# matters in both:
#   A) non-bursty, no admission cap  -- comparable to the 8GB Phase 1 table
#   B) bursty + --max-num-seqs 4     -- comparable to every 2GB sweep
#
# If tiered TTFT is not clearly better than native here, then no policy over
# tiering can win on TTFT on this workload, and the RL work needs a different
# workload before it is worth training. See "THE METRIC PROBLEM" in the spec.
set -u
PROJ=/home/alisher/RL_KV
cd "$PROJ" || exit 1
W="$PROJ/data/workload/short100/requests.jsonl"

echo "############ A: native, non-bursty (Phase 1 config) ############"
NO_TIERING=1 RUN_TAG=native_a RATE=0.10 BURST=1 \
  ./run_baseline.sh native 8021 "$W" "$PROJ/results/native_nonbursty.json"
sleep 20

echo "############ B: native, bursty + max-num-seqs 4 (sweep config) ############"
NO_TIERING=1 RUN_TAG=native_b MAX_NUM_SEQS=4 BURST=16 RATE=0.10 \
  ./run_baseline.sh native 8022 "$W" "$PROJ/results/native_bursty.json"
echo "############ NATIVE BASELINES DONE ############"
