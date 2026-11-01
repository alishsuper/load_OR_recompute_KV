#!/bin/bash
# Llama-2-7B TP=2 smoke5: clean 500-request no-warm baseline after the two
# fixes: (1) /dev/shm remounted to 150G -> per-rank CPU pool raised 40->65GiB;
# (2) prepare_store KeyError guard in rlkv_engine_ext.py so pool exhaustion
# degrades to allocation failures instead of EngineDead.
# Success = 500/500 ok, engine exits clean, unbiased TTFT number.
set -u
cd "$(dirname "$0")/.."

A='run_base'; while pgrep -f "${A}line.sh" > /dev/null 2>&1; do sleep 60; done
V='vllm '; while pgrep -f "${V}serve" > /dev/null 2>&1; do sleep 30; done
sleep 15

tools/cool_down.sh 45 1200 /dev/null   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
.venv/bin/python hw_etiquette.py || { echo "PREFLIGHT FAILED"; exit 1; }

echo "=== LLAMA TP=2 SMOKE5: 500-request baseline, 65GiB/rank pool + guard ==="
env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
  RLKV_MODEL="$PWD/models/llama-2-7b-hf" \
  RLKV_LIMIT=500 \
  SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
  RLKV_SCHED_POLICY=priority RLKV_IPHASES=83:8,13:1 RLKV_PAUSE_S=20 \
  RUN_TAG=bbL_smoke5 \
  bash run_baseline.sh standard_lru 8055 \
  "$PWD/data/workload/hiloc4800L/requests.jsonl" \
  "$PWD/results/prefetch_ceiling/bbL_smoke5.json" \
  > logs/bbL_smoke5.out 2>&1
RC=$?
echo "=== SMOKE EXIT $RC ==="
grep -E "GPU KV cache size|TENSOR PARALLEL|prepare_store guard|RLKV-STATS" logs/bbL_smoke5.out | tail -8
echo "--- guard firings + exhaustion evidence ---"
grep -c "prepare_store KeyError" logs/bbL_smoke5.out || echo "guard fired 0 times"
grep -c "cannot store chunks" logs/bbL_smoke5.out || echo "0 'cannot store chunks' warnings"
grep -E "EngineDead|KeyError" logs/bbL_smoke5.out | grep -v "prepare_store KeyError" | head -5
[ -s results/prefetch_ceiling/bbL_smoke5.json ] || { echo "SMOKE FAILED - no results"; exit 1; }

.venv/bin/python - <<'PY'
import json, math, statistics as st
d = json.load(open("results/prefetch_ceiling/bbL_smoke5.json"))
rows = d["results"]
ok = [r["ttft"] for r in rows if r.get("error") is None and r.get("ttft") is not None]
print(f"LLAMA SMOKE5: n={len(ok)}/{len(rows)} ok, "
      f"ttft mean {st.mean(ok):.3f} +/- {st.stdev(ok)/math.sqrt(len(ok)):.3f}  "
      f"(smoke2 unbiased ref was 7.958; smoke4 biased 6.132)")
m = d.get("offload_metrics", {})
for k, v in sorted(m.items()):
    if any(s in k for s in ("allocation_failure", "usage_perc", "store_bytes", "load_bytes")):
        print(f"  {k} = {v}")
PY
echo "=== LLAMA SMOKE5 DONE ==="
