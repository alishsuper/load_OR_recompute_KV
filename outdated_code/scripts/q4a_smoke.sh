#!/bin/bash
# 4A step-2 mechanics smoke on Qwen TP=1: 500 requests under the stochastic
# schedule (q4a_s41), two arms -- trough then clair -- with a settle gap
# between engine starts (the leg-1 TP init race lesson). Validates: schedule
# executes under a real engine, pauses open once, policy observables logged,
# clair fires late-in-pause while trough fires at entry.
set -u
cd "$(dirname "$0")/.."

settle() {
  V='vllm '
  while pgrep -f "${V}serve" > /dev/null 2>&1; do sleep 10; done
  for i in $(seq 1 60); do
    M0=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 0)
    M1=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i 1)
    [ "$M0" -lt 200 ] && [ "$M1" -lt 200 ] && break
    sleep 10
  done
  sleep 30
}

COMMON="CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=1 \
SSD_BYTES=9573236736 DRAM_BYTES=4786618368 KV_CACHE_BYTES=4294967296 \
RLKV_SCHED_POLICY=priority \
RLKV_SCHED_FILE=$PWD/data/sched/q4a_s41.json \
RLKV_WARM_INDICES=$PWD/logs/warm_sel_q4a.json \
RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12"
WL="/home/alisher/.claude/jobs/2bfd88a5/tmp/q4a_reqs.jsonl"

for ARM in trough clair; do
  if [ "$ARM" = "clair" ]; then
    POL="clair:$PWD/data/sched/q4a_s41.json:12"
  else
    POL="trough"
  fi
  settle
  tools/cool_down.sh 45 1200 /dev/null   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py || { echo "PREFLIGHT FAILED ($ARM)"; exit 1; }
  echo "=== Q4A SMOKE ARM: $ARM ==="
  env $COMMON RUN_TAG="q4a_$ARM" RLKV_WARM_POLICY="$POL" \
    RLKV_WARM_SIDECAR="$PWD/logs/warm_q4a_${ARM}.json" \
    bash run_baseline.sh standard_lru 8055 "$WL" \
    "$PWD/results/prefetch_ceiling/q4a_${ARM}.json" \
    > "logs/q4a_${ARM}.out" 2>&1
  echo "=== ARM $ARM EXIT $? ==="
  [ -s "results/prefetch_ceiling/q4a_${ARM}.json" ] || { echo "$ARM FAILED"; exit 1; }
done

echo "=== SMOKE VERIFICATION ==="
.venv/bin/python - <<'PY'
import json, statistics as st
for arm in ("trough", "clair"):
    rows = json.load(open(f"results/prefetch_ceiling/q4a_{arm}.json"))["results"]
    ok = [r for r in rows if r.get("error") is None and r.get("ttft") is not None]
    side = json.load(open(f"logs/warm_q4a_{arm}.json"))
    fired_ok = sum(1 for r in side if r["ok"])
    prem = [r["obs"]["pause_remaining"] for r in side
            if r.get("obs", {}).get("in_pause")]
    print(f"{arm:<7} reqs {len(ok)}/{len(rows)} ok | warms {fired_ok}/{len(side)} ok | "
          f"in-pause fires {len(prem)}, pause_remaining p50 "
          f"{st.median(prem) if prem else -1:.1f}s")
    assert all("obs" in r and "policy" in r for r in side), f"{arm}: obs missing"
print("EXPECT: clair's pause_remaining p50 <= 12; trough's larger (fires at entry).")
PY
echo "=== Q4A SMOKE DONE ==="
