#!/bin/bash
# Llama-2-7B TP=2 full pair on hiloc4800L: no-warm baseline + oracle-b3 warm
# arm, same index-locked phase geometry as Qwen bb4 (83:8,13:1 + 20s dead
# window, lead 12, trough-only). Purpose: size the warming headroom on the
# big-KV (9x byte-rate) substrate for phase 4A, and capture PCIe DMA busy%
# for #37. Env = smoke5's validated recipe (65GiB/rank pools + store guard).
set -u
cd "$(dirname "$0")/.."

COMMON="CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
RLKV_MODEL=$PWD/models/llama-2-7b-hf \
SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
RLKV_SCHED_POLICY=priority RLKV_IPHASES=83:8,13:1 RLKV_PAUSE_S=20"
WL="$PWD/data/workload/hiloc4800L/requests.jsonl"

# --- sampler: fs tier + shm + PCIe rx/tx every 30s while an engine runs ---
(
  : > logs/bbL_pair_sampler.log
  V='vllm '
  for i in $(seq 1 1000); do
    if pgrep -f "${V}serve" > /dev/null 2>&1; then
      B=$(du -sm data/ssd_tier 2>/dev/null | cut -f1)
      S=$(df --output=used -BG /dev/shm | tail -1 | tr -dc 0-9)
      P=$(nvidia-smi dmon -s t -c 1 2>/dev/null | tail -2 | awk '{printf "gpu%s_rx=%s tx=%s ", $1, $2, $3}')
      echo "$(date +%H:%M:%S) fs_MB=${B:-0} shm_G=${S:-0} $P" >> logs/bbL_pair_sampler.log
    fi
    sleep 30
  done
) &
SAMPLER=$!

# --- watchdog: engine dead + client still running (2 consecutive checks
# 30s apart) => kill the client so the leg fails fast instead of grinding
# out hours against a dead server. Engine always outlives the client in a
# healthy leg (run_baseline tears down AFTER the client exits), so this
# only ever fires post-crash.
(
  V='vllm '; B='bench_cl'; STRIKES=0
  for i in $(seq 1 1000); do
    sleep 30
    CPID=$(pgrep -f "${B}ient.py" | head -1)
    if [ -n "$CPID" ] && ! pgrep -f "${V}serve" > /dev/null 2>&1; then
      STRIKES=$((STRIKES+1))
      if [ "$STRIKES" -ge 2 ]; then
        echo "$(date +%H:%M:%S) WATCHDOG: engine dead, killing client $CPID" \
          >> logs/bbL_pair_sampler.log
        kill -TERM "$CPID" 2>/dev/null
        STRIKES=0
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
echo "=== LEG 0: bbL_nowarm (4800 reqs) ==="
env $COMMON RUN_TAG=bbL_nowarm \
  bash run_baseline.sh standard_lru 8055 "$WL" \
  "$PWD/results/prefetch_ceiling/bbL_nowarm.json" \
  > logs/bbL_nowarm.out 2>&1
echo "=== LEG 0 EXIT $? ==="
grep -c "prepare_store KeyError" logs/bbL_nowarm.out || echo "guard fired 0x (leg0)"
[ -s results/prefetch_ceiling/bbL_nowarm.json ] || { echo "LEG0 FAILED"; exit 1; }

.venv/bin/python hw_etiquette.py || { echo "PREFLIGHT FAILED (oracle)"; exit 1; }
echo "=== LEG 1: bbL_b3_oracle ==="
env $COMMON RUN_TAG=bbL_b3_oracle \
  RLKV_WARM_TROUGH_ONLY=1 RLKV_WARM_LEAD=12 RLKV_WARM_PRIORITY=-1 \
  RLKV_WARM_INDICES="$PWD/logs/warm_sel_bbL_b3_oracle.json" \
  RLKV_WARM_SIDECAR="$PWD/logs/warm_bbL_b3_oracle.json" \
  bash run_baseline.sh standard_lru 8055 "$WL" \
  "$PWD/results/prefetch_ceiling/bbL_b3_oracle.json" \
  > logs/bbL_b3_oracle.out 2>&1
echo "=== LEG 1 EXIT $? ==="
grep -c "prepare_store KeyError" logs/bbL_b3_oracle.out || echo "guard fired 0x (leg1)"
[ -s results/prefetch_ceiling/bbL_b3_oracle.json ] || { echo "LEG1 FAILED"; exit 1; }

echo "=== BBL PAIR FINISHED ==="
PYTHONPATH=. .venv/bin/python tools/analyze_bb3.py \
  results/prefetch_ceiling/bbL_b3_oracle.json \
  results/prefetch_ceiling/bbL_nowarm.json \
  logs/warm_sel_bbL_b3_oracle.json \
  logs/warm_bbL_b3_oracle.json
echo "--- baseline summary ---"
.venv/bin/python - <<'PY'
import json, math, statistics as st
for tag in ("bbL_nowarm", "bbL_b3_oracle"):
    rows = json.load(open(f"results/prefetch_ceiling/{tag}.json"))["results"]
    ok = [r["ttft"] for r in rows if r.get("error") is None and r.get("ttft") is not None]
    print(f"{tag}: n={len(ok)}/{len(rows)} ttft {st.mean(ok):.3f} +/- "
          f"{st.stdev(ok)/math.sqrt(len(ok)):.3f}")
PY
echo "--- sampler tail (DMA + tier) ---"
tail -12 logs/bbL_pair_sampler.log
