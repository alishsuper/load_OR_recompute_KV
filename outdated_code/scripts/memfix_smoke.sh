#!/bin/bash
# Smoke for the in-memory batch_lookup fix: 500 requests, Llama TP=2,
# stochastic schedule. Green = SSD tier ALIVE end-to-end:
#   mem_lookups > 0 in RLKV-SSD stats (override active)
#   loads > 0 (hits actually served from the tier)
#   async-lookup timeouts ~ 0 (no backlog)
#   checkpoint partial file appears mid-run
set -u
cd "$(dirname "$0")/.."
V='vllm '
while pgrep -f "${V}serve" > /dev/null 2>&1; do sleep 10; done
tools/cool_down.sh 45 1200 /dev/null   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py || { echo "PREFLIGHT FAILED"; exit 1; }

env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL=$PWD/models/llama-2-7b-hf RLKV_LIMIT=500 \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
  RLKV_CHECKPOINT_EVERY=100 RUN_TAG=memfix_smoke \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/memfix_smoke.json" \
  > logs/memfix_smoke.out 2>&1
echo "=== SMOKE EXIT $? ==="
L=logs/serve_standard_lru_memfix_smoke.log
grep -oE "mem_lookups=[0-9]+" $L | tail -1
grep "RLKV-SSD" $L | tail -1 | grep -oE "stores=[0-9]+|loads=[0-9]+"
echo "timeout guard firings (want ~0):"
grep "async-lookup timeout #" $L | tail -1 || echo "  none"
ls results/prefetch_ceiling/memfix_smoke.json.partial.json 2>/dev/null \
  && echo "checkpoint file appeared" || echo "NO checkpoint file"
.venv/bin/python - <<'PY'
import json, math, statistics as st
d = json.load(open("results/prefetch_ceiling/memfix_smoke.json"))["results"]
ok = [r["ttft"] for r in d if r.get("error") is None and r.get("ttft") is not None]
print(f"n={len(ok)}/{len(d)} ttft {st.mean(ok):.3f} +/- {st.stdev(ok)/math.sqrt(len(ok)):.3f}")
PY
echo "=== MEMFIX SMOKE DONE ==="
