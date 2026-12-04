#!/bin/bash
# KVP-derived learned eviction on LLAMA, offline (CPU, niced; never touches the GPU chain).
# Stage 3 = imitation of the clairvoyant (DAgger); Stage 4 = RLOO (Plackett-Luce ranking,
# Gumbel-sort sampling, RLOO baseline -- ported from KVP's recipe). Trace is the pure
# tokenization of hiloc4800L (substrate-independent). Geometry = the live Llama config.
# Capture (of the LRU->Belady miss gap) is unit-free; ms pricing waits for the live
# Llama Belady ceiling (belady_v4 pair, Sun).
set -u
cd "$(dirname "$0")/.."
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 PYTHONPATH=.:tools
export RLKV_ENV_GPU_BLOCKS=4096 RLKV_ENV_DRAM_BLOCKS=8320 RLKV_ENV_TIER_BLOCKS=51200
LOG=logs/rl_llama/pipeline.log; : > $LOG
echo "$(date +%H:%M) stage 3 (imitation, 3 seeds)" >> $LOG
nice -n 19 .venv/bin/python3 tools/stage3_train.py --trace data/traces/derived/hiloc4800L.jsonl \
  --out models/llama_stage3 --seeds 0 1 2 --epochs 12 --dagger 1 >> $LOG 2>&1
BEST=$(.venv/bin/python3 -c "
import json,glob
r=[(json.load(open(f))['capture'],f) for f in glob.glob('models/llama_stage3/s*_result.json')]
print(max(r)[1].replace('_result',''))")
echo "$(date +%H:%M) stage 4 (RLOO) from $BEST" >> $LOG
nice -n 19 .venv/bin/python3 tools/rl_train2.py --trace data/traces/derived/hiloc4800L.jsonl \
  --init $BEST --rounds 12 --rollouts 4 --out models/llama_stage4 >> $LOG 2>&1
echo "$(date +%H:%M) === RL LLAMA OFFLINE COMPLETE ===" >> $LOG
