#!/bin/bash
# v4 EXTENSION B: re-run of the claim-1 arms after the inert-bypass defect.
# bypass_v4 (08-22 12:52-15:45) ran with RLKV_TIER_READ_BYPASS=1 but the v4 sync
# lookup() ignored the flag (sync_hits == loads == baseline) -> banked as none_v4_aa.
# Fixed in bounded_fs_tier.lookup() with tests/test_v4_tier.TestReadBypassOnSyncPath.
set -u
cd "$(dirname "$0")/.."
LOG=logs/v4_ext_b_chain.log
say() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
: > $LOG
say "v4 ext B: bypass flag now honoured on the sync lookup path (fix 08-22 15:50)"
say "v4 core done"
run() { # tag extra
  ARM=$1; EXTRA=${2:-}
  V='vllm '; while pgrep -f "${V}serve" >/dev/null 2>&1; do sleep 10; done; sleep 90
  tools/cool_down.sh 45 1200 "$LOG"   # 08-30: every arm starts from a cool drive (<= 45 C, at most 20 min)
  .venv/bin/python hw_etiquette.py >> $LOG 2>&1 || { say "PREFLIGHT FAILED"; exit 1; }
  echo "=== $ARM START $(date +%H:%M) ===" >> $LOG
  ( LAST=-1; ST=0; B='bench_cl'
    for i in $(seq 1 250); do sleep 300
      S=logs/serve_standard_lru_${ARM}.log; [ -f "$S" ] || continue
      N=$(grep -c "200 OK" "$S" 2>/dev/null || echo 0)
      if pgrep -f "${B}ient.py" >/dev/null 2>&1 && pgrep -f "${V}serve" >/dev/null 2>&1 \
         && [ "$N" -gt 0 ] && [ "$N" = "$LAST" ]; then
        ST=$((ST+1)); [ "$ST" -ge 3 ] && { say "$ARM WEDGED"; pkill -TERM -f "${B}ient.py"; ST=0; }
      else ST=0; fi; LAST=$N
    done ) & WD=$!
  env CONCURRENCY=8 MAX_NUM_SEQS=4 TENSOR_PARALLEL=2 \
    RLKV_MODEL=$PWD/models/llama-2-7b-hf \
    SSD_BYTES=429496729600 DRAM_BYTES=69793218560 KV_CACHE_BYTES=17179869184 \
    RLKV_SCHED_POLICY=priority RLKV_SCHED_FILE=$PWD/data/sched/stoch_a.json \
    RLKV_CHECKPOINT_EVERY=200 $EXTRA RUN_TAG="$ARM" \
    bash run_baseline.sh standard_lru 8055 \
    "$PWD/data/workload/hiloc4800L/requests.jsonl" \
    "$PWD/results/prefetch_ceiling/${ARM}.json" >> "logs/${ARM}.out" 2>&1
  say "$ARM exit $?"
  kill $WD 2>/dev/null
  if [ ! -s "results/prefetch_ceiling/${ARM}.json" ] && [ -s "results/prefetch_ceiling/${ARM}.json.partial.json" ]; then
    .venv/bin/python -c "
import json, statistics as st
rows=json.load(open('results/prefetch_ceiling/${ARM}.json.partial.json'))['results']
ok=[r for r in rows if r.get('error') is None and r.get('ttft') is not None]
json.dump({'summary':{'label':'standard_lru','n_requests':len(rows),'n_ok':len(ok),
  'ttft_mean':st.mean([r['ttft'] for r in ok]),'SALVAGED':True},'results':rows},
  open('results/prefetch_ceiling/${ARM}.json','w'))" >> $LOG 2>&1
  fi
}
run bypass_v4b   "RLKV_TIER_READ_BYPASS=1"
run combined_v4b "RLKV_TIER_READ_BYPASS=1 RLKV_WARM_INDICES=$PWD/logs/warm_sel_4a_stoch_a.json RLKV_WARM_PRIORITY=-1 RLKV_WARM_LEAD=12 RLKV_WARM_POLICY=trough RLKV_WARM_SIDECAR=$PWD/logs/warm_combined_v4b.json"
echo "=== V4EXTB ANALYSIS COMPLETE ===" >> $LOG
