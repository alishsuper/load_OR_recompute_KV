#!/bin/bash
# Leg 1 only: bbL_b3_oracle warm arm on hiloc4800L. Run AFTER bbL_nowarm.json
# exists (paired analysis needs it). Same env as bbL_pair.sh leg 1.
set -u
cd "$(dirname "$0")/.."

[ -s results/prefetch_ceiling/bbL_nowarm.json ] || { echo "no leg-0 baseline"; exit 1; }

COMMON="CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
RLKV_MODEL=$PWD/models/llama-2-7b-hf \
SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
RLKV_SCHED_POLICY=priority RLKV_IPHASES=83:8,13:1 RLKV_PAUSE_S=20"
WL="$PWD/data/workload/hiloc4800L/requests.jsonl"

# sampler + watchdog (same as bbL_pair.sh)
(
  : > logs/bbL_leg1_sampler.log
  V='vllm '
  for i in $(seq 1 1000); do
    if pgrep -f "${V}serve" > /dev/null 2>&1; then
      B=$(du -sm data/ssd_tier 2>/dev/null | cut -f1)
      P=$(nvidia-smi dmon -s t -c 1 2>/dev/null | tail -2 | awk '{printf "gpu%s_rx=%s tx=%s ", $1, $2, $3}')
      echo "$(date +%H:%M:%S) fs_MB=${B:-0} $P" >> logs/bbL_leg1_sampler.log
    fi
    sleep 30
  done
) &
SAMPLER=$!
(
  V='vllm '; B='bench_cl'; STRIKES=0
  for i in $(seq 1 1000); do
    sleep 30
    CPID=$(pgrep -f "${B}ient.py" | head -1)
    if [ -n "$CPID" ] && ! pgrep -f "${V}serve" > /dev/null 2>&1; then
      STRIKES=$((STRIKES+1))
      if [ "$STRIKES" -ge 2 ]; then
        echo "$(date +%H:%M:%S) WATCHDOG: engine dead, killing client $CPID" \
          >> logs/bbL_leg1_sampler.log
        kill -TERM "$CPID" 2>/dev/null; STRIKES=0
      fi
    else
      STRIKES=0
    fi
  done
) &
WATCHDOG=$!
trap 'kill $SAMPLER $WATCHDOG 2>/dev/null' EXIT

tools/cool_down.sh 45 1200 /dev/null   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py || { echo "PREFLIGHT FAILED"; exit 1; }
echo "=== LEG 1: bbL_b3_oracle ==="
env $COMMON RUN_TAG=bbL_b3_oracle \
  RLKV_WARM_TROUGH_ONLY=1 RLKV_WARM_LEAD=12 RLKV_WARM_PRIORITY=-1 \
  RLKV_WARM_INDICES="$PWD/logs/warm_sel_bbL_b3_oracle.json" \
  RLKV_WARM_SIDECAR="$PWD/logs/warm_bbL_b3_oracle.json" \
  bash run_baseline.sh standard_lru 8055 "$WL" \
  "$PWD/results/prefetch_ceiling/bbL_b3_oracle.json" \
  > logs/bbL_b3_oracle.out 2>&1
echo "=== LEG 1 EXIT $? ==="
grep -c "prepare_store KeyError" logs/bbL_b3_oracle.out || echo "keyerror-guard 0x"
grep -c "store-state corruption" logs/bbL_b3_oracle.out || echo "storejobs-guard 0x"
[ -s results/prefetch_ceiling/bbL_b3_oracle.json ] || { echo "LEG1 FAILED"; exit 1; }

echo "=== BBL PAIR ANALYSIS ==="
PYTHONPATH=. .venv/bin/python tools/analyze_bb3.py \
  results/prefetch_ceiling/bbL_b3_oracle.json \
  results/prefetch_ceiling/bbL_nowarm.json \
  logs/warm_sel_bbL_b3_oracle.json \
  logs/warm_bbL_b3_oracle.json
.venv/bin/python - <<'PY'
import json, math, statistics as st
for tag in ("bbL_nowarm", "bbL_b3_oracle"):
    rows = json.load(open(f"results/prefetch_ceiling/{tag}.json"))["results"]
    ok = [r["ttft"] for r in rows if r.get("error") is None and r.get("ttft") is not None]
    print(f"{tag}: n={len(ok)}/{len(rows)} ttft {st.mean(ok):.3f} +/- "
          f"{st.stdev(ok)/math.sqrt(len(ok)):.3f}")
PY
